"""Vehicle fridge controls derived from the mobile app's VehicleFridge UI."""
from __future__ import annotations

import json
import logging

from homeassistant.components.climate import ClimateEntity, ClimateEntityFeature, HVACMode
from homeassistant.const import ATTR_TEMPERATURE, UnitOfTemperature
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN
from .entity_helper import route_id_of_vin
from .gate import require_control
from .vehicle_hpcm import get_hpcm

_LOGGER = logging.getLogger(__name__)
CMD_FRIDGE = "remoteVehFrgControl"
PRESETS = {
    "冷冻": ("cool", -6),
    "冰沙": ("cool", -2),
    "冷藏": ("cool", 3),
    "药妆": ("cool", 7),
    "温奶": ("heat", 38),
    "热饮": ("heat", 50),
}
TEMPERATURES = {"cool": ("frgClTmp", -6, 15), "heat": ("frgHtTmp", 35, 50)}


V1_TEMPERATURES = {**TEMPERATURES, "cool": ("frgClTmp", 0, 7)}


def fridge_capability(coordinator, api):
    """Apply the APK hardware check and return its 0/1/2 capability."""
    hpcm = get_hpcm(coordinator)
    configured = hpcm.get("hc_car_refrigeratory")
    if configured is None:
        signal = ((coordinator.data or {}).get("vss") or {}).get("config_code") or {}
        config = signal.get("value")
        if isinstance(config, str):
            try:
                config = json.loads(config)
            except ValueError:
                return 0
        supported = isinstance(config, dict) and config.get("vehRefrigerator") == "LI1"
    else:
        supported = str(configured) == "1"
    if not supported:
        return 0
    platform = api._hmi_platform() or str(hpcm.get("hmi_platform") or "")
    if not platform:
        return 0
    return 2 if platform == "1" else 1


class FridgeClimate(CoordinatorEntity, ClimateEntity):
    _attr_has_entity_name = True
    _attr_name = "冰箱"
    _attr_icon = "mdi:fridge-outline"
    _attr_hvac_modes = [HVACMode.OFF, HVACMode.AUTO]
    _attr_supported_features = (
        ClimateEntityFeature.TARGET_TEMPERATURE
        | ClimateEntityFeature.TURN_ON
        | ClimateEntityFeature.TURN_OFF
    )
    _attr_temperature_unit = UnitOfTemperature.CELSIUS
    _attr_target_temperature_step = 1

    def __init__(self, coordinator, api, device_info, vin, *, capability):
        super().__init__(coordinator)
        self._api = api
        self._is_v2 = capability == 2
        self._temperatures = TEMPERATURES if self._is_v2 else V1_TEMPERATURES
        if self._is_v2:
            self._attr_preset_modes = list(PRESETS)
            self._attr_supported_features |= ClimateEntityFeature.PRESET_MODE
        else:
            self._attr_hvac_modes = [HVACMode.OFF, HVACMode.COOL, HVACMode.HEAT]
            self._attr_preset_modes = []
        self._attr_device_info = device_info
        self._attr_unique_id = f"{DOMAIN}_{route_id_of_vin(vin)}_fridge_climate"

    def _read(self, key):
        signal = ((self.coordinator.data or {}).get("vss") or {}).get(key) or {}
        try:
            return int(signal.get("value"))
        except (ValueError, TypeError):
            return None

    def _number(self, key):
        raw = self._read(key)
        return None if raw is None else raw + int(self._is_v2)

    def _power(self):
        status = self._number("fridge_status")
        return None if status is None else status not in (0, 4, 5)

    def _mode(self):
        power = self._power()
        if power is None:
            return None
        if not power:
            return "关闭"
        return {1: "制冷", 2: "制热"}.get(self._number("fridge_mode"))

    def _temperature(self, zone):
        cool = self._read("fridge_cool_temp")
        if cool is not None and 2**31 <= cool < 2**32:
            cool -= 2**32
        if zone == "cool":
            if cool is None:
                return None
            if not self._is_v2:
                # The V1 App display subtracts one and clamps to 0..7.
                return max(0, min(7, cool - 1))
            return cool if -6 <= cool <= 15 else None
        heat = self._read("fridge_heat_temp")
        # VehicleFridgeV2 uses CoolTempSt as its active target, including heat.
        if self._is_v2 and cool is not None and 35 <= cool <= 50 and self._mode() == "制热":
            return cool
        # The independent heating display in the App adds 29 to HeatTempSt.
        if heat is not None and 6 <= heat <= 21:
            return heat + 29
        return heat if heat is not None and 35 <= heat <= 50 else None

    @property
    def hvac_mode(self):
        power = self._power()
        if power is None:
            return None
        if not power:
            return HVACMode.OFF
        if self._is_v2:
            return HVACMode.AUTO
        return {"制冷": HVACMode.COOL, "制热": HVACMode.HEAT}.get(self._mode())

    @property
    def min_temp(self):
        zone = self._active_zone() if not self._is_v2 else None
        return self._temperatures[zone or "cool"][1]

    @property
    def max_temp(self):
        zone = self._active_zone() if not self._is_v2 else None
        return self._temperatures[zone or ("heat" if self._is_v2 else "cool")][2]

    @property
    def extra_state_attributes(self):
        return {
            "工作模式": self._mode(),
            "制冷目标温度": self._temperature("cool"),
            "制热目标温度": self._temperature("heat"),
        }

    def _active_zone(self):
        return {"制冷": "cool", "制热": "heat"}.get(self._mode())

    def _target_temperature(self):
        zone = self._active_zone()
        return self._temperature(zone) if zone else None

    if hasattr(ClimateEntity, "native_target_temperature"):
        native_target_temperature = property(_target_temperature)
        _attr_native_temperature_unit = UnitOfTemperature.CELSIUS
    else:
        target_temperature = property(_target_temperature)

    @property
    def preset_mode(self):
        if not self._is_v2:
            return None
        setting = (self._active_zone(), self._target_temperature())
        return next((name for name, preset in PRESETS.items() if setting == preset), None)

    @require_control
    async def _send(self, control_type, value):
        try:
            await self.hass.async_add_executor_job(self._api.send_command, CMD_FRIDGE, {
                "frgCtrlType": control_type, "frgCtrlValue": value,
            })
        except Exception as err:
            from .li_api import label_command_error
            raise label_command_error(self.name or "冰箱", err) from err
        finally:
            # Read vehicle state even if the command receipt was lost.
            try:
                await self.coordinator.async_request_refresh()
            except Exception:
                _LOGGER.debug("冰箱控制后刷新状态失败", exc_info=True)

    async def _send_temperature(self, zone, value):
        field, lower, upper = self._temperatures[zone]
        if not lower <= value <= upper or int(value) != value:
            raise HomeAssistantError(f"冰箱温度需为 {lower} 至 {upper} °C 的整数")
        # Keep the signed Celsius value on the wire. On 8797, unsigned
        # negative values sent as decimal strings produced a 50 °C target.
        await self._send(field, str(int(value)))


    async def async_turn_on(self):
        await self._send("frgModeState", "ON")

    async def async_turn_off(self):
        await self._send("frgModeState", "OFF")

    async def async_set_hvac_mode(self, hvac_mode):
        if hvac_mode == HVACMode.OFF:
            await self.async_turn_off()
        elif self._is_v2 and hvac_mode == HVACMode.AUTO:
            await self.async_turn_on()
        elif not self._is_v2 and hvac_mode in (HVACMode.COOL, HVACMode.HEAT):
            await self._send("frgModeState", "COOL" if hvac_mode == HVACMode.COOL else "HEAT")
        else:
            raise HomeAssistantError("当前冰箱不支持此工作模式")

    async def async_set_temperature(self, **kwargs):
        value = kwargs.get(ATTR_TEMPERATURE)
        if value is None:
            return
        if self._is_v2:
            zone = "heat" if value >= TEMPERATURES["heat"][1] else "cool"
        else:
            zone = self._active_zone()
            if zone is None:
                raise HomeAssistantError("请先选择冰箱的制冷或制热模式")
        await self._send_temperature(zone, value)

    async def async_set_preset_mode(self, preset_mode):
        if preset_mode not in self._attr_preset_modes:
            raise HomeAssistantError("当前冰箱不支持此预设")
        await self._send_temperature(*PRESETS[preset_mode])
