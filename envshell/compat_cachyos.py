# Modified for the independent Rafruwu EnvShell adaptation (2026). See repository NOTICE and CREDITS.md; original notices retained.
import gi
from utils.gi_compat import Gio

# Cvc / Fabric audio compatibility
gi.require_version("Cvc", "1.0")
from gi.repository import Cvc

if not hasattr(Cvc.MixerStream, "get_volume"):
    Cvc.MixerStream.get_volume = lambda self: self.get_property("volume")


# Initialize envShell communication files
from pathlib import Path

for filename, content in (
    ("/tmp/envctl.socket", "{}"),
    ("/tmp/envshell.socket", "true\n"),
):
    try:
        with Path(filename).open("x") as file:
            file.write(content)
    except FileExistsError:
        pass
