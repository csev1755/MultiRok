import threading
import time

import serial
import serial.tools.list_ports

from devices.vehicle import Vehicle

# TODO: Button 1 and 2 Implementation in Frontend
# TODO: Serial Send Thread for Continuous Sending


class RokStarSerial(Vehicle):
    """
    Device type/vehicle class for Rok Star devices that are controlled over serial.
    https://github.com/stepstools/ROK-Star-XIAO-IR
    """

    type = "rok_star_serial"
    num_rs_vehicles = 0
    serial = None
    serial_sequence = 0
    _receive_thread = None

    def __init__(self, play_manager, config, id, name, logger):
        super().__init__(play_manager, config, id, name, logger)
        RokStarSerial.num_rs_vehicles += 1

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
                            RokStarSerial.serial = serial.Serial(port.device, 1000000)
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

        b_1 = "1_BUTTON" in controls
        b_2 = "2_BUTTON" in controls

        b_hey = ("DPAD_UP" in controls) and ("DPAD_DOWN" in controls) and ("DPAD_LEFT" in controls) and ("DPAD_RIGHT" in controls)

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
        Constructs and sends a packet containing the state of all players to the serial device.
        """
        RokStarSerial.serial_sequence = (RokStarSerial.serial_sequence + 1) % 256
        packet = bytearray([0xA5, RokStarSerial.serial_sequence & 0xFF, RokStarSerial.num_rs_vehicles])
        for vehicle in self.play_manager.vehicles:
            if vehicle.type == self.type:
                byte1, byte2 = self.encode_controls(vehicle.controls)
                packet.extend([vehicle.id, byte1, byte2])
        packet.append(self.compute_crc8(packet))
        self.send_packet(packet)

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

            time.sleep(0.01)
