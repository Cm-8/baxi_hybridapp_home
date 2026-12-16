"""Valori scritti tenuti in UI finché il cloud non li conferma (set_pending)."""

import asyncio
import logging
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest

from custom_components.baxi_hybridapp_home import api as api_module
from custom_components.baxi_hybridapp_home.const import WRITE_PENDING_SECONDS
from custom_components.baxi_hybridapp_home.select import BaxiSeasonModeSelect

from .conftest import values_response, writable

API_LOGGER = "custom_components.baxi_hybridapp_home.api"
SEASON = "Modo Stagione"
ECO = "Set-point sanitario eco"
HOLIDAY = "Modo vacanza"
HOLIDAY_END = "Data/Ora fine modo vacanza"
BOOST_DURATION = "Sanitario - Tempo max boost"


@pytest.fixture
def clock(monkeypatch):
    """Orologio monotonic controllato dal test."""
    now = [1000.0]
    monkeypatch.setattr(api_module, "_monotonic", lambda: now[0])
    return now


def epoch_ms(value: datetime) -> str:
    return str(int(value.timestamp() * 1000))


def test_written_value_is_held_until_the_cloud_confirms_it(api, cloud, clock):
    api.set_pending("season_mode", "Estate")
    cloud[SEASON] = values_response("0001")  # il device non ha ancora ri-pubblicato
    api.fetch_simple_metrics()
    assert api.season_mode == "Estate"

    clock[0] += 60
    cloud[SEASON] = values_response("0002")
    api.fetch_simple_metrics()
    assert api.season_mode == "Estate"
    assert "season_mode" not in api._pending

    # Confermato: le letture successive valgono di nuovo così come arrivano.
    cloud[SEASON] = values_response("0001")
    api.fetch_simple_metrics()
    assert api.season_mode == "Inverno"


def test_unconfirmed_write_gives_way_to_the_cloud_with_a_warning(api, cloud, clock, caplog):
    api.set_pending("setpoint_eco_temp", 47)
    cloud[ECO] = values_response("46")
    api.fetch_simple_metrics()
    assert api.setpoint_eco_temp == 47

    clock[0] += WRITE_PENDING_SECONDS + 1
    with caplog.at_level(logging.WARNING, logger=API_LOGGER):
        api.fetch_simple_metrics()
    assert api.setpoint_eco_temp == 46.0
    assert "setpoint_eco_temp" not in api._pending
    # Nome della metrica, non quello interno dell'attributo.
    assert [r.getMessage() for r in caplog.records] == [
        "⚠️ Set-point sanitario eco: la caldaia non ha applicato 47 entro 4 minuti, "
        "il cloud riporta ancora 46.0",
    ]


def test_failed_request_keeps_the_written_value_pending(api, cloud, clock):
    api.set_pending("setpoint_eco_temp", 47)
    api.fetch_simple_metrics()  # nessuna risposta: richiesta fallita
    assert api.setpoint_eco_temp == 47
    assert "setpoint_eco_temp" in api._pending


def test_number_written_as_int_is_confirmed_by_the_float_read(api, cloud, clock):
    api.set_pending("setpoint_eco_temp", 45)
    cloud[ECO] = values_response("45.0")
    api.fetch_simple_metrics()
    assert "setpoint_eco_temp" not in api._pending


def test_holiday_switched_off_stays_off_while_the_device_catches_up(api, cloud, clock):
    # Visto il 16/12: la fine diventa subito una data passata, "Modo vacanza"
    # resta On per ~2,5 minuti.
    api.holiday_mode, api.holiday_mode_end = "On", datetime.now(timezone.utc) + timedelta(days=1)
    api.set_pending("holiday_mode", "Off")
    api.holiday_mode_end = None
    cloud[HOLIDAY] = values_response("0001")
    cloud[HOLIDAY_END] = values_response(epoch_ms(datetime.now(timezone.utc) - timedelta(days=1)))
    api.fetch_simple_metrics()
    assert api.holiday_mode == "Off"
    assert api.holiday_mode_end is None

    cloud[HOLIDAY] = values_response("0000")
    api.fetch_simple_metrics()
    assert api._pending == {}


def test_holiday_switched_on_keeps_the_written_end(api, cloud, clock):
    target = datetime.now(timezone.utc).replace(microsecond=0) + timedelta(days=2)
    api.set_pending("holiday_mode", "On")
    api.set_pending("holiday_mode_end", target)
    # Prima della conferma il cloud riporta l'ora del suo ultimo ricalcolo.
    cloud[HOLIDAY] = values_response("0000")
    cloud[HOLIDAY_END] = values_response(epoch_ms(datetime.now(timezone.utc)))
    api.fetch_simple_metrics()
    assert api.holiday_mode == "On"
    assert api.holiday_mode_end == target

    # Il device arrotonda i secondi: la data è confermata lo stesso.
    cloud[HOLIDAY] = values_response("0001")
    cloud[HOLIDAY_END] = values_response(epoch_ms(target - timedelta(seconds=30)))
    api.fetch_simple_metrics()
    assert api._pending == {}


def test_holiday_switched_off_drops_a_pending_end(api, cloud, clock):
    api.set_pending("holiday_mode_end", datetime.now(timezone.utc) + timedelta(days=2))
    api.set_pending("holiday_mode", "Off")
    cloud[HOLIDAY] = values_response("0000")
    cloud[HOLIDAY_END] = values_response(epoch_ms(datetime.now(timezone.utc)))
    api.fetch_simple_metrics()
    assert api.holiday_mode_end is None
    assert api._pending == {}  # niente warning a scadenza per la fine


def test_configuration_is_read_every_cycle_while_a_parameter_is_pending(api, cloud, clock):
    api._config_read_at = clock[0]
    assert not api.config_due()

    api.set_pending("boost_max_duration", 61.0)
    assert api.config_due()
    cloud[BOOST_DURATION] = values_response("60")
    api.fetch_config_metrics()
    assert api.boost_max_duration == 61.0
    assert api.config_due()

    cloud[BOOST_DURATION] = values_response("61")
    api.fetch_config_metrics()
    assert not api.config_due()


class FakeHass:
    async def async_add_executor_job(self, func, *args):
        return func(*args)

    def async_create_task(self, coro):
        coro.close()  # refresh differito: non serve nel test


def test_select_keeps_the_chosen_season_through_a_stale_read(api, cloud, clock, monkeypatch):
    # Visto il 16/12: Inverno scelto alle 11:33:17, il ciclo delle 11:33:19
    # (avviato da un'altra scrittura) leggeva ancora Estate.
    writable(api)
    monkeypatch.setattr(api, "send_command", lambda cid: True)
    select = BaxiSeasonModeSelect(SimpleNamespace(last_update_success=True), api)
    select.hass = FakeHass()
    select.async_write_ha_state = lambda: None
    asyncio.run(select.async_select_option("Inverno"))

    cloud[SEASON] = values_response("0002")
    api.fetch_simple_metrics()
    assert select.current_option == "Inverno"
