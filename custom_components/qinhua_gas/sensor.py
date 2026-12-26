"""秦华燃气传感器实体。"""

from __future__ import annotations

import datetime as dt
from typing import Any

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorStateClass,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import UnitOfElectricPotential
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN
from .coordinator import QinhuaGasCoordinator

UNIT_YUAN = "元"
UNIT_PRICE = "元/m³"
UNIT_M3 = "m³"

TZ_CN = dt.timezone(dt.timedelta(hours=8))

SENSORS: list[dict[str, Any]] = [
    {
        "key": "balance",
        "name": "账户余额",
        "unit": UNIT_YUAN,
        "state_class": SensorStateClass.MEASUREMENT,
        "icon": "mdi:cash",
    },
    {
        "key": "price",
        "name": "当前气价",
        "unit": UNIT_PRICE,
        "state_class": SensorStateClass.MEASUREMENT,
        "icon": "mdi:tag",
    },
    {
        "key": "meter_total",
        "name": "表底累计用气量",
        "unit": UNIT_M3,
        "device_class": SensorDeviceClass.GAS,
        "state_class": SensorStateClass.TOTAL_INCREASING,
        "icon": "mdi:gas-meter",
    },
    {
        "key": "month_usage",
        "name": "本月用气",
        "unit": UNIT_M3,
        "device_class": SensorDeviceClass.GAS,
        "state_class": SensorStateClass.TOTAL,
        "icon": "mdi:fire",
    },
    {
        "key": "last_month_usage",
        "name": "上月用气",
        "unit": UNIT_M3,
        "device_class": SensorDeviceClass.GAS,
        "state_class": SensorStateClass.TOTAL,
        "icon": "mdi:fire",
    },
    {
        "key": "today_usage",
        "name": "今日用气",
        "unit": UNIT_M3,
        "state_class": SensorStateClass.MEASUREMENT,
        "icon": "mdi:fire",
    },
    {
        "key": "last_payment_amount",
        "name": "最近缴费金额",
        "unit": UNIT_YUAN,
        "state_class": SensorStateClass.MEASUREMENT,
        "icon": "mdi:cash",
    },
    {
        "key": "last_payment_time",
        "name": "最近缴费时间",
        "device_class": SensorDeviceClass.TIMESTAMP,
        "icon": "mdi:clock",
    },
    {
        "key": "battery",
        "name": "电池电压",
        "unit": UnitOfElectricPotential.VOLT,
        "device_class": SensorDeviceClass.VOLTAGE,
        "state_class": SensorStateClass.MEASUREMENT,
        "icon": "mdi:battery",
    },
    {
        "key": "valve",
        "name": "阀门状态",
        "icon": "mdi:valve",
    },
    {
        "key": "signal",
        "name": "信号强度",
        "state_class": SensorStateClass.MEASUREMENT,
        "icon": "mdi:signal",
    },
    {
        "key": "data_time",
        "name": "数据更新时间",
        "device_class": SensorDeviceClass.TIMESTAMP,
        "icon": "mdi:clock-check",
    },
]


def _to_float(value: Any) -> float | None:
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _parse_dt(value: Any) -> dt.datetime | None:
    if not value:
        return None
    text = str(value).strip()
    if text.endswith(".0"):
        text = text[:-2]
    for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M", "%Y-%m-%d"):
        try:
            naive = dt.datetime.strptime(text, fmt)
        except ValueError:
            continue
        return naive.replace(tzinfo=TZ_CN)
    return None


def _usage_rows(rows: Any) -> list[dict[str, Any]]:
    result: list[dict[str, Any]] = []
    for row in rows or []:
        if not isinstance(row, dict):
            continue
        result.append({"day": row.get("day"), "gas": _to_float(row.get("f_gas")) or 0.0})
    result.sort(key=lambda item: str(item.get("day") or ""))
    return result


def _build_values(item: dict[str, Any]) -> dict[str, Any]:
    balance_raw = item.get("balance") or {}
    meter_rows = [r for r in (item.get("meter") or []) if isinstance(r, dict)]
    meter_rows.sort(key=lambda r: str(r.get("f_hand_date") or ""), reverse=True)
    meter_latest = meter_rows[0] if meter_rows else {}

    this_month = _usage_rows(item.get("this_month"))
    last_month = _usage_rows(item.get("last_month"))

    payments = [p for p in (item.get("payments") or []) if isinstance(p, dict)]
    payments.sort(key=lambda p: str(p.get("orderDate") or ""), reverse=True)
    payment = payments[0] if payments else {}

    today = this_month[-1] if this_month else {}

    meter_total = _to_float(meter_latest.get("f_tablebase"))
    if meter_total is None:
        meter_total = _to_float(meter_latest.get("f_meter_base"))

    return {
        "balance": _to_float(balance_raw.get("balance")),
        "price": _to_float(balance_raw.get("nowPrice")),
        "meter_total": meter_total,
        "month_usage": round(sum(r["gas"] for r in this_month), 3) if this_month else None,
        "last_month_usage": round(sum(r["gas"] for r in last_month), 3) if last_month else None,
        "today_usage": today.get("gas"),
        "last_payment_amount": _to_float(payment.get("orderMoney")),
        "last_payment_time": _parse_dt(payment.get("orderDate")),
        "battery": _to_float(balance_raw.get("battery_level")),
        "valve": balance_raw.get("valveState"),
        "signal": _to_float(balance_raw.get("signal")),
        "data_time": _parse_dt(balance_raw.get("date")),
    }


def _build_attrs(item: dict[str, Any]) -> dict[str, dict[str, Any]]:
    return {
        "month_usage": {"daily": _usage_rows(item.get("this_month"))},
        "last_month_usage": {"daily": _usage_rows(item.get("last_month"))},
    }


class QinhuaGasSensor(CoordinatorEntity[QinhuaGasCoordinator], SensorEntity):
    """单张燃气卡上的一个数据点。"""

    _attr_has_entity_name = True

    def __init__(
        self,
        coordinator: QinhuaGasCoordinator,
        entry_id: str,
        card_id: str,
        device_name: str,
        spec: dict[str, Any],
    ) -> None:
        super().__init__(coordinator)
        self._card_id = card_id
        self._key = spec["key"]
        self._attr_name = spec["name"]
        self._attr_unique_id = f"{entry_id}_{card_id}_{spec['key']}"
        self._attr_icon = spec.get("icon")
        if "unit" in spec:
            self._attr_native_unit_of_measurement = spec["unit"]
        if "device_class" in spec:
            self._attr_device_class = spec["device_class"]
        if "state_class" in spec:
            self._attr_state_class = spec["state_class"]
        self._attr_device_info = {
            "identifiers": {(DOMAIN, card_id)},
            "name": device_name,
            "manufacturer": "西安秦华燃气",
            "model": "物联网燃气表",
        }

    @property
    def _item(self) -> dict[str, Any] | None:
        for item in self.coordinator.data or []:
            card = item.get("card") or {}
            if str(card.get("cardId")) == self._card_id:
                return item
        return None

    @property
    def native_value(self) -> Any:
        item = self._item
        if item is None:
            return None
        return _build_values(item).get(self._key)

    @property
    def extra_state_attributes(self) -> dict[str, Any] | None:
        item = self._item
        if item is None:
            return None
        return _build_attrs(item).get(self._key)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """按卡建立设备，每张卡一组传感器。"""
    coordinator: QinhuaGasCoordinator = hass.data[DOMAIN][entry.entry_id]
    entities: list[QinhuaGasSensor] = []
    for item in coordinator.data or []:
        card = item.get("card") or {}
        card_id = str(card.get("cardId"))
        if not card_id:
            continue
        user_name = card.get("userName") or ""
        device_name = f"秦华燃气 {card_id}"
        if user_name:
            device_name = f"{device_name}（{user_name}）"
        for spec in SENSORS:
            entities.append(
                QinhuaGasSensor(coordinator, entry.entry_id, card_id, device_name, spec)
            )
    async_add_entities(entities)
