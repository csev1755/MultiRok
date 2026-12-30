import argparse
import datetime
import json
import logging
import os
import sys
import threading
from dataclasses import dataclass, field

import colorlog
from aiohttp import web
from PyQt6.QtWidgets import QApplication

from devices import VEHICLE_TYPES_SCHEMA
from server.go2rtc import VIDEO_STREAMS_SCHEMA, Go2RTC
from server.manager import PlayManager
from server.web import WEB_SERVER_SCHEMA, init_webserver
from server.settings import OptionFields, OptionSchema, SettingsPageSchema, SettingsSchema, create_default_config


@dataclass(frozen=True)
class LoggingSettings(OptionFields):
    """Settings for application, aiohttp, and go2rtc logging."""

    main: OptionSchema = field(
        default_factory=lambda: OptionSchema(
            type="choice",
            choices=("DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"),
            default="WARNING",
            label="Main Logging Level",
            description="Verbosity of the main application logging messages.",
        )
    )
    aiohttp: OptionSchema = field(
        default_factory=lambda: OptionSchema(
            type="choice",
            choices=("DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"),
            default="ERROR",
            label="AIOHTTP Logging Level",
            description="Verbosity of aiohttp server logging messages.",
        )
    )
    go2rtc: OptionSchema = field(
        default_factory=lambda: OptionSchema(
            type="choice",
            choices=("DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"),
            default="ERROR",
            label="go2rtc Logging Level",
            description="Verbosity of go2rtc application logging messsages.",
        )
    )
    file: OptionSchema = field(
        default_factory=lambda: OptionSchema(
            type="bool",
            default=False,
            label="Enable Log File",
            description="The server will save all logs to a file when selected.",
        )
    )


LOGGING_SCHEMA = SettingsPageSchema(label="Logging", options=LoggingSettings())
CONFIG_SCHEMA = SettingsSchema(
    webserver=WEB_SERVER_SCHEMA,
    logging=LOGGING_SCHEMA,
    video_streams=VIDEO_STREAMS_SCHEMA,
    vehicle_types=VEHICLE_TYPES_SCHEMA,
)

version_string = "MultiRok (dev)"

# Handle paths when bundled via PyInstaller
if getattr(sys, "frozen", False) and hasattr(sys, "_MEIPASS"):
    app_dir = getattr(sys, "_MEIPASS")
    bundle_dir = getattr(sys, "_MEIPASS")
else:
    app_dir = "."
    bundle_dir = "."

argparser = argparse.ArgumentParser()
config = {}

if __name__ == "__main__":
    argparser.add_argument(
        "-c",
        "--config",
        dest="config_file",
        help="Name of the config file",
        default="settings.json",
    )
    args = argparser.parse_args()

    # Read the user's config, generating the default file on first run.
    config_file = os.path.join(app_dir, args.config_file)
    if os.path.exists(config_file):
        with open(config_file, encoding="utf-8") as config_input:
            config = json.load(config_input)
    else:
        config = create_default_config(CONFIG_SCHEMA)
        with open(config_file, "w", encoding="utf-8") as config_output:
            json.dump(config, config_output, indent=4)
            config_output.write("\n")
        print(f"Created default configuration file '{config_file}'")

    # Configure logging
    main_log_level = config["logging"]["main"]

    console_handler = colorlog.StreamHandler()
    console_handler.setLevel(main_log_level)
    console_handler.setFormatter(
        colorlog.ColoredFormatter(
            "%(asctime)s - %(log_color)s%(levelname)s%(reset)s - %(name)s - %(message)s",
            log_colors={
                "DEBUG": "cyan",
                "INFO": "green",
                "WARNING": "yellow",
                "ERROR": "red",
                "CRITICAL": "red,bg_white",
            },
        )
    )

    handlers: list[logging.Handler] = [console_handler]
    if config["logging"]["file"]:
        log_filename = f"MultiRok-{datetime.datetime.now().strftime('%Y-%m-%d_%H-%M-%S')}.log"
        logfile_handler = logging.FileHandler(os.path.join(app_dir, log_filename))
        logfile_handler.setFormatter(logging.Formatter("%(asctime)s - %(levelname)s - %(name)s - %(message)s"))
        handlers.append(logfile_handler)
    logging.basicConfig(level=main_log_level, handlers=handlers)

    aiohttp_log_level = config["logging"]["aiohttp"]
    logging.getLogger("aiohttp.access").setLevel(aiohttp_log_level)

    logger = logging.getLogger(version_string)

    print(f"{version_string}")

    # Init manager and webserver
    play_manager = PlayManager(config=config, logger=logger)
    aiohttp_app = init_webserver(bundle_dir, config, play_manager, version_string)

    # Start go2rtc if configured
    go2rtc = None
    go2rtc_log_level = config["logging"]["go2rtc"]
    if config["webserver"]["enable_video"]:
        go2rtc = Go2RTC(bundle_dir, config, go2rtc_log_level, logger)
        go2rtc.start()

    # Start the webserver in a background thread
    listen_port = config["webserver"]["listen_port"] or 5001

    def start_webserver():
        try:
            web.run_app(
                aiohttp_app,
                host=config["webserver"]["listen_ip"],
                port=listen_port,
                shutdown_timeout=0.1,
                handle_signals=False,
            )
        except Exception as e:
            logger.error(f"Webserver failed to start or crashed: {e}")

    web_thread = threading.Thread(target=start_webserver, daemon=True)
    web_thread.start()

    # Start PyQt Application on the main thread
    try:
        from server.gui.main_gui import MultiRokGUI

        app = QApplication(sys.argv)
        gui = MultiRokGUI(play_manager, go2rtc, bundle_dir, config_file, listen_port)
        logging.getLogger().addHandler(gui.log_handler)
        gui.show()
        sys.exit(app.exec())
    except Exception as e:
        logger.error(f"GUI failed to start or crashed: {e}")
    finally:
        print("Program interrupted, exiting...")
        if go2rtc:
            go2rtc.stop()
        sys.exit(0)
