"""
Water heater platform for Baxi Hybrid App custom integration for Home Assistant.

custom_components/baxi_hybridapp_home/water_heater.py
"""

from __future__ import annotations

from homeassistant.components.water_heater import (
    WaterHeaterEntity,
    WaterHeaterEntityFeature,
)
from homeassistant.const import UnitOfTemperature
from homeassistant.exceptions import HomeAssistantError
import asyncio
from .const import (
    DOMAIN,
    PARAM_ID_SETPOINT_COMFORT, PARAM_ID_SETPOINT_ECO,
    SANITARY_MIN_TEMP, SANITARY_MAX_TEMP,
    WRITE_GRACE_SECONDS,
)
from .device import async_add_provided_entities, build_device_info
from homeassistant.util import dt as dt_util

# Scritture verso il device: una alla volta.
PARALLEL_UPDATES = 1

# ---------------------------------------------------------
# Classe base con helper comuni per Comfort/Eco
# ---------------------------------------------------------
class BaxiSanitaryBase:
    #"""Metodi e utility comuni per entità Comfort/Eco."""

    @property
    def available(self) -> bool:
        # Non è una CoordinatorEntity: controlla l'esito dell'ultimo
        # aggiornamento (False se il cloud è irraggiungibile).
        # Disponibile se c'è il setpoint: le caldaie istantanee (LUNA) non
        # hanno la temperatura dell'accumulo, che resta solo assente.
        return self._coordinator.last_update_success and self.native_target_temperature is not None

    def _raise_write_failed(self, translation_key: str, value: float):
        raise HomeAssistantError(
            translation_domain=DOMAIN,
            translation_key=translation_key,
            translation_placeholders={"value": f"{value:.0f}"},
        )

    async def _grace_refresh(self):
        """Attende il read-back del device e riallinea dal cloud."""
        await asyncio.sleep(WRITE_GRACE_SECONDS)
        await self._coordinator.async_request_refresh()

    async def _log_put(self, mode: str, value: float):
        #"""Scrive un evento nel registro attività (Logbook) e sul bus."""
        await self.hass.services.async_call(
            "logbook",
            "log",
            {
                "name": f"Sanitario {mode}",
                "message": f"impostato a {value:.0f}°C",
                "entity_id": self.entity_id,
            },
            blocking=False,
        )
        # Evento personalizzato utile per automazioni
        self.hass.bus.async_fire(
            "baxi_hybridapp_put",
            {
                "entity_id": self.entity_id,
                "mode": mode,
                "value": value,
                "when": dt_util.utcnow().isoformat(),
            },
        )

# COMFORT
class BaxiSanitaryComfort(BaxiSanitaryBase, WaterHeaterEntity):
    """
    Entità Comfort
    """

    _attr_has_entity_name = True
    _attr_translation_key = "dhw_comfort"
    _attr_unique_id = "baxi_water_heater_comfort"
    _source_attr = "setpoint_comfort_temp"
    _attr_native_temperature_unit = UnitOfTemperature.CELSIUS
    _attr_supported_features = WaterHeaterEntityFeature.TARGET_TEMPERATURE

    def __init__(self, coordinator, api):
        self._api = api
        self._coordinator = coordinator
        # override locale della modalità, opzionale
        self._mode_override: str | None = None

    # ---------------- Base ----------------

    @property
    def native_current_temperature(self):
        # mostriamo la temperatura di accumulo come "current"
        return self._api.dhw_storage_temp

    @property
    def min_temp(self):
        return SANITARY_MIN_TEMP

    @property
    def max_temp(self):
        return SANITARY_MAX_TEMP

    def _current_mode(self) -> str:
        """eco|comfort (usa override locale se impostato, altrimenti lo stato calcolato)."""
        if self._mode_override in ("eco", "comfort"):
            return self._mode_override
        mode = (self._api.sanitary_mode_now or "").strip().lower()
        return "Attivo" if mode == "comfort" else "Non attivo"

    # ---------------- On/Off + icone ----------------
    @property
    def is_on(self) -> bool:
        val = (self._api.sanitary_on or "").lower()
        return val.startswith("on")

    @property
    def icon(self) -> str:
        mode = self._mode_override or (self._api.sanitary_mode_now or "").strip().lower()
        return "mdi:water-boiler" if mode == "comfort" else "mdi:water-boiler-off"

    # ---------------- Operation Mode ----------------
    @property
    def current_operation(self):
        return self._current_mode()

    async def async_set_operation_mode(self, operation_mode: str) -> None:
        # switch locale della modalità (solo per test UI)
        mode = operation_mode.strip().lower()
        if mode not in ("eco", "comfort"):
            return
        self._mode_override = mode
        self.async_write_ha_state()

    # ---------------- Target Temperature (setpoint) ----------------   
    @property
    def native_target_temperature(self):
        return self._api.setpoint_comfort_temp

    @property
    def target_temperature_step(self) -> float:
        return 1.0  # step a 1°C

    async def async_set_temperature(self, **kwargs) -> None:
        """Scrive il setpoint Comfort o Eco su Baxi (PUT) e aggiorna l'entità."""
        new_t = kwargs.get("temperature")
        if new_t is None:
            return
        # clamp 30..52
        new_t = max(self.min_temp, min(self.max_temp, float(new_t)))
    
        param_id = PARAM_ID_SETPOINT_COMFORT
    
        # fallback sicurezza
        if not param_id:
            # Se non hai ancora messo gli ID, aggiorna solo localmente per test UI
            self._api.setpoint_comfort_temp = new_t
            self.async_write_ha_state()
            return
    
        ok = await self.hass.async_add_executor_job(
            self._api.set_configuration_parameter, param_id, int(new_t)
        )
    
        if not ok:
            self._raise_write_failed("comfort_setpoint_failed", new_t)

        if ok:
            # 1) Aggiorna subito in locale (optimistic UI)
            self._api.setpoint_comfort_temp = new_t
            self.async_write_ha_state()

            mode = "comfort"
            await self._log_put(mode, new_t) # vedi nelle attività

            # 2) Refresh differito in background: grazia per il read-back del
            # device, senza bloccare la service call.
            self.hass.async_create_task(self._grace_refresh())

    # ---------------- Extra ----------------
    @property
    def extra_state_attributes(self):
        mode = self._current_mode()
        return {
            "stato_sanitario": "Acceso" if self.is_on else "Spento",
            "modalita": mode,                                 # eco|comfort (override o API)
            "setpoint_comfort": self._api.setpoint_comfort_temp,
            "setpoint_eco": self._api.setpoint_eco_temp,
        }

    @property
    def device_info(self):
        return build_device_info(self._api)


# ECO
class BaxiSanitaryEco(BaxiSanitaryBase, WaterHeaterEntity):
    """
    Entità Eco
    """

    _attr_has_entity_name = True
    _attr_translation_key = "dhw_eco"
    _attr_unique_id = "baxi_water_heater_eco"
    _source_attr = "setpoint_eco_temp"
    _attr_native_temperature_unit = UnitOfTemperature.CELSIUS
    _attr_supported_features = WaterHeaterEntityFeature.TARGET_TEMPERATURE

    def __init__(self, coordinator, api):
        self._api = api
        self._coordinator = coordinator
        # override locale della modalità, opzionale
        self._mode_override: str | None = None

    # ---------------- Base ----------------
        
    @property
    def native_current_temperature(self):
        # mostriamo la temperatura di accumulo come "current"
        return self._api.dhw_storage_temp

    @property
    def min_temp(self):
        return SANITARY_MIN_TEMP

    @property
    def max_temp(self):
        return SANITARY_MAX_TEMP

    def _current_mode(self) -> str:
        """eco|comfort (usa override locale se impostato, altrimenti lo stato calcolato)."""
        if self._mode_override in ("eco", "comfort"):
            return self._mode_override
        mode = (self._api.sanitary_mode_now or "").strip().lower()
        return "Non attivo" if mode == "comfort" else "Attivo"

    # ---------------- On/Off + icone ----------------
    @property
    def is_on(self) -> bool:
        val = (self._api.sanitary_on or "").lower()
        return val.startswith("on")

    @property
    def icon(self) -> str:
        mode = self._mode_override or (self._api.sanitary_mode_now or "").strip().lower()
        return "mdi:water-boiler-off" if mode == "comfort" else "mdi:water-boiler"

    # ---------------- Operation Mode ----------------
    @property
    def current_operation(self):
        return self._current_mode()

    async def async_set_operation_mode(self, operation_mode: str) -> None:
        # switch locale della modalità (solo per test UI)
        mode = operation_mode.strip().lower()
        if mode not in ("eco", "comfort"):
            return
        self._mode_override = mode
        self.async_write_ha_state()

    # ---------------- Target Temperature (setpoint) ----------------  
    @property
    def native_target_temperature(self):
        return self._api.setpoint_eco_temp

    @property
    def target_temperature_step(self) -> float:
        return 1.0  # step a 1°C

    async def async_set_temperature(self, **kwargs) -> None:
        """Scrive il setpoint Eco su Baxi (PUT) e aggiorna l'entità."""
        new_t = kwargs.get("temperature")
        if new_t is None:
            return
        # clamp 30..52
        new_t = max(self.min_temp, min(self.max_temp, float(new_t)))
    
        param_id = PARAM_ID_SETPOINT_ECO
    
        if not param_id:
            # Se non hai ancora messo gli ID, aggiorna solo localmente per test UI
            self._api.setpoint_eco_temp = new_t
            self.async_write_ha_state()
            return
    
        ok = await self.hass.async_add_executor_job(
            self._api.set_configuration_parameter, param_id, int(new_t)
        )
    
        if not ok:
            self._raise_write_failed("eco_setpoint_failed", new_t)

        if ok:
            # 1) Aggiorna subito in locale (optimistic UI)
            self._api.setpoint_eco_temp = new_t
            self.async_write_ha_state()

            mode = "eco"
            await self._log_put(mode, new_t) # vedi nelle attività

            # 2) Refresh differito in background: grazia per il read-back del
            # device, senza bloccare la service call.
            self.hass.async_create_task(self._grace_refresh())

    # ---------------- Extra ----------------
    @property
    def extra_state_attributes(self):
        mode = self._current_mode()
        return {
            "stato_sanitario": "Acceso" if self.is_on else "Spento",
            "modalita": mode,                                 # eco|comfort (override o API)
            "setpoint_comfort": self._api.setpoint_comfort_temp,
            "setpoint_eco": self._api.setpoint_eco_temp,
        }

    @property
    def device_info(self):
        return build_device_info(self._api)


# Home Assistant < 2026.11 non conosce i nomi "native_*": lì le proprietà
# vengono ancora lette con i nomi vecchi. Li esponiamo solo in quel caso,
# così su HA >= 2026.11 non compare il warning di deprecazione.
if not hasattr(WaterHeaterEntity, "native_current_temperature"):
    for _cls in (BaxiSanitaryComfort, BaxiSanitaryEco):
        _cls._attr_temperature_unit = UnitOfTemperature.CELSIUS
        _cls.current_temperature = property(
            lambda self: self.native_current_temperature
        )
        _cls.target_temperature = property(
            lambda self: self.native_target_temperature
        )


async def async_setup_entry(hass, entry, async_add_entities):
    api = entry.runtime_data.api
    coordinator = entry.runtime_data.coordinator
    async_add_provided_entities(hass, api, "water_heater", [
        BaxiSanitaryComfort(coordinator, api),
        BaxiSanitaryEco(coordinator, api),
    ], async_add_entities)
