# Panamax BlueBOLT for Home Assistant

Control and monitor Panamax power conditioners that have a BlueBOLT network
card, locally over Telnet. No cloud account and no credentials are needed.

## Supported devices

- Panamax M4320-PRO (BlueBOLT-CV3 card), tested
- Panamax M4315-PRO, which uses the same Telnet protocol

Other BlueBOLT-enabled Panamax models with 8 outlets will probably work. If
you try one, please [open an issue](https://github.com/bhamiltoncx/ha-panamax-bluebolt/issues)
and attach its diagnostics: on the device's page in Home Assistant, open the
menu and choose **Download diagnostics**. The file holds the PDU's raw replies
(`?ID`, `?LIST_CONFIG`, and the outlet, voltage, current and fault queries),
its current readings and its connection history, with the address removed.

## What you get

Each PDU becomes one device with:

| Entity | Notes |
|---|---|
| Outlet 1–8 switches | Turn each outlet on or off |
| All outlets on / off buttons | The device's `!ALL_ON` / `!ALL_OFF`; no sequencing delay |
| Cycle outlet 1–8 buttons | Off for 30 s, then on (`#CYCLE`) |
| Voltage sensor | Line voltage, whole volts |
| Current sensor | Total draw, to 0.1 A |
| Apparent power sensor | Voltage × current (VA) |
| Power (estimated) sensor | Voltage × current × 0.65 (W); see [Power factor](#power-factor) |
| Power, Breaker, Wire fault, Temperature, AVM | Diagnostic problem sensors, on when the PDU reports a fault |

## Requirements

- Home Assistant 2026.3 or later
- The PDU on your network with Telnet (port 23) reachable from Home Assistant

## Installation

### HACS

[![Open your Home Assistant instance and open this repository in HACS.](https://my.home-assistant.io/badges/hacs_repository.svg)](https://my.home-assistant.io/redirect/hacs_repository/?owner=bhamiltoncx&repository=ha-panamax-bluebolt&category=integration)

Or add `https://github.com/bhamiltoncx/ha-panamax-bluebolt` as a custom
repository of type **Integration** in HACS, then download **Panamax BlueBOLT**
and restart Home Assistant.

### Manual

Copy `custom_components/panamax_bluebolt/` into your Home Assistant
`config/custom_components/` folder and restart.

## Setup

Home Assistant discovers PDUs by DHCP (MAC prefix `10:65:A3`) and asks you to
confirm each one. To add one by hand, go to **Settings → Devices & services →
Add integration → Panamax BlueBOLT** and enter:

| Field | Description |
|---|---|
| Host | IP address or hostname of the PDU |
| Port | Telnet port, 23 unless you changed it |

A discovered PDU that later gets a new IP address is followed automatically. A
PDU added by hand keeps the address you entered, so give it a DHCP reservation.

## How data updates

The integration keeps one Telnet session open and turns on the PDU's
unsolicited feedback (`!SET_FEEDBACK ON`), so outlet and fault changes appear
in Home Assistant right away, including changes made at the front panel or by
another controller.

The PDU never pushes voltage or current, so those are polled every 4 minutes.
That poll also keeps the session alive: the PDU closes sessions that are idle
for about 5 minutes.

If the session drops, every entity becomes unavailable and the integration
reconnects, waiting 5 s at first and backing off to 5 minutes.

The PDU silently ignores a command that arrives less than about a second after
the previous one, so commands are queued and sent one second apart. Switching
several outlets at once therefore takes a few seconds.

## Power factor

The device measures only voltage and current. Real power depends on the
connected load's power factor, which the device cannot measure.

The 0.65 comes from the device itself. The BlueBOLT network card's web UI
(`http://<host>/m43.status.xml`, behind HTTP Basic auth) shows a "wattage". It
is always voltage × current × 0.65. Two M4320-PRO units under different loads
both reported `<pwrfact>0.65</pwrfact>`, and each `<wattage>` matched
`<pwrva>` × 0.65 exactly:

| `<voltage>` | `<amperage>` | `<pwrva>` | `<wattage>` |
|---|---|---|---|
| 120.00 | 2.20 | 264.00 | 171.60 |
| 124.00 | 1.20 | 148.80 | 96.72 |

The Telnet protocol has no power or power-factor query (`?HELP` lists none),
so this integration applies the same constant. The estimate agrees with the
device's web UI, but it is only as good as that assumption. Use the Apparent
Power sensor if you want the measured value.

## Known limitations

- The PDU measures only total voltage and current; there is no per-outlet
  power.
- Outlets are named "Outlet 1"–"Outlet 8"; rename the entities in Home
  Assistant. The PDU's own outlet names are not available over Telnet.
- The cycle buttons always use 30 s, the PDU's default reboot delay.
- Turning feedback on is a stored setting on the PDU, so other Telnet clients
  will also receive unsolicited updates.

## Troubleshooting

- **Cannot connect:** check that you can reach the PDU with
  `telnet <host> 23` and that `?ID` answers `$PANAMAX`.
- **Not a Panamax PDU:** the address answered, but not as a Panamax.
  Other devices from the same maker share the MAC prefix.
- **Reporting a problem:** attach the device's **Download diagnostics** file
  to the issue.
- **Entities go unavailable now and then:** the session dropped. The log shows
  why (`custom_components.panamax_bluebolt`), and the integration reconnects
  on its own. For more detail, enable debug logging for the integration.

## Removal

Go to **Settings → Devices & services → Panamax BlueBOLT**, open each PDU's
menu and choose **Delete**. To uninstall, remove it in HACS (or delete
`custom_components/panamax_bluebolt/`) and restart Home Assistant.

## Development

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements_test.txt
.venv/bin/pytest
```

The tests run Home Assistant against a local fake PDU that replays replies
recorded from a real M4320-PRO (`tests/fixtures/`). To also run read-only
checks against a real PDU:

```bash
BLUEBOLT_HOST=<pdu address> .venv/bin/pytest -p no:homeassistant tests_live
```
