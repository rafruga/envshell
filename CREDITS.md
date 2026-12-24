# Credits and acknowledgements

## Original project

- [E3nviction / EnvShell](https://github.com/E3nviction/envshell) — original implementation, UI concepts, configuration, and foundation for this adaptation. The original project's Apache-2.0 license and attribution are retained.
- The original README acknowledges [Hyprland](https://github.com/hyprwm/Hyprland), [Fabric](https://github.com/Fabric-Development/fabric), and [Axenide's dotfiles](https://github.com/Axenide/Dotfiles). Their contributions and inspiration remain acknowledged here.

## Rafruwu edition

- **Rafruwu** — adaptation maintainer, product direction, design decisions, local integration and interactive testing.
- **ChatGPT** — assisted with implementation, review, documentation and verification of the patch workflow. The maintainer's acceptance and the recorded tests determine what is included.

- Original 2026 EnvShell mark, workstation illustration and geometric fallback icon family — Rafruwu edition, with ChatGPT assistance. Released under AGPL-3.0-only.

## Ecosystem

- [CachyOS](https://cachyos.org/) — reference distribution and session environment.
- [StyledWidgets](https://github.com/E3nviction/StyledWidgets) — styling library by Enviction, MIT at the pinned revision.
- [Hymission](https://github.com/gfhdhytghd/hymission) — compositor-native window/workspace overview used by EnvSpace.
- [GTK](https://www.gtk.org/), [PyGObject](https://pygobject.gnome.org/), [Cairo](https://www.cairographics.org/) and GTK layer shell — toolkit and rendering ecosystem.
- [PipeWire](https://pipewire.org/), [WirePlumber](https://gitlab.freedesktop.org/pipewire/wireplumber) and [playerctl](https://github.com/altdesktop/playerctl) — system audio and media integration.
- [Hyprlock](https://github.com/hyprwm/hyprlock), [Hypridle](https://github.com/hyprwm/hypridle) and [Hyprpolkitagent](https://github.com/hyprwm/hyprpolkitagent) — external session tools.
- [wl-clipboard](https://github.com/bugaevc/wl-clipboard), [cliphist](https://github.com/sentriz/cliphist), [grim](https://gitlab.freedesktop.org/emersion/grim), [slurp](https://github.com/emersion/slurp) and [wf-recorder](https://github.com/ammen99/wf-recorder) — clipboard and capture tools.
- [ddcutil](https://github.com/rockowitz/ddcutil), [wlr-randr](https://gitlab.freedesktop.org/emersion/wlr-randr) and [Hyprsunset](https://github.com/hyprwm/hyprsunset) — external display tools.
- [MangoHud](https://github.com/flightlessmango/MangoHud) — optional overlay and benchmark logging.
- The reference desktop uses the KDE/Dolphin, Papirus and Breeze icon ecosystems. The user's installed icon themes and wallpaper are not included in the adaptation export.
- Noctalia and its CachyOS integration provided the original session environment. EnvShell replaces the shell services in the reference setup; this is not a Noctalia derivative license claim.
- [ReGreet](https://github.com/rharish101/ReGreet), greetd and cage — separately installed login ecosystem, credited for the related EnvGreeter experiment; not part of this shell release archive.

All listed projects, authors and trademarks are independent. The attribution does not assert endorsement or transfer of rights. See the [third-party licensing review](docs/release-1.0/THIRD-PARTY.md).
