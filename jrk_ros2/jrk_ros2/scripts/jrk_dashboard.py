#!/usr/bin/env python3
"""Desktop dashboard for monitoring and commanding a Pololu Jrk G2."""

from __future__ import annotations

import argparse
import tkinter as tk
from tkinter import messagebox, ttk

from jrk_ros2.jrk_g2_lib.jrk_usb import JrkError, JrkStatus, JrkUsb


class JrkDashboard:
    """Display live Jrk telemetry and let the user send speed commands."""

    def __init__(
        self,
        root: tk.Tk,
        device_serial: str = "",
        poll_ms: int = 250,
    ) -> None:
        self.root = root
        self.root.title("Pololu Jrk G2 Dashboard")
        self.root.geometry("920x620")
        self.root.minsize(820, 560)

        self.poll_ms = max(int(poll_ms), 100)
        self.controller: JrkUsb | None = None
        self.connected = False
        self._poll_job: str | None = None
        self._suspend_slider_callback = False

        self.device_serial_var = tk.StringVar(value=device_serial)
        self.connection_var = tk.StringVar(value="Disconnected")
        self.device_name_var = tk.StringVar(value="-")
        self.command_port_var = tk.StringVar(value="-")
        self.ttl_port_var = tk.StringVar(value="-")
        self.status_var = tk.StringVar(value="Ready")
        self.clear_errors_var = tk.BooleanVar(value=True)

        self.speed_var = tk.IntVar(value=0)
        self.target_preview_var = tk.StringVar(
            value=str(JrkUsb.CENTER_TARGET + self.speed_var.get())
        )

        self.telemetry_vars = {
            "target": tk.StringVar(value="-"),
            "speed": tk.StringVar(value="-"),
            "feedback": tk.StringVar(value="-"),
            "scaled_feedback": tk.StringVar(value="-"),
            "error": tk.StringVar(value="-"),
            "duty_cycle_target": tk.StringVar(value="-"),
            "duty_cycle": tk.StringVar(value="-"),
            "current_ma": tk.StringVar(value="-"),
            "vin_voltage": tk.StringVar(value="-"),
            "overall_status": tk.StringVar(value="-"),
            "stopping_errors": tk.StringVar(value="-"),
        }

        self._build_ui()
        self._set_controls_state(False)
        self.root.protocol("WM_DELETE_WINDOW", self._on_close)
        self.root.after(150, self.connect)

    def _build_ui(self) -> None:
        """Create the Tk desktop interface."""
        self.root.columnconfigure(0, weight=1)
        self.root.rowconfigure(1, weight=1)

        self.connection_frame = ttk.Frame(self.root, padding=12)
        self.connection_frame.grid(row=0, column=0, sticky="ew")
        self.connection_frame.columnconfigure(1, weight=1)

        ttk.Label(self.connection_frame, text="Device serial").grid(
            row=0, column=0, sticky="w", padx=(0, 8)
        )
        ttk.Entry(
            self.connection_frame,
            textvariable=self.device_serial_var,
            width=18,
        ).grid(row=0, column=1, sticky="ew")

        ttk.Button(
            self.connection_frame,
            text="Connect",
            command=self.connect,
        ).grid(row=0, column=2, padx=(12, 6))
        ttk.Button(
            self.connection_frame,
            text="Disconnect",
            command=self.disconnect,
        ).grid(row=0, column=3)

        body = ttk.Frame(self.root, padding=(12, 0, 12, 8))
        body.grid(row=1, column=0, sticky="nsew")
        body.columnconfigure(0, weight=3)
        body.columnconfigure(1, weight=2)
        body.rowconfigure(0, weight=1)

        control_frame = ttk.LabelFrame(body, text="Speed Control", padding=12)
        control_frame.grid(row=0, column=0, sticky="nsew", padx=(0, 8))
        control_frame.columnconfigure(0, weight=1)

        ttk.Label(
            control_frame,
            textvariable=self.speed_var,
            font=("TkDefaultFont", 18, "bold"),
        ).grid(row=0, column=0, sticky="w")

        ttk.Label(
            control_frame,
            textvariable=self.target_preview_var,
            foreground="#4c4c4c",
        ).grid(row=1, column=0, sticky="w", pady=(2, 12))

        self.speed_scale = ttk.Scale(
            control_frame,
            from_=JrkUsb.MIN_SPEED,
            to=JrkUsb.MAX_SPEED,
            orient="horizontal",
            command=self._on_slider_changed,
        )
        self.speed_scale.grid(row=2, column=0, sticky="ew", pady=(0, 12))

        entry_row = ttk.Frame(control_frame)
        entry_row.grid(row=3, column=0, sticky="ew")
        entry_row.columnconfigure(0, weight=1)
        ttk.Entry(
            entry_row,
            textvariable=self.speed_var,
            justify="center",
            width=12,
        ).grid(row=0, column=0, sticky="w")
        ttk.Button(
            entry_row,
            text="Apply speed",
            command=self._apply_entry,
        ).grid(row=0, column=1, padx=(8, 0))

        actions = ttk.Frame(control_frame)
        actions.grid(row=4, column=0, sticky="ew", pady=(12, 0))
        actions.columnconfigure((0, 1, 2), weight=1)
        ttk.Button(actions, text="Center", command=self.center_speed).grid(
            row=0, column=0, padx=4, sticky="ew"
        )
        ttk.Button(actions, text="Hard stop", command=self.hard_stop).grid(
            row=0, column=1, padx=4, sticky="ew"
        )
        ttk.Button(actions, text="Clear errors", command=self.clear_errors).grid(
            row=0, column=2, padx=4, sticky="ew"
        )

        ttk.Checkbutton(
            control_frame,
            text="Clear errors on send",
            variable=self.clear_errors_var,
        ).grid(row=5, column=0, sticky="w", pady=(12, 0))

        ttk.Label(
            control_frame,
            text="Speed command maps to target = 2048 + speed.",
            foreground="#4c4c4c",
        ).grid(row=6, column=0, sticky="w", pady=(8, 0))

        telemetry_frame = ttk.LabelFrame(body, text="Live Telemetry", padding=12)
        telemetry_frame.grid(row=0, column=1, sticky="nsew")
        telemetry_frame.columnconfigure(1, weight=1)

        rows = [
            ("Connection", self.connection_var),
            ("Device", self.device_name_var),
            ("Command port", self.command_port_var),
            ("TTL port", self.ttl_port_var),
            ("Target", self.telemetry_vars["target"]),
            ("Speed cmd", self.telemetry_vars["speed"]),
            ("Feedback", self.telemetry_vars["feedback"]),
            ("Scaled feedback", self.telemetry_vars["scaled_feedback"]),
            ("Error", self.telemetry_vars["error"]),
            ("Duty cycle target", self.telemetry_vars["duty_cycle_target"]),
            ("Duty cycle", self.telemetry_vars["duty_cycle"]),
            ("Current", self.telemetry_vars["current_ma"]),
            ("VIN", self.telemetry_vars["vin_voltage"]),
            ("Motor stop errors", self.telemetry_vars["stopping_errors"]),
            ("Overall status", self.telemetry_vars["overall_status"]),
        ]

        for row, (label, variable) in enumerate(rows):
            ttk.Label(telemetry_frame, text=label).grid(
                row=row,
                column=0,
                sticky="w",
                pady=2,
                padx=(0, 12),
            )
            ttk.Label(
                telemetry_frame,
                textvariable=variable,
                wraplength=250,
                justify="left",
            ).grid(row=row, column=1, sticky="w", pady=2)

        footer = ttk.Frame(self.root, padding=(12, 4, 12, 12))
        footer.grid(row=2, column=0, sticky="ew")
        footer.columnconfigure(0, weight=1)
        ttk.Label(
            footer,
            textvariable=self.status_var,
            relief="sunken",
            anchor="w",
        ).grid(row=0, column=0, sticky="ew")

    def _set_controls_state(self, enabled: bool) -> None:
        """Enable or disable the command widgets."""
        state = "!disabled" if enabled else "disabled"
        for child in self.root.winfo_children():
            self._set_state_recursive(child, state)

        for widget in self.connection_frame.winfo_children():
            widget.state(["!disabled"])

    def _set_state_recursive(self, widget, state: str) -> None:
        """Apply the Tk state recursively to child widgets."""
        if isinstance(widget, ttk.Widget):
            try:
                widget.state([state])
            except tk.TclError:
                pass
        for child in widget.winfo_children():
            self._set_state_recursive(child, state)

    def connect(self) -> None:
        """Connect to the selected Jrk device."""
        self.disconnect(show_status=False)
        try:
            requested_serial = self.device_serial_var.get().strip() or None
            self.controller = JrkUsb(requested_serial)

            self.connected = True
            self.device_serial_var.set(self.controller.device_info.serial_number)
            self.connection_var.set("Connected")
            self.device_name_var.set(self.controller.device_info.name)
            self.command_port_var.set(self.controller.get_command_port())
            self.ttl_port_var.set(self.controller.get_ttl_port())
            self.status_var.set(
                f"Connected to {self.controller.device_info.serial_number}"
            )
            self._set_controls_state(True)

            status = self.controller.get_status_summary()
            self._update_speed_widgets(status.target - JrkUsb.CENTER_TARGET)
            self._update_telemetry(status)
            self._schedule_poll()
        except Exception as exc:
            self._clear_poll_job()
            self.controller = None
            self.connected = False
            self.connection_var.set("Disconnected")
            self.device_name_var.set("-")
            self.command_port_var.set("-")
            self.ttl_port_var.set("-")
            self.status_var.set(f"Connection failed: {exc}")
            self._set_controls_state(False)
            messagebox.showerror("Connection error", str(exc))

    def disconnect(self, show_status: bool = True) -> None:
        """Disconnect from the Jrk controller."""
        self._clear_poll_job()

        if self.controller is not None:
            try:
                self.controller.stop()
            except JrkError:
                pass

        self.controller = None
        self.connected = False
        self.connection_var.set("Disconnected")
        self.device_name_var.set("-")
        self.command_port_var.set("-")
        self.ttl_port_var.set("-")
        if show_status:
            self.status_var.set("Disconnected")
        self._set_controls_state(False)

    def _schedule_poll(self) -> None:
        """Schedule the next telemetry poll."""
        self._clear_poll_job()
        self._poll_job = self.root.after(self.poll_ms, self._poll_telemetry)

    def _clear_poll_job(self) -> None:
        """Cancel any outstanding telemetry poll timer."""
        if self._poll_job is not None:
            self.root.after_cancel(self._poll_job)
            self._poll_job = None

    def _poll_telemetry(self) -> None:
        """Refresh the telemetry panel from the Jrk controller."""
        if not self.connected or self.controller is None:
            return

        try:
            status = self.controller.get_status_summary()
            self._update_telemetry(status)
        except Exception as exc:
            self.status_var.set(f"Telemetry read failed: {exc}")
        finally:
            if self.connected:
                self._schedule_poll()

    def _update_telemetry(self, status: JrkStatus) -> None:
        """Render the latest Jrk telemetry in the desktop interface."""
        speed_command = status.target - JrkUsb.CENTER_TARGET
        self.telemetry_vars["target"].set(str(status.target))
        self.telemetry_vars["speed"].set(str(speed_command))
        self.telemetry_vars["feedback"].set(str(status.feedback))
        self.telemetry_vars["scaled_feedback"].set(str(status.scaled_feedback))
        self.telemetry_vars["error"].set(str(status.error))
        self.telemetry_vars["duty_cycle_target"].set(str(status.duty_cycle_target))
        self.telemetry_vars["duty_cycle"].set(str(status.duty_cycle))
        self.telemetry_vars["current_ma"].set(f"{status.current_ma:.0f} mA")
        self.telemetry_vars["vin_voltage"].set(f"{status.vin_voltage:.3f} V")
        self.telemetry_vars["overall_status"].set(status.overall_status or "-")
        self.telemetry_vars["stopping_errors"].set(
            ", ".join(status.stopping_errors) if status.stopping_errors else "none"
        )

    def _on_slider_changed(self, raw_value: str) -> None:
        """Send a speed command when the slider changes."""
        if self._suspend_slider_callback:
            return

        value = int(float(raw_value))
        self._update_speed_widgets(value)
        self._send_speed(value)

    def _apply_entry(self) -> None:
        """Apply a speed value typed manually in the entry widget."""
        value = self._clamp_speed(self.speed_var.get())
        self._update_speed_widgets(value)
        self._send_speed(value)

    def _send_speed(self, value: int) -> None:
        """Send a centered speed command to the Jrk controller."""
        if not self.connected or self.controller is None:
            return

        try:
            self.controller.set_speed(
                value,
                clear_errors=bool(self.clear_errors_var.get()),
            )
            self.status_var.set(
                f"Speed command sent: {value} (target {JrkUsb.CENTER_TARGET + value})"
            )
        except Exception as exc:
            self.status_var.set(f"Failed to send speed: {exc}")

    def center_speed(self) -> None:
        """Center the slider and send a zero-speed command."""
        self._update_speed_widgets(0)
        self._send_speed(0)

    def hard_stop(self) -> None:
        """Send a stop command to the Jrk controller."""
        if not self.connected or self.controller is None:
            return

        try:
            self.controller.stop()
            self._update_speed_widgets(0)
            self.status_var.set("Hard stop command sent")
        except Exception as exc:
            self.status_var.set(f"Failed to send hard stop: {exc}")

    def clear_errors(self) -> None:
        """Clear the current Jrk error flags."""
        if not self.connected or self.controller is None:
            return

        try:
            self.controller.clear_errors()
            self.status_var.set("Jrk errors cleared")
            self._poll_telemetry()
        except Exception as exc:
            self.status_var.set(f"Failed to clear errors: {exc}")

    def _update_speed_widgets(self, value: int) -> None:
        """Keep the slider, entry, and target preview synchronized."""
        clamped = self._clamp_speed(value)
        self._suspend_slider_callback = True
        self.speed_var.set(clamped)
        self.target_preview_var.set(str(JrkUsb.CENTER_TARGET + clamped))
        self.speed_scale.set(clamped)
        self._suspend_slider_callback = False

    @staticmethod
    def _clamp_speed(value: int) -> int:
        """Clamp the user speed command to the Jrk supported range."""
        return max(JrkUsb.MIN_SPEED, min(JrkUsb.MAX_SPEED, int(value)))

    def _on_close(self) -> None:
        """Close the dashboard cleanly."""
        self.disconnect(show_status=False)
        self.root.destroy()


def main() -> None:
    """Launch the Tk dashboard."""
    parser = argparse.ArgumentParser(description="Desktop dashboard for Pololu Jrk G2")
    parser.add_argument(
        "-d",
        "--device-serial",
        default="",
        help="USB serial of the Jrk device. Leave empty to auto-select one.",
    )
    parser.add_argument(
        "--poll-ms",
        type=int,
        default=250,
        help="Telemetry refresh period in milliseconds.",
    )
    args = parser.parse_args()

    root = tk.Tk()
    style = ttk.Style()
    if "clam" in style.theme_names():
        style.theme_use("clam")

    JrkDashboard(root, device_serial=args.device_serial, poll_ms=args.poll_ms)
    root.mainloop()


if __name__ == "__main__":
    main()
