"""Constants and parse helpers for the Panamax BlueBOLT integration."""
from __future__ import annotations
from dataclasses import dataclass, replace as _dc_replace
from typing import Final

DOMAIN: Final = "panamax_bluebolt"

CONF_HOST: Final = "host"
CONF_PORT: Final = "port"

DEFAULT_PORT: Final = 23

TELNET_READ_TIMEOUT: Final = 2.0
FEEDBACK_INIT_TIMEOUT: Final = 60.0
NUM_OUTLETS: Final = 8

# The device measures only voltage and current; it has no power-factor sensor.
# Its BlueBOLT network card's web UI (http://<host>/m43.status.xml, behind HTTP
# Basic auth) shows a "wattage" that is always volts x amps x 0.65: two units
# under different loads both reported <pwrfact>0.65</pwrfact>, and every
# <wattage> matched <pwrva> x 0.65 exactly (e.g. 120 V x 2.20 A = 264.0 VA,
# reported as 171.60 W). We use the same constant so Home Assistant agrees with
# the device, but the true power factor of the connected load is unknown.
ASSUMED_POWER_FACTOR: Final = 0.65


@dataclass
class PanamaxState:
    outlets: dict[int, bool]
    voltage: int
    current: float  # amps
    power_ok: bool
    breaker_ok: bool
    wire_fault_ok: bool
    temperature_ok: bool
    avm_ok: bool
    reboot_delays: dict[int, int]


def parse_outlet_status(raw: str) -> dict[int, bool]:
    """Parse ?OUTLETSTAT response: '$OUTLET1 = ON\r\n...' → {1: True, ...}"""
    result: dict[int, bool] = {}
    for line in raw.splitlines():
        line = line.strip().lstrip("$")
        if not line.upper().startswith("OUTLET"):
            continue
        try:
            key, val = line.split("=", 1)
            n = int(key.strip()[len("OUTLET"):])
            result[n] = val.strip().upper() == "ON"
        except (ValueError, IndexError):
            continue
    return result


def parse_int_value(raw: str, key: str) -> int:
    """Parse '$KEY = 124\r\n' → 124. Returns 0 if key not found."""
    for line in raw.splitlines():
        line = line.strip().lstrip("$")
        if line.upper().startswith(key.upper()):
            try:
                return int(line.split("=", 1)[1].strip())
            except (ValueError, IndexError):
                pass
    return 0


def parse_current(raw: str) -> float:
    """Parse '$CURRENT = 23\r\n' → 2.3. The device reports tenths of an amp."""
    return _tenths_to_amps(parse_int_value(raw, "CURRENT"))


def _tenths_to_amps(tenths: int) -> float:
    return tenths / 10


def estimate_power_watts(voltage: int, current: float) -> float:
    """Estimate real power the way the BlueBOLT web UI does (see ASSUMED_POWER_FACTOR)."""
    return round(voltage * current * ASSUMED_POWER_FACTOR, 1)


def parse_fault_status(raw: str) -> dict[str, bool]:
    """Parse ?FAULTSTAT response → {field: is_ok}. Defaults True if absent."""
    result: dict[str, bool] = {
        "power_ok": True,
        "breaker_ok": True,
        "wire_fault_ok": True,
        "temperature_ok": True,
        "avm_ok": True,
    }
    key_map = {
        "PWR": "power_ok",
        "BREAKER": "breaker_ok",
        "WIRE FAULT": "wire_fault_ok",
        "TEMPERATURE": "temperature_ok",
        "AVM": "avm_ok",
    }
    for line in raw.splitlines():
        line = line.strip().lstrip("$")
        for proto_key, field in key_map.items():
            if line.upper().startswith(proto_key):
                try:
                    val = line.split("=", 1)[1].strip().upper()
                    result[field] = val in ("OK", "NORMAL")
                except IndexError:
                    pass
    return result


def parse_list_config(raw: str) -> dict[str, str]:
    """Parse ?LIST_CONFIG → key-value dictionary."""
    result: dict[str, str] = {}
    for line in raw.splitlines():
        line = line.strip().lstrip("$")
        if "=" not in line:
            continue
        left, right = line.split("=", 1)
        result[left] = right
    return result


def parse_reboot_delays(config: dict[str, str]) -> dict[int, int]:
    """Parse config dict → per-outlet off-duration in seconds.

    Config format: 'DELAY FOR OUTLET{n} -> {on_delay}, {off_delay}'
    Uses off_delay (second value) as the cycle delay.
    """
    result: dict[int, int] = {}
    for left, right in config.items():
        try:
            n = int(left.strip()[len("DELAY FOR OUTLET"):])
            delays = right.strip().split(",")
            result[n] = int(delays[-1].strip())
        except (ValueError, IndexError):
            continue
    return result


def parse_feedback_dump(lines: list[str]) -> PanamaxState:
    """Build a PanamaxState from the initial dump lines received before !SET_FEEDBACK ON."""
    raw = "\r\n".join(lines)
    config: dict[str, str] = {}
    for line in lines:
        line = line.strip().lstrip("$")
        if "=" not in line:
            continue
        left, right = line.split("=", 1)
        config[left] = right
    return PanamaxState(
        outlets=parse_outlet_status(raw),
        voltage=parse_int_value(raw, "VOLTAGE"),
        current=parse_current(raw),
        reboot_delays=parse_reboot_delays(config),
        **parse_fault_status(raw),
    )


_OUTLET_PREFIX = "OUTLET"
_FAULT_KEY_MAP: dict[str, str] = {
    "PWR": "power_ok",
    "BREAKER": "breaker_ok",
    "WIRE FAULT": "wire_fault_ok",
    "TEMPERATURE": "temperature_ok",
    "AVM": "avm_ok",
}


def apply_feedback_line(state: PanamaxState, line: str) -> PanamaxState | None:
    """Apply one push notification line to state. Returns new state or None if line is unknown."""
    line = line.strip().lstrip("$")
    if "=" not in line:
        return None
    key, value = line.split("=", 1)
    key = key.strip()
    value = value.strip()
    key_upper = key.upper()

    if key_upper.startswith(_OUTLET_PREFIX):
        try:
            n = int(key_upper[len(_OUTLET_PREFIX):])
            new_outlets = dict(state.outlets)
            new_outlets[n] = value.upper() == "ON"
            return _dc_replace(state, outlets=new_outlets)
        except ValueError:
            return None

    if key_upper == "VOLTAGE":
        try:
            return _dc_replace(state, voltage=int(value))
        except ValueError:
            return None

    if key_upper == "CURRENT":
        try:
            return _dc_replace(state, current=_tenths_to_amps(int(value)))
        except ValueError:
            return None

    for proto_key, field in _FAULT_KEY_MAP.items():
        if key_upper == proto_key:
            return _dc_replace(state, **{field: value.upper() in ("OK", "NORMAL")})

    return None
