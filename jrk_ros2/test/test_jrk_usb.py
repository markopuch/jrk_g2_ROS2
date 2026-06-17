"""Unit tests for the Jrk USB helper."""

import importlib
from pathlib import Path
import sys
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

_jrk_usb = importlib.import_module("jrk_ros2.jrk_g2_lib.jrk_usb")
JrkDeviceInfo = _jrk_usb.JrkDeviceInfo
JrkStatus = _jrk_usb.JrkStatus
JrkUsb = _jrk_usb.JrkUsb


def test_list_devices_parses_jrk2cmd_output():
    """The helper should parse `jrk2cmd --list` lines into device metadata."""
    sample = "00387010,         Jrk G2 21v3\n00387011,         Jrk G2 18v19\n"

    with patch.object(JrkUsb, "_run_cli", return_value=sample):
        devices = JrkUsb.list_devices()

    assert [device.serial_number for device in devices] == ["00387010", "00387011"]
    assert [device.name for device in devices] == ["Jrk G2 21v3", "Jrk G2 18v19"]


def test_get_status_summary_normalizes_numeric_fields():
    """The helper should remove units and expose a typed status snapshot."""
    status = {
        "Target": 0,
        "Feedback": 123,
        "Scaled feedback": 456,
        "Error": -12,
        "Duty cycle target": -600,
        "Duty cycle": 0,
        "Current": "1500 mA",
        "VIN voltage": "11.950 V",
        "Overall status": "Motor stopped: VIN is disconnected.",
        "Errors currently stopping the motor": ["Awaiting command", "No power"],
    }

    with patch.object(
        JrkUsb,
        "_resolve_device_info",
        return_value=JrkDeviceInfo("00387010", "Jrk G2 21v3"),
    ):
        controller = JrkUsb("00387010")

    with patch.object(controller, "get_status", return_value=status):
        summary = controller.get_status_summary()

    assert isinstance(summary, JrkStatus)
    assert summary.feedback == 123
    assert summary.scaled_feedback == 456
    assert summary.error == -12
    assert summary.duty_cycle_target == -600
    assert summary.current_ma == 1500.0
    assert summary.vin_voltage == 11.95
    assert summary.overall_status == "Motor stopped: VIN is disconnected."
    assert summary.stopping_errors == ("Awaiting command", "No power")


def test_set_speed_clamps_and_maps_to_target():
    """The speed helper should map centered commands into Jrk targets."""
    with patch.object(
        JrkUsb,
        "_resolve_device_info",
        return_value=JrkDeviceInfo("00387010", "Jrk G2 21v3"),
    ):
        controller = JrkUsb("00387010")

    with patch.object(controller, "_run") as mock_run:
        controller.set_speed(5000, clear_errors=True)

    mock_run.assert_called_once_with("--clear-errors", "--target", "4095")
