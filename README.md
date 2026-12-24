# EnvShell — Rafruwu edition

**1.0.0-rc.2** · **A cohesive Wayland desktop shell for Hyprland, built on EnvShell and Fabric.**

[Español](docs/release-1.0/README.es.md) · [Installation](docs/release-1.0/INSTALLATION.md) · [User guide](docs/release-1.0/USAGE.md) · [Architecture](docs/release-1.0/ARCHITECTURE.md) · [Changelog](CHANGELOG.md)

This is an independent adaptation of [E3nviction/envshell](https://github.com/E3nviction/envshell), maintained and tested by Rafruwu. It brings a unified translucent visual language, a native GTK3 interface, keyboard-driven desktop interactions and a modular gaming workflow to a CachyOS/Hyprland session. It is not a new upstream release, a distribution, or an official product of any of the projects it uses.

## Desktop experience

| Component | What it does |
| --- | --- |
| Panel & Notch | App context, workspace controls, media, notifications, OSD, system tray and configurable fullscreen notch |
| Dock | Pinned and running apps, reordering, context menus and intelligent hiding |
| Control Center | Network, Bluetooth, audio devices, volume, display brightness and quiet mode |
| EnvLight | App search, calculations, clipboard, emojis, wallpapers and window-picker access |
| EnvSpace | Native workspace/window overview through the external Hymission plugin |
| EnvSettings | Preferences, glass materials, typography, motion, shortcuts and profiles |
| EnvCapture & EnvDisplay | Screenshots, recording, display management and night-light controls |
| EnvGame | Focus-based gaming policy and optional local MangoHud configuration and analysis |
| Session | Session actions and a coordinated Hyprlock theme |

The core processes run as separate systemd user services. Applications launched from the shell can be isolated in their own scopes. EnvSpace delegates rendering to the compositor rather than maintaining the previous Python window-preview renderer.

## Requirements

- CachyOS/Arch-family system, Wayland, systemd user session and Hyprland using its Lua API. Reference environment: CachyOS, Hyprland 0.57.2, UWSM, Python 3.12.
- Fabric for GTK3, GTK layer shell, GObject introspection, Cvc and the reference Python dependencies in [requirements.cachyos.txt](requirements.cachyos.txt).
- A compatible Hymission build for EnvSpace. Optional features need the corresponding system tools and supported hardware.

This is a source release candidate, not a compatibility guarantee for every distribution, GPU, compositor version or monitor. The dedicated native EnvGreeter experiment is **not** shipped by this source installer.

## Getting started

From the repository root, enter the application directory:

    cd envshell
    python3 install.py --prepare-venv --requirements ../requirements.cachyos.txt
    ../.venv/bin/python install.py --dependencies

Read [the installation guide](docs/release-1.0/INSTALLATION.md) before preparing a new session. On a fresh checkout the installer can create missing user service units; activation is separate and requires a compatible graphical session. No automatic removal of another shell, privileged configuration change or plugin installation is performed.

    ../.venv/bin/python install.py --setup-user
    ../.venv/bin/python install.py --activate

If Panel and Dock are already working, do not recreate or reactivate the services.

## Development and validation

From the application directory:

    ../.venv/bin/python -B -m unittest discover -s tests -v

The source includes 17 regression tests covering preferences, atomic writes, stale updates, EnvSpace, frame pacing, session CLI, first-config compatibility, original assets and fullscreen notch policy. The previous live stability audit reported no errors. A fresh system installation, external components and long-duration stability still require validation.

- [Troubleshooting](docs/release-1.0/TROUBLESHOOTING.md)
- [Release checklist](docs/release-1.0/RELEASE-CHECKLIST.md)

## Origin, license and credits

The Rafruwu edition as a combined work and its original contributions use **AGPL-3.0-only** (see [COPYING](COPYING) and [license policy](LICENSE-POLICY.md)). E3nviction’s original Apache-2.0 [LICENSE](LICENSE), attribution and notices are retained. Fabric (GNU AGPL v3 at the pinned revision), StyledWidgets (MIT at the pinned revision) and external components retain their own terms. See [NOTICE](NOTICE), [CREDITS.md](CREDITS.md) and [third-party review](docs/release-1.0/THIRD-PARTY.md).

Base source revision: [fbecaa3d0575fc4a03071b842a693b303884c457](https://github.com/E3nviction/envshell/tree/fbecaa3d0575fc4a03071b842a693b303884c457).

![EnvShell mark](envshell/assets/svgs/envshell-mark.svg)

The bundled [visual resources](envshell/assets/README.md) are original SVGs for this edition. Application and tray icons continue to use the installed theme. Old upstream screenshots and iMac artwork are excluded from the current source tree; the original upstream history remains available in the development repository and is not republished in this source snapshot.
