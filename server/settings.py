from dataclasses import dataclass, fields
from typing import Annotated, Any, Literal


@dataclass(frozen=True)
class OptionSchema:
    """Describes an editable JSON setting and its settings-editor presentation."""

    type: Annotated[Literal["str", "int", "bool", "choice"], "Widget/value type; omitted types behave as text."] = "str"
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
        """Return configured option defaults using each option field's name."""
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
        """Return this page's options as a flat JSON object."""
        return self.options.default_config


@dataclass(frozen=True)
class DynamicMapSchema:
    """A settings page for a dynamic JSON object of keys and values."""

    label: Annotated[str, "Name shown in the settings navigation tree and page heading."]
    description: Annotated[str, "Help text displayed above the key/value table."]
    key_range: Annotated[tuple[int, int] | None, "Inclusive allowed key range; None permits arbitrary keys."] = None

    @property
    def default_config(self) -> dict[str, Any]:
        """Dynamic maps have no entries until the user configures them."""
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
        """Return the JSON object for this type, including its options and empty vehicle map."""
        return {"options": self.options.default_config, "vehicles": {}}


@dataclass(frozen=True)
class VehicleDynamicMapSchema:
    """A settings page for numbered vehicles configured under each device type."""

    label: Annotated[str, "Name shown in the settings navigation tree and page heading."]
    description: Annotated[str, "Help text displayed above the vehicle table."]
    vehicle_types: Annotated[tuple[VehicleTypeSchema, ...], "Ordered vehicle types available for selection."]

    @property
    def default_config(self) -> dict[str, Any]:
        """Return the configured vehicle types keyed by their runtime identifiers."""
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
        """Compose the top-level JSON object from each section schema."""
        return {section_field.name: getattr(self, section_field.name).default_config for section_field in fields(self)}


def create_default_config(schema: SettingsSchema) -> dict[str, Any]:
    """Return a nested JSON-compatible config composed by the schema."""
    return schema.default_config
