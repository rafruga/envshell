<div align="center">
  <img src="envshell/assets/svgs/envshell-mark.svg" alt="EnvShell — Rafruwu edition mark" width="96" height="96" />
  <h1>EnvShell</h1>
  <p><strong>A cohesive desktop shell for Hyprland.</strong></p>
  <p>Rafruwu edition · GTK3 · Wayland · Frost visual language</p>
  <p>
    <a href="https://github.com/rafruga/envshell/releases/tag/v1.0.0-rc.2"><strong>Release 1.0.0-rc.2</strong></a>
    · <a href="docs/release-1.0/INSTALLATION.md">Install</a>
    · <a href="docs/release-1.0/USAGE.md">User guide</a>
    · <a href="docs/release-1.0/README.es.md">Español</a>
  </p>
</div>

![EnvShell on Hyprland — desktop, top bar, notch and dock](docs/gallery/01-desktop.webp)

EnvShell brings a coordinated desktop experience to Hyprland: a minimal top bar, dynamic notch, intelligent dock, translucent controls, keyboard-driven search and integrated desktop tools. The core is built with GTK3 and Fabric, with native compositor integration where available.

This is an independent adaptation of [E3nviction/envshell](https://github.com/E3nviction/envshell), maintained and tested by Rafruwu. It is not an official upstream release or a Linux distribution.

## In action

| Control Center | EnvLight |
| --- | --- |
| ![Translucent control center](docs/gallery/02-control-center.webp) | ![Keyboard-driven application launcher](docs/gallery/03-envlight.webp) |
| **EnvSpace** | **EnvSettings** |
| ![Window overview with private content obscured](docs/gallery/04-envspace.webp) | ![EnvSettings information panel](docs/gallery/05-envsettings.webp) |

[Browse the full screenshot gallery and image credits →](docs/gallery/README.md)

## Desktop experience

| Component | Experience |
| --- | --- |
| **Panel & Notch** | App context, media, workspaces, OSD, system tray and configurable fullscreen behavior |
| **Dock** | Pinned and running apps, drag-to-reorder, context menus and intelligent auto-hide |
| **Control Center** | Network, Bluetooth, audio devices, volume, display brightness and quiet mode |
| **Notifications** | Notification history and integrated desktop alerts |
| **EnvLight** | Apps, calculations, clipboard, emojis, wallpapers and window-picker access |
| **EnvSpace** | Compositor-native window and workspace overview through the external Hymission plugin |
| **EnvSettings** | Glass materials, typography, motion, preferences, shortcuts and profiles |
| **EnvCapture & EnvDisplay** | Screenshots, recording, monitor management and night light |
| **EnvGame** | Focus-based gaming policy, optional local MangoHud settings and performance analysis |
| **Session** | Energy and session actions, coordinated Hyprlock theme |

The core processes run as separate systemd user services. Applications launched from the shell can be isolated in their own scopes. EnvSpace delegates window previews to the compositor instead of maintaining a separate Python renderer.

## Installation

**Reference environment:** CachyOS, Hyprland 0.57.2 (Lua configuration API), UWSM, Wayland and Python 3.12.

- Fabric for GTK3, GTK layer shell, GObject introspection, Cvc and the pinned [Python dependencies](requirements.cachyos.txt).
- Compatible Hymission build for EnvSpace.
- Supported system tools and hardware for optional features such as brightness and MangoHud.

Read the [installation guide](docs/release-1.0/INSTALLATION.md) before configuring a new session.

```bash
git clone --branch v1.0.0-rc.2 https://github.com/rafruga/envshell.git
cd envshell/envshell
python3 install.py --prepare-venv --requirements ../requirements.cachyos.txt
../.venv/bin/python install.py --dependencies
```

On a fresh checkout, the installer can create the missing user service units. Activation is a separate step that requires a compatible graphical session:

```bash
../.venv/bin/python install.py --setup-user
../.venv/bin/python install.py --activate
```

No automatic removal of another shell, privileged configuration change or plugin installation is performed. If Panel and Dock already work, do not recreate or reactivate their services.

## Documentation

| Guide | |
| --- | --- |
| [Installation](docs/release-1.0/INSTALLATION.md) | Dependencies, session integration and setup |
| [User guide](docs/release-1.0/USAGE.md) | Keyboard shortcuts and everyday use |
| [Architecture](docs/release-1.0/ARCHITECTURE.md) | Components, services and extension points |
| [Troubleshooting](docs/release-1.0/TROUBLESHOOTING.md) | Diagnostics and recovery |
| [Changelog](CHANGELOG.md) | Release notes |
| [Release checklist](docs/release-1.0/RELEASE-CHECKLIST.md) | Validation status |
| [Español](docs/release-1.0/README.es.md) | Spanish overview and documentation |

## Release status

**1.0.0-rc.2 — Public release candidate.** All 17 regression tests passed on the reviewed source; the reference live stability audit reported no errors. An installation in a separate graphical session, external-component compatibility and long-running stability still require validation. EnvGreeter Native is a separate experiment and is not included.

Run the tests from the application directory:

```bash
../.venv/bin/python -B -m unittest discover -s tests -v
```

Report reproducible problems via [GitHub Issues](https://github.com/rafruga/envshell/issues). Include the Hyprland version, relevant system details and steps to reproduce; remove private data from logs.

## Origin, license and credits

The Rafruwu edition as a combined work and its original contributions use **AGPL-3.0-only** (see [COPYING](COPYING) and [license policy](LICENSE-POLICY.md)). E3nviction’s original Apache-2.0 [LICENSE](LICENSE), attribution and notices are retained. Fabric (GNU AGPL v3 at the pinned revision), StyledWidgets (MIT at the pinned revision) and external components retain their own terms.

- [Credits](CREDITS.md) · [Notice](NOTICE) · [Third-party review](docs/release-1.0/THIRD-PARTY.md)
- [Upstream base revision](https://github.com/E3nviction/envshell/tree/fbecaa3d0575fc4a03071b842a693b303884c457)
- [Source provenance](SOURCE-PROVENANCE.md)
- [Original visual resources](envshell/assets/README.md)

Application and tray icons continue to use the installed theme. Old upstream screenshots and iMac artwork are excluded from the current source tree; upstream history remains available in the development repository and is not republished in this source snapshot.
