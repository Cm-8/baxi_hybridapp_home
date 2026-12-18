"""Valori calcolati dalla regolazione (#32): sensori diagnostici letti solo se abilitati."""

from types import SimpleNamespace

from homeassistant.components.sensor import SensorDeviceClass
from homeassistant.helpers.entity import EntityCategory

from custom_components.baxi_hybridapp_home.api import (
    CONFIG_METRIC_NAMES, METRIC_OF_ATTR, WIRED_METRIC_NAMES,
)
from custom_components.baxi_hybridapp_home.metrics import READ_WHEN_ENABLED
from custom_components.baxi_hybridapp_home.sensor import CALCULATED_SENSORS, CalculatedTempSensor

MODEL = frozenset([n for n in WIRED_METRIC_NAMES if n != "Flame status"] + list(CONFIG_METRIC_NAMES))
ATTRS = [attr for attr, _ in CALCULATED_SENSORS]
METRICS = [METRIC_OF_ATTR[attr] for attr in ATTRS]
TS = 1_700_000_000_000


def cycle(api, cloud, values=None):
    """Un ciclo con la configurazione già letta: nomi chiesti nelle letture multiple."""
    api.model_metrics = MODEL
    api._config_read_at = 10**12  # configurazione appena letta: niente rilettura
    cloud.last_values = {n: ("1", TS) for n in MODEL}
    cloud.last_values.update(values or {})
    cloud.calls.clear()
    api.fetch_all_metrics()
    return [n for kind, names in cloud.calls if kind == "lastValues" for n in names]


def test_calculated_metrics_not_read_with_sensors_disabled(api, cloud):
    assert not set(METRICS) & set(cycle(api, cloud))
    assert all(getattr(api, attr) is None for attr in ATTRS)


def test_calculated_metrics_read_when_enabled(api, cloud):
    api.enabled_optional = frozenset(ATTRS)
    names = cycle(api, cloud, {
        "Temperatura media climatica": ("0.0", TS),
        "Set point mandata PDC caldo (calcolato)": ("34.0", TS),
        "Set point riscaldamento (calcolato)": ("---", TS),
    })
    assert set(METRICS) <= set(names)
    assert api.climate_avg_temp == 0.0
    assert api.pdc_flow_setpoint_calc == 34.0
    assert api.heating_setpoint_calc is None  # "---" = nessun valore


def test_created_on_models_with_the_metrics(api):
    api.model_metrics = MODEL
    assert all(api.provides(attr) for attr in ATTRS)
    api.model_metrics = frozenset(n for n in MODEL if n not in METRICS)
    assert not any(api.provides(attr) for attr in ATTRS)


def test_calculated_sensors_are_diagnostic_and_disabled_by_default(api):
    coordinator = SimpleNamespace(last_update_success=True)
    sensors = [CalculatedTempSensor(coordinator, api, attr, key) for attr, key in CALCULATED_SENSORS]
    assert [s.unique_id for s in sensors] == [READ_WHEN_ENABLED[attr] for attr in ATTRS]
    assert all(s.entity_category == EntityCategory.DIAGNOSTIC for s in sensors)
    assert not any(s.entity_registry_enabled_default for s in sensors)
    assert all(s.device_class == SensorDeviceClass.TEMPERATURE for s in sensors)
    api.pdc_flow_setpoint_calc = 34.0
    assert sensors[1].native_value == 34.0
