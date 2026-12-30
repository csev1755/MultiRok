from dataclasses import dataclass
from typing import Annotated, Literal


@dataclass(frozen=True)
class OptionSchema:
    """Describes an editable INI option and its settings-editor presentation."""

    type: Annotated[Literal["str", "int", "bool", "choice"], "Widget/value type; omitted types behave as text."] = "str"
    default: Annotated[str | int | bool | None, "Initial value used when the INI option is absent."] = None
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


@dataclass(frozen=True)
class SettingsPageSchema:
    """A standard settings page containing named option schemas."""

    label: Annotated[str, "Name shown in the settings navigation tree."]
    options: Annotated[OptionFields, "Named option schemas; field names are the INI option names."]


@dataclass(frozen=True)
class DynamicMapSchema:
    """A settings page for a dynamic set of INI keys and values."""

    label: Annotated[str, "Name shown in the settings navigation tree and page heading."]
    description: Annotated[str, "Help text displayed above the key/value table."]
    key_range: Annotated[tuple[int, int] | None, "Inclusive allowed key range; None permits arbitrary keys."] = None


@dataclass(frozen=True)
class VehicleTypeSchema:
    """Settings for one vehicle implementation and its supported vehicle IDs."""

    key: Annotated[str, "Vehicle type identifier used in the INI section and runtime registry."]
    label: Annotated[str, "Name shown in the vehicle type selector and settings navigation."]
    max_key: Annotated[int | None, "Highest supported vehicle ID; None means there is no limit."]
    options: Annotated[OptionFields, "Device-specific option schemas for its INI section."]


@dataclass(frozen=True)
class VehicleDynamicMapSchema:
    """A settings page for numbered vehicles configured across device INI sections."""

    label: Annotated[str, "Name shown in the settings navigation tree and page heading."]
    description: Annotated[str, "Help text displayed above the vehicle table."]
    vehicle_types: Annotated[tuple[VehicleTypeSchema, ...], "Ordered vehicle types available for selection."]


@dataclass(frozen=True)
class SettingsSchema(SchemaFields):
    """Complete settings-editor schema, grouped by INI section."""

    webserver: Annotated[SettingsPageSchema, "Schema for the [webserver] INI section."]
    logging: Annotated[SettingsPageSchema, "Schema for the [logging] INI section."]
    video_streams: Annotated[DynamicMapSchema, "Schema for the [video_streams] key/value section."]
    vehicle_types: Annotated[VehicleDynamicMapSchema, "Schema for device-specific *.vehicles sections."]
