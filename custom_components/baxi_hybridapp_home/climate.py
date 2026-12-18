"""
Climate platform for Baxi Hybrid App — termostato della zona 1 (#27).

- Temperatura attuale: "Zona 1 - Temperatura ambiente" (api.temp_int).
- Modalità: "Modo zona 1" → Automatico = auto (segue il programma),
  Comfort e Risparmio = heat, Spento = off. Preset: comfort (Comfort),
  eco (Risparmio), none (Automatico, Spento).
- Temperatura richiesta: in Automatico la fascia in corso del programma
  "Riscaldamento - Zona 1"; in Comfort e Risparmio "Set-point comfort zona 1",
  che è la temperatura in vigore nella zona (segue anche il programma, il
  Risparmio e il Comfort, con 10-16 s di ritardo dopo un cambio di modo).
- Azione: dal riscaldamento in corso ("Riscaldamento per counter"), dove il
  modello lo pubblica.

Creato solo con zone gestite dall'app ("Numero zone" ≥ 1, DISABLED_BY_CONFIG):
le caldaie LUNA sì, gli ibridi no (la zona la gestisce il pannello). Una sola
entità (stesso unique_id) con il comportamento scelto dai dati del modello:
- BaxiZone1Climate: comune a tutti i modelli;
- BaxiZone1GasClimate: modelli con la fiamma (caldaie a gas): azione dalla
  fiamma accesa senza prelievo di acqua calda ("Sanitario on") e attributo
  `fiamma`.

Scritture (dalla 0.10.0-beta.4, da verificare sul campo; dalla beta.6 per
nome nel catalogo del modello, come le altre: writes.py):
- auto → comando Automatico, off → Spento, preset eco → Risparmio,
  preset none → Automatico;
- heat / preset comfort → Comfort fino alla prossima fascia del programma,
  con la temperatura del Comfort invariata;
- cambio di temperatura: in Comfort solo la temperatura (l'ora di fine resta);
  altrimenti Comfort con quella temperatura fino alla prossima fascia, poi la
  caldaia torna da sola ad Automatico e al programma. A zona spenta: errore.
Senza una prossima fascia nota il Comfort dura fino a mezzanotte (ora italiana).
Dalla beta.7 il Comfort parte con il comando e solo dopo si scrivono fine e
temperatura (vedi api.start_zone1_comfort, #31).
I valori scritti restano in attesa di conferma del cloud (api.set_pending);
finché un modo Comfort o Risparmio scritto non è confermato, senza una
temperatura scritta, la temperatura richiesta resta vuota.

Temperature con i nomi "native_*" di Home Assistant 2026.11 (i nomi vecchi
smettono di funzionare nella 2027.11); per le versioni precedenti un blocco in
fondo al file ricrea i nomi vecchi, come in water_heater.py.

custom_components/baxi_hybridapp_home/climate.py
"""

import asyncio
import logging
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from homeassistant.components.climate import (
    ATTR_HVAC_MODE,
    PRESET_COMFORT,
    PRESET_ECO,
    PRESET_NONE,
    ClimateEntity,
    ClimateEntityFeature,
    HVACAction,
    HVACMode,
)
from homeassistant.const import (
    ATTR_TEMPERATURE,
    PRECISION_HALVES,
    PRECISION_TENTHS,
    UnitOfTemperature,
)
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError
from homeassistant.helpers.update_coordinator import CoordinatorEntity
from homeassistant.util import slugify

from .const import DOMAIN, WRITE_GRACE_SECONDS
from .device import async_add_provided_entities, async_write, build_device_info

_LOGGER = logging.getLogger(__name__)

# Scrive sul device: una scrittura alla volta.
PARALLEL_UPDATES = 1

_TZ = ZoneInfo("Europe/Rome")

# Modo zona 1 (stringhe del mapper in metrics.py) → modalità e preset HA.
_HVAC_MODE_OF_ZONE_MODE = {
    "Automatico": HVACMode.AUTO,
    "Comfort": HVACMode.HEAT,
    "Risparmio": HVACMode.HEAT,
    "Spento": HVACMode.OFF,
}
_PRESET_OF_ZONE_MODE = {
    "Automatico": PRESET_NONE,
    "Comfort": PRESET_COMFORT,
    "Risparmio": PRESET_ECO,
    "Spento": PRESET_NONE,
}
# Modi che si impostano con un solo comando (il Comfort ha anche la fine).
_ZONE_MODE_OF_HVAC_MODE = {HVACMode.AUTO: "Automatico", HVACMode.OFF: "Spento"}
_ZONE_MODE_OF_PRESET = {PRESET_NONE: "Automatico", PRESET_ECO: "Risparmio"}


def comfort_end(api, now: datetime | None = None) -> datetime:
    """Fine di un Comfort avviato da HA: la prossima fascia del programma.

    Senza un prossimo cambio noto (programma non letto) o con uno già passato:
    la mezzanotte successiva, come la fine a riposo pubblicata dalla caldaia.
    """
    now = (now or datetime.now(_TZ)).astimezone(_TZ)
    next_change = getattr(api, "zone1_schedule_next_change", None)
    if isinstance(next_change, datetime) and next_change > now:
        return next_change
    return datetime.combine(now.date() + timedelta(days=1), datetime.min.time(), _TZ)


def _round_half(value: float) -> float:
    return round(float(value) * 2) / 2


class BaxiZone1Climate(CoordinatorEntity, ClimateEntity):
    """Termostato della zona 1."""

    _attr_has_entity_name = True
    _attr_translation_key = "zone_1"
    _attr_native_temperature_unit = UnitOfTemperature.CELSIUS
    _attr_precision = PRECISION_TENTHS
    _attr_target_temperature_step = PRECISION_HALVES
    # Range del setpoint Comfort della zona (parametro 5-30 °C, passo 0,5).
    _attr_min_temp = 5.0
    _attr_max_temp = 30.0
    _attr_hvac_modes = [HVACMode.AUTO, HVACMode.HEAT, HVACMode.OFF]
    _attr_preset_modes = [PRESET_NONE, PRESET_COMFORT, PRESET_ECO]
    _attr_supported_features = (
        ClimateEntityFeature.TARGET_TEMPERATURE
        | ClimateEntityFeature.PRESET_MODE
        | ClimateEntityFeature.TURN_ON
        | ClimateEntityFeature.TURN_OFF
    )
    # L'entità esiste solo se il modello ha il programma della zona 1.
    _source_attr = "zone1_schedule_temp"

    def __init__(self, coordinator, api) -> None:
        super().__init__(coordinator)
        self._api = api
        self._attr_unique_id = "baxi_climate_zone_1"
        serial_slug = slugify(str(getattr(api, "serialNumber", None) or "unknown"))
        self._attr_suggested_object_id = f"baxi_{serial_slug}_zone_1"

    @property
    def device_info(self) -> dict:
        return build_device_info(self._api)

    @property
    def available(self) -> bool:
        return super().available and (
            self._api.zone1_mode is not None or self._api.zone1_schedule_temp is not None
        )

    @property
    def native_current_temperature(self) -> float | None:
        return self._api.temp_int

    @property
    def hvac_mode(self) -> HVACMode | None:
        return _HVAC_MODE_OF_ZONE_MODE.get(self._api.zone1_mode)

    @property
    def preset_mode(self) -> str | None:
        return _PRESET_OF_ZONE_MODE.get(self._api.zone1_mode)

    @property
    def native_target_temperature(self) -> float | None:
        mode = self._api.zone1_mode
        if mode == "Automatico":
            # Il programma, non il setpoint: subito giusto anche nei secondi
            # dopo un cambio di modo, quando il setpoint è ancora il vecchio.
            schedule = self._api.zone1_schedule_temp
            return schedule if schedule is not None else self._api.zone1_comfort_setpoint
        if mode in ("Comfort", "Risparmio"):
            # Modo scritto da HA e non ancora confermato, senza una temperatura
            # scritta: il setpoint è ancora quello del modo precedente (es. i
            # 5 °C dello Spento, #31). Nessuna temperatura finché non arriva.
            if self._api.is_pending("zone1_mode") and not self._api.is_pending(
                "zone1_comfort_setpoint"
            ):
                return None
            return self._api.zone1_comfort_setpoint
        return None  # Spento: nessuna richiesta

    @property
    def hvac_action(self) -> HVACAction | None:
        if self._api.zone1_mode == "Spento":
            return HVACAction.OFF
        active = getattr(self._api, "heating_active", None)
        if active == "On":
            return HVACAction.HEATING
        if active == "Off":
            return HVACAction.IDLE
        return None

    @property
    def extra_state_attributes(self) -> dict:
        # L'API azzera la fine del Comfort fuori dal Comfort.
        comfort_end_at = self._api.zone1_comfort_end
        return {
            "modo_zona": self._api.zone1_mode,
            "temperatura_programmata": self._api.zone1_schedule_temp,
            "setpoint_zona": self._api.zone1_comfort_setpoint,
            "comfort_fino_alle": comfort_end_at.isoformat() if comfort_end_at else None,
        }

    # ── Scritture ──────────────────────────────────────────────────────────
    async def async_set_temperature(self, **kwargs) -> None:
        hvac_mode = kwargs.get(ATTR_HVAC_MODE)
        temperature = kwargs.get(ATTR_TEMPERATURE)
        if hvac_mode == HVACMode.OFF or temperature is None:
            if hvac_mode is not None:
                await self.async_set_hvac_mode(hvac_mode)
            return
        temperature = _round_half(temperature)
        mode = self._api.zone1_mode
        if mode == "Spento" and hvac_mode is None:
            raise ServiceValidationError(
                translation_domain=DOMAIN,
                translation_key="zone1_off",
            )
        if mode == "Comfort":
            # Comfort già attivo: cambia solo la temperatura, l'ora di fine resta.
            await self._write(
                "temperature", self._api.set_zone1_setpoint, temperature,
            )
            self._api.set_pending("zone1_comfort_setpoint", temperature)
        else:
            await self._start_comfort(temperature)
        self._after_write()

    async def async_set_hvac_mode(self, hvac_mode: HVACMode) -> None:
        zone_mode = _ZONE_MODE_OF_HVAC_MODE.get(hvac_mode)
        if zone_mode is not None:
            await self._set_zone_mode(zone_mode)
        elif hvac_mode == HVACMode.HEAT:
            if self._api.zone1_mode in ("Comfort", "Risparmio"):
                return  # già in heat
            await self._start_comfort(None)
            self._after_write()
        else:
            raise ServiceValidationError(
                translation_domain=DOMAIN,
                translation_key="invalid_option",
                translation_placeholders={"option": str(hvac_mode)},
            )

    async def async_set_preset_mode(self, preset_mode: str) -> None:
        zone_mode = _ZONE_MODE_OF_PRESET.get(preset_mode)
        if zone_mode is not None:
            await self._set_zone_mode(zone_mode)
        elif preset_mode == PRESET_COMFORT:
            if self._api.zone1_mode == "Comfort":
                return
            await self._start_comfort(None)
            self._after_write()
        else:
            raise ServiceValidationError(
                translation_domain=DOMAIN,
                translation_key="invalid_option",
                translation_placeholders={"option": str(preset_mode)},
            )

    async def async_turn_on(self) -> None:
        await self.async_set_hvac_mode(HVACMode.AUTO)

    async def async_turn_off(self) -> None:
        await self.async_set_hvac_mode(HVACMode.OFF)

    async def _set_zone_mode(self, zone_mode: str) -> None:
        if self._api.zone1_mode == zone_mode:
            return
        await self._write(zone_mode, self._api.set_zone1_mode, zone_mode)
        self._api.set_pending("zone1_mode", zone_mode)
        if zone_mode != "Comfort":
            self._api.zone1_comfort_end = None
        self._after_write()

    async def _start_comfort(self, temperature: float | None) -> None:
        end = comfort_end(self._api)
        await self._write(
            "Comfort", self._api.start_zone1_comfort, temperature, end,
        )
        _LOGGER.info(
            "🌡️ Zona 1: Comfort%s fino alle %s",
            f" a {temperature} °C" if temperature is not None else "",
            end.strftime("%d/%m %H:%M"),
        )
        self._api.set_pending("zone1_mode", "Comfort")
        self._api.set_pending("zone1_comfort_end", end)
        if temperature is not None:
            self._api.set_pending("zone1_comfort_setpoint", temperature)

    async def _write(self, action: str, func, *args) -> None:
        # Modello non verificato o senza i comandi della zona: errore che lo
        # spiega (async_write); False = rifiuto del cloud.
        ok = await async_write(self.hass, func, *args)
        if not ok:
            raise HomeAssistantError(
                translation_domain=DOMAIN,
                translation_key="zone1_failed",
                translation_placeholders={"action": action},
            )

    def _after_write(self) -> None:
        # Optimistic + refresh differito (il device ri-pubblica con ritardo).
        self.async_write_ha_state()
        self.hass.async_create_task(self._grace_refresh())

    async def _grace_refresh(self) -> None:
        await asyncio.sleep(WRITE_GRACE_SECONDS)
        await self.coordinator.async_request_refresh()


class BaxiZone1GasClimate(BaxiZone1Climate):
    """Termostato della zona 1 sulle caldaie a gas (modelli con la fiamma, es. LUNA).

    Senza "Riscaldamento per counter" l'azione viene dalla fiamma: si accende
    anche per l'acqua calda, che si riconosce da "Sanitario on". Home
    Assistant mostra l'azione "riscaldamento" con l'icona della fiamma.
    """

    @property
    def hvac_action(self) -> HVACAction | None:
        action = super().hvac_action
        if action is not None:
            return action
        flame = getattr(self._api, "flame_status", None)
        if flame == "On":
            if getattr(self._api, "sanitary_on", None) == "On":
                return HVACAction.IDLE
            return HVACAction.HEATING
        if flame == "Off":
            return HVACAction.IDLE
        return None

    @property
    def extra_state_attributes(self) -> dict:
        return {**super().extra_state_attributes, "fiamma": self._api.flame_status}


# Home Assistant < 2026.11 non conosce i nomi "native_*": lì le temperature
# vengono ancora lette con i nomi vecchi. Li esponiamo solo in quel caso, così
# su HA >= 2026.11 non compare l'avviso di deprecazione. La sottoclasse per le
# caldaie a gas li eredita. Da togliere quando la versione minima arriva alla
# 2026.11.
if not hasattr(ClimateEntity, "native_current_temperature"):
    BaxiZone1Climate._attr_temperature_unit = UnitOfTemperature.CELSIUS
    BaxiZone1Climate.current_temperature = property(
        lambda self: self.native_current_temperature
    )
    BaxiZone1Climate.target_temperature = property(
        lambda self: self.native_target_temperature
    )


async def async_setup_entry(hass, entry, async_add_entities):
    api = entry.runtime_data.api
    coordinator = entry.runtime_data.coordinator
    # Stessa entità (unique_id) per tutti i modelli: cambia solo il comportamento.
    cls = BaxiZone1GasClimate if api.provides("flame_status") else BaxiZone1Climate
    async_add_provided_entities(
        hass, api, "climate", [cls(coordinator, api)], async_add_entities,
    )
