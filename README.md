# Baxi HybridApp Home

**Unofficial integration for Baxi HybridApp in Home Assistant**

[![hacs_badge](https://img.shields.io/badge/HACS-Custom-orange.svg?style=for-the-badge)](https://hacs.xyz/)
[![GitHub Release](https://img.shields.io/github/v/release/Cm-8/baxi_hybridapp_home.svg?style=for-the-badge&color=blue)](https://github.com/Cm-8/baxi_hybridapp_home/releases)
[![Integration Usage](https://img.shields.io/badge/dynamic/json?color=41BDF5&style=for-the-badge&logo=home-assistant&label=usage&suffix=%20installs&cacheSeconds=15600&url=https://analytics.home-assistant.io/custom_integrations.json&query=$['baxi_hybridapp_home'].total)](https://analytics.home-assistant.io/)
[![CI](https://img.shields.io/github/actions/workflow/status/Cm-8/baxi_hybridapp_home/validate.yaml?branch=main&style=for-the-badge&label=CI)](https://github.com/Cm-8/baxi_hybridapp_home/actions/workflows/validate.yaml)
[![Home Assistant](https://img.shields.io/badge/dynamic/json?url=https://raw.githubusercontent.com/Cm-8/baxi_hybridapp_home/main/hacs.json&query=$.homeassistant&label=Home%20Assistant&prefix=%E2%89%A5&style=for-the-badge&logo=home-assistant)](https://www.home-assistant.io/)
[![License](https://img.shields.io/github/license/Cm-8/baxi_hybridapp_home?style=for-the-badge)](LICENSE)

> **Disclaimer:** This is an unofficial integration and is not affiliated with or endorsed by Baxi in any way.

Custom integration for Home Assistant to monitor data from your Baxi system through the **HybridApp** cloud API.


## References

<img src="https://raw.githubusercontent.com/Cm-8/baxi_hybridapp_home/main/assets/pannello-di-controllo-wi-fi-da-esterno.png" alt="Pannello Controllo Wifi Esterno" width="250" height="auto" align="right">

This extension is only compatible with devices:
- [CSI IN Alya / Auriga H WI-FI (Baxi website)](https://www.baxi.it/prodotti/pompe-di-calore/sistemi-ad-incasso-in-pompa-di-calore-con-integrazione-solo-elettrica/csi-in-auriga-e-wi-fi)
- [Baxi HybridApp (Baxi website)](https://www.baxi.it/news/baxi-hybrid-app)
- [Cronotermostato modulante - Kit pannello di controllo wi fi da esterno (Baxi website)](https://www.youtube.com/redirect?event=video_description&redir_token=QUFFLUhqa2tDRmdtdDdKWFViSkpSbkViWmtqUldxX2o3UXxBQ3Jtc0tsZ0VnT0hxN2ZhUEk0MkVMU1ZvOE5fMVhDZEZnalkwNFhCRHBYU2lFQ2ljZnRFQ3JtdmFjcnRfZWtNYXNQVC1FOEx3SEwyd00zRUVGVzlTMDU2Ym1KR29SdjNvMWxsTlIzNlB6eU9ZcFNPbEZ4MHQzTQ&q=https%3A%2F%2Fwww.baxi.it%2Fprodotti%2Fdigital%2Fkit-pannello-di-controllo-wi-fi-da-esterno&v=RW-ZO0UKzrE)
- [Pannello di controllo WI-FI - (Youtube video)](https://www.youtube.com/watch?v=RW-ZO0UKzrE)

Systems confirmed with this integration (all of them use the **CSI IN SPLIT E** model in the Baxi cloud, so they share the same readings and controls):

| Model reported by the Baxi cloud | System | Confirmed by |
|---|---|---|
| MOD.IDR.CSI IN HPS E Wi-Fi | heat pump, external Wi-Fi control panel | [@Cm-8](https://github.com/Cm-8) (maintainer) |
| MOD.IDRAUL.CSI IN SPLIT E WiFi | heat pump, 3 zones, summer/winter set by a hardwired remote control | [@jacoporunchi](https://github.com/jacoporunchi) ([#23](https://github.com/Cm-8/baxi_hybridapp_home/issues/23)) |
| IDU CSI Alya E 4-6 | heat pump with cooling | [@riccardorossi92](https://github.com/riccardorossi92) ([#25](https://github.com/Cm-8/baxi_hybridapp_home/issues/25)) |

Other systems supported by the Baxi HybridApp, **not yet tested** with this integration:
- Artemis systems
- Luna OpenTherm built-in systems

Readings may partly work. Controls (DHW setpoints, system and season mode, boost, cooling setpoint, holiday mode, zone 1 thermostat) are sent only on the Baxi cloud models whose commands have been checked on a diagnostic: **CSI IN SPLIT E**, **CSI IN SPLIT H** and **LUNA IN PLUS AIR** (on the last two they still need a field test). On other models a control shows an error asking for the diagnostics, and nothing is sent to the boiler. The model name is in the diagnostics, under `device` → `thing_definition_name`. **Help us support more systems:** download the diagnostics and attach it to [the diagnostics collection issue](https://github.com/Cm-8/baxi_hybridapp_home/issues/25) — especially hybrid systems with a gas boiler, solar thermal, multi-zone, Artemis and Luna OpenTherm systems.


---

## Features

### 🌡️ Temperature Sensors
- **External Temperature** — ambient outdoor temperature
- **Internal Temperature** — indoor room temperature (if available)
- **Boiler Flow Temperature** — heating circuit flow temperature
- **DHW Storage Temperature** — domestic hot water storage temperature
- **DHW Auxiliary Storage Temperature** — auxiliary tank temperature (created only when the auxiliary storage is enabled in the system configuration, see **Accumulo Ausiliario**)
- **PDC Exit Temperature** — heat pump outlet temperature
- **PDC Return Temperature** — heat pump return temperature
- **Sanitary Setpoint Instantaneous** — current target DHW temperature
- **Sanitary Setpoint Comfort** — comfort mode setpoint
- **Sanitary Setpoint Eco** — eco mode setpoint
- **Cooling Setpoint** — cooling flow setpoint (7–30 °C, disabled by default)

### 💧 Pressure Sensor
- **Water Pressure** — hydraulic circuit pressure (bar)

### ⚡ Power and Flow Sensors
- **Boiler Instantaneous Power** — current boiler power output (disabled by default: some systems do not publish it and it stays at 0 %)
- **PDC Instantaneous Power** — current heat pump power output (disabled by default, same reason)
- **Portata PDC** — heat pump flow rate (L/h)

### 🧭 Mode / Status Sensors
- **System Mode** — current operating mode (Automatico, Standby, Solo Sanitario)
- **System Operation Mode** — firmware-level operating mode (Automatico, Estate, Standby, Standby - Estate, Solo Sanitario, Solo Sanitario - Estate). With the season set manually, "Automatico" is shown in winter and "Estate" in summer; in standby "Standby" and "Standby - Estate"; in DHW-only mode "Solo Sanitario" and "Solo Sanitario - Estate"; "Auto - Inverno" when Season Mode is Estate/Inverno automatico (the season follows the averaged outdoor temperature; the summer code has not been observed yet); "Remoto - Inverno" / "Remoto - Estate" when it is Estate/Inverno remoto (the season follows a contact external to the system), and "Standby - Remoto - Estate" in standby
- **Season Mode** — current seasonal configuration (Estate, Inverno, Estate/Inverno automatico, Estate/Inverno remoto)
- **Sanitary On** — whether sanitary mode is active (On / Off)
- **Scheduler Status** — DHW scheduler state (active, off, or error)
- **Flame Status** — whether the boiler flame is currently active (On / Off)
- **Boiler Status** — boiler state (On / Off)
- **PDC Status** — heat pump state (On / Avvio / Off; "Avvio" is the short start-up phase)
- **Holiday Mode** — whether holiday mode is active (On / Off)
- **Holiday Mode End** — end date/time of the active holiday period (unknown while holiday mode is off)
- **System Operation Icon** — icon code from the Baxi cloud status (disabled by default)
- **Riscaldamento in corso** — heating is running right now (On / Off)
- **Sanitario in corso** — domestic hot water is being produced right now (On / Off)
- **Resistenze** — electric heaters state (On / Off, disabled by default: on several systems the cloud sends no value, even while the heaters are running)
- **Richiesta Riscaldamento (TA)** — state of the room thermostat contact 31/31 (On / Off, disabled by default). With the external Wi-Fi control panel this contact is usually bridged and always reads On: use **Riscaldamento in corso** instead.
- **Segnale WiFi** — WiFi signal of the system gateway (dBm, diagnostic)
- **Accumulo Ausiliario** — whether the auxiliary DHW storage is enabled in the system configuration (Abilitato / Disabilitato, diagnostic). When it is Disabilitato the auxiliary storage temperature is not created, and it is removed if an earlier version created it; after a configuration change, reload the integration
- **Fotovoltaico** — whether a photovoltaic system is connected in the system configuration (Presente / Non presente, diagnostic). The cloud publishes only the configuration, not when the photovoltaic contact is active
- **Incremento Fotovoltaico** — degrees of increment linked to the photovoltaic input (°C, diagnostic). Created only when **Fotovoltaico** is Presente; after a configuration change, reload the integration
- **Antilegionella** — anti-legionella cycle mode as set by the installer (for example *Funzione disattivata*, diagnostic). The cycle is disabled from the factory on the systems seen so far
- Anti-legionella cycle and related limits (diagnostic, disabled by default): **Setpoint Antilegionella** (°C), **Durata Antilegionella** (min), **Tempo Massimo Antilegionella** (hours allowed to bring the storage to the setpoint and hold it for the set duration; past it the boiler reports error E127), **Integrazione Resistenze** (when the electric heaters help with domestic hot water, for example *Attiva con T Ext*), **Temp. Esterna Resistenze** (outdoor temperature threshold for the heaters with *Attiva con T Ext*, °C), **Temp. Massima PDC** (maximum water temperature of the heat pump, °C). Useful to check whether the cycle can reach its setpoint. Read-only: these are installer parameters

The configuration values (**Accumulo Ausiliario**, **Fotovoltaico**, **Incremento Fotovoltaico**, the anti-legionella values, the solar thermal system type and **Durata Boost Sanitario**) change rarely: they are read at startup and then once an hour, not at every update. After a change of **Durata Boost Sanitario** from Home Assistant the value is read again with the next update.

### ☀️ Solar Thermal
Created only on systems with a solar thermal circuit (solar system type other than 0 in the system configuration) and **disabled by default**:
- **Temp. Collettore Solare** — solar collector temperature (°C)
- **Temp. Accumulo Solare** — solar storage tank temperature (°C)
- **Circolatore Solare** — solar circuit pump (On / Off)

Their values are read only while the sensors are enabled, so the regular update keeps to a single request to the Baxi cloud when you do not use them. Enabling or disabling one takes effect from the next update.

### 📈 Calculated Values
Values computed by the system control, diagnostic and **disabled by default** (read only while enabled, like the solar thermal sensors):
- **Temp. Media Climatica** — average temperature used by the climate curve (°C)
- **Setpoint Mandata PDC (calcolato)** — heat pump flow temperature requested for heating (°C)
- **Setpoint Riscaldamento (calcolato)** — heating flow temperature requested by the climate curve (°C). When it equals the maximum heating temperature set by the installer, the curve is at its limit

### 🌡️ Zone 1 Thermostat (pre-release)
For systems where the zone 1 weekly schedule drives the heating, such as the LUNA IN PLUS boilers ([#27](https://github.com/Cm-8/baxi_hybridapp_home/issues/27)). These entities are created only when the system reports at least one zone managed by the app (configuration value "Numero zone"): on the hybrid systems seen so far it is 0, the schedule keeps its factory values and the heating follows the Wi-Fi control panel, so the zone entities are not created and their values are not read. Only zone 1 is handled.

- **Termostato Zona 1** — climate entity: room temperature; mode (Automatico = auto, Comfort and Risparmio = heat, Spento = off) with a preset (comfort, eco for Risparmio, none); requested temperature (the current slot of the schedule in Automatico, the zone setpoint in Comfort and Risparmio; empty while a Comfort or Risparmio set from Home Assistant without a temperature waits for the boiler to confirm it); action (heating or idle, from the heating running signal where the system has it). On gas boilers (models that publish the flame status) the action comes from the flame: lit without a hot water draw = heating, and the flame status is shown in the `fiamma` attribute. Controls (being tested on the field):
  - **auto** → Automatico, **off** → Spento, preset **eco** → Risparmio, preset **none** → Automatico;
  - **heat** or preset **comfort** → Comfort until the next change of the schedule, at the current Comfort temperature;
  - **changing the temperature** → Comfort at that temperature until the next change of the schedule, then the boiler goes back to Automatico and follows the schedule again; if a Comfort is already active only its temperature changes. Not possible with the zone off. Without a known next change the Comfort lasts until midnight.
- **Programma Riscaldamento Zona 1** — temperature of the current schedule slot, with the next change, the temperature outside the slots and today's slots as attributes.
- **Fine Comfort Zona 1** — end time of the active Comfort; unknown when no Comfort is active.

### ⏱️ Daily Time per Mode
Time spent today in each mode: heat pump, boiler, heating, cooling, DHW, solar thermal and standby. The value grows during the day and restarts from zero at midnight; it is shown in minutes and recorded in long-term statistics. All are **disabled by default**.

### ⚡ Energy Sensors
All energy sensors are disabled by default and use `TOTAL_INCREASING` state class (compatible with the HA Energy dashboard).

- **Energia totale PDC** — total heat pump energy consumption (kWh)
- **Energia totale caldaia** — total boiler energy consumption (kWh)
- **Energia totale resistenze** — total electric resistance energy (kWh)
- **Energia totale globale** — total system energy (kWh)
- **Energia totale globale per day** — daily total system energy (kWh)
- **Energia parziale caldaia** — partial boiler energy (kWh)
- **Energia parziale PDC** — partial heat pump energy (kWh)
- **Energia parziale resistenze** — partial electric resistance energy (kWh)

### 🔔 Alert Monitoring
The integration polls the Baxi cloud for open and resolved FAILURE and WARNING alerts and for the device connection, and exposes them as diagnostic entities.

- **Connessione** — binary sensor (Connected / Disconnected); whether your system is connected to the Baxi cloud. It changes at the first update after the cloud marks the device offline, while the "OFFLINE" alert only comes after one hour. While the system is offline the cloud keeps returning the last values it received, so the other sensors stay frozen: use this sensor to know whether they are current. The `metric_timestamp_utc` attribute is the time of the last change.
- **Failure** — binary sensor (Problem / OK); active while a FAILURE alert is open
- **Warning** — binary sensor (Problem / OK); active while a WARNING alert is open, e.g. the system offline for at least one hour (disabled by default)
- **Failure ultime 24h** — count of FAILURE alerts in the last 24 hours
- **Failure ultimi 7g** — count of FAILURE alerts in the last 7 days

Each new alert fires a `baxi_hybridapp_alert` event on the Home Assistant event bus as soon as it opens (or when it is resolved, if it opened and closed between two updates), which can be used as a trigger for automations. The event payload includes `severity`, `code`, `description`, `title`, `start_ts`, and `end_ts` (empty or 0 while the alert is open).

A ready-made **blueprint** for push notifications is included — see [blueprints/automation/baxi_hybridapp_home/notifica_avvisi.yaml](blueprints/automation/baxi_hybridapp_home/notifica_avvisi.yaml).

[![Import Blueprint](https://my.home-assistant.io/badges/blueprint_import.svg)](https://my.home-assistant.io/redirect/blueprint_import/?blueprint_url=https%3A%2F%2Fraw.githubusercontent.com%2FCm-8%2Fbaxi_hybridapp_home%2Fmain%2Fblueprints%2Fautomation%2Fbaxi_hybridapp_home%2Fnotifica_avvisi.yaml)

### 🎛️ Operating Mode Control
- **Modo Impianto** — select entity to switch between **Automatico**, **Solo Sanitario** and **Standby**; sends the command to the Baxi cloud instantly and refreshes the state
- **Modo Stagione** — select entity to switch the season mode between **Estate**, **Inverno**, **Estate/Inverno automatico** and **Estate/Inverno remoto**

After a change from Home Assistant (these selects, setpoints, holiday mode, boost duration, zone 1 thermostat) the new value stays on screen until the Baxi cloud reports it, for up to 4 minutes: some changes take a while to reach the cloud (turning off holiday mode about two and a half minutes). If the cloud still reports the old value after 4 minutes, the integration shows it again and logs a warning: the boiler did not apply the change.

### 🛁 Water Heater Entities
- **Sanitario Comfort** — adjustable DHW comfort temperature setpoint (30–52 °C)
- **Sanitario Eco** — adjustable DHW eco temperature setpoint (30–52 °C)

The current temperature is the DHW storage temperature. Instantaneous boilers without a storage tank (for example the LUNA models) do not report it: the setpoints work the same, only the current temperature is missing.

### 🚀 DHW Boost
- **Boost Sanitario** — button that starts the DHW boost
- **Stato Boost Sanitario** — boost state (On / Off)
- **Durata Boost Sanitario** — maximum boost duration (10–120 min, configuration entity)

### 🏖️ Holiday Mode Control
Mirrors the Baxi app's on/off flag, avoiding accidental sends. Both entities are **disabled by default** — enable them if you use holiday mode:
- **Modo Vacanza Fine** — datetime entity for the end date/time. When holiday mode is **off**, setting it only *stages* the value locally (nothing is sent) — you apply it with the switch. When holiday mode is already **on**, changing it is sent immediately (extend/shorten the period).
- **Modo Vacanza** — switch: turning it **on** sends the staged end date and activates holiday mode; turning it **off** disables it. Set the date first, then flip the switch.

### ❄️ Cooling Control
- **Setpoint Raffrescamento** — adjustable cooling flow setpoint (7–30 °C, number entity, disabled by default); automatable via the native `number.set_value` service (e.g. lower it when you have photovoltaic surplus)

### 🔘 Diagnostic Entities
- **Aggiorna** — button to manually trigger a data refresh
- **Test Failure** — button to simulate a FAILURE alert (only available with debug logging enabled)

### 🧩 Only the data your model has
At startup the integration reads the list of metrics of your device model from the Baxi cloud. Metrics the model does not have are not requested, and their entities are not created (if a previous version created them, they are removed). For example, **Flame Status** does not appear on all-electric systems.

### 🩺 Diagnostics
From the integration page (**⋮** > **Download diagnostics**) you can download a JSON report with the current sensor values, the full catalog of commands, configuration parameters and metrics supported by your device model, the last value of every metric in the catalog (also those the integration does not read yet), and the last 10 changes of every metric the integration reads. Downloading it takes a few seconds. Credentials, serial number, device ID, WiFi network name, gateway serial number and zone names are redacted. Attach it when opening an issue — it makes troubleshooting much faster, especially for device models not yet fully supported.

---

## Requirements

- A valid account for the [Baxi HybridApp](https://play.google.com/store/apps/details?id=it.baxi.HybridApp)
- Home Assistant version >= 2025.1.0

---

## Installation

### Manual

1. Copy the `baxi_hybridapp_home` folder into your `custom_components` directory.
2. Restart Home Assistant.

### Via Marketplace (Home Assistant 2026.11 or later)

From Home Assistant 2026.11 HACS is built in as the **Marketplace**; an integration installed with HACS moves there by itself.

1. Go to **Settings** > **Marketplace** and select **Add from link**.
2. Enter `Cm-8/baxi_hybridapp_home` and select **Add** (the Marketplace asks to connect GitHub the first time you add a repository this way).
3. Open **Baxi HybridApp Home**, select **Install** and restart Home Assistant.

To try a pre-release: in **Settings** > **Devices & Services** > **Marketplace** open the **Baxi HybridApp Home** device, enable the **Pre-release** entity and turn it on; then on the repository page in the Marketplace select **⋮** > **Install another version**, choose the pre-release and restart Home Assistant.

### Via HACS (Home Assistant before 2026.11)

1. In HACS, go to **Integrations** > **Custom Repositories**.
2. Add `https://github.com/Cm-8/baxi_hybridapp_home` as a new repository.
3. Search for **Baxi HybridApp Home** and install it.

---

## Configuration

After installation, configure the integration via the Home Assistant UI:

1. Go to **Settings** > **Devices & Services**.
2. Click **Add Integration** and search for `Baxi HybridApp Home`.
3. Enter your Baxi app credentials (email and password).

Credentials are validated against the Baxi cloud before the integration is created: if the login fails, the form shows a specific error (invalid credentials, connection problem, or unknown error).

If your password changes later, Home Assistant will automatically ask you to re-authenticate — just enter the new password, no need to remove and re-add the integration.

To update the credentials yourself at any time, open the integration and select **⋮** > **Reconfigure**. The account must stay the same: to add a different Baxi system, add a new integration.

Entity names and messages follow the Home Assistant language (Italian or English) and are shown with the device name in front, as usual in Home Assistant (for example *Baxi HybridApp Home Temp. Esterna*).

### Update interval

Data is read from the Baxi cloud every **5 minutes**. To change it, open the integration and select **Configure**: you can choose 2, 5 (recommended) or 10 minutes. The new interval applies right away, without restarting and without entering the password again. Shorter intervals mean more requests to the Baxi cloud.

For a custom schedule (for example every 2 minutes only during the day), use an automation with the `homeassistant.update_entity` action. **Updating a single entity of the integration updates all the others too**, so one entity is enough. Example every 2 minutes (replace the `entity_id` with the real one of your *External Temperature* sensor, from **Settings** > **Devices & Services** > **Entities**):

```yaml
- alias: "Baxi: aggiornamento ogni 2 minuti"
  triggers:
    - trigger: time_pattern
      minutes: "/2"
  actions:
    - action: homeassistant.update_entity
      target:
        entity_id: sensor.baxi_temperatura_esterna
```

Use an entity that is enabled (not, for example, an energy sensor disabled by default). Updates closer than 10 seconds are merged into one. If you want only the automation to decide when to update, disable the automatic updates in the integration's **⋮** > **System options**.

---

## Service actions

| Action | Description |
|---|---|
| `baxi_hybridapp_home.set_comfort` | Sets the DHW **Comfort** setpoint (`value`: 30–52 °C) |
| `baxi_hybridapp_home.set_eco` | Sets the DHW **Eco** setpoint (`value`: 30–52 °C) |

```yaml
action: baxi_hybridapp_home.set_comfort
data:
  value: 45
```

The same actions are available as device actions in the automation editor. Like the controls, they show an error if the Baxi cloud rejects the request; the new value stays on screen until the cloud reports it (up to 4 minutes).

---

## Removal

1. Go to **Settings** > **Devices & Services**, open **Baxi HybridApp Home** and select **⋮** > **Delete**.
2. If you installed it from the Marketplace, open it there and select **⋮** > **Uninstall** (with HACS, before Home Assistant 2026.11, remove it from HACS); if you installed it manually, delete the `custom_components/baxi_hybridapp_home` folder.
3. Restart Home Assistant.

Removing the integration changes nothing on your Baxi system or in the Baxi app.

---

## Push Notification Blueprint

To receive push notifications on your phone when a Baxi alert is detected:

Click the button below to import the blueprint directly into your Home Assistant:

[![Import Blueprint](https://my.home-assistant.io/badges/blueprint_import.svg)](https://my.home-assistant.io/redirect/blueprint_import/?blueprint_url=https%3A%2F%2Fraw.githubusercontent.com%2FCm-8%2Fbaxi_hybridapp_home%2Fmain%2Fblueprints%2Fautomation%2Fbaxi_hybridapp_home%2Fnotifica_avvisi.yaml)

Or manually: **Settings** > **Automations & Scenes** > **Blueprints** > **Import Blueprint** and paste:
```
https://raw.githubusercontent.com/Cm-8/baxi_hybridapp_home/main/blueprints/automation/baxi_hybridapp_home/notifica_avvisi.yaml
```

Then create an automation from the blueprint, select your mobile notify service and the desired severity filter.

---

## Troubleshooting

- **All entities unavailable** — no request to the Baxi cloud succeeded: the entities recover by themselves at the next successful refresh. Check that the Baxi app works.
- **A single entity unavailable** — your system has that metric but is not sending a value for it (for example, a component that is not installed). Entities for metrics your model does not have at all are not created.
- **"Sconosciuto (…)" value** — the cloud sent a code the integration does not know yet: open an issue saying which mode the system was in.
- **Debug logs** — add to `configuration.yaml` and restart:
  ```yaml
  logger:
    logs:
      custom_components.baxi_hybridapp_home: debug
  ```
- **Diagnostics** — integration page > **⋮** > **Download diagnostics**, then attach the file to the issue (credentials, serial number, device ID and personal values such as the WiFi network name are redacted; in the logs the serial number and the account and device IDs show only the last 4 characters).

---

## Limitations

- This is a cloud polling integration and requires an internet connection.
- Data is refreshed every 5 minutes by default (2, 5 or 10 minutes from **Configure**, see [Update interval](#update-interval)).
- Currently, only one Baxi system is supported per configuration entry.

---

## Contributing

Contributions are welcome! If you find a bug or want to request a feature:

- [Open an issue here](https://github.com/Cm-8/baxi_hybridapp_home/issues)

---

## Acknowledgements

Thanks to everyone who helped with pull requests, tests on real systems and reports:

- [@arizz96](https://github.com/arizz96) — reading all metrics in one request with `/data/lastValues`, tested on a live device ([#14](https://github.com/Cm-8/baxi_hybridapp_home/pull/14))
- [@riccardorossi92](https://github.com/riccardorossi92) — refresh token renewal ([#15](https://github.com/Cm-8/baxi_hybridapp_home/pull/15)), holiday mode service proposal ([#13](https://github.com/Cm-8/baxi_hybridapp_home/pull/13)), reports on all-electric systems ([#6](https://github.com/Cm-8/baxi_hybridapp_home/issues/6), [#8](https://github.com/Cm-8/baxi_hybridapp_home/issues/8)), diagnostics of an IDU CSI Alya E with the summer operating mode code ([#25](https://github.com/Cm-8/baxi_hybridapp_home/issues/25)), water heater update for Home Assistant 2026.11 ([#26](https://github.com/Cm-8/baxi_hybridapp_home/pull/26))
- [@astorelli](https://github.com/astorelli) — season mode select and authentication error handling ([#10](https://github.com/Cm-8/baxi_hybridapp_home/pull/10))
- [@jacoporunchi](https://github.com/jacoporunchi) — holiday mode ([#12](https://github.com/Cm-8/baxi_hybridapp_home/issues/12)) and configurable update interval ([#11](https://github.com/Cm-8/baxi_hybridapp_home/issues/11)) requests, diagnostics with the remote season codes ([#23](https://github.com/Cm-8/baxi_hybridapp_home/issues/23))
- [@Max6502](https://github.com/Max6502) — early reports and the cooling setpoint request ([#1](https://github.com/Cm-8/baxi_hybridapp_home/issues/1), [#2](https://github.com/Cm-8/baxi_hybridapp_home/issues/2), [#4](https://github.com/Cm-8/baxi_hybridapp_home/issues/4), [#5](https://github.com/Cm-8/baxi_hybridapp_home/issues/5), [#9](https://github.com/Cm-8/baxi_hybridapp_home/issues/9))
- [@cudiz27](https://github.com/cudiz27) ([#3](https://github.com/Cm-8/baxi_hybridapp_home/issues/3)) and [@greggioalessandro71-web](https://github.com/greggioalessandro71-web) ([#7](https://github.com/Cm-8/baxi_hybridapp_home/issues/7)) — bug reports

---

## Author

[@Cm-8](https://github.com/Cm-8)

---

**Disclaimer:** This is an independent, non-commercial project, free of charge and not affiliated with, endorsed by or sponsored by Baxi. "Baxi" and the Baxi logos are trademarks of their respective owner and are used here only to identify the compatible products. The MIT license covers the code of this integration and grants no rights to those trademarks.
