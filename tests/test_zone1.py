"""Zona 1: programma del riscaldamento, metriche della zona e termostato in sola lettura (#27)."""

import asyncio
import json
from datetime import datetime, timedelta
from types import SimpleNamespace

import pytest
from homeassistant.components.climate import (
    ClimateEntity, ClimateEntityFeature, HVACAction, HVACMode,
)
from homeassistant.const import UnitOfTemperature
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError
from homeassistant.helpers import entity_registry as er
from homeassistant.util.unit_system import METRIC_SYSTEM, US_CUSTOMARY_SYSTEM

from custom_components.baxi_hybridapp_home import climate
from custom_components.baxi_hybridapp_home.api import (
    CONFIG_METRIC_NAMES, HEATING_SCHEDULE_METRIC, WIRED_METRIC_NAMES, BaxiWriteUnavailable,
)
from custom_components.baxi_hybridapp_home.climate import BaxiZone1Climate, BaxiZone1GasClimate
from custom_components.baxi_hybridapp_home.metrics import SIMPLE_METRICS
from custom_components.baxi_hybridapp_home.schedule import SCHEDULE_TZ, heating_schedule_state
from custom_components.baxi_hybridapp_home.sensor import ComfortEndZone1Sensor
from custom_components.baxi_hybridapp_home.writes import VERIFIED_DEFINITIONS

from .conftest import values_response
from .conftest import writable as writable_api

DAYS = ["Lun", "Mar", "Mer", "Gio", "Ven", "Sab", "Dom"]
# Programma di una caldaia LUNA IN PLUS (#27): stesso giorno per tutta la settimana.
LUNA = json.dumps({d: [
    {"start": "05:30", "end": "07:00", "params": {"Temperatura": 21}},
    {"start": "07:00", "end": "19:30", "params": {"Temperatura": 20.5}},
    {"start": None, "end": None, "params": {"Temperatura": 20.5}},
] for d in DAYS})
# Programma di fabbrica visto sugli ibridi.
FACTORY = json.dumps({d: [
    {"start": "07:30", "end": "08:30", "params": {"Temperatura": 22}},
    {"start": "12:00", "end": "13:30", "params": {"Temperatura": 22}},
    {"start": "18:00", "end": "22:30", "params": {"Temperatura": 22}},
    {"start": None, "end": None, "params": {"Temperatura": 16}},
] for d in DAYS})


def at(day, hh, mm=0):
    """Ora italiana; il 9/11/2026 è un lunedì."""
    return datetime(2026, 11, day, hh, mm, tzinfo=SCHEDULE_TZ)


def parser_for(attr):
    return next(spec.parser for spec in SIMPLE_METRICS if spec.attr == attr)


# --- Programma ---------------------------------------------------------------------


def test_luna_schedule_in_a_slot():
    state = heating_schedule_state(LUNA, at(9, 6))
    assert state["temperature"] == 21.0
    assert state["next_change"] == at(9, 7) and state["next_temperature"] == 20.5
    assert state["base_temperature"] == 20.5
    # La fascia 07:00-19:30 ha la stessa temperatura del resto: unita.
    assert state["today"] == [
        {"dalle": "00:00", "alle": "05:30", "temperatura": 20.5},
        {"dalle": "05:30", "alle": "07:00", "temperatura": 21.0},
        {"dalle": "07:00", "alle": "24:00", "temperatura": 20.5},
    ]


def test_next_change_can_be_tomorrow():
    state = heating_schedule_state(LUNA, at(9, 20))
    assert state["temperature"] == 20.5
    assert state["next_change"] == at(10, 5, 30) and state["next_temperature"] == 21.0


def test_factory_schedule_outside_the_slots():
    state = heating_schedule_state(FACTORY, at(9, 7))
    assert state["temperature"] == 16.0
    assert state["next_change"] == at(9, 7, 30) and state["next_temperature"] == 22.0


@pytest.mark.parametrize("end", ["24:00", "00:00"])
def test_slot_until_midnight(end):
    raw = {"Lun": [{"start": "18:00", "end": end, "params": {"Temperatura": 21}},
                   {"start": None, "end": None, "params": {"Temperatura": 17}}]}
    state = heating_schedule_state(raw, at(9, 23, 30))
    assert state["temperature"] == 21.0
    assert state["today"][-1] == {"dalle": "18:00", "alle": "24:00", "temperatura": 21.0}


@pytest.mark.parametrize("raw", ["1", "[]"])
def test_invalid_schedule_raises(raw):
    with pytest.raises(ValueError):
        heating_schedule_state(raw, at(9, 6))


# --- Lettura dal cloud ---------------------------------------------------------------


def test_schedule_metric_is_read_every_cycle():
    assert HEATING_SCHEDULE_METRIC in WIRED_METRIC_NAMES


def test_fetch_schedule(api, cloud):
    cloud[HEATING_SCHEDULE_METRIC] = values_response(LUNA)
    api.fetch_heating_schedule(at(9, 6))
    assert api.zone1_schedule_status == "ok"
    assert api.zone1_schedule_temp == 21.0 and api.zone1_schedule_next_temp == 20.5


def test_failed_request_recomputes_the_previous_schedule(api, cloud):
    cloud[HEATING_SCHEDULE_METRIC] = values_response(LUNA)
    api.fetch_heating_schedule(at(9, 6))
    del cloud[HEATING_SCHEDULE_METRIC]  # richiesta fallita
    api.fetch_heating_schedule(at(9, 8))
    assert api.zone1_schedule_status == "ok" and api.zone1_schedule_temp == 20.5


def test_no_data_schedule_is_empty(api, cloud):
    cloud[HEATING_SCHEDULE_METRIC] = values_response("---")
    api.fetch_heating_schedule(at(9, 6))
    assert api.zone1_schedule_status == "empty" and api.zone1_schedule_temp is None


def test_invalid_schedule_does_not_raise(api, cloud, caplog):
    cloud[HEATING_SCHEDULE_METRIC] = values_response("1")
    with caplog.at_level("WARNING"):
        api.fetch_heating_schedule(at(9, 6))
    assert api.zone1_schedule_status == "error" and api.zone1_schedule_temp is None
    assert any("Programma riscaldamento" in r.getMessage() for r in caplog.records)


def test_schedule_missing_from_model_is_not_requested(api, cloud):
    api.model_metrics = frozenset(n for n in WIRED_METRIC_NAMES if n != HEATING_SCHEDULE_METRIC)
    api.fetch_heating_schedule(at(9, 6))
    assert api.zone1_schedule_status == "empty" and not cloud.calls
    assert not api.provides("zone1_schedule_temp")


# --- Metriche della zona ---------------------------------------------------------------


@pytest.mark.parametrize(
    ("raw", "expected"),
    [("0000", "Spento"), ("0001", "Automatico"), ("0002", "Risparmio"), ("0003", "Comfort"),
     ("0004", "Sconosciuto (0004)")],
)
def test_zone_mode(raw, expected):
    assert parser_for("zone1_mode")(raw) == expected


def test_comfort_end_is_local_time():
    assert parser_for("zone1_comfort_end")("2026-11-07 19:41") == at(7, 19, 41)
    with pytest.raises(ValueError):
        parser_for("zone1_comfort_end")("1794089470755")


@pytest.mark.parametrize(("raw", "expected"), [("0000", 0), (1, 1), ("1", 1), ("2.0", 2)])
def test_zone_count(raw, expected):
    # Ibridi "0000" (testo), caldaie LUNA 1 (numero).
    assert parser_for("zone_count")(raw) == expected


ZONE1_ATTRS = ("zone1_mode", "zone1_comfort_setpoint", "zone1_comfort_end", "zone1_schedule_temp")
ZONE1_METRICS = ("Modo zona 1", "Set-point comfort zona 1", "Durata comfort zona 1", HEATING_SCHEDULE_METRIC)


@pytest.mark.parametrize(("zones", "provided"), [(None, True), (1, True), (0, False)])
def test_zone_entities_follow_zone_count(api, zones, provided):
    # Configurazione non ancora letta: tutto come prima.
    api.zone_count = zones
    assert all(api.provides(attr) is provided for attr in ZONE1_ATTRS)
    assert all(api.reads(name) is provided for name in ZONE1_METRICS)
    assert api.provides("temp_int") and api.reads("Zona 1 - Temperatura ambiente")


def test_zone_metrics_not_read_without_zones(api, cloud):
    # Ibrido (CSI IN SPLIT E): "Numero zone" 0, la zona la gestisce il pannello.
    hybrid = [n for n in WIRED_METRIC_NAMES if n != "Flame status"]
    api.model_metrics = frozenset(hybrid + list(CONFIG_METRIC_NAMES))
    cloud.last_values = {n: ("1", 1_700_000_000_000) for n in hybrid + list(CONFIG_METRIC_NAMES)}
    cloud.last_values["Numero zone"] = ("0000", 1_700_000_000_000)
    cloud.last_values[HEATING_SCHEDULE_METRIC] = (FACTORY, 1_700_000_000_000)
    api.fetch_all_metrics()  # primo ciclo: configurazione ancora sconosciuta, si legge tutto
    assert api.zone_count == 0
    cloud.calls.clear()
    api.fetch_all_metrics()
    requested = [n for kind, names in cloud.calls if kind == "lastValues" for n in names]
    assert not set(ZONE1_METRICS) & set(requested)
    assert len(requested) == 48 and len([c for c in cloud.calls if c[0] == "lastValues"]) == 1
    assert not [c for c in cloud.calls if c[0] == "values"]  # nessuna lettura singola
    assert api.zone1_mode is None and api.zone1_schedule_temp is None
    assert api.zone1_schedule_status == "empty"


@pytest.mark.parametrize(("mode", "kept"), [("0003", True), ("0001", False), ("0002", False)])
def test_comfort_end_only_while_comfort(api, cloud, mode, kept):
    # Dopo la fine del Comfort la metrica conserva l'ultima ora scelta.
    cloud["Modo zona 1"] = values_response(mode)
    cloud["Durata comfort zona 1"] = values_response("2026-11-12 10:18")
    api.fetch_simple_metrics()
    assert api.zone1_comfort_end == (at(12, 10, 18) if kept else None)


# --- Termostato ----------------------------------------------------------------------------


@pytest.fixture
def coordinator():
    return SimpleNamespace(last_update_success=True)


@pytest.fixture
def thermostat(api, coordinator):
    api.temp_int = 21.9
    api.zone1_schedule_temp = 20.5
    api.zone1_comfort_setpoint = 20.5
    return BaxiZone1Climate(coordinator, api)


@pytest.fixture
def gas_thermostat(api, coordinator):
    api.temp_int = 21.9
    api.zone1_schedule_temp = 20.5
    api.zone1_comfort_setpoint = 20.5
    return BaxiZone1GasClimate(coordinator, api)


def test_thermostat_follows_the_schedule_in_automatico(api, thermostat):
    api.zone1_mode = "Automatico"
    assert thermostat.available
    assert thermostat.hvac_mode == HVACMode.AUTO and thermostat.preset_mode == "none"
    assert thermostat.native_current_temperature == 21.9 and thermostat.native_target_temperature == 20.5
    assert thermostat.extra_state_attributes["comfort_fino_alle"] is None
    assert thermostat.supported_features == (
        ClimateEntityFeature.TARGET_TEMPERATURE | ClimateEntityFeature.PRESET_MODE
        | ClimateEntityFeature.TURN_ON | ClimateEntityFeature.TURN_OFF
    )
    assert thermostat.preset_modes == ["none", "comfort", "eco"]


def climate_attributes(entity, units=METRIC_SYSTEM):
    """Attributi dello stato come li scrive Home Assistant (nomi vecchi o "native_*")."""
    entity.hass = SimpleNamespace(config=SimpleNamespace(units=units))
    merged = {**entity.capability_attributes, **entity.state_attributes}
    return {getattr(key, "value", key): value for key, value in merged.items()}


def test_state_reports_room_and_target_temperature(api, thermostat):
    api.zone1_mode = "Comfort"
    attrs = climate_attributes(thermostat)
    assert (attrs["current_temperature"], attrs["temperature"]) == (21.9, 20.5)
    assert (attrs["min_temp"], attrs["max_temp"]) == (5, 30)
    assert thermostat._attr_native_temperature_unit == UnitOfTemperature.CELSIUS


def test_temperatures_are_converted_to_the_user_unit(api, thermostat):
    api.zone1_mode = "Comfort"
    attrs = climate_attributes(thermostat, US_CUSTOMARY_SYSTEM)
    assert (attrs["current_temperature"], attrs["temperature"]) == (71.4, 68.9)


@pytest.mark.parametrize(
    "old_name", ["current_temperature", "target_temperature", "_attr_temperature_unit"],
)
def test_old_names_only_without_the_native_api(old_name):
    # Da HA 2026.11 fornire i nomi vecchi scrive un avviso nel log (stop nella
    # 2027.11). La sottoclasse per le caldaie a gas li eredita dalla base.
    has_native_api = hasattr(ClimateEntity, "native_current_temperature")
    assert (old_name in vars(BaxiZone1Climate)) is not has_native_api
    assert old_name not in vars(BaxiZone1GasClimate)


def test_automatico_ignores_the_setpoint_still_changing(api, thermostat):
    # Nei secondi dopo la fine del Comfort il setpoint è ancora quello del Comfort.
    api.zone1_mode, api.zone1_comfort_setpoint = "Automatico", 22.5
    assert thermostat.native_target_temperature == 20.5
    api.zone1_schedule_temp = None
    assert thermostat.native_target_temperature == 22.5


def test_thermostat_in_comfort(api, thermostat):
    api.zone1_mode, api.zone1_comfort_setpoint = "Comfort", 22.5
    api.zone1_comfort_end = at(12, 10, 18)
    assert thermostat.hvac_mode == HVACMode.HEAT and thermostat.preset_mode == "comfort"
    assert thermostat.native_target_temperature == 22.5
    assert thermostat.extra_state_attributes["comfort_fino_alle"] == at(12, 10, 18).isoformat()


def test_thermostat_in_risparmio(api, thermostat):
    # In Risparmio il setpoint della zona vale la temperatura di risparmio (#27).
    api.zone1_mode, api.zone1_comfort_setpoint = "Risparmio", 17.5
    assert thermostat.hvac_mode == HVACMode.HEAT and thermostat.preset_mode == "eco"
    assert thermostat.native_target_temperature == 17.5


def test_thermostat_off(api, thermostat):
    api.zone1_mode = "Spento"
    assert thermostat.hvac_mode == HVACMode.OFF and thermostat.preset_mode == "none"
    assert thermostat.native_target_temperature is None
    assert thermostat.hvac_action == HVACAction.OFF


def test_thermostat_action_from_heating_running(api, thermostat):
    api.zone1_mode = "Automatico"
    assert thermostat.hvac_action is None  # niente "Riscaldamento per counter"
    api.heating_active = "On"
    assert thermostat.hvac_action == HVACAction.HEATING
    api.heating_active = "Off"
    assert thermostat.hvac_action == HVACAction.IDLE
    api.heating_active, api.flame_status = None, "On"
    assert thermostat.hvac_action is None  # la fiamma conta solo sulle caldaie a gas
    assert "fiamma" not in thermostat.extra_state_attributes


@pytest.mark.parametrize(
    ("flame", "dhw", "action"),
    [("On", "Off", HVACAction.HEATING), ("On", None, HVACAction.HEATING),
     ("On", "On", HVACAction.IDLE),  # fiamma per l'acqua calda
     ("Off", "Off", HVACAction.IDLE), (None, "Off", None)],
)
def test_gas_boiler_action_from_flame(api, gas_thermostat, flame, dhw, action):
    api.zone1_mode, api.flame_status, api.sanitary_on = "Automatico", flame, dhw
    assert gas_thermostat.hvac_action == action
    assert gas_thermostat.extra_state_attributes["fiamma"] == flame


def test_gas_boiler_running_heating_wins_over_flame(api, gas_thermostat):
    api.zone1_mode, api.heating_active, api.flame_status = "Automatico", "Off", "On"
    assert gas_thermostat.hvac_action == HVACAction.IDLE
    api.zone1_mode = "Spento"
    assert gas_thermostat.hvac_action == HVACAction.OFF


def test_thermostat_without_values_is_unavailable(api, coordinator):
    assert not BaxiZone1Climate(coordinator, api).available


# --- Scritture del termostato --------------------------------------------------


LUNA_COMMANDS = [
    {"id": "c-auto", "name": "Automatico - Zona 1"},
    {"id": "c-eco", "name": "Risparmio - Zona 1"},
    {"id": "c-comfort", "name": "Comfort - Zona 1"},
    {"id": "c-off", "name": "Spento - Zona 1"},
    {"id": "c-other", "name": "Automatico - Zona 2"},
]
LUNA_PARAMETERS = [
    {"id": "p-set", "name": "setPointComfortZona1", "type": "FLOAT"},
    {"id": "p-end", "name": "durataComfortZona1", "type": "DATE"},
]
# Definizione delle LUNA IN PLUS / LUNA AIR (#27, #31).
LUNA_DEFINITION = next(d for d, name in VERIFIED_DEFINITIONS.items() if name == "LUNA IN PLUS AIR")
HYBRID_PARAMETERS = [
    {"id": "h-set", "name": "Set-point comfort zona 1", "type": "FLOAT"},
    {"id": "h-end", "name": "Durata comfort zona 1", "type": "DATE"},
]


@pytest.fixture
def writes(api, monkeypatch):
    """Cataloghi del modello simulati e scritture registrate in ordine."""
    api.thingDefinitionId, api.thingDefinitionName = LUNA_DEFINITION, "LUNA IN PLUS AIR"
    catalogs = {"commands": LUNA_COMMANDS, "configurationParameters": LUNA_PARAMETERS}
    gets = []

    def get(url):
        gets.append(url)
        return catalogs.get(url.rsplit("/", 1)[-1])

    done = []
    monkeypatch.setattr(api, "_http_get_json", get)
    monkeypatch.setattr(api, "send_command", lambda cid: done.append(("cmd", cid)) or True)
    monkeypatch.setattr(
        api, "set_configuration_parameter",
        lambda pid, value: done.append((pid, value)) or True,
    )
    return SimpleNamespace(done=done, gets=gets, catalogs=catalogs)


class FakeHass:
    def __init__(self):
        self.tasks = 0

    async def async_add_executor_job(self, func, *args):
        return func(*args)

    def async_create_task(self, coro):
        coro.close()  # il refresh differito non serve nei test
        self.tasks += 1


def writable(entity):
    entity.hass, entity.entity_id = FakeHass(), "climate.test"
    entity.async_write_ha_state = lambda: None
    return entity


def test_zone1_writes_resolved_by_name_once(api, writes):
    assert api.set_zone1_mode("Risparmio") and api.set_zone1_mode("Spento")
    assert writes.done == [("cmd", "c-eco"), ("cmd", "c-off")]
    assert len(writes.gets) == 2  # cataloghi letti una volta sola


def test_zone1_writes_with_the_hybrid_parameter_names(api, writes):
    writes.catalogs["configurationParameters"] = HYBRID_PARAMETERS
    assert api.set_zone1_setpoint(21)
    assert writes.done == [("h-set", 21.0)]


def test_zone1_catalog_not_read_retries_next_time(api, writes):
    writes.catalogs.pop("commands")
    with pytest.raises(BaxiWriteUnavailable) as err:
        api.set_zone1_mode("Comfort")
    assert err.value.reason == "catalog_unavailable"
    assert writes.done == []
    writes.catalogs["commands"] = LUNA_COMMANDS
    assert api.set_zone1_mode("Comfort")
    assert writes.done == [("cmd", "c-comfort")]


def test_zone1_writes_only_on_verified_models(api, writes):
    api.thingDefinitionId = "definizione-nuova"
    with pytest.raises(BaxiWriteUnavailable) as err:
        api.set_zone1_mode("Spento")
    assert err.value.reason == "unverified_model"
    assert writes.done == [] and writes.gets == []  # cataloghi nemmeno letti


def test_zone1_setpoint_outside_the_catalog_range(api, writes):
    writes.catalogs["configurationParameters"] = [
        {"id": "p-set", "name": "setPointComfortZona1", "type": "FLOAT",
         "minValue": "5.0", "maxValue": "30.0"},
    ]
    with pytest.raises(BaxiWriteUnavailable) as err:
        api.set_zone1_setpoint(31)
    assert err.value.reason == "out_of_range"
    assert writes.done == []


def test_comfort_without_the_command_writes_nothing(api, writes):
    # Il modello ha temperatura e fine ma non il comando: niente scritture a metà.
    writes.catalogs["commands"] = [c for c in LUNA_COMMANDS if c["name"] != "Comfort - Zona 1"]
    with pytest.raises(BaxiWriteUnavailable) as err:
        api.start_zone1_comfort(22.5, at(12, 17))
    assert err.value.reason == "unsupported"
    assert writes.done == []


def test_comfort_end_parameter_must_be_a_date(api, writes):
    writes.catalogs["configurationParameters"] = [
        {"id": "p-set", "name": "setPointComfortZona1", "type": "FLOAT"},
        {"id": "p-end", "name": "durataComfortZona1", "type": "STRING"},
    ]
    with pytest.raises(BaxiWriteUnavailable):
        api.start_zone1_comfort(None, at(12, 17))
    assert writes.done == []


def test_comfort_sends_the_command_before_end_and_temperature(api, writes):
    # Con i parametri prima del comando la LUNA ha scartato il Comfort (#31).
    end = at(12, 17)
    assert api.start_zone1_comfort(22.5, end)
    assert writes.done == [
        ("cmd", "c-comfort"), ("p-end", int(end.timestamp() * 1000)), ("p-set", 22.5),
    ]


def test_comfort_without_temperature_keeps_the_setpoint(api, writes):
    assert api.start_zone1_comfort(None, at(12, 17))
    assert [w[0] for w in writes.done] == ["cmd", "p-end"]


def test_comfort_stops_at_the_first_failed_write(api, writes, monkeypatch):
    monkeypatch.setattr(api, "set_configuration_parameter", lambda pid, value: False)
    assert not api.start_zone1_comfort(22.5, at(12, 17))
    assert writes.done == [("cmd", "c-comfort")]  # niente temperatura dopo la fine rifiutata
    writes.done.clear()
    monkeypatch.setattr(api, "send_command", lambda cid: False)
    assert not api.start_zone1_comfort(22.5, at(12, 17))
    assert writes.done == []  # comando rifiutato: nessun parametro


def test_comfort_end_is_the_next_schedule_change(api):
    api.zone1_schedule_next_change = at(12, 17)
    assert climate.comfort_end(api, at(12, 10)) == at(12, 17)


@pytest.mark.parametrize("next_change", [None, "passato"])
def test_comfort_end_falls_back_to_midnight(api, next_change):
    api.zone1_schedule_next_change = at(12, 9) if next_change else None
    assert climate.comfort_end(api, at(12, 10)) == at(13, 0)


def test_set_temperature_in_automatico_starts_comfort_until_next_slot(api, writes, thermostat):
    next_slot = datetime.now(SCHEDULE_TZ).replace(microsecond=0) + timedelta(hours=3)
    api.zone1_mode, api.zone1_schedule_next_change = "Automatico", next_slot
    t = writable(thermostat)
    asyncio.run(t.async_set_temperature(temperature=22.3))  # arrotondata a 22,5
    assert writes.done == [
        ("cmd", "c-comfort"), ("p-end", int(next_slot.timestamp() * 1000)), ("p-set", 22.5),
    ]
    assert (api.zone1_mode, api.zone1_comfort_setpoint, api.zone1_comfort_end) == (
        "Comfort", 22.5, next_slot,
    )
    assert t.hvac_mode == HVACMode.HEAT and t.native_target_temperature == 22.5
    assert t.hass.tasks == 1  # refresh differito


def test_set_temperature_in_comfort_changes_only_the_temperature(api, writes, thermostat):
    api.zone1_mode, api.zone1_comfort_end = "Comfort", at(12, 19)
    asyncio.run(writable(thermostat).async_set_temperature(temperature=21))
    assert writes.done == [("p-set", 21.0)]
    assert api.zone1_comfort_end == at(12, 19)


def test_set_temperature_with_the_zone_off(api, writes, thermostat):
    api.zone1_mode = "Spento"
    with pytest.raises(ServiceValidationError) as err:
        asyncio.run(writable(thermostat).async_set_temperature(temperature=21))
    assert err.value.translation_key == "zone1_off"
    assert writes.done == []
    # Con la modalità heat nella stessa chiamata la zona si accende in Comfort.
    asyncio.run(writable(thermostat).async_set_temperature(
        temperature=21, hvac_mode=HVACMode.HEAT,
    ))
    assert writes.done[0] == ("cmd", "c-comfort") and writes.done[-1] == ("p-set", 21.0)


@pytest.mark.parametrize(
    ("call", "arg", "command"),
    [("async_set_hvac_mode", HVACMode.OFF, "c-off"),
     ("async_set_preset_mode", "eco", "c-eco"),
     ("async_set_preset_mode", "none", "c-auto")],
)
def test_modes_send_one_command(api, writes, thermostat, call, arg, command):
    api.zone1_mode, api.zone1_comfort_end = "Comfort", at(12, 19)
    asyncio.run(getattr(writable(thermostat), call)(arg))
    assert writes.done == [("cmd", command)]
    assert api.zone1_comfort_end is None


def test_heat_and_comfort_preset_start_comfort(api, writes, thermostat):
    api.zone1_mode, api.zone1_schedule_next_change = "Automatico", None
    asyncio.run(writable(thermostat).async_set_preset_mode("comfort"))
    assert [w[0] for w in writes.done] == ["cmd", "p-end"]  # temperatura invariata
    assert api.zone1_mode == "Comfort"
    writes.done.clear()
    asyncio.run(writable(thermostat).async_set_hvac_mode(HVACMode.HEAT))
    assert writes.done == []  # già in heat


def test_no_stale_target_while_the_comfort_is_pending(api, writes, thermostat, cloud):
    # Comfort da Spento senza temperatura: il setpoint in vigore è ancora i
    # 5 °C dello Spento (#31), non va mostrato come temperatura del Comfort.
    luna_cloud(api)
    api.zone1_mode, api.zone1_comfort_setpoint = "Spento", 5.0
    api.zone1_schedule_next_change = None
    t = writable(thermostat)
    asyncio.run(t.async_set_hvac_mode(HVACMode.HEAT))
    assert t.hvac_mode == HVACMode.HEAT and t.native_target_temperature is None
    cloud["Modo zona 1"] = values_response("0000")
    cloud["Set-point comfort zona 1"] = values_response("5")
    api.fetch_simple_metrics()
    assert t.native_target_temperature is None  # ancora in attesa
    cloud["Modo zona 1"] = values_response("0003")
    cloud["Set-point comfort zona 1"] = values_response("22")
    api.fetch_simple_metrics()
    assert t.native_target_temperature == 22.0  # Comfort confermato


def test_written_temperature_is_shown_while_the_comfort_is_pending(api, writes, thermostat):
    api.zone1_mode, api.zone1_schedule_next_change = "Spento", None
    t = writable(thermostat)
    asyncio.run(t.async_set_temperature(temperature=21, hvac_mode=HVACMode.HEAT))
    assert t.native_target_temperature == 21.0


def test_eco_preset_hides_the_previous_target_until_confirmed(api, writes, thermostat):
    api.zone1_mode = "Automatico"
    t = writable(thermostat)
    asyncio.run(t.async_set_preset_mode("eco"))
    assert t.preset_mode == "eco" and t.native_target_temperature is None


def test_turn_on_and_off(api, writes, thermostat):
    api.zone1_mode = "Spento"
    asyncio.run(writable(thermostat).async_turn_on())
    asyncio.run(writable(thermostat).async_turn_off())
    assert writes.done == [("cmd", "c-auto"), ("cmd", "c-off")]


def test_same_mode_sends_nothing(api, writes, thermostat):
    api.zone1_mode = "Automatico"
    asyncio.run(writable(thermostat).async_set_hvac_mode(HVACMode.AUTO))
    assert writes.done == []


def test_rejected_write_raises_and_keeps_the_state(api, writes, thermostat, monkeypatch):
    monkeypatch.setattr(api, "send_command", lambda cid: False)
    api.zone1_mode = "Automatico"
    with pytest.raises(HomeAssistantError) as err:
        asyncio.run(writable(thermostat).async_set_hvac_mode(HVACMode.OFF))
    assert err.value.translation_key == "zone1_failed"
    assert api.zone1_mode == "Automatico"


def test_missing_zone_command_has_its_own_error(api, writes, thermostat):
    # Causa nostra (il modello non ha il comando), non un rifiuto del cloud.
    writes.catalogs["commands"] = [c for c in LUNA_COMMANDS if c["name"] != "Spento - Zona 1"]
    api.zone1_mode = "Automatico"
    with pytest.raises(HomeAssistantError) as err:
        asyncio.run(writable(thermostat).async_set_hvac_mode(HVACMode.OFF))
    assert err.value.translation_key == "write_unsupported"
    assert err.value.translation_placeholders == {"model": "LUNA IN PLUS AIR"}
    assert writes.done == [] and api.zone1_mode == "Automatico"


def test_unverified_model_error_from_the_thermostat(api, writes, thermostat):
    api.thingDefinitionId, api.zone1_mode = "definizione-nuova", "Automatico"
    with pytest.raises(HomeAssistantError) as err:
        asyncio.run(writable(thermostat).async_set_preset_mode("eco"))
    assert err.value.translation_key == "write_unverified_model"
    assert writes.done == []


def luna_cloud(api):
    """Con la fixture cloud (che sostituisce le richieste): catalogo delle scritture già letto."""
    writable_api(api, LUNA_DEFINITION, (LUNA_COMMANDS, LUNA_PARAMETERS))


def test_written_zone_mode_is_held_until_the_cloud_confirms_it(api, writes, thermostat, cloud):
    luna_cloud(api)
    api.zone1_mode = "Automatico"
    asyncio.run(writable(thermostat).async_set_hvac_mode(HVACMode.OFF))
    cloud["Modo zona 1"] = values_response("0001")  # la caldaia non ha ancora ri-pubblicato
    api.fetch_simple_metrics()
    assert api.zone1_mode == "Spento"
    cloud["Modo zona 1"] = values_response("0000")
    api.fetch_simple_metrics()
    assert api.zone1_mode == "Spento" and "zone1_mode" not in api._pending


def test_started_comfort_is_held_with_its_end(api, writes, thermostat, cloud):
    luna_cloud(api)
    next_slot = datetime.now(SCHEDULE_TZ).replace(second=0, microsecond=0) + timedelta(hours=2)
    api.zone1_mode, api.zone1_schedule_next_change = "Automatico", next_slot
    asyncio.run(writable(thermostat).async_set_temperature(temperature=22))
    # Il cloud riporta ancora Automatico, il setpoint del programma e la
    # fine a riposo (mezzanotte): restano i valori scritti.
    cloud["Modo zona 1"] = values_response("0001")
    cloud["Set-point comfort zona 1"] = values_response("20.5")
    cloud["Durata comfort zona 1"] = values_response("2099-01-01 00:00")
    api.fetch_simple_metrics()
    assert (api.zone1_mode, api.zone1_comfort_setpoint, api.zone1_comfort_end) == (
        "Comfort", 22.0, next_slot,
    )
    # Confermati (fine al minuto, come la pubblica la caldaia).
    cloud["Modo zona 1"] = values_response("0003")
    cloud["Set-point comfort zona 1"] = values_response("22")
    cloud["Durata comfort zona 1"] = values_response(next_slot.strftime("%Y-%m-%d %H:%M"))
    api.fetch_simple_metrics()
    assert api.zone1_comfort_end == next_slot
    assert not {"zone1_mode", "zone1_comfort_setpoint", "zone1_comfort_end"} & set(api._pending)


def test_mode_change_drops_the_pending_comfort_end(api, writes, thermostat, cloud):
    luna_cloud(api)
    api.zone1_mode, api.zone1_schedule_next_change = "Automatico", None
    asyncio.run(writable(thermostat).async_set_preset_mode("comfort"))
    assert "zone1_comfort_end" in api._pending
    asyncio.run(writable(thermostat).async_set_preset_mode("none"))
    cloud["Modo zona 1"] = values_response("0001")
    api.fetch_simple_metrics()
    assert api.zone1_mode == "Automatico" and api.zone1_comfort_end is None
    assert "zone1_comfort_end" not in api._pending


def test_comfort_end_sensor(api, coordinator):
    sensor = ComfortEndZone1Sensor(coordinator, api)
    assert not sensor.available  # modo della zona non letto
    api.zone1_mode = "Automatico"
    assert sensor.available and sensor.native_value is None
    api.zone1_mode, api.zone1_comfort_end = "Comfort", at(12, 10, 18)
    assert sensor.native_value == at(12, 10, 18)
    assert sensor.state_class is None


class FakeRegistry:
    def async_get_entity_id(self, platform, domain, unique_id):
        return None


def added_climates(api, coordinator, monkeypatch):
    monkeypatch.setattr(er, "async_get", lambda hass: FakeRegistry())
    added = []
    entry = SimpleNamespace(runtime_data=SimpleNamespace(api=api, coordinator=coordinator))
    asyncio.run(climate.async_setup_entry(None, entry, lambda entities, *a: added.extend(entities)))
    return added


def setup_climate(api, coordinator, monkeypatch):
    return [e.unique_id for e in added_climates(api, coordinator, monkeypatch)]


def test_thermostat_created_only_with_the_schedule(api, coordinator, monkeypatch):
    assert setup_climate(api, coordinator, monkeypatch) == ["baxi_climate_zone_1"]
    api.model_metrics = frozenset(n for n in WIRED_METRIC_NAMES if n != HEATING_SCHEDULE_METRIC)
    assert setup_climate(api, coordinator, monkeypatch) == []


def test_thermostat_created_only_with_zones(api, coordinator, monkeypatch):
    api.zone_count = 0  # ibridi
    assert setup_climate(api, coordinator, monkeypatch) == []
    api.zone_count = 1  # caldaie LUNA
    assert setup_climate(api, coordinator, monkeypatch) == ["baxi_climate_zone_1"]


def test_gas_thermostat_on_models_with_the_flame(api, coordinator, monkeypatch):
    # LUNA: il catalogo ha "Flame status" → comportamento per le caldaie a gas.
    api.model_metrics = frozenset(WIRED_METRIC_NAMES)
    (entity,) = added_climates(api, coordinator, monkeypatch)
    assert type(entity) is BaxiZone1GasClimate and entity.unique_id == "baxi_climate_zone_1"
    # Modello senza fiamma: stessa entità, comportamento comune.
    api.model_metrics = frozenset(n for n in WIRED_METRIC_NAMES if n != "Flame status")
    (entity,) = added_climates(api, coordinator, monkeypatch)
    assert type(entity) is BaxiZone1Climate and entity.unique_id == "baxi_climate_zone_1"
