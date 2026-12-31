from dataclasses import dataclass, field

from devices.vehicle import Vehicle
from server.settings import OptionFields, OptionSchema, VehicleTypeSchema


@dataclass(frozen=True)
class TestDeviceSettings(OptionFields):
    """Settings for the test device, which have no runtime effect."""

    test_option: OptionSchema = field(
        default_factory=lambda: OptionSchema(
            value_type=bool,
            default=False,
            label="Test Option",
            description="Does absolutely nothing.",
        )
    )


class TestDevice(Vehicle):
    """
    Test device type that prints all controls to console for testing purposes.
    """

    type = "test_device"
    settings_schema = VehicleTypeSchema(
        key=type,
        label="Test Device",
        max_key=None,
        options=TestDeviceSettings(),
    )

    def __init__(self, play_manager, config, id, name, logger):
        super().__init__(play_manager, config, id, name, logger)

    def control(self):
        """
        Prints this vehicle's active controls.
        """
        print(f"Vehicle {self.id} controlled with input {self.controls if self.controls else {''}}")
