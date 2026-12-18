"""Solare termico: sensori solo con il solare installato, letti solo se abilitati."""

from types import SimpleNamespace

from homeassistant.components.sensor import SensorDeviceClass

from custom_components.baxi_hybridapp_home.api import CONFIG_METRIC_NAMES, WIRED_METRIC_NAMES
from custom_components.baxi_hybridapp_home.coordinator import enabled_optional_attrs
from custom_components.baxi_hybridapp_home.api import METRIC_OF_ATTR
from custom_components.baxi_hybridapp_home.metrics import READ_WHEN_ENABLED
from custom_components.baxi_hybridapp_home.sensor import (
    SolarCollectorTempSensor, SolarPumpSensor, SolarStorageTempSensor,
)


# Catalogo del CSI IN SPLIT H (solare termico): come lo SPLIT E, senza Flame status.
MODEL = frozenset([n for n in WIRED_METRIC_NAMES if n != "Flame status"] + list(CONFIG_METRIC_NAMES))
SOLAR_ATTRS = ("solar_collector_temp", "solar_storage_temp", "solar_pump")
SOLAR_METRICS = tuple(METRIC_OF_ATTR[attr] for attr in SOLAR_ATTRS)
COLLECTOR, STORAGE, PUMP = SOLAR_METRICS
TS = 1_700_000_000_000


def cycle(api, cloud, values=None):
    """Un ciclo con la configurazione già letta: nomi chiesti nelle letture multiple."""
    cloud.last_values = {n: ("1", TS) for n in MODEL}
    cloud.last_values.update(values or {})
    cloud.calls.clear()
    api.fetch_all_metrics()
    return [n for kind, names in cloud.calls if kind == "lastValues" for n in names]


def solar_api(api, solar_type=1.0):
    api.model_metrics = MODEL
    api.solar_type = solar_type
    api.zone_count = 0  # ibrido: zone gestite dal pannello, niente metriche di zona
    api._config_read_at = 10**12  # configurazione appena letta: niente rilettura
    return api


def test_solar_metrics_not_read_with_sensors_disabled(api, cloud):
    names = cycle(solar_api(api), cloud)
    assert not set(SOLAR_METRICS) & set(names)
    assert api.solar_collector_temp is None


def test_only_enabled_solar_sensors_are_read(api, cloud):
    solar_api(api).enabled_optional = frozenset({"solar_collector_temp"})
    names = cycle(api, cloud, {COLLECTOR: ("21.0", TS), STORAGE: ("14.0", TS)})
    assert COLLECTOR in names and STORAGE not in names and PUMP not in names
    assert api.solar_collector_temp == 21.0
    assert api.solar_storage_temp is None


def test_solar_values(api, cloud):
    solar_api(api).enabled_optional = frozenset(SOLAR_ATTRS)
    cycle(api, cloud, {COLLECTOR: ("21.0", TS), STORAGE: ("14.0", TS), PUMP: ("0001", TS)})
    assert (api.solar_collector_temp, api.solar_storage_temp, api.solar_pump) == (21.0, 14.0, "On")
    cycle(api, cloud, {PUMP: ("Off", TS)})
    assert api.solar_pump == "Off"


def test_without_solar_nothing_created_nor_read(api, cloud):
    solar_api(api, solar_type=0.0).enabled_optional = frozenset(SOLAR_ATTRS)
    assert not any(api.provides(attr) for attr in SOLAR_ATTRS)
    assert not set(SOLAR_METRICS) & set(cycle(api, cloud))


def test_with_solar_sensors_are_created(api):
    solar_api(api)
    assert all(api.provides(attr) for attr in SOLAR_ATTRS)
    api.solar_type = None  # configurazione non letta: create come le altre
    assert all(api.provides(attr) for attr in SOLAR_ATTRS)


def test_split_h_with_all_solar_sensors_stays_in_one_request(api, cloud):
    # Impianto di Kaphtziel: accumulo ausiliario disattivato, tre sensori
    # solari abilitati → 50 metriche, ancora una lettura multipla.
    solar_api(api).dhw_aux_storage_enabled = "Disabilitato"
    api.enabled_optional = frozenset(SOLAR_ATTRS)
    names = cycle(api, cloud)
    assert len(names) == 50
    assert [kind for kind, _ in cloud.calls] == ["lastValues"]


def test_solar_sensors_disabled_by_default(api):
    coordinator = SimpleNamespace(last_update_success=True)
    sensors = [cls(coordinator, api) for cls in (SolarCollectorTempSensor, SolarStorageTempSensor, SolarPumpSensor)]
    assert [s.unique_id for s in sensors] == [READ_WHEN_ENABLED[a] for a in SOLAR_ATTRS]
    assert [s._source_attr for s in sensors] == list(SOLAR_ATTRS)
    assert not any(s.entity_registry_enabled_default for s in sensors)
    assert sensors[0].device_class == SensorDeviceClass.TEMPERATURE
    assert sensors[1].device_class == SensorDeviceClass.TEMPERATURE
    api.solar_pump = "On"
    assert sensors[2].native_value == "On"


def test_enabled_sensors_from_the_registry():
    entries = {
        "sensor.collettore": SimpleNamespace(disabled=False),
        "sensor.accumulo": SimpleNamespace(disabled=True),
    }
    ids = {
        "baxi_solar_collector_temperature": "sensor.collettore",
        "baxi_solar_storage_temperature": "sensor.accumulo",
    }
    registry = SimpleNamespace(
        async_get_entity_id=lambda platform, domain, uid: ids.get(uid),
        async_get=entries.get,
    )
    # Circolatore non ancora registrato (prima installazione): non letto.
    assert enabled_optional_attrs(registry) == frozenset({"solar_collector_temp"})
