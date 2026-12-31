from dataclasses import dataclass, fields
from typing import Annotated, Any


@dataclass(frozen=True)
class OptionSchema:
    """Describes an editable JSON setting and its settings-editor presentation."""

    value_type: Annotated[type[str | int | bool], "Python type of the JSON value."] = str
    default: Annotated[str | int | bool | None, "Initial value used when the JSON property is absent."] = None
    label: Annotated[str | None, "Short display name; the option name is used when unset."] = None
    description: Annotated[str, "Subtitle shown beneath the setting label in the editor."] = ""
    min: Annotated[int, "Inclusive lower bound for integer input; defaults to 0."] = 0
    max: Annotated[int, "Inclusive upper bound for integer input; defaults to 99999."] = 99999
    choices: Annotated[tuple[str, ...], "Allowed values shown for a choice input."] = ()


@dataclass(frozen=True)
class SchemaFields:
    """Base for schema groups whose names are exposed as dataclass attributes."""


@dataclass(frozen=True)
class OptionFields(SchemaFields):
    """Named option schemas displayed on a standard settings page."""

    @property
    def default_config(self) -> dict[str, Any]:
        """Return configured option defaults using each option field's name.

        Returns:
            dict[str, Any]: Option names mapped to their non-None default values.
        """
        defaults = {}
        for option_field in fields(self):
            option_schema = getattr(self, option_field.name)
            if option_schema.default is not None:
                defaults[option_field.name] = option_schema.default
        return defaults


@dataclass(frozen=True)
class SettingsPageSchema:
    """A standard JSON object containing named option schemas."""

    label: Annotated[str, "Name shown in the settings navigation tree."]
    options: Annotated[OptionFields, "Named option schemas; field names are the JSON property names."]

    @property
    def default_config(self) -> dict[str, Any]:
        """Return this page's options as a flat JSON object.

        Returns:
            dict[str, Any]: Option names mapped to their default values.
        """
        return self.options.default_config


@dataclass(frozen=True)
class DynamicMapSchema:
    """A settings page for a dynamic JSON object of keys and values."""

    label: Annotated[str, "Name shown in the settings navigation tree and page heading."]
    description: Annotated[str, "Help text displayed above the key/value table."]
    key_range: Annotated[tuple[int, int] | None, "Inclusive allowed key range; None permits arbitrary keys."] = None

    @property
    def default_config(self) -> dict[str, Any]:
        """Dynamic maps have no entries until the user configures them.

        Returns:
            dict[str, Any]: An empty map.
        """
        return {}


@dataclass(frozen=True)
class VehicleTypeSchema:
    """Settings for one vehicle implementation and its supported vehicle IDs."""

    key: Annotated[str, "Vehicle type identifier used in the JSON object and runtime registry."]
    label: Annotated[str, "Name shown in the vehicle type selector and settings navigation."]
    max_key: Annotated[int | None, "Highest supported vehicle ID; None means there is no limit."]
    options: Annotated[OptionFields, "Device-specific JSON option schemas."]

    @property
    def default_config(self) -> dict[str, Any]:
        """Return the JSON object for this type, including its options and empty vehicle map.

        Returns:
            dict[str, Any]: The default options and an empty vehicles map.
        """
        return {"options": self.options.default_config, "vehicles": {}}


@dataclass(frozen=True)
class VehicleDynamicMapSchema:
    """A settings page for numbered vehicles configured under each device type."""

    label: Annotated[str, "Name shown in the settings navigation tree and page heading."]
    description: Annotated[str, "Help text displayed above the vehicle table."]
    vehicle_types: Annotated[tuple[VehicleTypeSchema, ...], "Ordered vehicle types available for selection."]

    @property
    def default_config(self) -> dict[str, Any]:
        """Return the configured vehicle types keyed by their runtime identifiers.

        Returns:
            dict[str, Any]: Vehicle type identifiers mapped to their default configurations.
        """
        return {vehicle_type.key: vehicle_type.default_config for vehicle_type in self.vehicle_types}


@dataclass(frozen=True)
class SettingsSchema(SchemaFields):
    """Complete settings-editor schema, grouped by top-level JSON property."""

    webserver: Annotated[SettingsPageSchema, "Schema for the webserver JSON object."]
    logging: Annotated[SettingsPageSchema, "Schema for the logging JSON object."]
    video_streams: Annotated[DynamicMapSchema, "Schema for the video_streams JSON object."]
    vehicle_types: Annotated[VehicleDynamicMapSchema, "Schema for device-specific vehicle types."]

    @property
    def default_config(self) -> dict[str, Any]:
        """Compose the top-level JSON object from each section schema.

        Returns:
            dict[str, Any]: Top-level JSON properties mapped to their default configurations.
        """
        return {section_field.name: getattr(self, section_field.name).default_config for section_field in fields(self)}

    def get_section_schema(self, section_name: str):
        """Return the top-level section schema with the given JSON property name.

        Args:
            section_name: Top-level JSON property name.

        Returns:
            The matching section schema, or None when no section matches.
        """
        for section_field in fields(self):
            if section_field.name == section_name:
                return getattr(self, section_name)
        return None

    def find_option_schema(self, section_name: str, option_name: str) -> OptionSchema:
        """Find an option schema for a settings page or vehicle type.

        Args:
            section_name: Settings page name or vehicle type identifier.
            option_name: Name of the option to find.

        Returns:
            OptionSchema: Matching option schema, or an empty schema if none matches.
        """
        section_schema = self.get_section_schema(section_name)
        if isinstance(section_schema, SettingsPageSchema):
            return getattr(section_schema.options, option_name, OptionSchema())

        for section_field in fields(self):
            section_schema = getattr(self, section_field.name)
            if isinstance(section_schema, VehicleDynamicMapSchema):
                for vehicle_type in section_schema.vehicle_types:
                    if vehicle_type.key == section_name:
                        return getattr(vehicle_type.options, option_name, OptionSchema())
        return OptionSchema()

    def get_options_config(self, config: dict[str, Any], section_name: str, create: bool = False) -> dict[str, Any] | None:
        """Return or create the JSON options object for a settings page or vehicle type.

        Args:
            config: Mutable JSON configuration to read from or update.
            section_name: Settings page name or vehicle type identifier.
            create: Whether to create missing objects along the path.

        Returns:
            dict[str, Any] | None: The options object, or None if the section is unknown.
        """
        section_schema = self.get_section_schema(section_name)
        if isinstance(section_schema, SettingsPageSchema):
            if create:
                return config.setdefault(section_name, {})
            return config.get(section_name, {})

        for section_field in fields(self):
            vehicle_map_name = section_field.name
            vehicle_map_schema = getattr(self, vehicle_map_name)
            if isinstance(vehicle_map_schema, VehicleDynamicMapSchema):
                for vehicle_type in vehicle_map_schema.vehicle_types:
                    if vehicle_type.key == section_name:
                        if create:
                            return (
                                config.setdefault(vehicle_map_name, {})
                                .setdefault(section_name, {"options": {}, "vehicles": {}})
                                .setdefault("options", {})
                            )
                        return config.get(vehicle_map_name, {}).get(section_name, {}).get("options", {})
        return None
