from __future__ import annotations

import builtins
from abc import ABC, abstractmethod
from typing import ClassVar

from settings_schema import VehicleTypeSchema


class Vehicle(ABC):
    """
    Abstract base class for controllable vehicles.

    Attributes:
        id (int): The numeric identifier for selection.
        name (str): The display name of the vehicle.
        type (str or None): The unique name of the control device type.
        play_manager (PlayManager): Reference to the parent PlayManager class.
        config (dict): Configuration for the vehicle's device type.
        vehicle_types (dict): Mapping of type names to device-specific vehicle classes.
    """

    type: ClassVar[str | None] = None
    settings_schema: ClassVar[VehicleTypeSchema]
    vehicle_types: ClassVar[dict[str, builtins.type[Vehicle]]] = {}

    def __init_subclass__(cls):
        """
        Registers vehicle subclasses in the vehicle_types registry.
        """
        super().__init_subclass__()
        if cls.type is None:
            raise TypeError(f"{cls.__name__} must define a vehicle type")
        settings_schema = getattr(cls, "settings_schema", None)
        if not isinstance(settings_schema, VehicleTypeSchema):
            raise TypeError(f"{cls.__name__} must define a vehicle settings schema")
        if settings_schema.key != cls.type:
            raise ValueError(f"{cls.__name__} settings schema key must match its vehicle type")
        Vehicle.vehicle_types[cls.type] = cls

    def __init__(self, play_manager, config, id, name, logger):
        """
        Initializes a vehicle instance.

        Args:
            play_manager (PlayManager): Parent PlayManager instance.
            config (dict): Configuration parameters for this vehicle.
            id (int): Unique numeric identifier for vehicle selection.
            name (str): Display name of the vehicle.
        """
        self.play_manager = play_manager
        self.id = id
        self.name = name
        self.config = config
        self.logger = logger
        self.controls: set[str] = set()
        self.player_ids: set[int] = set()

    @classmethod
    def configure(cls, play_manager, type, config, id, name, logger):
        """
        Factory method to create a vehicle instance of the specified type.

        Args:
            play_manager (PlayManager): Parent PlayManager instance.
            type (str): Vehicle type identifier.
            config (dict): Configuration parameters for the vehicle's contrtol device.
            id (int): Unique numeric identifier for vehicle selection.
            name (str): Display name of the vehicle.

        Returns:
            Vehicle: Instance of the appropriate vehicle subclass.

        Raises:
            ValueError: If the specified vehicle type is not registered.
        """
        try:
            device = cls.vehicle_types[type]
        except KeyError:
            raise ValueError(f"Unknown vehicle type: {type}")

        logger.info(f"Configured <{type}> vehicle <{name}> with id <{id}>")
        return device(play_manager, config, id, name, logger)

    @abstractmethod
    def control(self):
        """
        Abstract method to apply the vehicle's current controls.
        """
