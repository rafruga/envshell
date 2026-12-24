"""Pure generation of scoped GTK3 styles from finite, validated choices."""
from utils.appearance_store import validate, SURFACES, FONTS, ACCENTS, MOTIONS

# Explicit sizes preserve Harmony's hierarchy, exclude emoji, legacy glyphs and notch.
TEXT_SIZES = {
    "#env-panel #global-title-button label, #env-panel #global-menu-button-view label, #env-panel #global-menu-button-window label, #env-panel #global-menu-button-help label, #env-panel #date-time": 12,
    "#dropdown-option #dropdown-option-label, menu > menuitem > label, menu.env-dock-context menuitem label, tooltip label": 13,
    "#dropdown-option-keybind": 12,
    "#control-center-menu .cc-surface label": 12,
    "#control-center-menu .cc-surface .cc-muted, #control-center-menu .cc-surface .cc-device-section": 11,
    "#control-center-menu .cc-surface .cc-calendar-heading": 15,
    "#env-light .env-light-surface entry.env-light-search": 20,
    "#env-light .env-light-title": 14,
    "#env-light .env-light-description, #env-light .env-light-tab label": 12,
    "#env-light .env-light-section, #env-light .env-light-status, #env-light .env-light-row-action": 11,
    "#env-noti-center .env-noti-heading, #env-session .session-title": 18,
    ".env-notice-app, .env-notice-group": 11,
    ".env-notice-title": 14,
    ".env-notice-body, .env-notice-time, #env-session .session-description": 12,
    "#env-session .session-action label, .settings-window label, .settings-window button, .settings-window entry, .settings-window combobox, .settings-window spinbutton, .settings-window textview, .settings-window textview text": 13,
    ".settings-window .brand-title": 20,
    ".settings-window .page-title": 24,
    ".settings-window .muted, .settings-window .sidebar-footer": 12,
}
TEXT_NODES = """
#env-panel label, #dropdown-options label, menu menuitem label, tooltip label,
#control-center-menu label:not(#left-player-icon), #control-center-menu entry,
#env-light label:not(.env-light-emoji), #env-light entry,
#env-noti-center label, .env-toast label, #env-session label, #about-menu label,
#envshell-osd label, .settings-window label, .settings-window entry,
.settings-window button, .settings-window combobox, .settings-window spinbutton,
.settings-window textview, .settings-window textview text
""".strip()
ACCENT_NODES = """
#control-center-menu button.cc-tile.cc-on .cc-tile-icon,
#control-center-menu calendar.cc-calendar:selected,
#env-noti-center .env-noti-focus switch:checked,
#more-info-button, .settings-window button.primary, .settings-window switch:checked,
.settings-window button.suggested-action, #control-center-menu button.cc-game-mode.cc-game-selected, .settings-window checkbutton check:checked,
.settings-window radiobutton radio:checked, .settings-window entry selection, .settings-window textview text selection
""".strip()
HOVER_NODES = """
#env-panel .button, #env-panel .button:hover, #env-panel .button.active,
#env-panel .env-tray-icon, #dropdown-option, #dropdown-option:hover,
menu > menuitem, menu > menuitem:hover, menu.env-dock-context menuitem,
#control-center-menu button.cc-tile, #control-center-menu .cc-surface button.cc-icon-button,
#control-center-menu button.cc-text-button, #control-center-menu button.cc-device-link,
#control-center-menu button.cc-device-row, #control-center-menu button.cc-tray-row,
#env-light .env-light-row, #env-light .env-light-tab, #env-light .env-light-wallpaper-tile,
#env-light .env-light-emoji-tile, #env-light .env-light-tool, #env-light .env-light-search,
#env-session .session-action, .env-notice-action, .env-notice-close,
#env-noti-center .env-noti-group-toggle, #more-info-button,
.settings-window .settings-nav row, .settings-window button, .settings-window button:hover
""".strip()
STATE_NODES = """
#control-center-menu .cc-tile-icon, #env-noti-center .env-noti-focus switch,
#env-noti-center .env-noti-focus switch slider, .settings-window switch, .settings-window switch slider
""".strip()

def generate(values, transparent=True):
    v = validate(values)
    rules = ["/* EnvSettings appearance overrides — no rules for the current defaults. */"]
    def rule(selector, declaration):
        rules.append(f"{selector} {{ {declaration} }}")
    if transparent:
        for key, (_, selector) in SURFACES.items():
            if v[key]:
                # Change only the material alpha; no geometry, reflections or mouse catcher.
                rgb = "0,0,0" if key == "control_cards" else "30,31,34"
                rule(selector, f"background-color: rgba({rgb},{v[key]/100:.2f});")
    if not transparent:
        rule("menu, menu.env-dock-context", "background-color: #202124; background-image: none; box-shadow: none;")
    if v["accent"] != "actual":
        _, color, light = ACCENTS[v["accent"]]
        rule(ACCENT_NODES, f"background-color: {color};")
        rule("#more-info-button:hover, .settings-window button.primary:hover",
             f"background-color: shade({color},1.12);")
        rule("#control-center-menu button.cc-device-row .cc-device-check", f"color: {light};")
    if v["font"] != "actual":
        rule(TEXT_NODES, f'font-family: "{FONTS[v["font"]]}", "Adwaita Sans", "Noto Sans", "Fira Code Nerd Font", sans-serif;')
    if v["text_scale"] != 100:
        for selector, size in TEXT_SIZES.items():
            rule(selector, f"font-size: {size*v['text_scale']/100:.2f}px;")
    if v["motion"] != "actual":
        hover, state = MOTIONS[v["motion"]][1]
        rule(HOVER_NODES, f"transition: background-color {hover}ms ease-out, border-color {hover}ms ease-out, color {hover}ms ease-out;")
        rule(STATE_NODES, f"transition: background-color {state}ms ease-out, color {state}ms ease-out;")
    return "\n".join(rules) + "\n"
