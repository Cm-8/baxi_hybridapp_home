"""Fixture condivise: client API con un cloud Servitly simulato (nessuna rete)."""

from urllib.parse import parse_qs, urlparse

import pytest

from custom_components.baxi_hybridapp_home.api import METRIC_OF_ATTR, BaxiHybridAppAPI
from custom_components.baxi_hybridapp_home.metrics import READ_WHEN_ENABLED
from custom_components.baxi_hybridapp_home.writes import (
    COMMAND, FALLBACK_DEFINITION, WRITE_TARGETS, catalog_by_name,
)

# Metriche lette solo con il sensore abilitato (di default no): solare, valori calcolati.
OPTIONAL_METRICS = tuple(METRIC_OF_ATTR[attr] for attr in READ_WHEN_ENABLED)


def values_response(value, timestamp=1_700_000_000_000):
    """Risposta di /data/values con un solo campione, nel formato Servitly."""
    return {
        "data": [
            {
                "timestamp": timestamp,
                "values": [{"name": "X", "value": value, "path": "measures", "filled": False}],
            }
        ]
    }


# Range dei parametri nel catalogo del CSI IN SPLIT E.
SPLIT_E_RANGES = {
    "setpoint_comfort": (30, 52), "setpoint_eco": (30, 52),
    "setpoint_cooling": (7, 30), "boost_duration": (10, 120),
}


def split_e_catalog() -> tuple[list, list]:
    """Cataloghi comandi e parametri del CSI IN SPLIT E (gli ID di const.py), come dal cloud.

    Senza le scritture della zona 1, che non hanno un ID di ripiego (il
    termostato non esiste sugli ibridi).
    """
    commands, parameters = [], []
    for key, target in WRITE_TARGETS.items():
        if not target.fallback_id:
            continue
        entry = {"id": target.fallback_id, "name": target.names[0]}
        if target.kind == COMMAND:
            commands.append(entry)
            continue
        entry["type"] = target.value_type
        if key in SPLIT_E_RANGES:
            low, high = SPLIT_E_RANGES[key]
            entry["minValue"], entry["maxValue"] = str(float(low)), str(float(high))
        parameters.append(entry)
    return commands, parameters


def writable(client, definition=FALLBACK_DEFINITION, catalog=None):
    """Impianto con la definizione del modello e il catalogo delle scritture già letto."""
    client.thingDefinitionId = definition
    client.thingDefinitionName = "CSI IN SPLIT E" if definition == FALLBACK_DEFINITION else "Modello"
    commands, parameters = catalog or split_e_catalog()
    client._write_catalog = (catalog_by_name(commands), catalog_by_name(parameters))
    return client


@pytest.fixture
def api():
    """Client già 'collegato' a un impianto: thingId valorizzato, nessun login."""
    client = BaxiHybridAppAPI("user@example.com", "secret")
    client.thingId = "thing-test"
    return client


class FakeCloud(dict):
    """Risposte di /data/values per metricName, più la lettura multipla /data/lastValues.

    - cloud[metricName] = values_response(...): risposta di /data/values; una
      metrica senza risposta restituisce None (= richiesta fallita).
    - cloud.last_values: None = /data/lastValues fallisce (default, come prima
      della lettura multipla); un dict {metricName: (value, ts)} = metriche
      presenti nella risposta multipla.
    - cloud.catalog: catalogo metriche del modello (lista di {"name": ...});
      None = la richiesta del catalogo fallisce (default).
    - cloud.active_alerts / cloud.historical_alerts: risposte di /alerts e
      /historicalAlerts; None = la richiesta fallisce (default).
    - cloud.commands / cloud.parameters: cataloghi comandi e parametri del
      modello (liste); None = la richiesta fallisce (default).
    - cloud.calls: elenco delle richieste fatte, come ("values", nome),
      ("lastValues", [nomi]), ("catalog", None) o ("alerts", None).
    """

    def __init__(self):
        super().__init__()
        self.last_values = None
        self.catalog = None
        self.commands = None
        self.parameters = None
        self.active_alerts = None
        self.historical_alerts = None
        self.calls = []

    def get_json(self, url):
        parsed = urlparse(url)
        if parsed.path.endswith("/metrics"):
            self.calls.append(("catalog", None))
            return self.catalog
        if parsed.path.endswith("/commands"):
            self.calls.append(("commands", None))
            return self.commands
        if parsed.path.endswith("/configurationParameters"):
            self.calls.append(("parameters", None))
            return self.parameters
        if parsed.path.endswith("/alerts"):
            self.calls.append(("alerts", None))
            return self.active_alerts
        if parsed.path.endswith("/historicalAlerts"):
            self.calls.append(("historicalAlerts", None))
            return self.historical_alerts
        names = parse_qs(parsed.query).get("metricName", [])
        if parsed.path.endswith("/data/lastValues"):
            self.calls.append(("lastValues", names))
            if self.last_values is None:
                return None
            return {"data": [
                {"metric": n, "ts": self.last_values[n][1], "value": self.last_values[n][0]}
                for n in names if n in self.last_values
            ]}
        name = names[0] if names else None
        self.calls.append(("values", name))
        return self.get(name)


@pytest.fixture
def cloud(api, monkeypatch):
    """Sostituisce lo strato HTTP con un cloud simulato (vedi FakeCloud).

    Viene sostituito _http_get_json e non _make_request, così il conteggio
    degli esiti delle richieste resta vero.
    """
    fake = FakeCloud()
    monkeypatch.setattr(api, "_http_get_json", fake.get_json)
    return fake
