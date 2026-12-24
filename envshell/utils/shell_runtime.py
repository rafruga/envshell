"""Shared initialization for the two Fabric shell processes."""
from pathlib import Path

from fabric.utils import monitor_file
from loguru import logger

from utils.functions import apply_style

_STYLES = Path(__file__).resolve().parents[1] / "styles"
_QUIET_LOGGERS = (
    "fabric.hyprland.widgets",
    "fabric.widgets.wayland",
    "fabric.audio.service",
    "fabric.bluetooth.service",
    "fabric.core.application",
)


def configure_logging():
    for name in _QUIET_LOGGERS:
        logger.disable(name)


def watch_styles(app):
    """Return the monitor so the caller retains it for the application's lifetime."""
    monitor = monitor_file(str(_STYLES))
    monitor.connect("changed", lambda *_: apply_style(app))
    apply_style(app)
    return monitor
