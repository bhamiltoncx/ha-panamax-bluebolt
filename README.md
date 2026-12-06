# Panamax BlueBOLT — Home Assistant Integration

Local-polling integration for Panamax BlueBOLT PDUs (power distribution units).
Communicates over Telnet (port 23) with no authentication required.

## Confirmed Compatible Devices

- Panamax BlueBOLT M4320-PRO (8 outlets)
- Panamax BlueBOLT M4315-PRO (8 outlets, same firmware protocol)

## Features

- **Outlet switches** — turn each outlet on/off individually
- **Voltage sensor** — AC voltage in volts
- **Current sensor** — total current draw in amps
- **Apparent Power sensor** — computed as voltage × current (VA)
- **Power (estimated) sensor** — voltage × current × 0.65 (W); see [Power factor](#power-factor)
- **Fault binary sensors** — Power, Breaker, Wire Fault, Temperature, AVM (diagnostic category)
- **Cycle buttons** — power-cycle each outlet using the device's configured off-duration
- **All On / All Off buttons** — bulk outlet control
- **DHCP auto-discovery** — automatically detected when a Panamax device (MAC OUI `10:65:A3`) joins the network

## Installation (HACS)

1. Add this repository as a custom HACS repository.
2. Install "BlueBolt / Panamax" from the HACS integrations list.
3. Restart Home Assistant.
4. Either accept the discovered device notification or go to **Settings → Integrations → Add Integration → BlueBolt / Panamax**.

## Manual Installation

Copy `custom_components/panamax_bluebolt/` into your HA `config/custom_components/` directory and restart.

## Configuration

| Field | Default | Description |
|---|---|---|
| Host | — | IP address or hostname of the PDU |
| Port | 23 | Telnet port |
| Polling interval | 60 s | How often to query the device (10–3600 s) |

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

## Known Limitations

- Per-outlet power monitoring is not available from the device protocol; only aggregate voltage and current are exposed.
- Outlet names are fixed as "Outlet 1"–"Outlet 8"; the device does not support named outlets over Telnet.

## Removal

Go to **Settings → Integrations**, find "Panamax BlueBOLT", and click **Delete**.
