import threading
import time
from dataclasses import dataclass, field

import serial
import serial.tools.list_ports

from devices.vehicle import Vehicle
from settings_schema import OptionFields, OptionSchema, VehicleTypeSchema


@dataclass(frozen=True)
class SmartPortSerialSettings(OptionFields):
    """Options for connecting to a Smart Port Serial device."""

    serial_port: OptionSchema = field(
        default_factory=lambda: OptionSchema(
            default="auto",
            label="Serial Port",
            description="COM port, device path, or 'auto' for automatic port detection.",
        )
    )
    enable_wifi: OptionSchema = field(
        default_factory=lambda: OptionSchema(
            type="bool",
            default=False,
            label="Enable WiFi",
            description="WiFi/webserver remain on when selected (for applicable device types).",
        )
    )


class SmartPortSerial(Vehicle):
    """
    Device type/vehicle class for Smart Port devices that are controlled over serial.
    https://github.com/stepstools/Rokenbok-Smart-Port-Arduino
    https://github.com/stepstools/Rokenbok-Smart-Port-WiFi
    """

    type = "smart_port_serial"
    settings_schema = VehicleTypeSchema(
        key=type,
        label="Smart Port Serial",
        max_key=15,
        options=SmartPortSerialSettings(),
    )
    serial = None
    _receive_thread = None

    sp_status = 0  # 0 = SP Not Connected, 1 = SP Connected
    sp_player_ids = []  # [V1, V2, V3, V4, P1, P2, P3, P4, D1, D2, D3, D4]
    sp_selects = []  # [V1, V2, V3, V4, P1, P2, P3, P4, D1, D2, D3, D4]

    def __init__(self, play_manager, config, id, name, logger):
        super().__init__(play_manager, config, id, name, logger)

    def connect_serial(self):
        """
        Establishes a serial connection to the Smart Port serial device if not already connected.
        """
        if SmartPortSerial.serial is None:
            try:
                if self.config["serial_port"] == "auto":
                    device_found = False
                    for port in serial.tools.list_ports.comports():
                        if port.vid in [0x2341, 0x1A86, 0x239A, 0x1B4F, 0x303A]:  # Common Arduino and ESP32 VIDs
                            SmartPortSerial.serial = serial.Serial(port.device, 1000000)
                            print(f" * Auto detected and connected to Smart Port serial device at '{port.device}'")
                            device_found = True
                            break
                    if not device_found:
                        self.logger.error("Failed to auto detect Smart Port serial device")
                        return False
                else:
                    SmartPortSerial.serial = serial.Serial(self.config["serial_port"], 1000000)
                    print(f" * Connected to Smart Port serial device at '{self.config['serial_port']}'")

                if SmartPortSerial._receive_thread is None or not SmartPortSerial._receive_thread.is_alive():
                    SmartPortSerial._receive_thread = threading.Thread(target=self._receive_packet_loop, daemon=True)
                    SmartPortSerial._receive_thread.start()
                elif SmartPortSerial._receive_thread is threading.Thread and SmartPortSerial._receive_thread.is_alive():
                    SmartPortSerial._receive_thread.restart()

                return True
            except serial.SerialException as e:
                self.logger.error(f"Cannot connect to Smart Port serial device at '{self.config['serial_port']}'")
                self.logger.debug(e)
                return False
        else:
            return True

    def send_configuration(self):
        """
        Sends configuration bytes to the serial device using send_packet().
        """
        packet = bytearray(
            [
                253,
                int(self.play_manager.allow_share),
                int(sum(1 for v in self.play_manager.vehicles if v.type == self.type) > 8),
                int(self.config.getboolean("enable_wifi")),
                0,  # Reserved for future use.
                255,
            ]
        )
        self.send_packet(packet)
        self.logger.debug("SmartPortSerial - Sent Config")

    def encode_controls(self, controls):
        """
        Encodes vehicle controls into two bytes for serial transmission.

        Byte 1: D-pad directions (up, down, right, left)
        Byte 2: Action buttons (A, B, X, Y) and triggers

        Args:
            controls (set[str]): Active controls for this vehicle.

        Returns:
            tuple[int, int]: Two bytes representing the player state.
        """
        up = "DPAD_UP" in controls
        down = "DPAD_DOWN" in controls
        right = "DPAD_RIGHT" in controls
        left = "DPAD_LEFT" in controls

        b_a = "A_BUTTON" in controls
        b_b = "B_BUTTON" in controls
        b_x = "X_BUTTON" in controls
        b_y = "Y_BUTTON" in controls

        b_rt = int("LEFT_TRIGGER" in controls or "RIGHT_TRIGGER" in controls)

        byte1 = (up << 3) | (down << 2) | (right << 1) | left
        byte2 = (b_a << 4) | (b_b << 3) | (b_x << 2) | (b_y << 1) | b_rt

        return byte1, byte2

    def control(self):
        """
        Constructs and sends a packet containing the state of all players to the serial device.
        """
        available_controllers = 12 - SmartPortSerial.sp_player_ids.count(1)
        packet = bytearray([254])
        for player in self.play_manager.players:
            if not available_controllers:
                break
            if player.active and player.selected_vehicle and player.selected_vehicle.type == self.type:
                player_id = player.player_id
                vehicle_id = player.selected_vehicle.id
                byte1, byte2 = self.encode_controls(player.selected_vehicle.controls)
                packet.extend([player_id + 2, vehicle_id - 1, byte1, byte2])
                available_controllers -= 1
        packet.append(255)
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
            if SmartPortSerial.serial is not None:
                SmartPortSerial.serial.write(packet)
                self.logger.debug(f"SmartPortSerial - Sent: {packet}")
            else:
                self.logger.error("Connection to Smart Port serial device is not established")

        except serial.SerialException as e:
            self.logger.debug(e)
            self.logger.error(f"Cannot connect to Smart Port serial device at '{self.config['serial_port']}'")
            SmartPortSerial.serial = None

    def _receive_packet_loop(self):
        """
        Sends the one-time configuration packet before entering loop.
        Continuously receives response packets from serial in a background thread.
        """
        time.sleep(3)  # Give Time for Arduino Devices to Perform Automatic Reset
        self.send_configuration()

        while SmartPortSerial.serial is not None:
            try:
                if SmartPortSerial.serial.in_waiting >= 27:
                    raw = SmartPortSerial.serial.read(SmartPortSerial.serial.in_waiting)
                    start = raw.rfind(254)

                    if start != -1 and len(raw) >= start + 27 and raw[start + 26] == 255:
                        frame = raw[start : start + 27]
                        SmartPortSerial.sp_status = frame[1]
                        if not SmartPortSerial.sp_status:
                            self.logger.warning("SmartPortSerial - Smart Port Connection to Command Deck Not Established")
                        SmartPortSerial.sp_player_ids = list(frame[2:14])
                        self.logger.debug(f"SmartPortSerial Player IDs - {SmartPortSerial.sp_player_ids}")
                        SmartPortSerial.sp_selects = [None if x == 15 else x + 1 for x in frame[14:26]]
                        self.logger.debug(f"SmartPortSerial Selections - {SmartPortSerial.sp_selects}")
                    else:
                        self.logger.debug(f"SmartPortSerial - Invalid Response: {raw}")
                        self.logger.warning("SmartPortSerial - Smart Port Communication Error")

            except (serial.SerialException, OSError) as e:
                self.logger.debug(e)
                self.logger.error(f"Cannot connect to Smart Port serial device at '{self.config['serial_port']}'")
                SmartPortSerial.serial = None

            time.sleep(0.01)
