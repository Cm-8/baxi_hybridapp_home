"""
Tabelle delle metriche Servitly per Baxi Hybrid App.

Questo modulo concentra:
- SimpleMetricSpec + SIMPLE_METRICS  → metriche "semplici" (un valore per
  metricName), lette dal dispatcher in api.fetch_simple_metrics
- BaxiEnergySensorEntityDescription + ENERGY_SENSOR_TYPES → sensori energia,
  letti da fetch_energy_metrics ed esposti come entità HA in sensor.py

Aggiungere una metrica = una sola riga in una di queste tabelle. Il file
const.py resta dedicato alle costanti pure (DOMAIN, credenziali statiche,
parameter ID, limiti); l'API client (api.py) resta dedicato al
trasporto HTTP.

custom_components/baxi_hybridapp_home/metrics.py
"""

from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any
from zoneinfo import ZoneInfo

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntityDescription,
    SensorStateClass,
)
from homeassistant.const import UnitOfEnergy

__all__ = [
    "SimpleMetricSpec",
    "SIMPLE_METRICS",
    "DAILY_MODE_TIME_METRICS",
    "DISABLED_BY_CONFIG",
    "READ_WHEN_ENABLED",
    "BaxiEnergySensorEntityDescription",
    "ENERGY_SENSOR_TYPES",
]


# ---------------------------------------------------------------------------
# Metriche "semplici" — un singolo valore per metricName Servitly.
# Lette in sequenza dal dispatcher fetch_simple_metrics in api.py.
# ---------------------------------------------------------------------------

_LOCAL_TZ = ZoneInfo("Europe/Rome")


def _parse_float(raw: Any) -> float:
    """Parser per metriche numeriche float."""
    return float(raw)


def _parse_int(raw: Any) -> int:
    """Parser per interi mandati come numero (1) o come codice ("0000")."""
    return int(float(str(raw).strip()))


def _parse_passthrough(raw: Any) -> Any:
    """Parser identità: memorizza il raw così com'è (interpretazione lato sensore)."""
    return raw


def _parse_epoch_ms(raw: Any) -> Any:
    """Parser per timestamp epoch in millisecondi → datetime tz-aware (UTC).

    Valori ≤ 0 → None (metrica presente ma nessuna data impostata).
    Raw non numerico → ValueError, gestita dal dispatcher (warning + None).

    Nota: l'API a volte restituisce l'epoch come float ("1784797954954.0"),
    quindi passiamo da float() prima di int() per accettare entrambe le forme.
    """
    ms = int(float(str(raw).strip()))
    if ms <= 0:
        return None
    return datetime.fromtimestamp(ms / 1000, tz=timezone.utc)


def _parse_local_datetime(raw: Any) -> datetime:
    """Parser per data/ora locale "AAAA-MM-GG HH:MM" (es. "Durata comfort zona 1").

    Il cloud la manda nell'ora italiana: datetime tz-aware Europe/Rome.
    Formato diverso → ValueError, gestita dal dispatcher (warning + None).
    """
    return datetime.strptime(str(raw).strip(), "%Y-%m-%d %H:%M").replace(tzinfo=_LOCAL_TZ)


def _make_mapper(mapping: dict, *, normalize: bool = False) -> Callable[[Any], str]:
    """
    Costruisce un parser che mappa il raw value tramite un dizionario.

    - normalize=True applica str(raw).strip().lower() prima del lookup
      (utile per valori misti "0"/"1"/"true"/"false").
    - Chiave non trovata → "Sconosciuto ({raw})".
    """
    def _parse(raw: Any) -> str:
        key = str(raw).strip().lower() if normalize else raw
        if key in mapping:
            return mapping[key]
        return f"Sconosciuto ({raw})"
    return _parse


# Stati on/off (Stato caldaia, Stato PDC): il cloud manda a volte il codice
# grezzo ("0000"/"0001") e a volte il valore già trasformato ("Off"/"On").
# Chiavi in minuscolo: i mapper sono usati con normalize=True.
_STATUS_ON_OFF = {
    "0000": "Off", "0": "Off", "off": "Off", "false": "Off",
    "0001": "On",  "1": "On",  "on": "On",   "true": "On",
}


# Tempi giornalieri per modalità: attributo api (anche translation_key del
# sensore) → metricName. Millisecondi trascorsi nella modalità dall'inizio del
# giorno: il valore cresce durante la giornata (timestamp = mezzanotte) e
# riparte da zero il giorno dopo. Unità verificata sul campo il 5/10/2026.
DAILY_MODE_TIME_METRICS: tuple[tuple[str, str], ...] = (
    ("daily_time_heat_pump", "Pompa di calore giornaliero"),
    ("daily_time_boiler", "Caldaia giornaliero"),
    ("daily_time_heating", "Riscaldamento giornaliero"),
    ("daily_time_cooling", "Raffrescamento giornaliero"),
    ("daily_time_dhw", "Sanitario giornaliero"),
    ("daily_time_solar", "Solare termico giornaliero"),
    ("daily_time_standby", "Standby giornaliero"),
)


@dataclass(frozen=True)
class SimpleMetricSpec:
    """Descrittore di una metrica letta come singolo valore da /data/values."""
    attr: str                            # attributo sull'istanza API (anche per `<attr>_timestamp`)
    metric_name: str                     # metricName esatto Servitly (italiano)
    parser: Callable[[Any], Any]         # raw → valore memorizzato
    log_emoji: str = "📥"                # emoji nel log info (override per famiglia di metriche)
    # Configurazione dell'impianto (cambia di rado): letta all'avvio e poi una
    # volta l'ora (api.fetch_config_metrics), non a ogni ciclo.
    configuration: bool = False


SIMPLE_METRICS: tuple[SimpleMetricSpec, ...] = (
    # --- Float / numerici | temperatura ---------------------------------------------------
    SimpleMetricSpec("temp_ext", "Temperatura esterna", _parse_float, log_emoji="🌡️"),
    SimpleMetricSpec("temp_int", "Zona 1 - Temperatura ambiente", _parse_float, log_emoji="🌡️"),
    SimpleMetricSpec("boiler_flow_temp", "Temperatura di mandata", _parse_float, log_emoji="🌡️"),
    SimpleMetricSpec("dhw_storage_temp", "Temperatura accumulo sanitario", _parse_float, log_emoji="🌡️"),
    SimpleMetricSpec("dhw_aux_storage_temp", "Sonda accumulo ausiliario", _parse_float, log_emoji="🌡️"),
    SimpleMetricSpec("pdc_exit_temp", "Temperatura uscita pdc", _parse_float, log_emoji="🌡️"),
    SimpleMetricSpec("pdc_return_temp", "Temperatura ritorno pdc", _parse_float, log_emoji="🌡️"),
    SimpleMetricSpec("setpoint_instant_temp", "Set-point sanitario istantaneo", _parse_float, log_emoji="🌡️"),
    SimpleMetricSpec("setpoint_comfort_temp", "Set-point sanitario comfort", _parse_float, log_emoji="🌡️"),
    SimpleMetricSpec("setpoint_eco_temp", "Set-point sanitario eco", _parse_float, log_emoji="🌡️"),
    SimpleMetricSpec("setpoint_raffrescamento_temp", "Set-point raffrescamento", _parse_float, log_emoji="🌡️"),

    # --- Float / numerici | pressione ---------------------------------------------------
    SimpleMetricSpec("water_pressure", "Pressione impianto", _parse_float),

    # --- Float / numerici | stato e potenza ---------------------------------------------------
    SimpleMetricSpec("power_boiler", "Potenza caldaia - istantanea", _parse_float),
    SimpleMetricSpec("power_pdc", "Potenza PDC - istantanea", _parse_float),
    SimpleMetricSpec("sanitary_request_status", "Stato richiesta sanitario", _parse_float),
    SimpleMetricSpec("pdc_flow_rate", "Portata flusso pdc", _parse_float),  # L/h
    # min; parametro: dopo una scrittura il number fa rileggere la configurazione.
    SimpleMetricSpec("boost_max_duration", "Sanitario - Tempo max boost", _parse_float, configuration=True),
    SimpleMetricSpec("wifi_signal", "WiFi signal", _parse_float),  # dBm

    # --- Stringhe mappate (codici Servitly → testo leggibile) ---------------
    SimpleMetricSpec(
        "sanitary_on", "Sanitario on",
        # None: valore vuoto mandato in Standby (sanitario non attivo).
        # Le caldaie LUNA mandano 0/1 come numeri: confronto sul testo.
        _make_mapper({"0": "Off", "0_1": "On", "1": "On", "none": "Off"}, normalize=True),
    ),
    SimpleMetricSpec(
        "system_mode", "Modo Impianto",
        _make_mapper({None: "Automatico", "0000": "Standby", "0005": "Solo Sanitario"}),
    ),
    SimpleMetricSpec(
        "season_mode", "Modo Stagione",
        _make_mapper({
            "0001": "Inverno",
            "0002": "Estate",
            "0003": "Estate/Inverno automatico",
            "0004": "Estate/Inverno remoto",
        }),
    ),
    SimpleMetricSpec(
        "system_operation_mode", "Modo funzionamento sistema",
        # L'API manda valori con zeri iniziali ("0001", "0007", "000D").
        # Aggiunte anche le forme senza zeri ("1", "7", "d") per robustezza.
        # normalize=True porta il raw in minuscolo: le chiavi esadecimali
        # vanno quindi scritte in minuscolo ("000d", non "000D").
        # 0005/0006: inverno e estate con Modo Stagione "Estate/Inverno remoto"
        # (stagione decisa da un contatto esterno al sistema, #23, #25).
        # 0003: Modo Stagione "Estate/Inverno automatico" (stagione decisa dalla
        # temperatura esterna mediata, #25), visto solo in inverno. L'estate è
        # presumibilmente 0004: non ancora osservato, resta "Sconosciuto".
        # 0002: estate con la stagione manuale (Modo Stagione "Estate", #25).
        # Lo 0001 corrisponde all'inverno manuale: resta "Automatico" per non
        # rompere le automazioni che confrontano lo stato.
        # 000e: Solo Sanitario con Modo Stagione "Estate" (000d con "Inverno"),
        # visto il 16/12 sull'impianto di test: stessa coppia di 0001/0002.
        # 0008: Standby con "Estate"; 000c: Standby con "Estate/Inverno remoto"
        # (stesso giorno). I codici visti seguono uno schema: Automatico
        # 0001-0006, Standby 0007-000c, Solo Sanitario 000d-0012, e in ogni
        # gruppo inverno, estate, auto inverno, auto estate, remoto inverno,
        # remoto estate. Per lo schema 000c è l'estate remota (stagione dal
        # contatto). Codici non ancora visti: restano "Sconosciuto".
        _make_mapper({
            "0001": "Automatico",       "1": "Automatico",
            "0002": "Estate",           "2": "Estate",
            "0003": "Auto - Inverno",   "3": "Auto - Inverno",
            "0005": "Remoto - Inverno", "5": "Remoto - Inverno",
            "0006": "Remoto - Estate",  "6": "Remoto - Estate",
            "0007": "Standby",          "7": "Standby",
            "0008": "Standby - Estate", "8": "Standby - Estate",
            "000c": "Standby - Remoto - Estate", "c": "Standby - Remoto - Estate",
            "000d": "Solo Sanitario",   "d": "Solo Sanitario",
            "000e": "Solo Sanitario - Estate", "e": "Solo Sanitario - Estate",
        }, normalize=True),
    ),
    SimpleMetricSpec(
        "flame_status", "Flame status",
        _make_mapper(
            {"0": "Off", "1": "On", "false": "Off", "true": "On"},
            normalize=True,
        ),
    ),
    SimpleMetricSpec(
        "holiday_mode", "Modo vacanza",
        # Registro P02A012E: 0000=disattivo, 0001=attivo (issue #12)
        _make_mapper({
            "0000": "Off", "0": "Off",
            "0001": "On",  "1": "On",
        }, normalize=True),
    ),
    SimpleMetricSpec(
        "status_boiler", "Stato caldaia",
        _make_mapper(_STATUS_ON_OFF, normalize=True),
    ),
    SimpleMetricSpec(
        "status_pdc", "Stato PDC",
        # 0002 precede sempre di ~1 minuto lo 0001: è la fase di avvio della
        # pompa di calore (sequenza tipica 0002 → 0001 → 0000).
        _make_mapper({**_STATUS_ON_OFF, "0002": "Avvio", "2": "Avvio"}, normalize=True),
    ),
    # Stati on/off con codici non ancora osservati: stesso mapper di caldaia/PDC,
    # un codice diverso compare come "Sconosciuto (<raw>)".
    SimpleMetricSpec(
        "boost_status", "Stato attivazione BOOST sanitario",
        _make_mapper(_STATUS_ON_OFF, normalize=True),
    ),
    SimpleMetricSpec(
        "heating_request", "Stato richiesta riscaldamento (TA) - contatto 31/31",
        _make_mapper(_STATUS_ON_OFF, normalize=True),
    ),
    SimpleMetricSpec(
        "resistances_on", "Resistenze on",
        # Valore vuoto (None) anche con le resistenze al lavoro (#25): non
        # indica che sono spente, è un dato mancante → nessuno stato.
        _make_mapper({**_STATUS_ON_OFF, "none": None}, normalize=True),
    ),
    # Funzione in corso adesso (le metriche "per counter" alimentano i tempi
    # giornalieri): indicano la richiesta reale anche con il pannello Wi-Fi,
    # dove il contatto TA 31/31 è ponticellato e resta sempre On.
    SimpleMetricSpec(
        "heating_active", "Riscaldamento per counter",
        _make_mapper(_STATUS_ON_OFF, normalize=True),
    ),
    SimpleMetricSpec(
        "dhw_active", "Sanitario per counter",
        _make_mapper(_STATUS_ON_OFF, normalize=True),
    ),
    # Solare termico (#25): solo con il solare installato (DISABLED_BY_CONFIG)
    # e solo se l'entità è abilitata (READ_WHEN_ENABLED), per non superare
    # senza motivo le 50 metriche di una lettura multipla.
    SimpleMetricSpec("solar_collector_temp", "Temperatura collettore solare", _parse_float, log_emoji="☀️"),
    SimpleMetricSpec("solar_storage_temp", "Temperatura accumulo solare", _parse_float, log_emoji="☀️"),
    SimpleMetricSpec(
        "solar_pump", "Stato circolatore solare",
        _make_mapper(_STATUS_ON_OFF, normalize=True),
    ),
    # Valori calcolati dalla regolazione (#32): temperatura media usata dalla
    # curva climatica e mandate richieste. Letti solo se il sensore è
    # abilitato (READ_WHEN_ENABLED). Mandata richiesta = mandata massima del
    # riscaldamento → la curva climatica è al limite.
    SimpleMetricSpec("climate_avg_temp", "Temperatura media climatica", _parse_float),
    SimpleMetricSpec("pdc_flow_setpoint_calc", "Set point mandata PDC caldo (calcolato)", _parse_float),
    SimpleMetricSpec("heating_setpoint_calc", "Set point riscaldamento (calcolato)", _parse_float),
    # Collegamento del prodotto al cloud, calcolato dal cloud: 1 online,
    # 0 offline (-1 = irraggiungibile nella codifica Servitly). Cambia alla
    # disconnessione; l'alert "OFFLINE" arriva solo dopo un'ora.
    SimpleMetricSpec(
        "connection_status", "Connection Status",
        _make_mapper({"1": "Online", "0": "Offline", "-1": "Offline"}, normalize=True),
        log_emoji="📶",
    ),
    # Configurazione dell'impianto: accumulo sanitario ausiliario abilitato.
    # Il cloud manda il valore già tradotto ("Abilitato" / "Disabilitato").
    SimpleMetricSpec(
        "dhw_aux_storage_enabled", "Sanitario - Abilitazione accumulo ausiliario",
        _make_mapper({
            "abilitato": "Abilitato", "disabilitato": "Disabilitato", "none": None,
        }, normalize=True),
        configuration=True,
    ),
    # Termostato della zona 1 (#27): modalità della zona e Comfort temporaneo
    # (temperatura fissa fino a un'ora scelta). Codici dalle condizioni dei
    # comandi "Automatico/Risparmio/Comfort/Spento - Zona 1", uguali su
    # ibridi e LUNA. Il programma settimanale ha un parsing proprio
    # (schedule.py, api.fetch_heating_schedule).
    SimpleMetricSpec(
        "zone1_mode", "Modo zona 1",
        _make_mapper({
            "0000": "Spento",     "0": "Spento",
            "0001": "Automatico", "1": "Automatico",
            "0002": "Risparmio",  "2": "Risparmio",
            "0003": "Comfort",    "3": "Comfort",
        }, normalize=True),
    ),
    SimpleMetricSpec("zone1_comfort_setpoint", "Set-point comfort zona 1", _parse_float, log_emoji="🌡️"),
    # Fine del Comfort: senza Comfort attivo vale la mezzanotte successiva.
    SimpleMetricSpec("zone1_comfort_end", "Durata comfort zona 1", _parse_local_datetime),
    # Configurazione dell'impianto: fotovoltaico collegato all'ingresso dedicato
    # (contatti 38-39 sui CSI IN). Il cloud manda il valore già tradotto
    # ("Presente" / "Non presente"); lo stato del contatto non è pubblicato.
    SimpleMetricSpec(
        "pv_presence", "Presenza fotovoltaico",
        _make_mapper({
            "presente": "Presente", "non presente": "Non presente", "none": None,
        }, normalize=True),
        configuration=True,
    ),
    # Gradi di incremento legati al fotovoltaico (parametro 0-5 °C, passo 1).
    SimpleMetricSpec("pv_increment", "Incremento fotovoltaico", _parse_float, configuration=True),
    # Configurazione dell'impianto: zone del riscaldamento gestite dall'app.
    # Caldaie LUNA: 1 (numero). Ibridi CSI IN SPLIT E: "0000" anche con un
    # modulo di espansione zone, perché le zone le gestisce il pannello.
    SimpleMetricSpec("zone_count", "Numero zone", _parse_int, configuration=True),
    # Ciclo antilegionella e limiti collegati (#29): parametri da installatore,
    # solo lettura. Modo e tipo integrazione arrivano già tradotti dal cloud
    # (visti solo "Funzione disattivata", "Attiva con T Ext", "Non abilitata"):
    # passthrough, così un valore nuovo resta visibile com'è.
    SimpleMetricSpec(
        "legionella_mode", "Sanitario - Modo antilegionella", _parse_passthrough,
        configuration=True,
    ),
    SimpleMetricSpec(
        "legionella_setpoint", "Sanitario - Setpoint antilegionella resistenza", _parse_float,
        configuration=True,
    ),
    SimpleMetricSpec(  # minuti
        "legionella_duration", "Sanitario - Durata antilegionella", _parse_float,
        configuration=True,
    ),
    SimpleMetricSpec(  # ore
        "legionella_max_time", "Sanitario - Tempo massimo antilegionella", _parse_float,
        configuration=True,
    ),
    SimpleMetricSpec(
        "dhw_heater_integration", "Resistenze in sanitario - Tipo integrazione", _parse_passthrough,
        configuration=True,
    ),
    SimpleMetricSpec(
        "dhw_heater_ext_temp", "Resistenze in sanitario - Temperatura esterna", _parse_float,
        configuration=True,
    ),
    SimpleMetricSpec(
        "pdc_max_temp", "Pompa di calore - Massima temperatura PDC", _parse_float,
        configuration=True,
    ),
    # Tipo di impianto solare (parametro 0-6): 0 = nessun solare termico. Il
    # significato degli altri valori non è noto (visto 1 con il solare).
    SimpleMetricSpec("solar_type", "Solare - Tipo Impianto", _parse_float, configuration=True),
    *(SimpleMetricSpec(attr, name, _parse_float, log_emoji="⏱️") for attr, name in DAILY_MODE_TIME_METRICS),

    # --- Passthrough: il sensore HA decide come interpretare il raw ---------
    SimpleMetricSpec("system_operation_icon", "Icona funzionamento sistema", _parse_passthrough),
    # Data/ora fine vacanza (registri P02A012F+P02A0130): epoch in millisecondi
    # (es. 1784494020000 → 2026-07-19 20:47 UTC), convertita in datetime per
    # il sensore timestamp (issue #12)
    SimpleMetricSpec("holiday_mode_end", "Data/Ora fine modo vacanza", _parse_epoch_ms),
)


# Attributo → (attributo di configurazione, valore): le entità che leggono il
# primo non vengono create se l'impianto ha quella parte disattivata nella
# configurazione, anche se il modello ne ha la metrica (vedi api.provides), e
# le metriche del ciclo che servono solo a loro non vengono lette (api.reads).
# Con la configurazione non ancora letta l'entità si crea come prima.
DISABLED_BY_CONFIG: dict[str, tuple[str, Any]] = {
    # Senza accumulo ausiliario la sonda manda solo "---".
    "dhw_aux_storage_temp": ("dhw_aux_storage_enabled", "Disabilitato"),
    # Senza fotovoltaico l'incremento non ha effetto.
    "pv_increment": ("pv_presence", "Non presente"),
    # Zona 1 (#27): solo con zone gestite dall'app. Sugli ibridi la zona la
    # gestisce il pannello e il programma di fabbrica non regola niente.
    "zone1_mode": ("zone_count", 0),
    "zone1_comfort_setpoint": ("zone_count", 0),
    "zone1_comfort_end": ("zone_count", 0),
    "zone1_schedule_temp": ("zone_count", 0),
    # Senza solare termico le sonde mandano "---" e il circolatore resta Off.
    "solar_collector_temp": ("solar_type", 0),
    "solar_storage_temp": ("solar_type", 0),
    "solar_pump": ("solar_type", 0),
}


# Attributo → unique_id del sensore: metriche del ciclo lette solo se quel
# sensore è abilitato nel registro delle entità (disabilitati di default).
# Il coordinator controlla il registro a ogni ciclo (vedi api.enabled_optional).
READ_WHEN_ENABLED: dict[str, str] = {
    "solar_collector_temp": "baxi_solar_collector_temperature",
    "solar_storage_temp": "baxi_solar_storage_temperature",
    "solar_pump": "baxi_solar_pump",
    "climate_avg_temp": "baxi_climate_average_temperature",
    "pdc_flow_setpoint_calc": "baxi_pdc_flow_setpoint_calculated",
    "heating_setpoint_calc": "baxi_heating_setpoint_calculated",
}


# ---------------------------------------------------------------------------
# Sensori energia — letti da fetch_energy_metrics ed esposti come entità HA
# in sensor.BaxiEnergySensor (entity_description-based).
# ---------------------------------------------------------------------------

@dataclass(frozen=True, kw_only=True)
class BaxiEnergySensorEntityDescription(SensorEntityDescription):
    """SensorEntityDescription + metric_name esatto per Servitly."""
    metric_name: str


ENERGY_SENSOR_TYPES: tuple[BaxiEnergySensorEntityDescription, ...] = (
    BaxiEnergySensorEntityDescription(
        key="energia_totale_pdc",
        translation_key="energia_totale_pdc",
        metric_name="Energia totale pdc",
        entity_registry_enabled_default=False,
        native_unit_of_measurement=UnitOfEnergy.KILO_WATT_HOUR,
        device_class=SensorDeviceClass.ENERGY,
        state_class=SensorStateClass.TOTAL_INCREASING,
    ),
    BaxiEnergySensorEntityDescription(
        key="energia_totale_caldaia",
        translation_key="energia_totale_caldaia",
        metric_name="Energia totale caldaia",
        entity_registry_enabled_default=False,
        native_unit_of_measurement=UnitOfEnergy.KILO_WATT_HOUR,
        device_class=SensorDeviceClass.ENERGY,
        state_class=SensorStateClass.TOTAL_INCREASING,
    ),
    BaxiEnergySensorEntityDescription(
        key="energia_totale_resistenze",
        translation_key="energia_totale_resistenze",
        metric_name="Energia totale delle resistenze",
        entity_registry_enabled_default=False,
        native_unit_of_measurement=UnitOfEnergy.KILO_WATT_HOUR,
        device_class=SensorDeviceClass.ENERGY,
        state_class=SensorStateClass.TOTAL_INCREASING,
    ),
    BaxiEnergySensorEntityDescription(
        key="energia_totale_globale",
        translation_key="energia_totale_globale",
        metric_name="Energia totale globale",
        entity_registry_enabled_default=False,
        native_unit_of_measurement=UnitOfEnergy.KILO_WATT_HOUR,
        device_class=SensorDeviceClass.ENERGY,
        state_class=SensorStateClass.TOTAL_INCREASING,
    ),
    BaxiEnergySensorEntityDescription(
        key="energia_totale_globale_day",
        translation_key="energia_totale_globale_day",
        metric_name="Energia totale globale per day",
        entity_registry_enabled_default=False,
        native_unit_of_measurement=UnitOfEnergy.KILO_WATT_HOUR,
        device_class=SensorDeviceClass.ENERGY,
        state_class=SensorStateClass.TOTAL_INCREASING,
    ),
    BaxiEnergySensorEntityDescription(
        key="energia_parziale_caldaia",
        translation_key="energia_parziale_caldaia",
        metric_name="Energia parziale caldaia",
        entity_registry_enabled_default=False,
        native_unit_of_measurement=UnitOfEnergy.KILO_WATT_HOUR,
        device_class=SensorDeviceClass.ENERGY,
        state_class=SensorStateClass.TOTAL_INCREASING,
    ),
    BaxiEnergySensorEntityDescription(
        key="energia_parziale_pdc",
        translation_key="energia_parziale_pdc",
        metric_name="Energia parziale pdc",
        entity_registry_enabled_default=False,
        native_unit_of_measurement=UnitOfEnergy.KILO_WATT_HOUR,
        device_class=SensorDeviceClass.ENERGY,
        state_class=SensorStateClass.TOTAL_INCREASING,
    ),
    BaxiEnergySensorEntityDescription(
        key="energia_parziale_resistenze",
        translation_key="energia_parziale_resistenze",
        metric_name="Energia parziale delle resistenze",
        entity_registry_enabled_default=False,
        native_unit_of_measurement=UnitOfEnergy.KILO_WATT_HOUR,
        device_class=SensorDeviceClass.ENERGY,
        state_class=SensorStateClass.TOTAL_INCREASING,
    ),
)
