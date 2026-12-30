import configparser
import os
from dataclasses import fields

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import (
    QAbstractItemView,
    QCheckBox,
    QComboBox,
    QDialog,
    QFileDialog,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QSpinBox,
    QSplitter,
    QStackedWidget,
    QTableWidget,
    QTableWidgetItem,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

from devices import VEHICLE_TYPES_SCHEMA
from MultiRok import LOGGING_SCHEMA
from server.go2rtc import VIDEO_STREAMS_SCHEMA
from server.web import WEB_SERVER_SCHEMA
from settings_schema import DynamicMapSchema, OptionSchema, SettingsPageSchema, SettingsSchema, VehicleDynamicMapSchema, VehicleTypeSchema

CONFIG_SCHEMA = SettingsSchema(
    webserver=WEB_SERVER_SCHEMA,
    logging=LOGGING_SCHEMA,
    video_streams=VIDEO_STREAMS_SCHEMA,
    vehicle_types=VEHICLE_TYPES_SCHEMA,
)


def _parse_bool(raw_value):
    """
    Safely convert schema values into a boolean.

    Args:
        raw_value (Any): The value to be parsed.

    Returns:
        bool: Output boolean from conversion.
    """
    if isinstance(raw_value, bool):
        return raw_value
    if isinstance(raw_value, str):
        return raw_value.strip().lower() in frozenset({"true", "1", "yes", "on"})
    return bool(raw_value)


def _parse_int(raw_value, fallback=0):
    """
    Safely convert schema values into an integer.

    Args:
        raw_value (Any): The value to be parsed.
        fallback (int): Default integer returned if parsing fails or `raw_value` is `None`.

    Returns:
        int: Output integer from conversion, or `fallback` if invalid.
    """
    if raw_value is None:
        return fallback
    try:
        return int(raw_value)
    except ValueError, TypeError:
        return fallback


class NoScrollSpinBox(QSpinBox):
    """
    QSpinBox that ignores wheel events so scrolling a tab won't change numbers.
    """

    def wheelEvent(self, wheel_event):
        """
        Ignore mouse wheel events so scrolling a parent container does not alter the value.

        Args:
            wheel_event (QWheelEvent): Incoming wheel event to ignore.
        """
        wheel_event.ignore()


class SettingsEditorDialog(QDialog):
    """
    Settings editor dialog dynamically generated from `CONFIG_SCHEMA` and the settings file.

    Attributes:
        config_file (str): Path to config file used by __main__.
        parent (QWidget | None): Parent QWidget that opened the dialog.
        config (ConfigParser): Loaded configuration parser instance.
        widgets_map (dict): Maps schema section keys or `(section, option)` tuples to `(config_section_type, widget_or_table)`.
        _table_schemas (dict): Stores dynamic table schema objects by INI section name.
        restart_requested (bool): Flag checked by the parent widget after closing to see if a restart is needed.
    """

    def __init__(self, config_file="settings.ini", parent=None):
        """
        Initialize the settings editor dialog.

        Args:
            config_file (str): Path to config file used by __main__.
            parent (QWidget | None): Parent QWidget that opened the dialog.
        """
        super().__init__(parent)
        self.config_file = config_file
        self.config = self._load_config_parser(config_file)

        self.widgets_map = {}
        self._table_schemas: dict[str, DynamicMapSchema | VehicleDynamicMapSchema] = {}
        self.restart_requested = False

        self.setWindowTitle("Settings Editor")
        self.resize(780, 550)

        self._init_ui()
        self._populate_ui()

    @staticmethod
    def _load_config_parser(config_path):
        """
        Create a ConfigParser and load it from the target path.

        Args:
            config_path (str): System path to the configuration file.

        Returns:
            ConfigParser: ConfigParser object loaded from the target path.
        """
        config_parser = configparser.ConfigParser()
        config_parser.optionxform = lambda option_str: option_str
        if config_path and os.path.exists(config_path):
            config_parser.read(config_path)
        return config_parser

    def _on_tree_item_changed(self, current_item, _previous_item):
        """
        Change `settings_page_stack` to display the page corresponding to the selected tree item.

        Args:
            current_item (QTreeWidgetItem | None): Newly selected navigation tree item.
            _previous_item (QTreeWidgetItem | None): Previously selected navigation tree item.
        """
        if current_item is None:
            return
        page_index = current_item.data(0, Qt.ItemDataRole.UserRole)
        if page_index is not None:
            self.settings_page_stack.setCurrentIndex(page_index)

    def _init_ui(self):
        """
        Build the splitter navigation layout and bottom action buttons.

        The navigation tree and settings pages start empty until `_populate_ui()` is called.
        """
        main_layout = QVBoxLayout(self)

        # Splitter for Separating Nav Tree from Settings Pages
        self.settings_splitter = QSplitter(Qt.Orientation.Horizontal)
        main_layout.addWidget(self.settings_splitter)

        # Settings Navigation Tree
        self.settings_nav_tree = QTreeWidget()
        self.settings_nav_tree.setHeaderHidden(True)
        self.settings_nav_tree.setIndentation(14)
        self.settings_nav_tree.currentItemChanged.connect(self._on_tree_item_changed)
        self.settings_splitter.addWidget(self.settings_nav_tree)

        # Stack of Settings Page Widgets
        self.settings_page_stack = QStackedWidget()
        self.settings_splitter.addWidget(self.settings_page_stack)

        # Buttons at Bottom of Dialog
        button_bar_layout = QHBoxLayout()

        self.reload_button = QPushButton("Reload from File")
        button_bar_layout.addWidget(self.reload_button)
        self.reload_button.clicked.connect(self.on_reload)

        self.defaults_button = QPushButton("Load Defaults")
        self.defaults_button.clicked.connect(self.on_defaults)
        button_bar_layout.addWidget(self.defaults_button)

        self.export_button = QPushButton("Export")
        self.export_button.clicked.connect(self.on_export)
        button_bar_layout.addWidget(self.export_button)

        button_bar_layout.addStretch()

        self.save_button = QPushButton("Save")
        self.save_button.clicked.connect(self.on_save)
        button_bar_layout.addWidget(self.save_button)

        self.cancel_button = QPushButton("Cancel")
        self.cancel_button.clicked.connect(self.reject)
        button_bar_layout.addWidget(self.cancel_button)

        main_layout.addLayout(button_bar_layout)

    def _populate_ui(self):
        """
        Dynamically populate the navigation tree and settings pages from `CONFIG_SCHEMA`.
        """

        def add_page_to_ui(page_widget, page_label, parent_tree_item=None):
            """
            Add `page_widget` to `settings_page_stack` and a matching entry to `settings_nav_tree`.

            Args:
                page_widget (QWidget): Settings page widget to add to the stack.
                page_label (str): Display label for the navigation tree item.
                parent_tree_item (QTreeWidgetItem | None): Parent tree item if nested, or `None` for top-level.

            Returns:
                QTreeWidgetItem: The navigation tree item that was created.
            """
            page_index = self.settings_page_stack.addWidget(page_widget)
            tree_item = QTreeWidgetItem([page_label])
            tree_item.setData(0, Qt.ItemDataRole.UserRole, page_index)
            if parent_tree_item is None:
                self.settings_nav_tree.addTopLevelItem(tree_item)
            else:
                parent_tree_item.addChild(tree_item)
            return tree_item

        for section_field in fields(CONFIG_SCHEMA):
            section_name = section_field.name
            section_schema = getattr(CONFIG_SCHEMA, section_name)
            section_label = section_schema.label

            if isinstance(section_schema, SettingsPageSchema):
                settings_page = self.create_settings_page(section_name, section_schema)
                add_page_to_ui(settings_page, section_label)

            elif isinstance(section_schema, VehicleDynamicMapSchema):
                vehicles_page = self.create_vehicle_dynamic_map_page(section_name, section_schema)
                vehicle_map_tree_item = add_page_to_ui(vehicles_page, section_label)

                for vehicle_type_schema in section_schema.vehicle_types:
                    vehicle_type_key = vehicle_type_schema.key
                    if fields(vehicle_type_schema.options):
                        vehicle_type_label = vehicle_type_schema.label
                        vehicle_settings_page = self.create_settings_page(vehicle_type_key, vehicle_type_schema)
                        add_page_to_ui(
                            vehicle_settings_page,
                            vehicle_type_label,
                            parent_tree_item=vehicle_map_tree_item,
                        )

                vehicle_map_tree_item.setExpanded(True)

            elif isinstance(section_schema, DynamicMapSchema):
                dynamic_map_page = self.create_dynamic_map_page(section_name, section_schema)
                add_page_to_ui(dynamic_map_page, section_label)

        self.settings_nav_tree.resizeColumnToContents(0)
        tree_width = max(self.settings_nav_tree.sizeHintForColumn(0) + 30, 150)
        self.settings_splitter.setSizes([tree_width, max(self.width() - tree_width, 400)])

        if self.settings_nav_tree.topLevelItemCount() > 0:
            self.settings_nav_tree.setCurrentItem(self.settings_nav_tree.topLevelItem(0))

    # ------------------------------------------------------------------
    # GENERIC SETTINGS PAGE
    # ------------------------------------------------------------------

    def create_settings_page(self, page_name, page_schema: SettingsPageSchema | VehicleTypeSchema):
        """
        Create a scrollable form page for standard key/value schema options.

        Args:
            page_name (str): Name of this settings page / config section.
            page_schema: Schema object defining the page and its options.

        Returns:
            QScrollArea: Scrollable widget holding the form controls for the settings page.
        """
        page_scroll_area = QScrollArea()
        page_scroll_area.setWidgetResizable(True)

        page_content_widget = QWidget()
        page_form_layout = QVBoxLayout(page_content_widget)
        page_form_layout.setAlignment(Qt.AlignmentFlag.AlignTop)
        page_form_layout.setSpacing(16)

        for option_field in fields(page_schema.options):
            option_name = option_field.name
            option_schema = getattr(page_schema.options, option_name)
            option_type = option_schema.type
            current_value = self._get_val_from_config(page_name, option_name, option_schema)
            option_widget = self._create_option_widget(option_type, option_schema, current_value)
            self.widgets_map[(page_name, option_name)] = (option_type, option_widget)

            option_container = QWidget()
            option_layout = QVBoxLayout(option_container)
            option_layout.setContentsMargins(0, 0, 0, 0)
            option_layout.setSpacing(4)

            option_label_text = option_schema.label or option_name
            option_label = QLabel(f"<b>{option_label_text}</b>")
            option_layout.addWidget(option_label)

            option_description = option_schema.description
            if option_description:
                description_label = QLabel(f"<small style='color: gray;'>{option_description}</small>")
                description_label.setWordWrap(True)
                option_layout.addWidget(description_label)

            if option_type != "bool":
                option_widget.setMaximumWidth(300)

            option_input_layout = QHBoxLayout()
            option_input_layout.setContentsMargins(0, 0, 0, 0)
            option_input_layout.addWidget(option_widget)
            option_input_layout.addStretch()
            option_layout.addLayout(option_input_layout)

            page_form_layout.addWidget(option_container)

        page_form_layout.addStretch()
        page_scroll_area.setWidget(page_content_widget)
        return page_scroll_area

    def _get_val_from_config(self, section_name, option_name, option_schema: OptionSchema):
        """
        Get the saved value of an option from `self.config`, or fall back to its schema default.

        Args:
            section_name (str): Name of the config section / settings page.
            option_name (str): Name of the option being retrieved.
            option_schema (OptionSchema): Schema definition for this option.

        Returns:
            Any: Saved value from `self.config`, or the schema default if not present.
        """
        if self.config.has_section(section_name) and self.config.has_option(section_name, option_name):
            return self.config.get(section_name, option_name)
        return option_schema.default

    def _create_option_widget(self, option_type, option_schema: OptionSchema, initial_value):
        """
        Create and initialize the input widget for a schema option.

        Args:
            option_type (str): Option type (`"bool"`, `"int"`, `"choice"`, or `"str"`).
            option_schema (OptionSchema): Schema definition for this option.
            initial_value (Any): Initial value to display in the created widget.

        Returns:
            QCheckBox | NoScrollSpinBox | QComboBox | QLineEdit: Configured input widget.
        """
        if option_type == "bool":
            option_widget = QCheckBox()
        elif option_type == "int":
            option_widget = NoScrollSpinBox()
            option_widget.setRange(option_schema.min, option_schema.max)
        elif option_type == "choice":
            option_widget = QComboBox()
            option_widget.addItems(list(option_schema.choices))
        else:  # option_type == "str"
            option_widget = QLineEdit()

        self._set_widget_value(option_type, option_schema, option_widget, initial_value)
        return option_widget

    @staticmethod
    def _set_widget_value(option_type, option_schema: OptionSchema, option_widget, target_value):
        """
        Set the value of an option input widget.

        Args:
            option_type (str): Option type (`"bool"`, `"int"`, `"choice"`, or `"str"`).
            option_schema (OptionSchema): Schema definition for this option.
            option_widget (QWidget): Input widget whose value will be updated.
            target_value (Any): Value to apply to `option_widget`.
        """
        default_int = _parse_int(option_schema.default, 0)

        if option_type == "bool" and isinstance(option_widget, QCheckBox):
            option_widget.setChecked(_parse_bool(target_value))
        elif option_type == "int" and isinstance(option_widget, QSpinBox):
            option_widget.setValue(_parse_int(target_value, fallback=default_int))
        elif option_type == "choice" and isinstance(option_widget, QComboBox):
            choices = option_schema.choices
            str_value = str(target_value) if target_value is not None else ""
            if str_value in choices:
                option_widget.setCurrentText(str_value)
        elif isinstance(option_widget, QLineEdit):  # option_type == "str"
            option_widget.setText(str(target_value) if target_value is not None else "")

    @staticmethod
    def _get_widget_value(option_type, option_widget):
        """
        Get the current value of an option input widget formatted as a string.

        Args:
            option_type (str): Option type (`"bool"`, `"int"`, `"choice"`, or `"str"`).
            option_widget (QWidget): Input widget to read from.

        Returns:
            str: String representation of the widget's current value.
        """
        if option_type == "bool" and isinstance(option_widget, QCheckBox):
            return str(option_widget.isChecked()).lower()
        if option_type == "int" and isinstance(option_widget, QSpinBox):
            return str(option_widget.value())
        if option_type == "choice" and isinstance(option_widget, QComboBox):
            return option_widget.currentText()
        if isinstance(option_widget, QLineEdit):  # option_type == "str"
            return option_widget.text()
        return ""

    def _find_option_def(self, section_name, option_name) -> OptionSchema:
        """
        Look up an option definition in a settings page or vehicle type schema.

        Args:
            section_name (str): Name of the config section / settings page.
            option_name (str): Name of the option being searched for.

        Returns:
            OptionSchema: Schema for the matching option, or an empty default schema.
        """
        for section_field in fields(CONFIG_SCHEMA):
            schema_section_name = section_field.name
            schema_section_def = getattr(CONFIG_SCHEMA, schema_section_name)
            if schema_section_name == section_name and isinstance(schema_section_def, SettingsPageSchema):
                return getattr(schema_section_def.options, option_name, OptionSchema())
            if isinstance(schema_section_def, VehicleDynamicMapSchema):
                for vehicle_type_def in schema_section_def.vehicle_types:
                    if vehicle_type_def.key == section_name:
                        return getattr(vehicle_type_def.options, option_name, OptionSchema())
        return OptionSchema()

    def _get_vehicle_map_schema(self, section_name) -> VehicleDynamicMapSchema:
        section_schema = self._table_schemas[section_name]
        if not isinstance(section_schema, VehicleDynamicMapSchema):
            raise TypeError(f"Expected a vehicle map schema for section: {section_name}")
        return section_schema

    def _get_dynamic_map_schema(self, section_name) -> DynamicMapSchema:
        section_schema = self._table_schemas[section_name]
        if not isinstance(section_schema, DynamicMapSchema):
            raise TypeError(f"Expected a dynamic map schema for section: {section_name}")
        return section_schema

    # ------------------------------------------------------------------
    # DYNAMIC TABLE SETTINGS PAGES
    # ------------------------------------------------------------------

    @staticmethod
    def _hide_vertical_header(table_widget):
        """
        Hide the vertical row-number header of a table widget.

        Args:
            table_widget (QTableWidget): Table widget whose vertical header will be hidden.
        """
        vertical_header = table_widget.verticalHeader()
        if vertical_header:
            vertical_header.setVisible(False)
            vertical_header.hide()
            vertical_header.setDefaultSectionSize(24)

    def _build_table_shell(self, section_schema, column_headers, on_add_clicked, on_remove_clicked):
        """
        Create the common scroll container, heading/description, action buttons, and table widget.

        Args:
            section_schema (DynamicMapSchema | VehicleDynamicMapSchema): Schema definition for the table section.
            column_headers (list[str]): Header labels for each table column.
            on_add_clicked (Callable): Callback connected to the "Add Entry" button.
            on_remove_clicked (Callable): Callback connected to the "Remove Selected" button.

        Returns:
            tuple[QScrollArea, QTableWidget]: The scrollable page widget and the configured table widget.
        """
        page_scroll_area = QScrollArea()
        page_scroll_area.setWidgetResizable(True)

        page_content_widget = QWidget()
        table_page_layout = QVBoxLayout(page_content_widget)
        table_page_layout.setAlignment(Qt.AlignmentFlag.AlignTop)
        table_page_layout.setContentsMargins(8, 8, 8, 8)
        table_page_layout.setSpacing(6)

        section_label = section_schema.label
        heading_label = QLabel(f"<h2 style='margin-top: 0; margin-bottom: 0;'>{section_label}</h2>")
        table_page_layout.addWidget(heading_label)

        section_description = section_schema.description
        if section_description:
            description_label = QLabel(f"<small style='color: gray;'>{section_description}</small>")
            description_label.setWordWrap(True)
            table_page_layout.addWidget(description_label)

        table_widget = QTableWidget()
        table_widget.setColumnCount(len(column_headers))
        table_widget.setHorizontalHeaderLabels(column_headers)
        table_widget.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        table_widget.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)

        self._hide_vertical_header(table_widget)

        button_bar_layout = QHBoxLayout()
        add_entry_button = QPushButton("Add Entry")
        remove_entry_button = QPushButton("Remove Selected")
        add_entry_button.clicked.connect(on_add_clicked)
        remove_entry_button.clicked.connect(on_remove_clicked)
        button_bar_layout.addWidget(add_entry_button)
        button_bar_layout.addWidget(remove_entry_button)
        button_bar_layout.addStretch()

        table_page_layout.addLayout(button_bar_layout)
        table_page_layout.addWidget(table_widget)
        page_scroll_area.setWidget(page_content_widget)
        return page_scroll_area, table_widget

    @staticmethod
    def _make_readonly_item(cell_text):
        """
        Create a non-editable table item displaying the given text.

        Args:
            cell_text (str): Text to display in the table cell.

        Returns:
            QTableWidgetItem: Table item with `ItemIsEditable` disabled.
        """
        table_item = QTableWidgetItem(cell_text)
        table_item.setFlags(table_item.flags() & ~Qt.ItemFlag.ItemIsEditable)
        return table_item

    def create_vehicle_dynamic_map_page(self, section_name, section_schema: VehicleDynamicMapSchema):
        """
        Create a table page for editing numbered vehicles across `<vehicle_type>.vehicles` INI sections.

        Args:
            section_name (str): Name of the vehicle dynamic map section in the schema.
            section_schema (VehicleDynamicMapSchema): Schema definition for this vehicle section.

        Returns:
            QScrollArea: Scrollable widget containing the vehicle configuration table.
        """
        vehicle_types = section_schema.vehicle_types
        finite_max_keys = [vehicle_type.max_key for vehicle_type in vehicle_types if vehicle_type.max_key is not None]
        max_vehicle_rows = max(finite_max_keys) if (vehicle_types and len(finite_max_keys) == len(vehicle_types)) else None

        table_state = {}

        def add_vehicle_row():
            """Append a new vehicle row if below the maximum allowed row count."""
            vehicle_table = table_state["table_widget"]
            current_row_count = vehicle_table.rowCount()
            if max_vehicle_rows is not None and current_row_count >= max_vehicle_rows:
                QMessageBox.information(
                    self,
                    "Limit Reached",
                    f"Maximum of {max_vehicle_rows} entries reached.",
                )
                return
            vehicle_table.insertRow(current_row_count)
            vehicle_table.setItem(current_row_count, 1, QTableWidgetItem(""))
            vehicle_table.setCellWidget(current_row_count, 2, QComboBox())
            table_state["refresh_rows"]()
            vehicle_table.selectRow(current_row_count)
            self._hide_vertical_header(vehicle_table)

        def remove_selected_vehicle_row():
            """Remove the currently selected vehicle row and refresh row numbers/options."""
            vehicle_table = table_state["table_widget"]
            selected_row = vehicle_table.currentRow()
            if selected_row >= 0:
                vehicle_table.removeRow(selected_row)
                table_state["refresh_rows"]()
                if vehicle_table.rowCount() > 0:
                    vehicle_table.selectRow(min(selected_row, vehicle_table.rowCount() - 1))

        page_scroll_area, vehicle_table = self._build_table_shell(
            section_schema,
            column_headers=["Number", "Name", "Type"],
            on_add_clicked=add_vehicle_row,
            on_remove_clicked=remove_selected_vehicle_row,
        )

        horizontal_header = vehicle_table.horizontalHeader()
        if horizontal_header:
            horizontal_header.setSectionResizeMode(0, QHeaderView.ResizeMode.Interactive)
            horizontal_header.setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
            horizontal_header.setSectionResizeMode(2, QHeaderView.ResizeMode.Interactive)
        vehicle_table.setColumnWidth(0, 60)
        vehicle_table.setColumnWidth(2, 160)

        refresh_rows = self._populate_vehicle_dynamic_map_table(vehicle_table, section_schema)
        self._hide_vertical_header(vehicle_table)
        table_state["table_widget"] = vehicle_table
        table_state["refresh_rows"] = refresh_rows

        self._table_schemas[section_name] = section_schema
        self.widgets_map[section_name] = ("vehicle_dynamic_map", vehicle_table)
        return page_scroll_area

    def _populate_vehicle_dynamic_map_table(self, vehicle_table, section_schema: VehicleDynamicMapSchema):
        """
        Load numbered vehicle entries from `<source>.vehicles` sections into `vehicle_table`.

        Args:
            vehicle_table (QTableWidget): Target table widget to populate.
            section_schema (VehicleDynamicMapSchema): Schema definition for the vehicle section.

        Returns:
            Callable: Function (`refresh_rows`) that updates row numbers and allowed vehicle types.
        """
        vehicle_types = section_schema.vehicle_types
        label_to_type_key = {vehicle_type.label: vehicle_type.key for vehicle_type in vehicle_types}
        type_key_to_label = {vehicle_type.key: vehicle_type.label for vehicle_type in vehicle_types}
        vehicle_types_by_key = {vehicle_type.key: vehicle_type for vehicle_type in vehicle_types}
        all_type_labels = list(label_to_type_key)
        default_type_label = vehicle_types[0].label if vehicle_types else ""

        vehicles_by_number = {}
        for type_key, expected_label in type_key_to_label.items():
            ini_section = f"{type_key}.vehicles"
            if self.config.has_section(ini_section):
                for key_str, vehicle_name in self.config.items(ini_section):
                    try:
                        vehicles_by_number[int(key_str)] = (vehicle_name, expected_label)
                    except ValueError:
                        continue

        # Vehicle numbers start at 1 and run consecutively up to the highest configured ID
        total_rows = max(max(vehicles_by_number.keys(), default=0), 1)
        rows_data = [vehicles_by_number.get(vehicle_num, ("", default_type_label)) for vehicle_num in range(1, total_rows + 1)]

        vehicle_table.setRowCount(len(rows_data))

        def refresh_rows():
            """Synchronize 1-based row numbers and per-row allowed vehicle type choices."""
            for row_idx in range(vehicle_table.rowCount()):
                vehicle_table.setItem(row_idx, 0, self._make_readonly_item(str(row_idx + 1)))

                type_combo_box = vehicle_table.cellWidget(row_idx, 2)
                if not isinstance(type_combo_box, QComboBox):
                    type_combo_box = QComboBox()
                    vehicle_table.setCellWidget(row_idx, 2, type_combo_box)

                previous_type = type_combo_box.currentText()
                allowed_labels = []
                for type_label in all_type_labels:
                    vehicle_type_key = label_to_type_key[type_label]
                    vehicle_type = vehicle_types_by_key[vehicle_type_key]
                    max_key = vehicle_type.max_key
                    if max_key is None or (row_idx + 1) <= max_key:
                        allowed_labels.append(type_label)

                type_combo_box.blockSignals(True)
                type_combo_box.clear()
                type_combo_box.addItems(allowed_labels)
                if previous_type in allowed_labels:
                    type_combo_box.setCurrentText(previous_type)
                elif allowed_labels:
                    type_combo_box.setCurrentIndex(0)
                type_combo_box.blockSignals(False)

        for row_idx, (vehicle_name, _) in enumerate(rows_data):
            vehicle_table.setItem(row_idx, 1, QTableWidgetItem(vehicle_name))
            vehicle_table.setCellWidget(row_idx, 2, QComboBox())

        refresh_rows()

        for row_idx, (_, vehicle_type_label) in enumerate(rows_data):
            type_combo_box = vehicle_table.cellWidget(row_idx, 2)
            if isinstance(type_combo_box, QComboBox) and type_combo_box.findText(vehicle_type_label) != -1:
                type_combo_box.setCurrentText(vehicle_type_label)

        return refresh_rows

    def create_dynamic_map_page(self, section_name, section_schema: DynamicMapSchema):
        """
        Create a key/value table page for dynamic map sections such as `video_streams`.

        Args:
            section_name (str): Name of the dynamic map section in the schema.
            section_schema (DynamicMapSchema): Schema definition for this map section.

        Returns:
            QScrollArea: Scrollable widget containing the key/value table.
        """
        key_range = section_schema.key_range
        table_state = {}

        def add_map_row():
            """Append a new key/value row, assigning the next available key if `key_range` is set."""
            map_table = table_state["table_widget"]
            current_row_count = map_table.rowCount()

            if key_range:
                start_key, end_key = key_range
                max_entries = end_key - start_key + 1
                if current_row_count >= max_entries:
                    QMessageBox.information(
                        self,
                        "Limit Reached",
                        f"Maximum of {max_entries} entries ({start_key}–{end_key}) reached.",
                    )
                    return

                existing_keys = set()
                for row_idx in range(current_row_count):
                    key_item = map_table.item(row_idx, 0)
                    if key_item and key_item.text().strip():
                        existing_keys.add(key_item.text().strip())

                next_key = ""
                for candidate_key in range(start_key, end_key + 1):
                    if str(candidate_key) not in existing_keys:
                        next_key = str(candidate_key)
                        break

                key_item = self._make_readonly_item(next_key)
            else:
                key_item = QTableWidgetItem("")

            map_table.insertRow(current_row_count)
            map_table.setItem(current_row_count, 0, key_item)
            map_table.setItem(current_row_count, 1, QTableWidgetItem(""))
            map_table.selectRow(current_row_count)
            self._hide_vertical_header(map_table)

        def remove_selected_map_row():
            """Remove the currently selected row from the key/value table."""
            map_table = table_state["table_widget"]
            selected_row = map_table.currentRow()
            if selected_row >= 0:
                map_table.removeRow(selected_row)
                if map_table.rowCount() > 0:
                    map_table.selectRow(min(selected_row, map_table.rowCount() - 1))

        page_scroll_area, map_table = self._build_table_shell(
            section_schema,
            column_headers=["Key", "Value"],
            on_add_clicked=add_map_row,
            on_remove_clicked=remove_selected_map_row,
        )

        horizontal_header = map_table.horizontalHeader()
        if horizontal_header:
            horizontal_header.setSectionResizeMode(0, QHeaderView.ResizeMode.Interactive)
            horizontal_header.setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        map_table.setColumnWidth(0, 150)

        self._populate_dynamic_map_table(map_table, section_name, section_schema)
        self._hide_vertical_header(map_table)
        table_state["table_widget"] = map_table

        self._table_schemas[section_name] = section_schema
        self.widgets_map[section_name] = ("dynamic_map", map_table)
        return page_scroll_area

    def _populate_dynamic_map_table(self, map_table, section_name, section_schema: DynamicMapSchema):
        """
        Populate `map_table` with key/value pairs from `section_name` in `self.config`.

        Args:
            map_table (QTableWidget): Target key/value table widget.
            section_name (str): INI and schema section name to read entries from.
            section_schema (DynamicMapSchema): Schema definition for the section.
        """
        rows_data = list(self.config.items(section_name)) if self.config.has_section(section_name) else []
        has_key_range = section_schema.key_range is not None

        map_table.setRowCount(len(rows_data))
        for row_idx, (key_str, value_str) in enumerate(rows_data):
            key_item = self._make_readonly_item(key_str) if has_key_range else QTableWidgetItem(key_str)
            map_table.setItem(row_idx, 0, key_item)
            map_table.setItem(row_idx, 1, QTableWidgetItem(value_str))

    # ------------------------------------------------------------------
    # ACTION BUTTON AND DIALOG FUNCTIONS
    # ------------------------------------------------------------------

    def _populate_config_from_ui(self):
        """
        Write current values from all mapped UI widgets and tables into `self.config`.
        """
        for widget_key, (config_section_type, target_widget) in self.widgets_map.items():
            if config_section_type == "vehicle_dynamic_map" and isinstance(target_widget, QTableWidget):
                section_schema = self._get_vehicle_map_schema(widget_key)
                vehicle_types = section_schema.vehicle_types
                label_to_type_key = {vehicle_type.label: vehicle_type.key for vehicle_type in vehicle_types}

                for vehicle_type in vehicle_types:
                    type_key = vehicle_type.key
                    ini_section = f"{type_key}.vehicles"
                    if self.config.has_section(ini_section):
                        self.config.remove_section(ini_section)
                    self.config.add_section(ini_section)

                for row_idx in range(target_widget.rowCount()):
                    vehicle_number_item = target_widget.item(row_idx, 0)
                    vehicle_name_item = target_widget.item(row_idx, 1)
                    type_combo_box = target_widget.cellWidget(row_idx, 2)
                    if not (vehicle_number_item and vehicle_name_item):
                        continue

                    type_key = label_to_type_key.get(type_combo_box.currentText()) if isinstance(type_combo_box, QComboBox) else None
                    if type_key:
                        self.config.set(
                            f"{type_key}.vehicles",
                            vehicle_number_item.text().strip(),
                            vehicle_name_item.text().strip(),
                        )

            elif config_section_type == "dynamic_map" and isinstance(target_widget, QTableWidget):
                section_name = widget_key
                if self.config.has_section(section_name):
                    self.config.remove_section(section_name)
                self.config.add_section(section_name)

                for row_idx in range(target_widget.rowCount()):
                    key_item = target_widget.item(row_idx, 0)
                    value_item = target_widget.item(row_idx, 1)
                    if key_item and key_item.text().strip():
                        self.config.set(
                            section_name,
                            key_item.text().strip(),
                            value_item.text().strip() if value_item else "",
                        )

            else:
                section_name, option_name = widget_key
                if not self.config.has_section(section_name):
                    self.config.add_section(section_name)
                self.config.set(section_name, option_name, self._get_widget_value(config_section_type, target_widget))

    def _refresh_ui_from_config(self):
        """
        Reload all UI widgets and tables from `self.config` (falling back to schema defaults).
        """
        for widget_key, (config_section_type, target_widget) in self.widgets_map.items():
            if config_section_type == "vehicle_dynamic_map" and isinstance(target_widget, QTableWidget):
                self._populate_vehicle_dynamic_map_table(target_widget, self._get_vehicle_map_schema(widget_key))
                self._hide_vertical_header(target_widget)
            elif config_section_type == "dynamic_map" and isinstance(target_widget, QTableWidget):
                self._populate_dynamic_map_table(target_widget, widget_key, self._get_dynamic_map_schema(widget_key))
                self._hide_vertical_header(target_widget)
            else:
                section_name, option_name = widget_key
                option_contents = self._find_option_def(section_name, option_name)
                current_value = self._get_val_from_config(section_name, option_name, option_contents)
                self._set_widget_value(config_section_type, option_contents, target_widget, current_value)

    def _load_defaults_into_ui(self):
        """
        Reset all UI widgets and tables to their schema default values without writing to disk.
        """
        for widget_key, (config_section_type, target_widget) in self.widgets_map.items():
            if config_section_type == "vehicle_dynamic_map" and isinstance(target_widget, QTableWidget):
                vehicle_types = self._get_vehicle_map_schema(widget_key).vehicle_types
                type_key_to_label = {vehicle_type.key: vehicle_type.label for vehicle_type in vehicle_types}
                default_type_label = vehicle_types[0].label if vehicle_types else ""

                target_widget.setRowCount(1)
                target_widget.setItem(0, 0, self._make_readonly_item("1"))
                target_widget.setItem(0, 1, QTableWidgetItem(""))

                type_combo_box = QComboBox()
                type_combo_box.addItems(list(type_key_to_label.values()))
                if default_type_label and type_combo_box.findText(default_type_label) != -1:
                    type_combo_box.setCurrentText(default_type_label)
                target_widget.setCellWidget(0, 2, type_combo_box)
                self._hide_vertical_header(target_widget)

            elif config_section_type == "dynamic_map" and isinstance(target_widget, QTableWidget):
                section_schema = self._get_dynamic_map_schema(widget_key)
                has_key_range = section_schema.key_range is not None
                target_widget.setRowCount(1)
                key_item = self._make_readonly_item("1") if has_key_range else QTableWidgetItem("")
                target_widget.setItem(0, 0, key_item)
                target_widget.setItem(0, 1, QTableWidgetItem(""))
                self._hide_vertical_header(target_widget)

            else:
                section_name, option_name = widget_key
                option_contents = self._find_option_def(section_name, option_name)
                self._set_widget_value(
                    config_section_type,
                    option_contents,
                    target_widget,
                    option_contents.default,
                )

    def _save_config_to_path(self, file_path):
        """
        Sync UI state into `self.config` and write the configuration to `file_path`.

        Args:
            file_path (str): Destination file path for saving the INI configuration.

        Returns:
            bool: `True` if saved successfully, otherwise `False`.
        """
        self._populate_config_from_ui()
        try:
            with open(file_path, "w") as config_file:
                self.config.write(config_file)
            return True
        except Exception as error:
            QMessageBox.critical(self, "Error", f"Failed to save configuration file:\n{error}")
            return False

    def on_save(self):
        """
        Save settings to `self.config_file`, prompt for a server restart, and close the dialog.
        """
        if not self._save_config_to_path(self.config_file):
            return

        restart_reply = QMessageBox.question(
            self,
            "Settings Saved",
            "Settings have been successfully saved.\n\nWould you like to restart now for changes to take effect?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        self.restart_requested = restart_reply == QMessageBox.StandardButton.Yes
        self.accept()

    def on_export(self):
        """
        Prompt the user for a destination path and export the current settings to an INI file.
        """
        export_file_path, _ = QFileDialog.getSaveFileName(
            self,
            "Export Settings",
            self.config_file,
            "INI Files (*.ini);;All Files (*)",
        )
        if not export_file_path:
            return

        if self._save_config_to_path(export_file_path):
            QMessageBox.information(
                self,
                "Export Successful",
                f"Settings successfully exported to:\n{export_file_path}",
            )

    def on_reload(self):
        """
        Prompt for confirmation and reload settings from `self.config_file`, discarding unsaved changes.
        """
        confirm_reply = QMessageBox.question(
            self,
            "Reload from File",
            "Are you sure you want to discard unsaved changes and reload from file?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
        )
        if confirm_reply != QMessageBox.StandardButton.Yes:
            return

        self.config = self._load_config_parser(self.config_file)
        self._refresh_ui_from_config()
        QMessageBox.information(self, "Reloaded", "Settings reloaded from file successfully.")

    def on_defaults(self):
        """
        Prompt for confirmation and reset all UI controls to their schema default values.
        """
        confirm_reply = QMessageBox.question(
            self,
            "Load Defaults",
            "Are you sure you want to reset all settings to their default values?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
        )
        if confirm_reply != QMessageBox.StandardButton.Yes:
            return

        self._load_defaults_into_ui()
        QMessageBox.information(
            self,
            "Defaults Loaded",
            "All settings have been reset to their defaults. Click Save to apply.",
        )
