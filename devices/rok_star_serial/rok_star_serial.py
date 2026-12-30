import threading
import time
from dataclasses import dataclass, field

import serial
import serial.tools.list_ports

from devices.vehicle import Vehicle
from server.settings import OptionFields, OptionSchema, VehicleTypeSchema

# TODO: Cleanup Thread Code
# TODO: Auto Device Detection
# TODO: Parse Received ACKs
# TODO: General Cleanup


@dataclass(frozen=True)
class RokStarSerialSettings(OptionFields):
    """Options for connecting to a Rok Star Serial device."""

    serial_port: OptionSchema = field(
        default_factory=lambda: OptionSchema(
            default="auto",
            label="Serial Port",
            description="COM port, device path, or 'auto' for automatic port detection.",
        )
    )


class RokStarSerial(Vehicle):
    """
    Device type/vehicle class for Rok Star devices that are controlled over serial.
    https://github.com/stepstools/ROK-Star-XIAO-IR
    """

    type = "rok_star_serial"
    settings_schema = VehicleTypeSchema(
        key=type,
        label="Rok Star Serial",
        max_key=255,
        options=RokStarSerialSettings(),
    )
    serial = None
    serial_sequence = 0

    _receive_thread = None
    _transmit_thread = None
    transmit_event = threading.Event()

    def __init__(self, play_manager, config, id, name, logger):
        super().__init__(play_manager, config, id, name, logger)

    def connect_serial(self):
        """
        Establishes a serial connection to the Rok Star serial device if not already connected.
        """
        if RokStarSerial.serial is None:
            try:
                if self.config["serial_port"] == "auto":
                    device_found = False
                    for port in serial.tools.list_ports.comports():
                        if port.vid == 0x303A:  # ESP32 VID
                            RokStarSerial.serial = serial.Serial(port.device, 1000000, write_timeout=5)
                            print(f" * Auto detected and connected to Rok Star serial device at '{port.device}'")
                            device_found = True
                            break
                    if not device_found:
                        self.logger.error("Failed to auto detect Rok Star serial device")
                        return False
                else:
                    RokStarSerial.serial = serial.Serial(self.config["serial_port"], 1000000)
                    print(f" * Connected to Rok Star serial device at '{self.config['serial_port']}'")

                if RokStarSerial._receive_thread is None or not RokStarSerial._receive_thread.is_alive():
                    RokStarSerial._receive_thread = threading.Thread(target=self._receive_packet_loop, daemon=True)
                    RokStarSerial._receive_thread.start()
                elif RokStarSerial._receive_thread is threading.Thread and RokStarSerial._receive_thread.is_alive():
                    RokStarSerial._receive_thread.restart()

                if RokStarSerial._transmit_thread is None or not RokStarSerial._transmit_thread.is_alive():
                    RokStarSerial._transmit_thread = threading.Thread(target=self._transmit_packet_loop, daemon=True)
                    RokStarSerial._transmit_thread.start()
                elif RokStarSerial._transmit_thread is threading.Thread and RokStarSerial._transmit_thread.is_alive():
                    RokStarSerial._transmit_thread.restart()

                return True
            except serial.SerialException as e:
                self.logger.error(f"Cannot connect to Rok Star serial device at '{self.config['serial_port']}'")
                self.logger.debug(e)
                return False
        else:
            return True

    def encode_controls(self, controls):
        """
        Encodes vehicle controls into two bytes for serial transmission.

        Byte 1: | Y | X | B |  A  | R | L | D  | U  |
        Byte 2: | 0 | 0 | 0 | HEY | 2 | 1 | RT | LT |

        Args:
            controls (set[str]): Active controls for this vehicle.

        Returns:
            tuple[int, int]: Two bytes representing the player state.
        """
        up = "DPAD_UP" in controls
        down = "DPAD_DOWN" in controls
        left = "DPAD_LEFT" in controls
        right = "DPAD_RIGHT" in controls

        b_a = "A_BUTTON" in controls
        b_b = "B_BUTTON" in controls
        b_x = "X_BUTTON" in controls
        b_y = "Y_BUTTON" in controls

        b_rt = "RIGHT_TRIGGER" in controls
        b_lt = "LEFT_TRIGGER" in controls

        b_1 = "EXTRA_1" in controls
        b_2 = "EXTRA_2" in controls

        b_hey = ("EXTRA_1" in controls) and ("EXTRA_2" in controls) and ("DPAD_LEFT" in controls) and ("DPAD_RIGHT" in controls)

        byte1 = (b_y << 7) | (b_x << 6) | (b_b << 5) | (b_a << 4) | (right << 3) | (left << 2) | (down << 1) | up
        byte2 = (b_hey << 4) | (b_2 << 3) | (b_1 << 2) | (b_rt << 1) | b_lt

        return byte1, byte2

    def compute_crc8(self, data: bytearray) -> int:
        """
        Calculates CRC-8 based on input data, polynomial 0x07, initial value 0.
        """
        crc = 0
        for byte in data:
            crc ^= byte
            for _ in range(8):
                top_bit_set = bool(crc & 0x80)
                crc = (crc << 1) & 0xFF
                if top_bit_set:
                    crc ^= 0x07
        return crc

    def control(self):
        """
        Signals to the transmit thread that a packet should be sent.
        """
        if not self.connect_serial():
            return
        RokStarSerial.transmit_event.set()

    def send_packet(self, packet):
        """
        Sends a packet via serial.

        Args:
            packet (bytearray): The packet to transmit.
        """
        if not self.connect_serial():
            return

        try:
            if RokStarSerial.serial is not None:
                RokStarSerial.serial.write(packet)
                self.logger.debug(f"RokStarSerial - Sent: {packet}")
            else:
                self.logger.error("Connection to Rok Star serial device is not established")

        except serial.SerialException as e:
            self.logger.debug(e)
            self.logger.error(f"Cannot connect to Rok Star serial device at '{self.config['serial_port']}'")
            RokStarSerial.serial = None

    def _receive_packet_loop(self):
        """
        Continuously receives response packets from serial in a background thread.
        """
        while RokStarSerial.serial is not None:
            try:
                if RokStarSerial.serial.in_waiting >= 3:
                    raw = RokStarSerial.serial.read(RokStarSerial.serial.in_waiting)
                    start = raw.rfind(0x5A)
                    self.logger.debug(f"Received Reply: '{raw[start : start + 2]}'")

            except (serial.SerialException, OSError) as e:
                self.logger.debug(e)
                self.logger.error(f"Cannot connect to Rok Star serial device at '{self.config['serial_port']}'")
                RokStarSerial.serial = None

            time.sleep(0.1)

    def _transmit_packet_loop(self):
        """
        Sends control packet when commanded by control(), but at least every second.
        """
        while RokStarSerial.serial is not None:
            RokStarSerial.transmit_event.wait(timeout=1)
            RokStarSerial.transmit_event.clear()

            RokStarSerial.serial_sequence = (RokStarSerial.serial_sequence + 1) % 256
            packet = bytearray([0xA5, RokStarSerial.serial_sequence & 0xFF, 0x00])
            num_vehicles = 0
            for vehicle in self.play_manager.vehicles:
                if vehicle.type == self.type and vehicle.id < 255 and num_vehicles < 32:
                    num_vehicles += 1
                    byte1, byte2 = self.encode_controls(vehicle.controls)
                    packet.extend([vehicle.id, byte1, byte2])
            packet[2] = num_vehicles
            packet.append(self.compute_crc8(packet))
            self.send_packet(packet)
