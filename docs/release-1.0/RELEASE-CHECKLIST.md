# Release checklist — 1.0.0-rc.2

This public candidate is a source-only snapshot; the development repository, full upstream history and local settings remain separate.

## Maintainer validation before publishing

- [ ] Verify notch behavior in fullscreen (hide, exit/restore, optional OSD; recording indicator remains visible).
- [ ] Verify Dock auto-hide, EnvSpace window switching, Panel menus, tray activation and lock/unlock in the real session.
- [ ] Review the source and license policy: AGPL-3.0-only combined edition; Apache-2.0 upstream LICENSE and notices preserved. External dependencies are not bundled.
- [ ] Review the export logs for source compilation, 17 unit tests, first run, GTK CSS, 47 SVGs and isolated service setup/idempotency.
- [ ] Inspect the exported directory and SHA-256 manifest. No .git history, generated config, binaries, venv or personal capture files.
- [ ] Only publish reviewed screenshots separately, with clearance of their contents and no personal data.

## Known limitations

- Reference platform CachyOS/Hyprland 0.57.2/UWSM/Python 3.12. A fresh graphical install on a separate machine and long-duration testing remain outstanding.
- Hymission is separately installed; exact installed source revision is unconfirmed. Use a compatible plugin build for EnvSpace.
- EnvGreeter Native and system login configuration are not part of this release.
- License records are attribution and review materials, not legal certification.

Promote the candidate to stable after fresh graphical-session testing and feedback.
