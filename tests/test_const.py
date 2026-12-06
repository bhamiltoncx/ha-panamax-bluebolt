"""Parser tests against replies recorded from a real M4320-PRO."""

from __future__ import annotations

from custom_components.panamax_bluebolt.const import (
    PanamaxIdentity,
    apply_feedback_line,
    estimate_power_watts,
    parse_identity,
    parse_state,
)

from .fake_pdu import RECORDED_REPLIES

STATE_LINES = [
    *RECORDED_REPLIES["?OUTLETSTAT"],
    *RECORDED_REPLIES["?VOLTAGE"],
    *RECORDED_REPLIES["?CURRENT"],
    *RECORDED_REPLIES["?FAULTSTAT"],
]


def test_identity_from_recorded_reply() -> None:
    assert parse_identity(RECORDED_REPLIES["?ID"]) == PanamaxIdentity(
        model="M4320-PRO", firmware="1.010"
    )


def test_identity_rejects_other_devices() -> None:
    assert parse_identity(["$FURMAN", "$PL-PRO", "$FIRMWARE: 2.0"]) is None
    assert parse_identity([]) is None


def test_state_from_recorded_replies() -> None:
    state = parse_state(STATE_LINES)
    assert state.outlets == dict.fromkeys(range(1, 9), True)
    assert state.voltage == 123
    assert state.current == 1.2  # "$CURRENT = 12" is tenths of an amp
    assert state.power_ok and state.breaker_ok and state.wire_fault_ok
    assert state.temperature_ok and state.avm_ok


def test_state_applies_interleaved_push_lines_in_order() -> None:
    lines = [*STATE_LINES[:2], "$OUTLET3 = OFF", *STATE_LINES[2:]]
    # The ?OUTLETSTAT reply that follows the push wins for outlet 3.
    assert parse_state(lines).outlets[3] is True
    assert parse_state([*STATE_LINES, "$OUTLET3 = OFF"]).outlets[3] is False


def test_power_status_normal_is_healthy() -> None:
    # ?POWERSTAT answers "$PWR = NORMAL" rather than "OK".
    state = parse_state([*STATE_LINES, *RECORDED_REPLIES["?POWERSTAT"]])
    assert state.power_ok


def test_feedback_lines() -> None:
    state = parse_state(STATE_LINES)
    off = apply_feedback_line(state, "$OUTLET4 = OFF")
    assert off is not None and off.outlets[4] is False and off.outlets[3] is True
    under = apply_feedback_line(state, "$PWR =UNDERVOLTAGE")
    assert under is not None and not under.power_ok
    current = apply_feedback_line(state, "$CURRENT = 23")
    assert current is not None and current.current == 2.3
    assert apply_feedback_line(state, "$FEEDBACK=ON") is None
    assert apply_feedback_line(state, "$VOLTAGE = n/a") is None
    assert apply_feedback_line(state, "garbage") is None


def test_estimated_power_matches_device_web_ui() -> None:
    # m43.status.xml: 120.00 V, 2.20 A -> <wattage>171.60</wattage>;
    # 124.00 V, 1.20 A -> <wattage>96.72</wattage>.
    assert estimate_power_watts(120, 2.2) == 171.6
    assert estimate_power_watts(124, 1.2) == 96.7
