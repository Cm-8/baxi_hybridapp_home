"""Scritture per nome: ID dal catalogo del modello, solo sulle definizioni verificate."""

import asyncio
from types import SimpleNamespace

import pytest
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError

from custom_components.baxi_hybridapp_home.api import BaxiWriteUnavailable
from custom_components.baxi_hybridapp_home.const import (
    COMMAND_ID_BOOST_SANITARIO, PARAM_ID_SETPOINT_COMFORT,
)
from custom_components.baxi_hybridapp_home.device import async_write
from custom_components.baxi_hybridapp_home.diagnostics import _writes_summary
from custom_components.baxi_hybridapp_home.select import BaxiSystemModeSelect
from custom_components.baxi_hybridapp_home.writes import (
    FALLBACK_DEFINITION, VERIFIED_DEFINITIONS, WRITE_TARGETS,
)

from .conftest import split_e_catalog, writable

SPLIT_H = "5a8ed7d3a0526200097cadba"
LUNA = "5d9b105e22c14c00076db8ff"
AURIGA = "60fae44caeb56f0001e47937"

# CSI IN SPLIT H: stessi nomi dello SPLIT E, ID diversi.
SPLIT_H_CATALOG = (
    [
        {"id": "5bec61a52898ef0008034853", "name": "Boost sanitario"},
        {"id": "5bec619fd5d24d000847cb21", "name": "Standby"},
        {"id": "5bec61a02898ef000803484d", "name": "Estate"},
    ],
    [
        {"id": "5bec60dfd5d24d000847caba", "name": "Set-point sanitario comfort",
         "type": "FLOAT", "minValue": "30.0", "maxValue": "52.0"},
    ],
)
# LUNA IN PLUS AIR: comandi con gli stessi nomi, parametri camelCase, niente stagione.
LUNA_CATALOG = (
    [
        {"id": "5da5c1969a9eef000739f6cb", "name": "Boost sanitario"},
        {"id": "5da5c17d9a9eef000739f6c5", "name": "Standby"},
        {"id": "5da5c19c9a9eef000739f6cc", "name": "Automatico - Zona 1"},
    ],
    [
        {"id": "5d9edf96a8580b0008298dc1", "name": "setpointSanitarioComfort",
         "type": "FLOAT", "minValue": "25.0", "maxValue": "65.0"},
        {"id": "5d9edf00a8580b0008298da6", "name": "dataOraFineModoVacanza", "type": "DATE"},
    ],
)

# AURIGA (IDU CSI AURIGA E): stessi nomi dello SPLIT E, ID diversi.
AURIGA_CATALOG = (
    [
        {"id": "60fae660aeb56f0001e4ab12", "name": "Automatico"},
        {"id": "60fae65faeb56f0001e4ab0d", "name": "Solo sanitario"},
    ],
    [
        {"id": "61b1c4e3b26c3200011789b7", "name": "Set-point sanitario eco",
         "type": "FLOAT", "minValue": "30.0", "maxValue": "52.0"},
    ],
)


def recorder(api, monkeypatch):
    """Registra le scritture inviate al cloud (sempre accettate)."""
    sent = []
    monkeypatch.setattr(api, "send_command", lambda cid: sent.append(cid) or True)
    monkeypatch.setattr(
        api, "set_configuration_parameter", lambda pid, value: sent.append((pid, value)) or True,
    )
    return sent


def unavailable(func, *args) -> BaxiWriteUnavailable:
    with pytest.raises(BaxiWriteUnavailable) as err:
        func(*args)
    return err.value


def test_split_e_uses_the_catalog_ids(api, monkeypatch):
    commands, parameters = split_e_catalog()
    for c in commands:
        c["id"] = "nuovo-" + c["id"]
    writable(api, catalog=(commands, parameters))
    sent = recorder(api, monkeypatch)
    assert api.write_command("boost") is True
    assert sent == ["nuovo-" + COMMAND_ID_BOOST_SANITARIO]


def test_split_h_found_by_the_same_names(api, monkeypatch):
    writable(api, SPLIT_H, SPLIT_H_CATALOG)
    sent = recorder(api, monkeypatch)
    api.write_parameter("setpoint_comfort", 45)
    api.write_command("mode_standby")
    assert sent == [("5bec60dfd5d24d000847caba", 45), "5bec619fd5d24d000847cb21"]


def test_auriga_found_by_the_same_names(api, monkeypatch):
    writable(api, AURIGA, AURIGA_CATALOG)
    sent = recorder(api, monkeypatch)
    api.write_parameter("setpoint_eco", 40)
    api.write_command("mode_solo_sanitario")
    api.write_command("mode_automatico")
    assert sent == [
        ("61b1c4e3b26c3200011789b7", 40),
        "60fae65faeb56f0001e4ab0d",
        "60fae660aeb56f0001e4ab12",
    ]


def test_luna_parameters_found_by_their_own_names(api, monkeypatch):
    writable(api, LUNA, LUNA_CATALOG)
    sent = recorder(api, monkeypatch)
    api.write_parameter("setpoint_comfort", 60)  # nel range della LUNA (25-65)
    api.write_parameter("holiday_end", "-1")     # spegnimento vacanza: stringa, nessun range
    api.write_command("boost")
    assert sent == [
        ("5d9edf96a8580b0008298dc1", 60),
        ("5d9edf00a8580b0008298da6", "-1"),
        "5da5c1969a9eef000739f6cb",
    ]


def test_unverified_model_sends_nothing(api, cloud, monkeypatch):
    api.thingDefinitionId, api.thingDefinitionName = "nuova-definizione", "NUOVO MODELLO"
    sent = recorder(api, monkeypatch)
    err = unavailable(api.write_command, "boost")
    assert (err.reason, err.model) == ("unverified_model", "NUOVO MODELLO")
    assert sent == [] and cloud.calls == []  # nemmeno il catalogo


def test_catalog_read_once(api, cloud, monkeypatch):
    api.thingDefinitionId = FALLBACK_DEFINITION
    cloud.commands, cloud.parameters = split_e_catalog()
    sent = recorder(api, monkeypatch)
    api.write_command("boost")
    api.write_parameter("setpoint_comfort", 45)
    assert cloud.calls == [("commands", None), ("parameters", None)]
    assert sent == [COMMAND_ID_BOOST_SANITARIO, (PARAM_ID_SETPOINT_COMFORT, 45)]


def test_unreadable_catalog_uses_the_split_e_ids_only_there(api, cloud, monkeypatch):
    sent = recorder(api, monkeypatch)
    api.thingDefinitionId = FALLBACK_DEFINITION
    api.write_command("boost")
    assert sent == [COMMAND_ID_BOOST_SANITARIO]

    api.thingDefinitionId = LUNA
    assert unavailable(api.write_command, "boost").reason == "catalog_unavailable"
    assert sent == [COMMAND_ID_BOOST_SANITARIO]


def test_catalog_read_again_after_a_failure(api, cloud, monkeypatch):
    api.thingDefinitionId = LUNA
    recorder(api, monkeypatch)
    unavailable(api.write_command, "boost")
    cloud.commands, cloud.parameters = LUNA_CATALOG
    assert api.write_command("boost") is True


def test_write_missing_from_the_model_is_unsupported(api, monkeypatch):
    writable(api, LUNA, LUNA_CATALOG)
    sent = recorder(api, monkeypatch)
    assert unavailable(api.write_command, "season_estate").reason == "unsupported"
    assert unavailable(api.write_parameter, "setpoint_cooling", 20).reason == "unsupported"
    assert sent == []


def test_parameter_with_another_type_is_unsupported(api, monkeypatch):
    commands, parameters = split_e_catalog()
    for p in parameters:
        if p["name"] == "Set-point sanitario comfort":
            p["type"] = "STRING"
    writable(api, catalog=(commands, parameters))
    recorder(api, monkeypatch)
    assert unavailable(api.write_parameter, "setpoint_comfort", 45).reason == "unsupported"


def test_value_outside_the_model_range(api, monkeypatch):
    writable(api)
    sent = recorder(api, monkeypatch)
    err = unavailable(api.write_parameter, "setpoint_comfort", 60)
    assert err.reason == "out_of_range"
    assert err.details == {"value": 60, "min": 30.0, "max": 52.0}
    assert sent == []


def test_every_verified_definition_and_fallback_id():
    assert FALLBACK_DEFINITION in VERIFIED_DEFINITIONS
    assert {SPLIT_H, LUNA, AURIGA} <= set(VERIFIED_DEFINITIONS)
    assert all(target.fallback_id for target in WRITE_TARGETS.values())


# --- Errori nell'interfaccia ----------------------------------------------------


class FakeHass:
    async def async_add_executor_job(self, func, *args):
        return func(*args)


def test_async_write_explains_an_unverified_model(api):
    api.thingDefinitionId, api.thingDefinitionName = "nuova-definizione", "NUOVO MODELLO"
    with pytest.raises(HomeAssistantError) as err:
        asyncio.run(async_write(FakeHass(), api.write_command, "boost"))
    assert err.value.translation_key == "write_unverified_model"
    assert err.value.translation_placeholders == {"model": "NUOVO MODELLO"}


def test_async_write_out_of_range_is_a_validation_error(api):
    writable(api)
    with pytest.raises(ServiceValidationError) as err:
        asyncio.run(async_write(FakeHass(), api.write_parameter, "setpoint_comfort", 60))
    assert err.value.translation_key == "write_out_of_range"
    assert err.value.translation_placeholders == {
        "model": "CSI IN SPLIT E", "value": "60", "min": "30", "max": "52",
    }


def test_async_write_returns_the_cloud_answer(api, monkeypatch):
    writable(api)
    monkeypatch.setattr(api, "send_command", lambda cid: False)
    assert asyncio.run(async_write(FakeHass(), api.write_command, "boost")) is False


def test_select_on_an_unverified_model_explains_why(api, monkeypatch):
    api.thingDefinitionId, api.thingDefinitionName = "nuova-definizione", "NUOVO MODELLO"
    sent = recorder(api, monkeypatch)
    select = BaxiSystemModeSelect(SimpleNamespace(last_update_success=True), api)
    select.hass = FakeHass()
    with pytest.raises(HomeAssistantError) as err:
        asyncio.run(select.async_select_option("Standby"))
    assert err.value.translation_key == "write_unverified_model"
    assert sent == []


def test_diagnostics_list_the_writes_found_on_the_model(api):
    api.thingDefinitionId = LUNA
    summary = _writes_summary(api, {
        "commands": LUNA_CATALOG[0], "configuration_parameters": LUNA_CATALOG[1],
    })
    assert summary["definition_verified"] is True and summary["catalog_read"] is True
    assert summary["found"]["setpoint_comfort"] == "setpointSanitarioComfort"
    assert summary["found"]["season_estate"] is None
