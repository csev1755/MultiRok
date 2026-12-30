from devices.rok_star_serial import rok_star_serial
from devices.smart_port_serial import smart_port_serial
from devices.test_device import test_device
from devices.vehicle import Vehicle
from server.settings import VehicleDynamicMapSchema

__all__ = ["VEHICLE_TYPES_SCHEMA", "rok_star_serial", "smart_port_serial", "test_device"]

VEHICLE_TYPES_SCHEMA = VehicleDynamicMapSchema(
    label="Vehicles",
    description="Configuration of all vehicle numbers, names, and types.  Vehicle numbers must start with 1 and count upwards consecutively.",
    vehicle_types=tuple(vehicle.settings_schema for vehicle in Vehicle.vehicle_types.values()),
)
