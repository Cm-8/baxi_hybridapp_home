"""Catalogo metriche del modello, entità create solo per i dati presenti, boost e nuovi sensori."""

import asyncio
from datetime import timedelta
from types import SimpleNamespace

import pytest
from homeassistant.components.binary_sensor import BinarySensorDeviceClass
from homeassistant.components.sensor import SensorDeviceClass, SensorStateClass
from homeassistant.const import UnitOfTime
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.entity import EntityCategory
from homeassistant.util import dt as dt_util

from custom_components.baxi_hybridapp_home import api as api_module
from custom_components.baxi_hybridapp_home import number as number_platform
from custom_components.baxi_hybridapp_home import sensor
from custom_components.baxi_hybridapp_home.api import WIRED_METRIC_NAMES, _mask_url
from custom_components.baxi_hybridapp_home.binary_sensor import BaxiConnectionBinarySensor
from custom_components.baxi_hybridapp_home.button import BaxiBoostButton
from custom_components.baxi_hybridapp_home.const import COMMAND_ID_BOOST_SANITARIO, PARAM_ID_BOOST_MAX_DURATION
from custom_components.baxi_hybridapp_home.number import BaxiBoostDurationNumber
from custom_components.baxi_hybridapp_home.sensor import (
    DailyModeTimeSensor, DHWAuxStorageSensor, HeatingActiveSensor, HeatingRequestSensor,
    PowerBoiler, PowerPDC, PVIncrementSensor, PVPresenceSensor, ResistancesOnSensor,
    WifiSignalSensor,
)

from .conftest import OPTIONAL_METRICS, values_response, writable

# Senza Flame status e senza i sensori da abilitare (letti solo se abilitati).
NO_FLAME = [n for n in WIRED_METRIC_NAMES if n != "Flame status" and n not in OPTIONAL_METRICS]


@pytest.fixture
def coordinator():
    return SimpleNamespace(last_update_success=True)


class FakeHass:
    """Quanto serve alle entità per una scrittura: executor, logbook, task in background."""

    def __init__(self):
        self.logbook = []
        self.tasks = 0
        self.services = SimpleNamespace(async_call=self._call)

    async def async_add_executor_job(self, func, *args):
        return func(*args)

    async def _call(self, domain, service, data, blocking=False):
        self.logbook.append(data)

    def async_create_task(self, coro):
        coro.close()  # il refresh differito non serve nei test
        self.tasks += 1


def entity(cls, *args):
    obj = cls(*args)
    obj.hass, obj.entity_id = FakeHass(), "x.test"
    obj.async_write_ha_state = lambda: None
    return obj


# --- Catalogo del modello -------------------------------------------------------


def test_catalog_marks_missing_metrics(api, cloud):
    api.thingDefinitionId = "def-1"
    cloud.catalog = [{"name": n} for n in NO_FLAME]
    assert api.fetch_model_metrics()
    assert not api.has_metric("Flame status") and api.has_metric("Temperatura esterna")
    assert not api.provides("flame_status") and api.provides("temp_ext")
    assert api.provides("failure_count_24h")  # non dipende da una metrica


def test_catalog_failure_keeps_reading_everything(api, cloud):
    api.thingDefinitionId = "def-1"
    assert not api.fetch_model_metrics()
    assert api.model_metrics is None and api.has_metric("Flame status")
    assert api.request_stats() == (0, [])  # non conta tra gli esiti del ciclo


def test_catalog_read_once_and_reused_by_capabilities(api, cloud):
    api.thingDefinitionId = "def-1"
    cloud.catalog = [{"name": n} for n in NO_FLAME]
    api.fetch_model_metrics()
    caps = api.fetch_capabilities()
    assert caps["metrics"] == cloud.catalog
    assert cloud.calls.count(("catalog", None)) == 1  # niente seconda lettura


def test_empty_numeric_value_keeps_the_previous_one(api, cloud, caplog):
    # "WiFi signal" alterna valori e vuoti: un vuoto non è un errore.
    api.wifi_signal = -68.0
    cloud.last_values = {n: ("1", 1_700_000_000_000) for n in WIRED_METRIC_NAMES}
    cloud.last_values["WiFi signal"] = (None, 1_700_000_000_001)
    cloud.last_values["Modo Impianto"] = (None, 1_700_000_000_001)
    with caplog.at_level("WARNING"):
        api.fetch_all_metrics()
    assert api.wifi_signal == -68.0
    assert not [r for r in caplog.records if "WiFi signal" in r.getMessage()]
    assert api.system_mode == "Automatico"  # ai codici None resta un valore vero


def test_metric_not_on_model_is_never_requested(api, cloud):
    api.model_metrics = frozenset(NO_FLAME)
    cloud.last_values = {n: ("1", 1_700_000_000_000) for n in NO_FLAME}
    api.flame_status = "On"
    api.fetch_all_metrics()
    assert [n for kind, names in cloud.calls if kind == "lastValues" for n in names] == NO_FLAME
    assert not [c for c in cloud.calls if c[0] == "values"]  # nessuna lettura singola
    assert api.flame_status is None


def test_without_catalog_missing_metric_is_read_singly(api, cloud):
    cloud.last_values = {n: ("1", 1_700_000_000_000) for n in NO_FLAME}
    cloud["Flame status"] = values_response("1")
    api.fetch_all_metrics()
    assert ("values", "Flame status") in cloud.calls
    assert api.flame_status == "On"


# --- Entità create solo per i dati presenti ----------------------------------------


class FakeRegistry:
    def __init__(self, existing):
        self.existing, self.removed = existing, []

    def async_get_entity_id(self, platform, domain, unique_id):
        return self.existing.get((platform, unique_id))

    def async_remove(self, entity_id):
        self.removed.append(entity_id)


def setup_sensors(api, coordinator, monkeypatch, existing=None):
    registry = FakeRegistry(existing or {})
    monkeypatch.setattr(er, "async_get", lambda hass: registry)
    added = []
    entry = SimpleNamespace(runtime_data=SimpleNamespace(api=api, coordinator=coordinator))
    asyncio.run(sensor.async_setup_entry(None, entry, lambda entities, *a: added.extend(entities)))
    return {e.unique_id for e in added}, registry


def test_sensor_for_missing_metric_is_not_created_and_removed(api, coordinator, monkeypatch):
    api.model_metrics = frozenset(NO_FLAME)
    existing = {("sensor", "baxi_flame_status"): "sensor.stato_fiamma"}
    created, registry = setup_sensors(api, coordinator, monkeypatch, existing)
    assert "baxi_flame_status" not in created and "baxi_external_temperature" in created
    assert "baxi_failure_count_24h" in created  # alert: non dipende dal catalogo
    assert registry.removed == ["sensor.stato_fiamma"]


def test_all_sensors_created_without_catalog(api, coordinator, monkeypatch):
    created, registry = setup_sensors(api, coordinator, monkeypatch)
    assert "baxi_flame_status" in created and not registry.removed


def test_aux_storage_temperature_follows_configuration(api):
    assert api.provides("dhw_aux_storage_temp")  # configurazione non ancora letta
    api.dhw_aux_storage_enabled = "Abilitato"
    assert api.provides("dhw_aux_storage_temp")
    api.dhw_aux_storage_enabled = "Disabilitato"
    assert not api.provides("dhw_aux_storage_temp")
    assert api.provides("dhw_aux_storage_enabled")  # il sensore della configurazione resta


def test_aux_storage_temperature_removed_when_disabled(api, coordinator, monkeypatch):
    # Accumulo ausiliario disabilitato: la sonda manda solo "---" (#25).
    api.dhw_aux_storage_enabled = "Disabilitato"
    existing = {("sensor", "baxi_dhw_aux_storage_temperature"): "sensor.temp_accumulo_ausiliario"}
    created, registry = setup_sensors(api, coordinator, monkeypatch, existing)
    assert "baxi_dhw_aux_storage_temperature" not in created
    assert "baxi_dhw_aux_storage" in created
    assert registry.removed == ["sensor.temp_accumulo_ausiliario"]


def test_pv_increment_follows_configuration(api):
    assert api.provides("pv_increment")  # configurazione non ancora letta
    api.pv_presence = "Presente"
    assert api.provides("pv_increment")
    api.pv_presence = "Non presente"
    assert not api.provides("pv_increment")
    assert api.provides("pv_presence")  # il sensore della configurazione resta


def test_pv_increment_removed_without_photovoltaic(api, coordinator, monkeypatch):
    api.pv_presence = "Non presente"
    existing = {("sensor", "baxi_pv_increment"): "sensor.incremento_fotovoltaico"}
    created, registry = setup_sensors(api, coordinator, monkeypatch, existing)
    assert "baxi_pv_increment" not in created and "baxi_pv_presence" in created
    assert registry.removed == ["sensor.incremento_fotovoltaico"]


def test_pv_sensors_not_created_on_models_without_them(api, coordinator, monkeypatch):
    # LUNA: le metriche del fotovoltaico non sono nel catalogo.
    api.model_metrics = frozenset(NO_FLAME)
    created, _ = setup_sensors(api, coordinator, monkeypatch)
    assert not {"baxi_pv_presence", "baxi_pv_increment"} & created


# --- Boost sanitario -----------------------------------------------------------------


def test_boost_button_sends_command(api, coordinator, monkeypatch):
    writable(api)
    sent = []
    monkeypatch.setattr(api, "send_command", lambda cid: sent.append(cid) or True)
    button = entity(BaxiBoostButton, coordinator, api)
    asyncio.run(button.async_press())
    assert sent == [COMMAND_ID_BOOST_SANITARIO]
    assert button.hass.tasks == 1  # refresh differito per leggere lo stato


def test_boost_button_rejected_raises(api, coordinator, monkeypatch):
    writable(api)
    monkeypatch.setattr(api, "send_command", lambda cid: False)
    with pytest.raises(HomeAssistantError) as err:
        asyncio.run(entity(BaxiBoostButton, coordinator, api).async_press())
    assert err.value.translation_key == "boost_failed"


def test_boost_duration_is_clamped_and_written(api, coordinator, monkeypatch):
    writable(api)
    written = []
    monkeypatch.setattr(api, "set_configuration_parameter", lambda pid, v: written.append((pid, v)) or True)
    asyncio.run(entity(BaxiBoostDurationNumber, coordinator, api).async_set_native_value(500))
    assert written == [(PARAM_ID_BOOST_MAX_DURATION, 120)]
    assert api.boost_max_duration == 120.0


def test_boost_duration_reread_after_write(api, coordinator, monkeypatch):
    # Letta con la configurazione (una volta l'ora): dopo l'attesa il refresh la rilegge.
    refreshed = []

    async def refresh():
        refreshed.append(api.config_due())

    coordinator.async_request_refresh = refresh
    monkeypatch.setattr(number_platform, "WRITE_GRACE_SECONDS", 0)
    api._config_read_at = 0.0
    monkeypatch.setattr(api_module, "_monotonic", lambda: 10.0)  # configurazione appena letta
    assert not api.config_due()
    asyncio.run(entity(BaxiBoostDurationNumber, coordinator, api)._grace_refresh())
    assert refreshed == [True]


# --- Tempi giornalieri -------------------------------------------------------------


def midnight_ms(days_ago=0):
    day = dt_util.start_of_local_day() - timedelta(days=days_ago)
    return int(day.timestamp() * 1000)


def test_daily_time_counts_today_in_minutes(api, coordinator):
    # Millisecondi dall'inizio del giorno (timestamp = mezzanotte di oggi).
    api.daily_time_heat_pump, api.daily_time_heat_pump_timestamp = 1_990_891.0, midnight_ms()
    s = DailyModeTimeSensor(coordinator, api, "daily_time_heat_pump")
    assert s.device_class == SensorDeviceClass.DURATION
    assert s.state_class == SensorStateClass.TOTAL_INCREASING
    assert s.native_unit_of_measurement == UnitOfTime.MILLISECONDS
    assert s.suggested_unit_of_measurement == UnitOfTime.MINUTES
    assert not s.entity_registry_enabled_default
    assert s.native_value == 1_990_891.0


def test_daily_time_from_a_previous_day_is_zero(api, coordinator):
    api.daily_time_dhw, api.daily_time_dhw_timestamp = 1_572_581.0, midnight_ms(days_ago=1)
    assert DailyModeTimeSensor(coordinator, api, "daily_time_dhw").native_value == 0.0


# --- Stati e segnale -------------------------------------------------------------


def test_instant_power_sensors_are_disabled_by_default(api, coordinator):
    # Su alcuni impianti la potenza istantanea non viene pubblicata (sempre 0 %).
    assert not PowerBoiler(coordinator, api).entity_registry_enabled_default
    assert not PowerPDC(coordinator, api).entity_registry_enabled_default


def test_thermostat_contact_is_disabled_by_default(api, coordinator):
    # Con il pannello Wi-Fi il contatto 31/31 è ponticellato: sempre On.
    assert not HeatingRequestSensor(coordinator, api).entity_registry_enabled_default
    assert HeatingActiveSensor(coordinator, api).entity_registry_enabled_default


def test_connection_sensor(api, coordinator):
    s = BaxiConnectionBinarySensor(coordinator, api)
    assert s.device_class == BinarySensorDeviceClass.CONNECTIVITY
    assert s.entity_category == EntityCategory.DIAGNOSTIC
    assert s.entity_registry_enabled_default
    assert not s.available  # nessun valore ancora letto
    api.connection_status, api.connection_status_timestamp = "Online", 1_793_513_174_505
    assert s.available and s.is_on is True
    assert s.extra_state_attributes["metric_timestamp_utc"].startswith("2026-11-01T06:06:14")
    api.connection_status = "Offline"
    assert s.is_on is False
    api.connection_status = "Sconosciuto (2)"
    assert s.is_on is None


def test_resistances_sensor_is_disabled_and_empty_is_not_off(api, coordinator):
    # La metrica arriva vuota anche con le resistenze al lavoro (#25).
    s = ResistancesOnSensor(coordinator, api)
    assert not s.entity_registry_enabled_default
    api.resistances_on = None
    assert not s.available


def test_aux_storage_sensor_is_a_diagnostic_text(api, coordinator):
    s = DHWAuxStorageSensor(coordinator, api)
    assert s.entity_category == EntityCategory.DIAGNOSTIC
    assert s.entity_registry_enabled_default
    assert s.state_class is None and s.native_unit_of_measurement is None
    assert not s.available  # nessun valore ancora letto
    api.dhw_aux_storage_enabled = "Abilitato"
    assert s.available and s.native_value == "Abilitato"


def test_pv_sensors_are_diagnostic(api, coordinator):
    presence = PVPresenceSensor(coordinator, api)
    increment = PVIncrementSensor(coordinator, api)
    for s in (presence, increment):
        assert s.entity_category == EntityCategory.DIAGNOSTIC
        assert s.entity_registry_enabled_default
        assert s.state_class is None and s.device_class is None
        assert not s.available  # nessun valore ancora letto
    assert presence.native_unit_of_measurement is None
    assert increment.native_unit_of_measurement == "°C"
    api.pv_presence, api.pv_increment = "Presente", 2.0
    assert presence.native_value == "Presente" and increment.native_value == 2.0


LEGIONELLA_VALUES = {  # valori visti sugli impianti di #25 e #29
    "Sanitario - Modo antilegionella": ("Funzione disattivata", "legionella_mode", "Funzione disattivata"),
    "Sanitario - Setpoint antilegionella resistenza": ("60.0", "legionella_setpoint", 60.0),
    "Sanitario - Durata antilegionella": ("30.0", "legionella_duration", 30.0),
    "Sanitario - Tempo massimo antilegionella": ("72.0", "legionella_max_time", 72.0),
    "Resistenze in sanitario - Tipo integrazione": ("Attiva con T Ext", "dhw_heater_integration", "Attiva con T Ext"),
    "Resistenze in sanitario - Temperatura esterna": ("0.0", "dhw_heater_ext_temp", 0.0),
    "Pompa di calore - Massima temperatura PDC": ("58.0", "pdc_max_temp", 58.0),
}


def test_legionella_values_read_with_the_configuration(api, cloud):
    for name, (raw, _, _) in LEGIONELLA_VALUES.items():
        cloud[name] = values_response(raw)
    api.fetch_config_metrics()
    for _, attr, expected in LEGIONELLA_VALUES.values():
        assert getattr(api, attr) == expected


def test_legionella_sensors(api, coordinator):
    sensors = {
        spec[0]: sensor.LegionellaConfigSensor(coordinator, api, *spec)
        for spec in sensor.LEGIONELLA_SENSORS
    }
    assert {s.unique_id for s in sensors.values()} == {f"baxi_{k}" for k in sensors}
    enabled = {k for k, s in sensors.items() if s.entity_registry_enabled_default}
    assert enabled == {"legionella_mode"}
    for s in sensors.values():
        assert s.entity_category == EntityCategory.DIAGNOSTIC and s.state_class is None
    units = {k: s.native_unit_of_measurement for k, s in sensors.items()}
    assert units == {
        "legionella_mode": None, "legionella_setpoint": "°C", "legionella_duration": "min",
        "legionella_max_time": "h", "dhw_heater_integration": None,
        "dhw_heater_ext_temp": "°C", "pdc_max_temp": "°C",
    }
    assert sensors["legionella_max_time"].device_class == SensorDeviceClass.DURATION
    assert not sensors["legionella_mode"].available
    api.legionella_mode = "Funzione disattivata"
    assert sensors["legionella_mode"].native_value == "Funzione disattivata"


def test_legionella_sensors_not_created_on_models_without_them(api, coordinator, monkeypatch):
    # LUNA: l'antilegionella è un'altra metrica ("P21 - Antilegionella").
    api.model_metrics = frozenset(NO_FLAME)
    created, _ = setup_sensors(api, coordinator, monkeypatch)
    assert not {f"baxi_{spec[0]}" for spec in sensor.LEGIONELLA_SENSORS} & created
    api.model_metrics = None
    created, _ = setup_sensors(api, coordinator, monkeypatch)
    assert {f"baxi_{spec[0]}" for spec in sensor.LEGIONELLA_SENSORS} <= created


def test_wifi_signal_is_a_diagnostic_signal_strength(api, coordinator):
    api.wifi_signal = -62.0
    s = WifiSignalSensor(coordinator, api)
    assert s.device_class == SensorDeviceClass.SIGNAL_STRENGTH
    assert s.native_unit_of_measurement == "dBm"
    assert s.entity_category == EntityCategory.DIAGNOSTIC
    assert s.native_value == -62.0


# --- Identificativi mascherati ------------------------------------------------------


def test_thing_id_masked_in_logged_urls():
    url = "https://x/api/data/values?thingId=655f0852c9683d184890e7dd&metricName=A"
    assert _mask_url(url) == "https://x/api/data/values?thingId=***e7dd&metricName=A"
