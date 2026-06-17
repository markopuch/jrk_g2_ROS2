#!/usr/bin/env python3
"""ROS 2 node that bridges a Pololu Jrk G2 controller with ROS topics."""

from __future__ import annotations

import rclpy
from rclpy.node import Node
from std_msgs.msg import Float32, Int32, String

from jrk_ros2.jrk_g2_lib.jrk_usb import JrkError, JrkStatus, JrkUsb


class JrkNode(Node):
    """Publish Jrk telemetry and accept target commands from ROS 2."""

    def __init__(self) -> None:
        super().__init__("jrk_node")

        self.declare_parameter("device_serial", "")
        self.declare_parameter("poll_hz", 10.0)
        self.declare_parameter("send_target_on_start", False)
        self.declare_parameter("target_on_start", 0)
        self.declare_parameter("clear_errors_on_start", True)
        self.declare_parameter("clear_errors_on_target", True)
        self.declare_parameter("stop_on_shutdown", True)

        device_serial = str(self.get_parameter("device_serial").value).strip() or None
        poll_hz = max(float(self.get_parameter("poll_hz").value), 1.0)
        self._send_target_on_start = bool(
            self.get_parameter("send_target_on_start").value
        )
        self._target_on_start = int(self.get_parameter("target_on_start").value)
        self._clear_on_start = bool(self.get_parameter("clear_errors_on_start").value)
        self._clear_on_target = bool(
            self.get_parameter("clear_errors_on_target").value
        )
        self._stop_on_shutdown = bool(self.get_parameter("stop_on_shutdown").value)
        self._last_poll_error_log_ns = 0
        self._shutdown_complete = False

        self.jrk = JrkUsb(device_serial)
        self._log_connection_details()

        self.feedback_pub = self.create_publisher(Int32, "jrk/feedback", 10)
        self.scaled_feedback_pub = self.create_publisher(Int32, "jrk/scaled_feedback", 10)
        self.target_echo_pub = self.create_publisher(Int32, "jrk/target_echo", 10)
        self.error_pub = self.create_publisher(Int32, "jrk/error", 10)
        self.duty_cycle_target_pub = self.create_publisher(
            Int32, "jrk/duty_cycle_target", 10
        )
        self.duty_cycle_pub = self.create_publisher(Int32, "jrk/duty_cycle", 10)
        self.current_ma_pub = self.create_publisher(Float32, "jrk/current_ma", 10)
        self.vin_voltage_pub = self.create_publisher(Float32, "jrk/vin_voltage", 10)
        self.status_text_pub = self.create_publisher(String, "jrk/status_text", 10)
        self.stopping_errors_pub = self.create_publisher(
            String, "jrk/errors_stopping_motor", 10
        )

        self.create_subscription(Int32, "jrk/target", self.on_target, 10)

        self._initialize_controller()

        period = 1.0 / poll_hz
        self.create_timer(period, self.poll_status)

    def _log_connection_details(self) -> None:
        """Log the detected Jrk model, serial number, and exposed USB ports."""
        self.get_logger().info(
            "Connected to %s (serial %s)"
            % (
                self.jrk.device_info.name,
                self.jrk.device_info.serial_number,
            )
        )
        try:
            self.get_logger().info(
                "Command port: %s | TTL port: %s"
                % (self.jrk.get_command_port(), self.jrk.get_ttl_port())
            )
        except JrkError as exc:
            self.get_logger().warning(f"No se pudieron leer los puertos del Jrk: {exc}")

    def _initialize_controller(self) -> None:
        """Apply startup options and log the initial controller status."""
        try:
            if self._clear_on_start:
                self.jrk.clear_errors()

            if self._send_target_on_start:
                self.jrk.set_target(
                    self._target_on_start,
                    clear_errors=self._clear_on_start,
                )
                self.get_logger().info(
                    f"Target inicial enviado: {self._target_on_start}"
                )

            status = self.jrk.get_status_summary()
            self.get_logger().info(f"Estado inicial del Jrk: {status.overall_status}")
        except JrkError as exc:
            self.get_logger().warning(f"No se pudo inicializar el Jrk: {exc}")

    def on_target(self, msg: Int32) -> None:
        """Forward target commands from ROS 2 to the Jrk controller."""
        clamped_target = max(0, min(4095, int(msg.data)))
        if clamped_target != int(msg.data):
            self.get_logger().warning(
                f"Target fuera de rango ({msg.data}), se limita a {clamped_target}"
            )
        try:
            self.jrk.set_target(
                clamped_target,
                clear_errors=self._clear_on_target,
            )
        except JrkError as exc:
            self.get_logger().error(
                f"Error enviando target {clamped_target} al Jrk: {exc}"
            )

    def poll_status(self) -> None:
        """Read Jrk telemetry and publish it to ROS 2 topics."""
        try:
            status = self.jrk.get_status_summary()
            self._publish_status(status)
        except JrkError as exc:
            self._throttled_poll_warning(exc)

    def safe_shutdown(self) -> None:
        """Stop the controller before shutdown when configured to do so."""
        if self._shutdown_complete:
            return

        self._shutdown_complete = True
        if not self._stop_on_shutdown:
            return

        try:
            self.jrk.stop()
        except JrkError as exc:
            if rclpy.ok():
                self.get_logger().warning(f"No se pudo parar el motor al salir: {exc}")

    def _publish_status(self, status: JrkStatus) -> None:
        """Publish the latest Jrk telemetry snapshot."""
        self._publish_int(self.feedback_pub, status.feedback)
        self._publish_int(self.scaled_feedback_pub, status.scaled_feedback)
        self._publish_int(self.target_echo_pub, status.target)
        self._publish_int(self.error_pub, status.error)
        self._publish_int(self.duty_cycle_target_pub, status.duty_cycle_target)
        self._publish_int(self.duty_cycle_pub, status.duty_cycle)
        self._publish_float(self.current_ma_pub, status.current_ma)
        self._publish_float(self.vin_voltage_pub, status.vin_voltage)
        self._publish_text(self.status_text_pub, status.overall_status)
        self._publish_text(
            self.stopping_errors_pub,
            ", ".join(status.stopping_errors) if status.stopping_errors else "none",
        )

    def _throttled_poll_warning(self, exc: JrkError) -> None:
        """Avoid spamming warnings when the controller is temporarily unavailable."""
        now_ns = self.get_clock().now().nanoseconds
        if now_ns - self._last_poll_error_log_ns >= 5_000_000_000:
            self.get_logger().warning(f"No se pudo leer estado del Jrk: {exc}")
            self._last_poll_error_log_ns = now_ns

    @staticmethod
    def _publish_int(publisher, value: int) -> None:
        """Publish an integer telemetry value."""
        msg = Int32()
        msg.data = int(value)
        publisher.publish(msg)

    @staticmethod
    def _publish_float(publisher, value: float) -> None:
        """Publish a floating-point telemetry value."""
        msg = Float32()
        msg.data = float(value)
        publisher.publish(msg)

    @staticmethod
    def _publish_text(publisher, value: str) -> None:
        """Publish a string telemetry value."""
        msg = String()
        msg.data = str(value)
        publisher.publish(msg)


def main(args=None) -> None:
    """Start the ROS 2 Jrk node."""
    rclpy.init(args=args)
    node = None
    try:
        node = JrkNode()
        rclpy.spin(node)
    except KeyboardInterrupt:
        pass
    finally:
        if node is not None:
            node.safe_shutdown()
            node.destroy_node()
        if rclpy.ok():
            rclpy.shutdown()
