# Changelog

## 1.0.0-rc.2 — source publication candidate (2026-12-24)

- Configurable notch fullscreen policy: hide, OSD only, or always visible; recording indication retained.
- 17 regression tests; source-only snapshot without generated configuration or historical assets.
- Public installer keeps dependency checks, venv preparation and systemd setup/activation; removes private patch replay and recovery commands.
- External Hymission must match the installed compositor. Fresh graphical-session validation on a separate machine remains outstanding.

## 1.0 RC — release preparation (2026-12-24)

- Separate Gio/GioUnix compatibility from runtime side effects; first-config import no longer requires the live shell entry point.
- Replace inherited graphics with 47 original editable SVG assets; remove 33 old image files from the active source tree.
- Align fresh default Dock pins with Dolphin and Kitty, bottom position, and EnvShell identity. Existing user configuration remains untouched.
- Adopt AGPL-3.0-only for the combined adaptation and original contributions, preserving the Apache-2.0 upstream LICENSE.


## 1.0.0 — Rafruwu edition (release candidate, 2026-12-24)

This version describes the independent local adaptation; it is not an upstream release tag.

### Added

- Unified Frost materials, preferences for typography, icon consistency and motion.
- Dynamic notch media/OSD, system tray, notification center and complete control-center controls.
- EnvLight's app, window, wallpaper, emoji and clipboard workflows; direct keyboard IPC.
- EnvSettings, optional profiles and personalization controls.
- Native EnvSpace integration with Hymission; EnvCapture, EnvDisplay and night light.
- EnvGame focus policy, local MangoHud profiles, overlay entry points and benchmark summaries.
- Independent systemd user services and scoped application launches.
- Unified source installer/recovery, regression tests, installation templates and documentation.

### Changed

- Notification and tray ownership migrated to EnvShell in the reference CachyOS session.
- Startup, preferences and shared style handling consolidated.
- More bounded work, fewer auxiliary processes and visibility-aware updates.
- Improved DDC/CI handling, focus, tray activation, configuration initialization and session CLI imports.
- Coordinated lockscreen appearance and session actions based on Hyprlock.

### Removed

- The former Python window carousel, window switcher and Deck OpenGL renderer, plus their unused preview helpers.
- Reliance on Noctalia for the core shell services in the reference environment. Package removal and third-party login setup are not installer operations.

### Validation and limitations

- Consolidation archive and release source hashes verified. Ten regression tests passed locally and in the reconstructed source fixture.
- The live audit preceding consolidation reported no errors; the full install/activation workflow on a new machine remains to be validated.
- EnvGreeter Native remains a separate ReGreet-based project experiment. No root-level system changes or login authentication configuration are included.
- Public distribution/tagging still requires review of third-party licenses, reproducible dependencies and assets. Exact dependency revisions are not included in the reviewed source delta unless already part of the repository.
