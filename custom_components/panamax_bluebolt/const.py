"""Constants and protocol parsers for the Panamax BlueBOLT integration."""

from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Any, Final

DOMAIN: Final = "panamax_bluebolt"

CONF_HOST: Final = "host"
CONF_PORT: Final = "port"
CONF_MODEL: Final = "model"
CONF_SW_VERSION: Final = "sw_version"

DEFAULT_PORT: Final = 23
NUM_OUTLETS: Final = 8

CONNECT_TIMEOUT: Final = 10.0
# Longest wait for the full reply to one query.
REPLY_TIMEOUT: Final = 10.0
# The device handles about one command every 0.9 s and silently drops commands
# that arrive faster, so every send waits at least this long after the last.
COMMAND_INTERVAL: Final = 1.0
# Voltage and current are never pushed, so they are polled. The poll doubles as
# a keepalive: the device closes connections that are idle for about 300 s.
POLL_INTERVAL: Final = 240.0
# Each poll draws a reply, so a connection with no data for this long is dead.
IDLE_TIMEOUT: Final = POLL_INTERVAL + 60.0
# ?LIST_CONFIG has no end marker, so its reply ends after this much silence.
CONFIG_QUIET_TIME: Final = 1.0
RECONNECT_INITIAL: Final = 5.0
RECONNECT_MAX: Final = 300.0

# #CYCLE needs an off time. The device's own reboot buttons default to 30 s
# (REBOOT_DELAY1/2 in ?LIST_CONFIG), so the cycle buttons use the same.
CYCLE_OFF_SECONDS: Final = 30

# The device measures only voltage and current; it has no power-factor sensor.
# Its BlueBOLT network card's web UI (http://<host>/m43.status.xml, behind HTTP
# Basic auth) shows a "wattage" that is always volts x amps x 0.65: two units
# under different loads both reported <pwrfact>0.65</pwrfact>, and every
# <wattage> matched <pwrva> x 0.65 exactly (e.g. 120 V x 2.20 A = 264.0 VA,
# reported as 171.60 W). We use the same constant so Home Assistant agrees with
# the device, but the true power factor of the connected load is unknown.
ASSUMED_POWER_FACTOR: Final = 0.65

# ?FAULTSTAT keys and the PanamaxState field each one sets.
FAULT_KEYS: Final[dict[str, str]] = {
    "PWR": "power_ok",
    "BREAKER": "breaker_ok",
    "WIRE FAULT": "wire_fault_ok",
    "TEMPERATURE": "temperature_ok",
    "AVM": "avm_ok",
}
_HEALTHY_VALUES: Final = frozenset({"OK", "NORMAL"})


@dataclass(frozen=True)
class PanamaxState:
    """Everything the integration knows about one PDU."""

    outlets: dict[int, bool]
    voltage: int
    current: float  # amps
    power_ok: bool
    breaker_ok: bool
    wire_fault_ok: bool
    temperature_ok: bool
    avm_ok: bool


@dataclass(frozen=True)
class PanamaxIdentity:
    """The model and firmware a PDU reports for ?ID."""

    model: str
    firmware: str


def split_line(line: str) -> tuple[str, str] | None:
    """Split '$KEY = value' into ('KEY', 'value'), with the key upper-cased."""
    line = line.strip().lstrip("$")
    if "=" not in line:
        return None
    key, value = line.split("=", 1)
    return key.strip().upper(), value.strip()


def outlet_number(key: str) -> int | None:
    """Return n for an 'OUTLETn' key, or None."""
    if not key.startswith("OUTLET"):
        return None
    try:
        return int(key[len("OUTLET") :])
    except ValueError:
        return None


def tenths_to_amps(tenths: int) -> float:
    """?CURRENT reports tenths of an amp: '$CURRENT = 33' is 3.3 A (manual §4.6.2)."""
    return tenths / 10


def estimate_power_watts(voltage: int, current: float) -> float:
    """Estimate real power the way the BlueBOLT web UI does (see ASSUMED_POWER_FACTOR)."""
    return round(voltage * current * ASSUMED_POWER_FACTOR, 1)


def parse_identity(lines: list[str]) -> PanamaxIdentity | None:
    """Parse the ?ID reply ('$PANAMAX', '$M4320-PRO', '$FIRMWARE: 1.010').

    Returns None unless the reply identifies a Panamax device.
    """
    stripped = [line.strip().lstrip("$").strip() for line in lines]
    stripped = [line for line in stripped if line]
    if not stripped or stripped[0].upper() != "PANAMAX":
        return None
    model = ""
    firmware = ""
    for line in stripped[1:]:
        if line.upper().startswith("FIRMWARE"):
            firmware = line.split(":", 1)[-1].strip()
        elif not model and "=" not in line:
            model = line
    return PanamaxIdentity(model=model or "PDU", firmware=firmware)


def parse_state(lines: list[str]) -> PanamaxState:
    """Build a PanamaxState from replies to ?OUTLETSTAT, ?VOLTAGE, ?CURRENT and ?FAULTSTAT.

    Later lines win, so a push line that arrives mid-read is applied in order.
    Missing fault keys count as healthy.
    """
    outlets: dict[int, bool] = {}
    voltage = 0
    current = 0.0
    faults: dict[str, bool] = dict.fromkeys(FAULT_KEYS.values(), True)
    for line in lines:
        parts = split_line(line)
        if parts is None:
            continue
        key, value = parts
        n = outlet_number(key)
        if n is not None:
            outlets[n] = value.upper() == "ON"
        elif key == "VOLTAGE" and value.isdigit():
            voltage = int(value)
        elif key == "CURRENT" and value.isdigit():
            current = tenths_to_amps(int(value))
        elif key in FAULT_KEYS:
            faults[FAULT_KEYS[key]] = value.upper() in _HEALTHY_VALUES
    return PanamaxState(outlets=outlets, voltage=voltage, current=current, **faults)


def apply_feedback_line(state: PanamaxState, line: str) -> PanamaxState | None:
    """Apply one pushed or polled line to state.

    Returns the new state, or None when the line changes nothing we track.
    """
    parts = split_line(line)
    if parts is None:
        return None
    key, value = parts
    n = outlet_number(key)
    if n is not None:
        return replace(state, outlets={**state.outlets, n: value.upper() == "ON"})
    if key == "VOLTAGE" and value.isdigit():
        return replace(state, voltage=int(value))
    if key == "CURRENT" and value.isdigit():
        return replace(state, current=tenths_to_amps(int(value)))
    if key in FAULT_KEYS:
        fault: dict[str, Any] = {FAULT_KEYS[key]: value.upper() in _HEALTHY_VALUES}
        return replace(state, **fault)
    return None
