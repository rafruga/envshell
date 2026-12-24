# Modified for the independent Rafruwu EnvShell adaptation (2026). See repository NOTICE and CREDITS.md; original notices retained.
import compat_cachyos
from modules.envdock.envdock_experimental import EnvDock as EnvDockExperimental
from modules.envdock.envdock import EnvDock
from fabric import Application
import sys
import setproctitle

from utils.shell_runtime import configure_logging, watch_styles
from config.c import c

configure_logging()

if __name__ == "__main__":
	if c.get_rule("Dock.enable"):
		app = Application(
			"envshellDock",
			EnvDock() if not c.get_rule("Dock.experimental") else EnvDockExperimental(),
			open_inspector=len(sys.argv) > 1,
		)
	else:
		exit()
	setproctitle.setproctitle("Dock")

	css_file = watch_styles(app)
	app.run()
