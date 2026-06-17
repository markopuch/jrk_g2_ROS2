"""Python helpers around the Pololu `jrk2cmd` CLI tool."""

from __future__ import annotations

from dataclasses import dataclass
import re
import subprocess
from typing import Any, Dict, List, Optional

import yaml


class JrkError(RuntimeError):
    """Raised when `jrk2cmd` fails or returns an unexpected result."""


@dataclass(frozen=True)
class JrkDeviceInfo:
    """Metadata for one Jrk G2 detected over USB."""

    serial_number: str
    name: str


@dataclass(frozen=True)
class JrkStatus:
    """Normalized snapshot of the telemetry reported by `jrk2cmd --status`."""

    target: int
    feedback: int
    scaled_feedback: int
    error: int
    duty_cycle_target: int
    duty_cycle: int
    current_ma: float
    vin_voltage: float
    overall_status: str
    stopping_errors: tuple[str, ...]


class JrkUsb:
    """Thin USB transport wrapper that shells out to `jrk2cmd`."""

    MIN_TARGET = 0
    MAX_TARGET = 4095
    CENTER_TARGET = 2048
    MIN_SPEED = MIN_TARGET - CENTER_TARGET
    MAX_SPEED = MAX_TARGET - CENTER_TARGET

    def __init__(self, device_serial: Optional[str] = None) -> None:
        self._device_info = self._resolve_device_info(device_serial)
        self._device_args = ["-d", self._device_info.serial_number]

    @property
    def device_info(self) -> JrkDeviceInfo:
        """Return the resolved Jrk USB device that this instance targets."""
        return self._device_info

    @classmethod
    def list_devices(cls) -> List[JrkDeviceInfo]:
        """List Jrk G2 devices currently visible to `jrk2cmd`."""
        output = cls._run_cli("--list")
        devices: List[JrkDeviceInfo] = []
        for raw_line in output.splitlines():
            line = raw_line.strip()
            if not line:
                continue

            serial_number, _, name = line.partition(",")
            devices.append(
                JrkDeviceInfo(
                    serial_number=serial_number.strip(),
                    name=name.strip() or "Jrk G2",
                )
            )
        return devices

    @classmethod
    def _resolve_device_info(cls, device_serial: Optional[str]) -> JrkDeviceInfo:
        """Resolve the USB serial number to use for future `jrk2cmd` calls."""
        devices = cls.list_devices()

        if device_serial:
            for device in devices:
                if device.serial_number == device_serial:
                    return device
            raise JrkError(
                f"No se encontró un Jrk G2 con serial '{device_serial}'."
            )

        if not devices:
            raise JrkError("No se detectó ningún Jrk G2 por USB.")

        if len(devices) > 1:
            serials = ", ".join(device.serial_number for device in devices)
            raise JrkError(
                "Hay múltiples Jrk G2 conectados. "
                f"Configura el parámetro device_serial. Disponibles: {serials}"
            )

        return devices[0]

    @staticmethod
    def _run_cli(*args: str) -> str:
        """Execute `jrk2cmd` and return its stdout."""
        cmd = ["jrk2cmd", *map(str, args)]
        try:
            completed = subprocess.run(
                cmd,
                check=True,
                text=True,
                capture_output=True,
            )
            return completed.stdout
        except subprocess.CalledProcessError as exc:
            msg = (exc.stdout or exc.stderr or str(exc)).strip()
            raise JrkError(msg) from exc
        except FileNotFoundError as exc:
            raise JrkError("jrk2cmd no está instalado o no está en PATH.") from exc

    def _run(self, *args: str) -> str:
        """Execute `jrk2cmd` against the selected USB device."""
        return self._run_cli(*self._device_args, *args)

    def set_target(self, target: int, clear_errors: bool = False) -> None:
        """Send a target value clamped to the valid 0-4095 Jrk range."""
        t = max(self.MIN_TARGET, min(self.MAX_TARGET, int(target)))
        args: List[str] = []
        if clear_errors:
            args.append("--clear-errors")
        args.extend(["--target", str(t)])
        self._run(*args)

    def set_speed(self, speed: int, clear_errors: bool = False) -> None:
        """Set a centered speed command in the range -2048 to 2047."""
        s = max(self.MIN_SPEED, min(self.MAX_SPEED, int(speed)))
        self.set_target(self.CENTER_TARGET + s, clear_errors=clear_errors)

    def stop(self) -> None:
        """Stop the motor output immediately."""
        self._run("--stop")

    def clear_errors(self) -> None:
        """Clear the latched Jrk error flags."""
        self._run("--clear-errors")

    def run(self) -> None:
        """Resume motor output after a previous stop command."""
        self._run("--run")

    def get_status(self) -> Dict[str, Any]:
        """Return the raw YAML-like status document emitted by `jrk2cmd`."""
        return yaml.safe_load(self._run("--status", "--full"))

    def get_status_summary(self) -> JrkStatus:
        """Return a normalized Jrk status snapshot with numeric values parsed."""
        status = self.get_status()
        return JrkStatus(
            target=self._require_int(status, "Target"),
            feedback=self._require_int(status, "Feedback"),
            scaled_feedback=self._require_int(status, "Scaled feedback"),
            error=self._require_int(status, "Error"),
            duty_cycle_target=self._require_int(status, "Duty cycle target"),
            duty_cycle=self._require_int(status, "Duty cycle"),
            current_ma=self._require_float(status, "Current"),
            vin_voltage=self._require_float(status, "VIN voltage"),
            overall_status=str(status.get("Overall status", "")),
            stopping_errors=self._coerce_text_tuple(
                status.get("Errors currently stopping the motor", [])
            ),
        )

    def get_target(self) -> int:
        """Read the current Jrk target."""
        return self.get_status_summary().target

    def get_feedback(self) -> int:
        """Read the raw Jrk feedback value."""
        return self.get_status_summary().feedback

    def get_scaled_feedback(self) -> int:
        """Read the scaled Jrk feedback value."""
        return self.get_status_summary().scaled_feedback

    def get_command_port(self) -> str:
        """Return the Jrk USB command-port path."""
        return self._run("--cmd-port").strip()

    def get_ttl_port(self) -> str:
        """Return the Jrk TTL serial-port path."""
        return self._run("--ttl-port").strip()

    @staticmethod
    def _require_int(status: Dict[str, Any], key: str) -> int:
        """Extract an integer from a Jrk status field."""
        return int(round(JrkUsb._require_float(status, key)))

    @staticmethod
    def _require_float(status: Dict[str, Any], key: str) -> float:
        """Extract a float from a Jrk status field, removing human-readable units."""
        if key not in status:
            raise JrkError(f"El estado del Jrk no incluye el campo '{key}'.")

        value = status[key]
        if isinstance(value, (int, float)):
            return float(value)

        match = re.search(r"[-+]?\d+(?:\.\d+)?", str(value))
        if match is None:
            raise JrkError(
                f"No se pudo convertir el campo '{key}' del Jrk a número: {value!r}"
            )
        return float(match.group(0))

    @staticmethod
    def _coerce_text_tuple(value: Any) -> tuple[str, ...]:
        """Normalize a status field into a tuple of strings."""
        if value in (None, ""):
            return ()
        if isinstance(value, list):
            return tuple(str(item) for item in value)
        return (str(value),)
