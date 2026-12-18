"""Test dei parser e delle tabelle dichiarative in metrics.py."""

from datetime import datetime, timezone

import pytest

from custom_components.baxi_hybridapp_home.metrics import (
    ENERGY_SENSOR_TYPES,
    SIMPLE_METRICS,
    _parse_epoch_ms,
    _parse_float,
)


def parser_for(attr):
    """Parser reale della metrica, preso dalla tabella SIMPLE_METRICS."""
    return next(spec.parser for spec in SIMPLE_METRICS if spec.attr == attr)


# --- Tabelle -----------------------------------------------------------------


def test_simple_metric_attrs_are_unique():
    attrs = [spec.attr for spec in SIMPLE_METRICS]
    assert len(attrs) == len(set(attrs))


def test_simple_metric_names_are_unique():
    names = [spec.metric_name for spec in SIMPLE_METRICS]
    assert len(names) == len(set(names))


def test_energy_keys_and_names_are_unique():
    keys = [desc.key for desc in ENERGY_SENSOR_TYPES]
    names = [desc.metric_name for desc in ENERGY_SENSOR_TYPES]
    assert len(keys) == len(set(keys))
    assert len(names) == len(set(names))


# --- Parser numerici -----------------------------------------------------------


def test_parse_float():
    assert _parse_float("21.5") == 21.5


class TestParseEpochMs:
    def test_integer_string(self):
        assert _parse_epoch_ms("1784494020000") == datetime(2026, 7, 19, 20, 47, tzinfo=timezone.utc)

    def test_float_string(self):
        # Il cloud a volte manda l'epoch come float: "invalid literal for int()".
        assert _parse_epoch_ms("1784797954954.0") == datetime(
            2026, 7, 23, 9, 12, 34, 954000, tzinfo=timezone.utc
        )

    def test_native_float(self):
        assert _parse_epoch_ms(1784797954954.0) == datetime(
            2026, 7, 23, 9, 12, 34, 954000, tzinfo=timezone.utc
        )

    @pytest.mark.parametrize("raw", ["0", "0.0", "-1", -1])
    def test_no_date_is_none(self, raw):
        # "-1" è anche il valore inviato per spegnere la vacanza.
        assert _parse_epoch_ms(raw) is None

    def test_non_numeric_raises(self):
        # L'errore è gestito dal dispatcher (warning + attributo None).
        with pytest.raises(ValueError):
            _parse_epoch_ms("---")


# --- Mapper dei codici -----------------------------------------------------------


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("0001", "Automatico"),
        ("1", "Automatico"),
        ("0007", "Standby"),
        ("000D", "Solo Sanitario"),
        ("000d", "Solo Sanitario"),
        (" 000D ", "Solo Sanitario"),
        ("D", "Solo Sanitario"),
    ],
)
def test_system_operation_mode(raw, expected):
    assert parser_for("system_operation_mode")(raw) == expected


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        # Modo Stagione "Estate/Inverno remoto" (#23, #25).
        ("0005", "Remoto - Inverno"), ("5", "Remoto - Inverno"),
        ("0006", "Remoto - Estate"), ("6", "Remoto - Estate"),
        # Estate con la stagione manuale (#25).
        ("0002", "Estate"), ("2", "Estate"),
        # Modo Stagione "Estate/Inverno automatico", in inverno (#25).
        ("0003", "Auto - Inverno"), ("3", "Auto - Inverno"),
        # Solo Sanitario con la stagione Estate (impianto di test, 16/12).
        ("000E", "Solo Sanitario - Estate"), ("e", "Solo Sanitario - Estate"),
        # Standby con la stagione Estate e con quella remota (stesso giorno).
        ("0008", "Standby - Estate"), ("8", "Standby - Estate"),
        ("000C", "Standby - Remoto - Estate"), ("c", "Standby - Remoto - Estate"),
        # L'estate automatica non è ancora stata osservata.
        ("0004", "Sconosciuto (0004)"),
    ],
)
def test_system_operation_mode_season_codes(raw, expected):
    assert parser_for("system_operation_mode")(raw) == expected


def test_unknown_code_is_reported_not_hidden():
    assert parser_for("system_operation_mode")("0009") == "Sconosciuto (0009)"


@pytest.mark.parametrize(
    ("raw", "expected"),
    [(None, "Automatico"), ("0000", "Standby"), ("0005", "Solo Sanitario")],
)
def test_system_mode(raw, expected):
    # Il cloud manda null quando l'impianto è in Automatico.
    assert parser_for("system_mode")(raw) == expected


@pytest.mark.parametrize(("raw", "expected"), [("0000", "Off"), ("0001", "On")])
def test_holiday_mode(raw, expected):
    assert parser_for("holiday_mode")(raw) == expected


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("0000", "Off"),
        ("0001", "On"),
        # Il cloud alterna il codice grezzo e il valore già trasformato.
        ("Off", "Off"),
        ("On", "On"),
    ],
)
def test_status_boiler(raw, expected):
    assert parser_for("status_boiler")(raw) == expected


@pytest.mark.parametrize(
    ("raw", "expected"),
    [("0000", "Off"), ("0001", "On"), ("0002", "Avvio"), ("Off", "Off")],
)
def test_status_pdc(raw, expected):
    assert parser_for("status_pdc")(raw) == expected


@pytest.mark.parametrize(
    ("attr", "raw", "expected"),
    [
        # Valore vuoto: sanitario in Standby → spento.
        ("sanitary_on", None, "Off"),
        ("sanitary_on", "1", "On"),
        ("sanitary_on", "0_1", "On"),
        # Caldaie LUNA: 0/1 come numeri.
        ("sanitary_on", 0, "Off"),
        ("sanitary_on", 1, "On"),
        # Resistenze: il vuoto arriva anche mentre lavorano → nessuno stato.
        ("resistances_on", None, None),
        ("resistances_on", "0001", "On"),
        ("resistances_on", "0000", "Off"),
        # Funzione in corso (metriche "per counter").
        ("heating_active", "0001", "On"),
        ("heating_active", "0000", "Off"),
        ("dhw_active", "0001", "On"),
        # Collegamento al cloud: intero 1/0 (-1 irraggiungibile).
        ("connection_status", 1, "Online"),
        ("connection_status", "1", "Online"),
        ("connection_status", 0, "Offline"),
        ("connection_status", -1, "Offline"),
    ],
)
def test_on_off_states(attr, raw, expected):
    assert parser_for(attr)(raw) == expected


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        # Il cloud manda il valore già tradotto.
        ("Abilitato", "Abilitato"),
        ("Disabilitato", "Disabilitato"),
        (None, None),
        ("0001", "Sconosciuto (0001)"),
    ],
)
def test_dhw_aux_storage_enabled(raw, expected):
    assert parser_for("dhw_aux_storage_enabled")(raw) == expected


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        # Il cloud manda il valore già tradotto (CSI IN SPLIT E, #25).
        ("Presente", "Presente"),
        ("Non presente", "Non presente"),
        (None, None),
        ("0001", "Sconosciuto (0001)"),
    ],
)
def test_pv_presence(raw, expected):
    assert parser_for("pv_presence")(raw) == expected


def test_configuration_metrics():
    # Lette all'avvio e poi una volta l'ora, non a ogni ciclo.
    config = {spec.attr for spec in SIMPLE_METRICS if spec.configuration}
    assert config == {
        "dhw_aux_storage_enabled", "pv_presence", "pv_increment", "boost_max_duration", "zone_count",
        "legionella_mode", "legionella_setpoint", "legionella_duration", "legionella_max_time",
        "dhw_heater_integration", "dhw_heater_ext_temp", "pdc_max_temp", "solar_type",
    }
