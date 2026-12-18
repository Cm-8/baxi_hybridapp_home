"""
Scritture verso il device: nomi di comandi e parametri, definizioni verificate.

Gli ID di comandi e parametri cambiano da una definizione di modello
(thingDefinition) all'altra, i nomi no: sono uguali sugli ibridi CSI IN SPLIT
E e H, mentre sulle LUNA i parametri hanno nomi camelCase (i comandi si
chiamano allo stesso modo). Ogni scrittura si cerca quindi per nome nel
catalogo del modello, e si scrive solo sulle definizioni viste su una
diagnostica (VERIFIED_DEFINITIONS): su un modello nuovo l'utente riceve un
errore chiaro invece di un rifiuto del cloud.

custom_components/baxi_hybridapp_home/writes.py
"""

from __future__ import annotations

from dataclasses import dataclass

from .const import (
    COMMAND_ID_BOOST_SANITARIO,
    COMMAND_ID_MODE_AUTOMATICO,
    COMMAND_ID_MODE_SOLO_SANITARIO,
    COMMAND_ID_MODE_STANDBY,
    COMMAND_ID_SEASON_AUTOMATICO,
    COMMAND_ID_SEASON_ESTATE,
    COMMAND_ID_SEASON_INVERNO,
    COMMAND_ID_SEASON_REMOTO,
    PARAM_ID_BOOST_MAX_DURATION,
    PARAM_ID_HOLIDAY_MODE_END,
    PARAM_ID_SETPOINT_COMFORT,
    PARAM_ID_SETPOINT_ECO,
    PARAM_ID_SETPOINT_RAFFRESCAMENTO,
)

COMMAND = "command"
PARAMETER = "parameter"


@dataclass(frozen=True)
class WriteTarget:
    """Una scrittura: comando o parametro, cercato per nome nel catalogo.

    `names`: nomi possibili, uno per convenzione (ibridi, LUNA).
    `value_type`: tipo atteso del parametro nel catalogo (FLOAT, DATE): se non
    coincide la scrittura non è supportata, per non scrivere su un parametro
    omonimo con un altro significato.
    `fallback_id`: ID sul CSI IN SPLIT E (FALLBACK_DEFINITION), usato solo su
    quella definizione se il catalogo non si legge.
    """

    kind: str
    names: tuple[str, ...]
    value_type: str | None = None
    fallback_id: str | None = None


WRITE_TARGETS: dict[str, WriteTarget] = {
    "setpoint_comfort": WriteTarget(
        PARAMETER, ("Set-point sanitario comfort", "setpointSanitarioComfort"),
        "FLOAT", PARAM_ID_SETPOINT_COMFORT,
    ),
    "setpoint_eco": WriteTarget(
        PARAMETER, ("Set-point sanitario eco", "setpointSanitarioEco"),
        "FLOAT", PARAM_ID_SETPOINT_ECO,
    ),
    "setpoint_cooling": WriteTarget(
        PARAMETER, ("Set-point raffrescamento",),
        "FLOAT", PARAM_ID_SETPOINT_RAFFRESCAMENTO,
    ),
    "holiday_end": WriteTarget(
        PARAMETER, ("Data/Ora fine modo vacanza", "dataOraFineModoVacanza"),
        "DATE", PARAM_ID_HOLIDAY_MODE_END,
    ),
    "boost_duration": WriteTarget(
        PARAMETER, ("Sanitario - Tempo max boost", "durataBoost"),
        "FLOAT", PARAM_ID_BOOST_MAX_DURATION,
    ),
    "boost": WriteTarget(COMMAND, ("Boost sanitario",), fallback_id=COMMAND_ID_BOOST_SANITARIO),
    "mode_automatico": WriteTarget(COMMAND, ("Automatico",), fallback_id=COMMAND_ID_MODE_AUTOMATICO),
    "mode_solo_sanitario": WriteTarget(COMMAND, ("Solo sanitario",), fallback_id=COMMAND_ID_MODE_SOLO_SANITARIO),
    "mode_standby": WriteTarget(COMMAND, ("Standby",), fallback_id=COMMAND_ID_MODE_STANDBY),
    "season_estate": WriteTarget(COMMAND, ("Estate",), fallback_id=COMMAND_ID_SEASON_ESTATE),
    "season_inverno": WriteTarget(COMMAND, ("Inverno",), fallback_id=COMMAND_ID_SEASON_INVERNO),
    "season_automatico": WriteTarget(
        COMMAND, ("Estate/Inverno automatico",), fallback_id=COMMAND_ID_SEASON_AUTOMATICO,
    ),
    "season_remoto": WriteTarget(
        COMMAND, ("Estate/Inverno remoto",), fallback_id=COMMAND_ID_SEASON_REMOTO,
    ),
    # Zona 1 (termostato): comandi con gli stessi nomi su ibridi e LUNA,
    # parametri camelCase sulle LUNA. Nessun ID di ripiego: il termostato
    # esiste solo con zone gestite dall'app (finora le LUNA).
    "zone1_automatico": WriteTarget(COMMAND, ("Automatico - Zona 1",)),
    "zone1_risparmio": WriteTarget(COMMAND, ("Risparmio - Zona 1",)),
    "zone1_comfort": WriteTarget(COMMAND, ("Comfort - Zona 1",)),
    "zone1_spento": WriteTarget(COMMAND, ("Spento - Zona 1",)),
    "zone1_setpoint": WriteTarget(
        PARAMETER, ("Set-point comfort zona 1", "setPointComfortZona1"), "FLOAT",
    ),
    "zone1_comfort_end": WriteTarget(
        PARAMETER, ("Durata comfort zona 1", "durataComfortZona1"), "DATE",
    ),
}

# Modo zona 1 (stringhe di "Modo zona 1" in metrics.py) → comando.
ZONE1_MODE_WRITES: dict[str, str] = {
    "Automatico": "zone1_automatico",
    "Risparmio": "zone1_risparmio",
    "Comfort": "zone1_comfort",
    "Spento": "zone1_spento",
}

# Definizioni di modello (thingDefinition id → nome) viste su una diagnostica,
# con i nomi di WRITE_TARGETS nel catalogo: le scritture partono solo su queste.
# Per aggiungerne una: diagnostica dell'utente, controllo dei nomi, una riga qui.
VERIFIED_DEFINITIONS: dict[str, str] = {
    "5a8ed92f9c270d000924fed8": "CSI IN SPLIT E",    # impianto di test; IDU CSI Alya E (#25)
    "5a8ed7d3a0526200097cadba": "CSI IN SPLIT H",    # MOD.IDR.CSI IN HPS H (#25)
    "5d9b105e22c14c00076db8ff": "LUNA IN PLUS AIR",  # LUNA IN PLUS / LUNA AIR (#27, #31)
}

# Definizione a cui appartengono gli ID di const.py (WriteTarget.fallback_id).
FALLBACK_DEFINITION = "5a8ed92f9c270d000924fed8"


def catalog_by_name(entries) -> dict[str, dict]:
    """Catalogo comandi o parametri (lista dal cloud) indicizzato per nome."""
    if not isinstance(entries, list):
        return {}
    return {
        e["name"]: e
        for e in entries
        if isinstance(e, dict) and e.get("name") and e.get("id")
    }


def find_target(target: WriteTarget, commands: dict, parameters: dict) -> dict | None:
    """Voce del catalogo per la scrittura, o None se il modello non la ha.

    Per i parametri il tipo deve essere quello atteso.
    """
    catalog = commands if target.kind == COMMAND else parameters
    for name in target.names:
        entry = catalog.get(name)
        if entry is None:
            continue
        if target.value_type and entry.get("type") != target.value_type:
            continue
        return entry
    return None


def value_range(entry: dict) -> tuple[float, float] | None:
    """Intervallo (min, max) del parametro nel catalogo, se numerico."""
    try:
        return float(entry["minValue"]), float(entry["maxValue"])
    except (KeyError, TypeError, ValueError):
        return None
