# Modified for the independent Rafruwu EnvShell adaptation (2026). See repository NOTICE and CREDITS.md; original notices retained.
import compat_cachyos
from utils.app_scope import stop_panel_bluetooth
from modules.envnotch.envnotch import EnvNotch
from modules.envpanel.envpanel import EnvPanel
from modules.envcorners.envcorners import EnvCorners
from modules.envnoti.envnoti import EnvNoti
from modules.envnoti.notification_store import notifications
from modules.envnoti.envnoticenter import EnvNotiCenter
from modules.envlight.envlight import EnvLight
from fabric import Application
import sys
import setproctitle

from utils.shell_runtime import configure_logging, watch_styles
from config.c import c
from utils.roam import envshell_service
from utils.panel_ipc import PanelIPC

from widgets.mousecapture import MouseCapture

configure_logging()

if __name__ == "__main__":
	envcorners = EnvCorners()
	envnoti = None
	envnoticenter = None
	envnotch = None
	envpanel = None
	if c.get_rule("Notifications.enable"):
		envnoti = EnvNoti()
		envnoticenter = MouseCapture(layer="top", child_window=EnvNotiCenter())
		envshell_service.connect("show-notificationcenter-changed", envnoticenter.toggle_mousecapture)
		notifications.connect("toggle-requested", envnoticenter.toggle_mousecapture)
	if c.get_rule("Notch.enable"):
		envnotch = EnvNotch()
	if c.get_rule("Panel.enable"):
		envpanel = EnvPanel()
	else:
		exit()
	apps = [
		envnotch,
		envpanel,
		envcorners,
		envnoti,
		envnoticenter,
	]
	apps = [window for window in apps if window is not None]
	app = Application(
		"envshellPanel",
		*apps,
		open_inspector=len(sys.argv) > 1,
	)
	setproctitle.setproctitle("Panel")
	panel_ipc = PanelIPC(envpanel, envnoticenter, envnotch)
	try:
		panel_ipc.start()
		css_file = watch_styles(app)
		app.run()
	finally:
		try:
			panel_ipc.stop()
		finally:
			stop_panel_bluetooth()
