"""秦华燃气微网厅只读客户端。

协议要点（2026-12 起）：
1. POST /rs/auth 用 openid 换 JWT 与 RSA 公钥；
2. 业务请求体先用 AES-GCM 加密，密钥用 RSA-OAEP 封装进 ukey 请求头，
   同时带 Authorization: Bearer <jwt> 与 token: <openid>；
3. 响应同样是 AES-GCM 密文，用同一把密钥解密。

只实现只读接口，不含控阀、写表、缴费。
报文加解密与 ukey 构造参考 baiyz0825/ha-qinhua-gas（MIT）。
"""

from __future__ import annotations

import base64
import hashlib
import json
import os
import time
from typing import Any

import aiohttp
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

BASE_URL = "http://wkf.qhgas.com"
UA = (
    "Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X) AppleWebKit/605.1.15 "
    "(KHTML, like Gecko) Mobile/15E148 MicroMessenger/8.0.50(0x1800322d) "
    "NetType/WIFI Language/zh_CN"
)

READ_ONLY_PATHS = {
    "user_card": "/rs/WX/userCard",
    "balance": "/rs/WX/getLastBalance",
    "meter": "/rs/WX/meterRead",
    "usage": "/rs/WX/getFulseAnalysis",
    "payments": "/rs/WX/searchSellgas",
}

_TIMEOUT = aiohttp.ClientTimeout(total=45)


class QinhuaAuthError(Exception):
    """openid 失效或被拒绝。"""


class QinhuaApiError(Exception):
    """接口返回异常。"""


def _compact(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))


def _token_s(payload: dict[str, Any]) -> str:
    return hashlib.md5((_compact({"data": payload}) + "qhgas").encode()).hexdigest()


def _encrypt(value: Any) -> tuple[str, bytes]:
    key, iv = os.urandom(32), os.urandom(12)
    sealed = AESGCM(key).encrypt(iv, _compact(value).encode(), None)
    return f"{base64.b64encode(iv).decode()}:{base64.b64encode(sealed).decode()}", key


def _decrypt(text: str, key: bytes) -> Any:
    iv64, sealed64 = text.strip().strip('"').split(":", 1)
    plain = AESGCM(key).decrypt(base64.b64decode(iv64), base64.b64decode(sealed64), None)
    return json.loads(plain)


def _make_ukey(public_key_der_b64: str, path: str, jwt: str, key: bytes) -> str:
    now_ms = int(time.time() * 1000)
    nonce = os.urandom(16)
    signature = hashlib.sha256(f"POST\n{path}\n{UA}\n{jwt}".encode()).hexdigest()
    clear = f"{key.hex()}|{now_ms}|{nonce.hex()}|{signature}".encode()
    public = serialization.load_der_public_key(base64.b64decode(public_key_der_b64))
    encrypted = public.encrypt(
        clear,
        padding.OAEP(
            mgf=padding.MGF1(hashes.SHA256()),
            algorithm=hashes.SHA256(),
            label=None,
        ),
    )
    return base64.b64encode(encrypted).decode()


class QinhuaGasClient:
    """一个 openid 对应的只读客户端。"""

    def __init__(self, session: aiohttp.ClientSession, openid: str, base_url: str = BASE_URL) -> None:
        self._http = session
        self.openid = openid
        self.base_url = base_url.rstrip("/")
        self._jwt: str | None = None
        self._public_key: str | None = None

    async def authenticate(self) -> None:
        body = {"openid": self.openid, "timestamp": int(time.time() * 1000)}
        headers = {
            "User-Agent": UA,
            "Origin": self.base_url,
            "Referer": f"{self.base_url}/index.html",
            "X-Requested-With": "XMLHttpRequest",
            "Content-Type": "application/json",
        }
        async with self._http.post(
            f"{self.base_url}/rs/auth", json=body, headers=headers, timeout=_TIMEOUT
        ) as resp:
            if resp.status in (401, 403):
                raise QinhuaAuthError(f"授权被拒绝（HTTP {resp.status}），openid 可能已失效")
            if resp.status >= 400:
                raise QinhuaApiError(f"授权请求失败（HTTP {resp.status}）")
            try:
                data = await resp.json(content_type=None)
            except (aiohttp.ContentTypeError, ValueError) as err:
                raise QinhuaApiError("授权响应不是合法 JSON") from err

        session = data.get("session") if isinstance(data, dict) else None
        if (
            not isinstance(data, dict)
            or not data.get("success")
            or not data.get("token")
            or not isinstance(session, dict)
            or not session.get("publicKey")
        ):
            raise QinhuaAuthError("授权失败：openid 可能已失效")
        self._jwt = str(data["token"])
        self._public_key = str(session["publicKey"])

    async def call(self, endpoint: str, payload: dict[str, Any]) -> Any:
        if endpoint not in READ_ONLY_PATHS:
            raise ValueError(f"不允许的接口：{endpoint}")
        path = READ_ONLY_PATHS[endpoint]

        last_error: Exception | None = None
        for attempt in range(2):
            if not self._jwt or not self._public_key:
                await self.authenticate()
            wrapped = {"data": payload, "tokenS": _token_s(payload)}
            encrypted, key = _encrypt(wrapped)
            headers = {
                "Authorization": f"Bearer {self._jwt}",
                "token": self.openid,
                "ukey": _make_ukey(self._public_key, path, self._jwt, key),
                "User-Agent": UA,
                "Origin": self.base_url,
                "Referer": f"{self.base_url}/index.html",
                "X-Requested-With": "XMLHttpRequest",
                "Content-Type": "application/json",
            }
            try:
                async with self._http.post(
                    f"{self.base_url}{path}",
                    json={"encrypted": encrypted},
                    headers=headers,
                    timeout=_TIMEOUT,
                ) as resp:
                    raw = await resp.text()
                    if resp.status in (401, 403):
                        raise QinhuaAuthError("会话失效")
                    if resp.status >= 400:
                        raise QinhuaApiError(f"{endpoint} 请求失败（HTTP {resp.status}）")
                return _decrypt(raw, key)
            except QinhuaAuthError as err:
                last_error = err
                self._jwt = None
                self._public_key = None
                if attempt:
                    raise QinhuaAuthError("重新授权后仍然被拒绝，openid 可能已失效") from err
        raise QinhuaAuthError("授权失败") from last_error

    async def snapshot(self) -> list[dict[str, Any]]:
        """返回每张卡一份完整快照。"""
        cards = await self.call("user_card", {"userId": self.openid})
        if not isinstance(cards, list):
            return []

        result: list[dict[str, Any]] = []
        for card in cards:
            if not isinstance(card, dict) or not card.get("cardId"):
                continue
            card_id = str(card["cardId"])
            balance = await self.call("balance", {"cardId": card_id})
            values = balance if isinstance(balance, dict) else {}

            price = values.get("nowPrice", "")
            if isinstance(price, float) and price.is_integer():
                price = int(price)

            meter = await self.call(
                "meter",
                {
                    "cardId": card_id,
                    "userName": card.get("userName", ""),
                    "nowPrice": price,
                },
            )
            this_month = await self.call(
                "usage", {"f_card_id": card_id, "dateType": "本月", "groupname": "day"}
            )
            last_month = await self.call(
                "usage", {"f_card_id": card_id, "dateType": "上月", "groupname": "day"}
            )
            payments = await self.call("payments", {"userId": self.openid, "cardId": card_id})

            result.append(
                {
                    "card": card,
                    "balance": values,
                    "meter": meter if isinstance(meter, list) else [],
                    "this_month": this_month if isinstance(this_month, list) else [],
                    "last_month": last_month if isinstance(last_month, list) else [],
                    "payments": payments if isinstance(payments, list) else [],
                }
            )
        return result
