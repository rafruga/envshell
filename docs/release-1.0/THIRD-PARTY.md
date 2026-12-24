# Third-party licensing review

## Status

This document is an attribution and release-review record, not a legal opinion or a declaration that every component has been fully cleared for public distribution. The maintainer has selected AGPL-3.0-only for the combined adaptation and its original contributions. See [COPYING](../../COPYING) and [license policy](../../LICENSE-POLICY.md). Public release still requires final tree and history review.

**Preserve the original license.** E3nviction/envshell publishes its source under Apache-2.0. The original LICENSE file from the exact checkout is retained rather than replaced. Changes to upstream files carry a prominent modification notice. Retain existing attribution and any existing NOTICE contents; the adaptation's added credits supplement them.

Primary sources:
- [Upstream EnvShell repository](https://github.com/E3nviction/envshell)
- [Upstream LICENSE](https://github.com/E3nviction/envshell/blob/master/LICENSE)
- [Apache License 2.0, section 4](https://www.apache.org/licenses/LICENSE-2.0.html)

The repository's public metadata was reviewed; the local documentation installer checks the original LICENSE at the exact base revision. New authorship/copyright ownership is not assigned by this document.

## Known license information

| Component | Role | Upstream license indication | Scope |
| --- | --- | --- | --- |
| E3nviction/envshell | Source foundation | Apache-2.0 | Retain LICENSE and source notices |
| Fabric | Imported GTK widget framework | GNU AGPL v3 license text at exact revision (current upstream package declares AGPL-3.0-or-later) | Review combined-work distribution obligations |
| StyledWidgets | Imported styling library | MIT at exact installed revision | Keep its license and copyright notice if redistributing copies |
| Hymission | External Hyprland plugin, installed 0.13.0 | Upstream LICENSE: GNU GPL v3; exact installed VCS revision not identified | Independently installed plugin, not bundled |
| cinnamon-desktop / Cvc | Audio typelib, installed 6.8.2-1.1 | GPL-2.0-or-later and LGPL-family code; 6.8.2 source contains COPYING and COPYING.LIB | System dependency, not bundled |
| ReGreet | Base of the separate EnvGreeter experiment | GPL-3.0-or-later source notices | Not part of this ZIP; retain GPL and corresponding source when distributing that derivative |

Primary sources:
- [Fabric repository](https://github.com/Fabric-Development/fabric) and [package manifest](https://github.com/Fabric-Development/fabric/blob/main/PKGBUILD)
- [Hymission repository](https://github.com/gfhdhytghd/hymission) (runtime 0.13.0; exact commit not identified)
- [Cinnamon Desktop 6.8.2 COPYING](https://github.com/linuxmint/cinnamon-desktop/blob/6.8.2/COPYING), [COPYING.LIB](https://github.com/linuxmint/cinnamon-desktop/blob/6.8.2/COPYING.LIB) and [Cvc mixer-control source](https://github.com/linuxmint/cinnamon-desktop/blob/6.8.2/libcvc/gvc-mixer-control.c)
- [ReGreet repository](https://github.com/rharish101/regreet) and [license-identified sample](https://github.com/rharish101/ReGreet/blob/main/regreet.sample.toml)
- [GNU license compatibility guide](https://www.gnu.org/licenses/quick-guide-gplv3.html)

Fabric and StyledWidgets license files were verified at the exact locally reported VCS revisions using GitHub file contents. Other entries are upstream indications, not verified license expressions for every installed version. EnvShell directly imports Fabric; it is not enough to assume that keeping dependency files outside the ZIP eliminates the AGPL issue. The Fabric revision is identified below. The maintainer selected AGPL-3.0-only for the combined work, while preserving upstream Apache-2.0 terms and attribution. Distribution obligations still apply. If distributing a combined work covered by AGPL obligations, provide the applicable license texts, corresponding source and notices as required. Do not unilaterally replace the upstream Apache-2.0 notice or assume an exception exists.

## Reference environment inventory (2026-12-24)

The maintainer reported the installed distribution versions below. The two VCS license files were independently retrieved from the exact commits:

- Fabric 0.0.2 — [5ab94b5e64ba342af2ef2abf829d1f2b0d9a032a: LICENSE](https://github.com/Fabric-Development/fabric/blob/5ab94b5e64ba342af2ef2abf829d1f2b0d9a032a/LICENSE), GNU Affero General Public License, version 3. Git blob SHA: `0ad25db4bd1d86c452db3f9602ccdbe172438f52`. Do not infer the exact “or later” grant from the bare license text alone.
- StyledWidgets 0.0.1 — [bfb293d1040d162ca3926478f5ee099ee34a4853: LICENSE](https://github.com/E3nviction/StyledWidgets/blob/bfb293d1040d162ca3926478f5ee099ee34a4853/LICENSE), MIT, copyright Enviction (2025). Git blob SHA: `9131364df82be8397985d7bfaaf63b39ac8097fb`.

Both Git revisions are pinned in [requirements.cachyos.txt](../../requirements.cachyos.txt). The following package metadata was supplied by the reference desktop; verify the actual license files before redistributing dependencies. These are a reference environment, not a full transitive lockfile.

| Python distribution | Installed version | Reported metadata |
| --- | --- | --- |
| PyGObject | 3.50.0 | LGPLv2+ |
| pycairo | 1.27.0 | LGPL-2.1-only OR MPL-1.1 |
| hyprpy | 0.1.10 | MIT |
| loguru | 0.7.3 | MIT |
| setproctitle | 1.3.4 | BSD (variant not identified by the reported classifier) |
| toml | 0.10.2 | MIT |
| psutil | 7.2.2 | BSD-3-Clause |
| PyOpenGL | 4.0.0 | BSD-3-Clause |
| annotated-types | 0.7.0 | MIT |
| click | 8.1.8 | BSD (classifier only) |
| numpy | 2.2.4 | BSD (classifier only) |
| pulsectl | 24.12.0 | MIT |
| pydantic | 2.10.6 | MIT |
| pydantic_core | 2.27.2 | MIT |
| typing_extensions | 4.12.2 | Python Software Foundation License |

The clean reference venv installed all 17 pinned distributions and passed the
dependency consistency check, 10 original regression tests and runtime
dependency probe. First-config initialization exposed a missing Gio compatibility
shim; the follow-up fixes it and the release export repeats the isolated first-run test.

The system package inventory also reports BSD-3-Clause for Hyprland, Hyprlock, Hypridle and Hyprpolkitagent; LGPL-family terms for GTK3, GTK layer shell, Python GObject/Cairo and playerctl; GPL-family terms for cliphist, wl-clipboard, awww, ddcutil and ReGreet; MIT for UWSM, grim, slurp, brightnessctl, wlr-randr, wf-recorder and MangoHud. These are independently installed tools, not bundled binaries. Hyprsunset reports BSD-3-Clause. The installed Hymission version is 0.13.0; its exact VCS revision remains unconfirmed. Cvc is supplied by cinnamon-desktop 6.8.2-1.1. All 17 clean Python distributions are identified; metadata does not replace license-text review when bundling third-party packages.

## Additional components and assets

Complete the inventory for the remaining Python and system packages (including transitive dependencies), any vendored components and the exact Hymission build. See [CREDITS.md](../../CREDITS.md) for project references. A dependency's absence of license metadata is not a permission grant.

- The source ZIP does not redistribute third-party binaries, venv, the native greeter or plugin build.
- The active tree replaces the 45 inherited SVGs and removes the imac SVG/PNG and 31 old screenshots. The new 47 SVGs and generator are original AGPL-3.0-only resources. No icon theme, wallpaper, font or third-party trademark artwork is bundled. The upstream Git history still contains the previous assets. This source snapshot excludes that history and does not redistribute its images.
- Personal wallpapers, album covers, application logos, profile avatars, screenshots with protected material and live device data are excluded from the documentation package.
- If images are added to a future README, use a cleared image and provide credit where required. Do not imply affiliation with Apple, CachyOS, Noctalia, or the upstream maintainers.

## Before public distribution

1. The maintainer has chosen AGPL-3.0-only for the adaptation, retaining Apache-2.0 upstream terms; exact Fabric and StyledWidgets LICENSE files are identified. Confirm Hymission revision for reproducibility and review any package-specific notices if bundling dependencies.
2. The clean reference venv verified all 17 pinned Python distributions. Preserve exact requirements and review any future additions.
3. Retain the upstream LICENSE and notices; preserve corresponding source where required. Include license texts for redistributed components.
4. Audit the final distribution tree, commit history if published, and any future screenshots. The current bundled assets are original SVGs; do not include personal wallpaper or proprietary artwork without authorization.
5. Record the approved license decision (done) and seek qualified open-source licensing advice if any combined-work or history-distribution issue remains.
6. Only then publish/tag a public release. Local workflow checkpoints and private Git commits do not require changing the upstream LICENSE.

Links and observations recorded for the 2026-12-24 documentation review. Versions and license terms can evolve; verify against the exact revisions before release.
