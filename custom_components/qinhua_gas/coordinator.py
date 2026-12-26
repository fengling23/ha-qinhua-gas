"""秦华燃气数据协调器。"""

from __future__ import annotations

import logging
from datetime import timedelta

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryAuthFailed
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .api import QinhuaAuthError, QinhuaGasClient
from .const import DOMAIN

LOGGER = logging.getLogger(__name__)


class QinhuaGasCoordinator(DataUpdateCoordinator):
    """按固定间隔拉取每张燃气卡的完整快照。"""

    def __init__(
        self,
        hass: HomeAssistant,
        entry: ConfigEntry,
        client: QinhuaGasClient,
        poll_minutes: int,
    ) -> None:
        super().__init__(
            hass,
            LOGGER,
            name=DOMAIN,
            update_interval=timedelta(minutes=poll_minutes),
            config_entry=entry,
        )
        self.client = client

    async def _async_update_data(self) -> list[dict]:
        try:
            return await self.client.snapshot()
        except QinhuaAuthError as err:
            raise ConfigEntryAuthFailed(str(err)) from err
        except Exception as err:  # noqa: BLE001 - 统一转成 UpdateFailed
            raise UpdateFailed(f"取数失败：{err}") from err
