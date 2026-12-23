"""Vehicle fridge controls derived from the mobile app's VehicleFridge UI."""
from __future__ import annotations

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


def fridge_supported(data):
    hpcm = get_hpcm(data["coordinator"])
    ability = data.get("ability")
    if hpcm.get("hc_car_refrigeratory") is not None:
        return hpcm.has("hc_car_refrigeratory")
    return ability is not None and ability.is_supported("fridge")


class FridgeClimate(CoordinatorEntity, ClimateEntity):
    _attr_has_entity_name = True
    _attr_name = "冰箱"
    _attr_icon = "mdi:fridge-outline"
    _attr_hvac_modes = [HVACMode.OFF, HVACMode.AUTO]
    _attr_preset_modes = list(PRESETS)
    _attr_supported_features = (
        ClimateEntityFeature.TARGET_TEMPERATURE
        | ClimateEntityFeature.TURN_ON
        | ClimateEntityFeature.TURN_OFF
        | ClimateEntityFeature.PRESET_MODE
    )
    _attr_temperature_unit = UnitOfTemperature.CELSIUS
    _attr_min_temp = TEMPERATURES["cool"][1]
    _attr_max_temp = TEMPERATURES["heat"][2]
    _attr_target_temperature_step = 1

    def __init__(self, coordinator, api, device_info, vin):
        super().__init__(coordinator)
        self._api = api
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
        return None if raw is None else raw + int(self._api._hmi_platform() == "1")

    def _power(self):
        status = self._number("fridge_status")
        return None if status is None else status not in (0, 4, 5)

    def _mode(self):
        if self._power() is False:
            return "关闭"
        return {1: "制冷", 2: "制热"}.get(self._number("fridge_mode"))

    def _temperature(self, zone):
        cool = self._read("fridge_cool_temp")
        if cool is not None and 2**31 <= cool < 2**32:
            cool -= 2**32
        if zone == "cool":
            return cool if cool is not None and -6 <= cool <= 15 else None
        heat = self._read("fridge_heat_temp")
        # VehicleFridgeV2 uses CoolTempSt as its active target, including heat.
        if cool is not None and 35 <= cool <= 50 and self._mode() == "制热":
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
        return HVACMode.AUTO if power else HVACMode.OFF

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
        field, lower, upper = TEMPERATURES[zone]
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
        elif hvac_mode == HVACMode.AUTO:
            await self.async_turn_on()
        else:
            raise HomeAssistantError("冰箱由设定温度决定制冷或制热")

    async def async_set_temperature(self, **kwargs):
        value = kwargs.get(ATTR_TEMPERATURE)
        if value is None:
            return
        zone = "heat" if value >= TEMPERATURES["heat"][1] else "cool"
        await self._send_temperature(zone, value)

    async def async_set_preset_mode(self, preset_mode):
        await self._send_temperature(*PRESETS[preset_mode])
