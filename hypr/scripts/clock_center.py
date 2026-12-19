#!/usr/bin/env python3
"""
clock_center.py — Полноэкранный всплывающий Центр Управления (GtkLayerShell)
Открывается при клике на время в Waybar:
- Занимает 100% экрана вплотную под/над Waybar (margin=0 + exclusive_zone=0)
- Обычные окна под ним НЕ сдвигаются и НЕ меняются
- Вкладки:
  1. Главная и Календарь
  2. Тема и Цвета (с встроенной всплывающей палитрой цветов для любого объекта)
  3. Wi-Fi (полноценное управление сетями через nmcli)
  4. Bluetooth (полноценное управление устройствами через bluetoothctl)
  5. Мониторы (2 экрана)
  6. Обои
"""
import datetime
import glob
import json
import os
import re
import signal
import subprocess
import sys
import threading

import gi

gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
gi.require_version("GdkPixbuf", "2.0")
gi.require_version("GtkLayerShell", "0.1")
from gi.repository import Gtk, Gdk, GdkPixbuf, GLib, GtkLayerShell

HOME = os.path.expanduser("~")
CONFIG_DIR = os.environ.get("XDG_CONFIG_HOME", os.path.join(HOME, ".config"))
CACHE_DIR = os.environ.get("XDG_CACHE_HOME", os.path.join(HOME, ".cache"))
HYPR_DIR = os.path.join(CONFIG_DIR, "hypr")
SCRIPTS_DIR = os.path.join(HYPR_DIR, "scripts")
WALLPAPER_DIR = os.path.join(HOME, "wallpapers")
THUMB_DIR = os.path.join(CACHE_DIR, "sidebar_thumbs")

PID_FILE = os.path.join(CACHE_DIR, "clock_center.pid")
THEME_FILE = os.path.join(CACHE_DIR, "sidebar_theme")
LANG_FILE = os.path.join(CACHE_DIR, "dots_lang")
WAYBAR_POS_FILE = os.path.join(CACHE_DIR, "waybar_position")
MODE_FILE = os.path.join(CACHE_DIR, "hypr_window_mode")
PROFILE_FILE = os.path.join(CACHE_DIR, "active_profile")
WP_IDX_FILE = os.path.join(CACHE_DIR, "wallpaper_index")

os.makedirs(CACHE_DIR, exist_ok=True)
os.makedirs(THUMB_DIR, exist_ok=True)

QUICK_SWATCHES = [
    "#000000", "#0b0b0f", "#181820", "#262632", "#ffffff", "#d4d4dc",
    "#ff007f", "#ff3b30", "#ff9500", "#ffcc00", "#34c759", "#00f0ff",
    "#0a84ff", "#5e5ce6", "#bf5af2", "#88c0d0", "#cba6f7", "#f5c2e7",
]

LOCALES = {
    "ru": {
        "title": "⚙  ЦЕНТР УПРАВЛЕНИЯ",
        "tab_home": "📅  Главная и Календарь",
        "tab_theme": "🎨  Тема и Цвета",
        "tab_wifi": "󰤨  Wi-Fi Сети",
        "tab_bt": "󰂯  Bluetooth",
        "tab_monitors": "🖥  Мониторы (2 экрана)",
        "tab_wallpapers": "🖼  Обои",
        "close": "✕  Закрыть (Esc)",
        "lang_btn": "🌐 EN",
        "calendar_title": "КАЛЕНДАРЬ",
        "modes_title": "РЕЖИМ ОКОН",
        "mode_tiling": "▦ Тайлинг (Обычный)",
        "mode_floating": "🪟 Свободный (Плавающий)",
        "waybar_title": "ПАНЕЛЬ WAYBAR",
        "wb_top": "⬆ Вверху",
        "wb_bottom": "⬇ Внизу",
        "wb_hide": "👁 Скрыть",
        "wireless_title": "СВЯЗЬ И ПИТАНИЕ",
        "wifi": "󰤨 Wi-Fi",
        "bt": "󰂯 Bluetooth",
        "airplane": "✈ Авиа",
        "power": "󰁹 Эко",
        "music_title": "МЕДИА И ГРОМКОСТЬ",
        "output_title": "УСТРОЙСТВО ВЫВОДА ЗВУКА",
        "bright_title": "ЯРКОСТЬ ЭКРАНА",
        "no_music": "Ничего не играет",
        "profiles_title": "ПРОФИЛЬ ОКРУЖЕНИЯ",
        "presets_title": "ГОТОВЫЕ ПРЕСЕТЫ ТЕМ",
        "custom_colors_title": "ПОЛНАЯ НАСТРОЙКА ЦВЕТОВ (НАЖМИТЕ НА ЦВЕТ ДЛЯ ПАЛИТРЫ)",
        "geom_title": "ГЕОМЕТРИЯ И ПРОЗРАЧНОСТЬ ОКОН",
        "apply_colors": "✔ Применить свои цвета",
        "reset_colors": "↺ Сбросить к пресету",
        "pick_ok": "✔ Выбрать цвет",
        "grp_hypr": "🪟 Окна (Hyprland)",
        "grp_waybar": "📊 Панель Waybar",
        "grp_kitty": "💻 Терминал Kitty",
        "grp_ui": "🎨 Виджет настроек",
        "wifi_title": "УПРАВЛЕНИЕ WI-FI СЕТЯМИ",
        "wifi_on": "Wi-Fi Включён",
        "wifi_off": "Wi-Fi Выключен",
        "wifi_scan": "↻ Сканировать",
        "wifi_scanning": "Сканирование...",
        "wifi_connect": "Подключиться",
        "wifi_disconnect": "Отключить",
        "wifi_forget": "Забыть",
        "wifi_connected": "● Подключено",
        "wifi_pass_ph": "Введите пароль для сети...",
        "wifi_none": "Сети не найдены",
        "bt_title": "УПРАВЛЕНИЕ BLUETOOTH",
        "bt_on": "Bluetooth Включён",
        "bt_off": "Bluetooth Выключен",
        "bt_scan": "↻ Поиск устройств (8с)",
        "bt_scanning": "Поиск устройств...",
        "bt_connect": "Подключить",
        "bt_disconnect": "Отключить",
        "bt_pair": "Сопрячь",
        "bt_remove": "Удалить",
        "bt_connected": "● Подключено",
        "bt_paired": "Сохранено",
        "bt_new": "Новое",
        "bt_none": "Устройства не найдены",
        "mon_title": "НАСТРОЙКА 2-Х МОНИТОРОВ",
        "laptop_lbl": "💻 Ноутбук:",
        "ext_lbl": "🖥 Внешний:",
        "no_ext": "Не подключён (подключите HDMI / DP)",
        "mon_modes": "РЕЖИМ РАБОТЫ",
        "m_ext_primary": "★ Внешний — главный (вкладки 1–9 там, 1 закреплённая на ноуте)",
        "m_mirror": "📺 Транслировать туда (Дублирование / Mirror)",
        "m_extend": "◫ Расширенный (2 независимых экрана)",
        "m_ext_only": "🖥 Только внешний",
        "m_lap_only": "💻 Только ноутбук",
        "ext_scale": "РАЗМЕР ИНТЕРФЕЙСА (МАСШТАБ ВНЕШНЕГО)",
        "lap_scale": "МАСШТАБ НОУТБУКА",
        "apply_mon": "✔ Применить настройки мониторов",
        "refresh": "↻ Обновить",
        "auto": "Авто",
        "wp_empty": "В папке ~/wallpapers пока нет изображений",
    },
    "en": {
        "title": "⚙  CONTROL CENTER",
        "tab_home": "📅  Dashboard & Calendar",
        "tab_theme": "🎨  Theme & Color Editor",
        "tab_wifi": "󰤨  Wi-Fi Networks",
        "tab_bt": "󰂯  Bluetooth",
        "tab_monitors": "🖥  Dual Monitors",
        "tab_wallpapers": "🖼  Wallpapers",
        "close": "✕  Close (Esc)",
        "lang_btn": "🌐 RU",
        "calendar_title": "CALENDAR",
        "modes_title": "WINDOW MODE",
        "mode_tiling": "▦ Tiling (Default)",
        "mode_floating": "🪟 Floating (Free)",
        "waybar_title": "WAYBAR POSITION",
        "wb_top": "⬆ Top",
        "wb_bottom": "⬇ Bottom",
        "wb_hide": "👁 Hide",
        "wireless_title": "CONNECTIVITY & POWER",
        "wifi": "󰤨 Wi-Fi",
        "bt": "󰂯 Bluetooth",
        "airplane": "✈ Flight",
        "power": "󰁹 Eco",
        "music_title": "MEDIA & VOLUME",
        "output_title": "AUDIO OUTPUT",
        "bright_title": "DISPLAY BRIGHTNESS",
        "no_music": "Nothing Playing",
        "profiles_title": "ENVIRONMENT PROFILE",
        "presets_title": "THEME PRESETS",
        "custom_colors_title": "FULL COLOR EDITOR (CLICK ANY COLOR FOR PALETTE)",
        "geom_title": "WINDOW GEOMETRY & OPACITY",
        "apply_colors": "✔ Apply Custom Colors",
        "reset_colors": "↺ Reset to Preset",
        "pick_ok": "✔ Select Color",
        "grp_hypr": "🪟 Hyprland Windows",
        "grp_waybar": "📊 Waybar Panel",
        "grp_kitty": "💻 Kitty Terminal",
        "grp_ui": "🎨 Control Center UI",
        "wifi_title": "WI-FI NETWORKS",
        "wifi_on": "Wi-Fi Enabled",
        "wifi_off": "Wi-Fi Disabled",
        "wifi_scan": "↻ Scan Networks",
        "wifi_scanning": "Scanning...",
        "wifi_connect": "Connect",
        "wifi_disconnect": "Disconnect",
        "wifi_forget": "Forget",
        "wifi_connected": "● Connected",
        "wifi_pass_ph": "Enter Wi-Fi password...",
        "wifi_none": "No networks found",
        "bt_title": "BLUETOOTH DEVICES",
        "bt_on": "Bluetooth Enabled",
        "bt_off": "Bluetooth Disabled",
        "bt_scan": "↻ Scan Devices (8s)",
        "bt_scanning": "Scanning...",
        "bt_connect": "Connect",
        "bt_disconnect": "Disconnect",
        "bt_pair": "Pair",
        "bt_remove": "Remove",
        "bt_connected": "● Connected",
        "bt_paired": "Paired",
        "bt_new": "New",
        "bt_none": "No devices found",
        "mon_title": "DUAL MONITOR CONFIGURATION",
        "laptop_lbl": "💻 Laptop:",
        "ext_lbl": "🖥 External:",
        "no_ext": "Not connected (plug in HDMI / DP)",
        "mon_modes": "DISPLAY MODE",
        "m_ext_primary": "★ External Primary (workspaces 1–9 there, 1 pinned on laptop)",
        "m_mirror": "📺 Mirror / Cast to External",
        "m_extend": "◫ Extended (2 independent screens)",
        "m_ext_only": "🖥 External Only",
        "m_lap_only": "💻 Laptop Only",
        "ext_scale": "INTERFACE SIZE (EXTERNAL SCALE)",
        "lap_scale": "LAPTOP SCALE",
        "apply_mon": "✔ Apply Display Settings",
        "refresh": "↻ Refresh",
        "auto": "Auto",
        "wp_empty": "No images found in ~/wallpapers",
    },
}

STYLE_PRESETS = [
    ("black", "solid", "⬛ OLED Black"),
    ("black", "stealth", "🌑 Matte Stealth"),
    ("black", "glass", "🧊 Smoked Glass"),
    ("white", "clean", "⬜ Snow Clean"),
    ("white", "glass", "🥛 Frosted White"),
    ("white", "latte", "☕ Latte"),
    ("macos", "pitch_dark", "🖤 macOS Black"),
    ("macos", "glass", "💎 macOS Glass"),
    ("macos", "dark", "🌘 macOS Dark"),
    ("macos", "light", "🌖 macOS Light"),
    ("cyber", "neon", "👾 Cyber Neon"),
    ("cyber", "nord", "❄ Nord Arctic"),
]

COLOR_GROUPS = [
    (
        "grp_hypr",
        [
            ("active_border_1", "Активная рамка 1", "Active Border 1"),
            ("active_border_2", "Активная рамка 2", "Active Border 2"),
            ("inactive_border", "Неактивная рамка", "Inactive Border"),
            ("shadow_color", "Цвет тени окон", "Window Shadow"),
        ],
    ),
    (
        "grp_waybar",
        [
            ("waybar_bg", "Фон панели Waybar", "Waybar Background"),
            ("waybar_fg", "Текст Waybar", "Waybar Foreground"),
            ("waybar_module_bg", "Фон модулей", "Module Background"),
            ("waybar_accent", "Акцент (акт. стол)", "Accent / Active WS"),
            ("waybar_accent_fg", "Текст на акценте", "Accent Text"),
            ("waybar_border", "Рамка Waybar", "Waybar Border"),
            ("waybar_clock_fg", "Цвет часов", "Clock Text Color"),
        ],
    ),
    (
        "grp_kitty",
        [
            ("kitty_bg", "Фон терминала", "Terminal Background"),
            ("kitty_fg", "Текст терминала", "Terminal Text"),
            ("kitty_cursor", "Цвет курсора", "Cursor Color"),
            ("kitty_selection_bg", "Фон выделения", "Selection Background"),
            ("kitty_accent", "Акцент (папки/URL)", "Accent (Dirs/URL)"),
        ],
    ),
    (
        "grp_ui",
        [
            ("ui_bg", "Фон окна настроек", "Panel Background"),
            ("ui_card_bg", "Фон карточек", "Card Background"),
            ("ui_fg", "Основной текст", "Primary Text"),
            ("ui_accent", "Акцент кнопок", "Button Accent"),
            ("ui_border", "Границы карточек", "Card Borders"),
        ],
    ),
]


def run_bg(cmd):
    subprocess.Popen(cmd, shell=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)


def run_out(cmd, timeout=5):
    try:
        return subprocess.check_output(cmd, shell=True, stderr=subprocess.DEVNULL, timeout=timeout).decode(errors="ignore").strip()
    except Exception:
        return ""


def script_path(name):
    p = os.path.join(SCRIPTS_DIR, name)
    if os.path.isfile(p):
        return p
    return os.path.join(HOME, "hyprland_dots", "hypr", "scripts", name)


def get_lang():
    try:
        if os.path.isfile(LANG_FILE):
            l = open(LANG_FILE).read().strip()
            if l in LOCALES:
                return l
    except Exception:
        pass
    return "ru"


def is_light_preset():
    try:
        if os.path.isfile(THEME_FILE):
            th = open(THEME_FILE).read().strip()
            return th.startswith("white") or th == "macos_light"
    except Exception:
        pass
    return False


def load_custom_theme():
    out = run_out(f'bash "{script_path("custom_theme_ctl.sh")}" get')
    try:
        return json.loads(out)
    except Exception:
        return {}


def contrast_fg(hex_color):
    s = str(hex_color or "#ffffff").lstrip("#")
    if len(s) != 6:
        return "#000000"
    r, g, b = int(s[0:2], 16), int(s[2:4], 16), int(s[4:6], 16)
    lum = (0.299 * r + 0.587 * g + 0.114 * b) / 255.0
    return "#000000" if lum > 0.55 else "#ffffff"


def rgba_from_hex(hex_str):
    rgba = Gdk.RGBA()
    if not rgba.parse(str(hex_str or "#ffffff")):
        rgba.parse("#ffffff")
    return rgba


def hex_from_rgba(rgba):
    return "#{:02x}{:02x}{:02x}".format(
        int(round(rgba.red * 255)),
        int(round(rgba.green * 255)),
        int(round(rgba.blue * 255)),
    )


def build_css(custom_data):
    if custom_data.get("enabled"):
        bg = custom_data.get("ui_bg", "#0a0a0f")
        card = custom_data.get("ui_card_bg", "#14141c")
        fg = custom_data.get("ui_fg", "#f4f4f8")
        acc = custom_data.get("ui_accent", "#ffffff")
        brd = custom_data.get("ui_border", "#262632")
        acc_fg = contrast_fg(acc)
        muted = "#9999a8" if contrast_fg(bg) == "#ffffff" else "#555566"
    elif is_light_preset():
        bg, card, fg, acc, acc_fg, brd, muted = "#f5f5f8", "#ffffff", "#111116", "#111116", "#ffffff", "#dcdce4", "#666674"
    else:
        bg, card, fg, acc, acc_fg, brd, muted = "#09090d", "#13131b", "#f4f4f8", "#ffffff", "#000000", "#252532", "#8a8a9a"

    return f"""
* {{
    transition: none;
    font-family: "JetBrainsMono Nerd Font", "SF Pro Display", sans-serif;
}}
window {{
    background-color: {bg};
    color: {fg};
}}
.shell-root {{
    background-color: {bg};
    color: {fg};
}}
.top-header {{
    background-color: {card};
    border-bottom: 1px solid {brd};
    padding: 10px 18px;
}}
.app-title {{
    font-size: 15px;
    font-weight: bold;
    color: {fg};
    letter-spacing: 0.8px;
}}
.live-clock-small {{
    font-size: 13px;
    font-weight: bold;
    color: {acc};
}}
.nav-rail {{
    background-color: {card};
    border-right: 1px solid {brd};
    padding: 12px 10px;
    min-width: 230px;
}}
.nav-btn {{
    background-color: transparent;
    color: {muted};
    border: 1px solid transparent;
    border-radius: 10px;
    padding: 11px 12px;
    font-size: 12px;
    font-weight: bold;
    margin-bottom: 4px;
}}
.nav-btn:hover {{
    background-color: {bg};
    color: {fg};
    border-color: {brd};
}}
.nav-btn.active {{
    background-color: {acc};
    color: {acc_fg};
    border-color: {acc};
}}
.card {{
    background-color: {card};
    border: 1px solid {brd};
    border-radius: 14px;
    padding: 14px 16px;
}}
.list-row {{
    background-color: {bg};
    border: 1px solid {brd};
    border-radius: 10px;
    padding: 8px 12px;
}}
.sec-title {{
    color: {muted};
    font-size: 10px;
    font-weight: bold;
    letter-spacing: 1px;
    margin-bottom: 6px;
}}
.big-clock {{
    font-size: 52px;
    font-weight: bold;
    color: {fg};
}}
.big-date {{
    font-size: 15px;
    color: {muted};
    margin-bottom: 10px;
}}
calendar {{
    background-color: {bg};
    color: {fg};
    border: 1px solid {brd};
    border-radius: 10px;
    padding: 8px;
    font-size: 13px;
}}
calendar:selected {{
    background-color: {acc};
    color: {acc_fg};
    border-radius: 6px;
}}
calendar.header {{
    background-color: {card};
    color: {fg};
}}
.act-btn {{
    background-color: {bg};
    color: {fg};
    border: 1px solid {brd};
    border-radius: 9px;
    padding: 7px 12px;
    font-size: 11px;
    font-weight: bold;
}}
.act-btn:hover {{
    border-color: {acc};
}}
.act-btn.active {{
    background-color: {acc};
    color: {acc_fg};
    border-color: {acc};
}}
.primary-btn {{
    background-color: {acc};
    color: {acc_fg};
    border: none;
    border-radius: 10px;
    padding: 8px 16px;
    font-size: 12px;
    font-weight: bold;
}}
.primary-btn:hover {{
    opacity: 0.88;
}}
.color-row-lbl {{
    color: {fg};
    font-size: 11px;
}}
.hex-entry {{
    background-color: {bg};
    color: {fg};
    border: 1px solid {brd};
    border-radius: 6px;
    padding: 3px 8px;
    font-size: 11px;
    min-width: 82px;
}}
.swatch-btn {{
    border: 2px solid {brd};
    border-radius: 7px;
    min-width: 36px;
    min-height: 26px;
    padding: 0;
}}
.swatch-btn:hover {{
    border-color: {acc};
}}
.mini-swatch {{
    border: 1px solid {brd};
    border-radius: 5px;
    min-width: 24px;
    min-height: 22px;
    padding: 0;
}}
popover {{
    background-color: {card};
    color: {fg};
    border: 1px solid {brd};
    border-radius: 12px;
    padding: 10px;
}}
.badge-ok {{
    color: #34c759;
    font-size: 10px;
    font-weight: bold;
}}
.badge-muted {{
    color: {muted};
    font-size: 10px;
}}
scale trough {{
    background-color: {bg};
    border: 1px solid {brd};
    border-radius: 4px;
    min-height: 6px;
}}
scale highlight {{
    background-color: {acc};
    border-radius: 4px;
}}
scale slider {{
    background-color: {acc};
    border: 1px solid {brd};
    border-radius: 8px;
    min-width: 14px;
    min-height: 14px;
    margin: -4px;
}}
.wp-btn {{
    padding: 2px;
    border-radius: 8px;
    border: 2px solid transparent;
    background-color: transparent;
}}
.wp-btn:hover {{ border-color: {muted}; }}
.wp-btn.active-wp {{ border-color: {acc}; }}
"""


class ClockControlCenter:
    def __init__(self):
        self.lang = get_lang()
        self.t = LOCALES[self.lang]
        self.custom_theme = load_custom_theme()
        self.nav_btns = {}
        self.color_widgets = {}
        self.geom_scales = {}
        self.mode_btns = {}
        self.pos_btns = {}
        self.prof_btns = {}
        self.preset_btns = {}
        self.mon_mode_btns = {}
        self.mon_ext_scale_btns = {}
        self.mon_lap_scale_btns = {}
        self.wp_btns = []

        self.window = Gtk.Window(type=Gtk.WindowType.TOPLEVEL)
        self.window.set_title("clock-control-center")
        self.window.connect("destroy", self._quit)
        self.window.connect("key-press-event", self._on_key)

        # LayerShell: TOP + exclusive_zone=0 + margin=0 со всех сторон ->
        # Hyprland сам отдаёт Waybar его полосу, а наше окно растягивает ровно на 100% оставшегося экрана
        # без лишнего зазора сверху и без сдвига обычных окон!
        GtkLayerShell.init_for_window(self.window)
        GtkLayerShell.set_layer(self.window, GtkLayerShell.Layer.TOP)
        GtkLayerShell.set_namespace(self.window, "clock-control-center")
        GtkLayerShell.set_exclusive_zone(self.window, 0)
        GtkLayerShell.set_keyboard_mode(self.window, GtkLayerShell.KeyboardMode.ON_DEMAND)

        GtkLayerShell.set_anchor(self.window, GtkLayerShell.Edge.TOP, True)
        GtkLayerShell.set_anchor(self.window, GtkLayerShell.Edge.BOTTOM, True)
        GtkLayerShell.set_anchor(self.window, GtkLayerShell.Edge.LEFT, True)
        GtkLayerShell.set_anchor(self.window, GtkLayerShell.Edge.RIGHT, True)

        GtkLayerShell.set_margin(self.window, GtkLayerShell.Edge.TOP, 0)
        GtkLayerShell.set_margin(self.window, GtkLayerShell.Edge.BOTTOM, 0)
        GtkLayerShell.set_margin(self.window, GtkLayerShell.Edge.LEFT, 0)
        GtkLayerShell.set_margin(self.window, GtkLayerShell.Edge.RIGHT, 0)

        self.css_provider = Gtk.CssProvider()
        Gtk.StyleContext.add_provider_for_screen(
            Gdk.Screen.get_default(), self.css_provider, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION
        )
        self._apply_css()

        self._build_ui()
        self.window.show_all()
        GLib.timeout_add(1000, self._tick_clock)

    def _apply_css(self):
        self.css_provider.load_from_data(build_css(self.custom_theme).encode())

    def _on_key(self, _, event):
        if event.keyval == Gdk.KEY_Escape:
            self._quit()

    def _quit(self, *_):
        try:
            if os.path.isfile(PID_FILE):
                os.remove(PID_FILE)
        except Exception:
            pass
        Gtk.main_quit()

    def _tick_clock(self):
        now = datetime.datetime.now()
        if hasattr(self, "big_clock_lbl"):
            self.big_clock_lbl.set_text(now.strftime("%H:%M:%S"))
        if hasattr(self, "big_date_lbl"):
            self.big_date_lbl.set_text(now.strftime("%A, %d %B %Y"))
        if hasattr(self, "hdr_clock_lbl"):
            self.hdr_clock_lbl.set_text(now.strftime("%H:%M  •  %d.%m.%Y"))
        return True

    def _build_ui(self):
        t = self.t
        root = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        root.get_style_context().add_class("shell-root")

        # Верхняя шапка
        hdr = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
        hdr.get_style_context().add_class("top-header")

        lbl_title = Gtk.Label(label=t["title"], xalign=0)
        lbl_title.get_style_context().add_class("app-title")
        hdr.pack_start(lbl_title, False, False, 0)

        self.hdr_clock_lbl = Gtk.Label(label=datetime.datetime.now().strftime("%H:%M  •  %d.%m.%Y"))
        self.hdr_clock_lbl.get_style_context().add_class("live-clock-small")
        hdr.pack_start(self.hdr_clock_lbl, True, True, 0)

        btn_lang = Gtk.Button(label=t["lang_btn"])
        btn_lang.get_style_context().add_class("act-btn")
        btn_lang.connect("clicked", self._on_toggle_lang)
        hdr.pack_end(btn_lang, False, False, 0)

        btn_close = Gtk.Button(label=t["close"])
        btn_close.get_style_context().add_class("act-btn")
        btn_close.connect("clicked", self._quit)
        hdr.pack_end(btn_close, False, False, 0)
        root.pack_start(hdr, False, False, 0)

        # Основное тело: левая навигация + Gtk.Stack
        body = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=0)

        nav = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        nav.get_style_context().add_class("nav-rail")

        self.stack = Gtk.Stack()
        self.stack.set_transition_type(Gtk.StackTransitionType.CROSSFADE)
        self.stack.set_transition_duration(120)

        pages = [
            ("home", t["tab_home"], self._page_home()),
            ("theme", t["tab_theme"], self._page_theme()),
            ("wifi", t["tab_wifi"], self._page_wifi()),
            ("bt", t["tab_bt"], self._page_bt()),
            ("monitors", t["tab_monitors"], self._page_monitors()),
            ("wallpapers", t["tab_wallpapers"], self._page_wallpapers()),
        ]
        for key, label, widget in pages:
            self.stack.add_named(widget, key)
            btn = Gtk.Button(label=label)
            btn.set_property("xalign", 0.05)
            btn.get_style_context().add_class("nav-btn")
            if key == "home":
                btn.get_style_context().add_class("active")
            btn.connect("clicked", self._switch_tab, key)
            self.nav_btns[key] = btn
            nav.pack_start(btn, False, False, 0)

        body.pack_start(nav, False, False, 0)
        body.pack_start(self.stack, True, True, 0)
        root.pack_start(body, True, True, 0)

        self.window.add(root)

    def _switch_tab(self, btn, key):
        for b in self.nav_btns.values():
            b.get_style_context().remove_class("active")
        if key in self.nav_btns:
            self.nav_btns[key].get_style_context().add_class("active")
        self.stack.set_visible_child_name(key)
        if key == "wifi":
            self._wifi_refresh(rescan=False)
        elif key == "bt":
            self._bt_refresh()

    def _on_toggle_lang(self, _):
        new_l = "en" if self.lang == "ru" else "ru"
        with open(LANG_FILE, "w") as f:
            f.write(new_l)
        run_bg(f'bash "{script_path("lang_ctl.sh")}" set {new_l}')
        self._quit()

    def _sec_lbl(self, text):
        l = Gtk.Label(label=text, xalign=0)
        l.get_style_context().add_class("sec-title")
        return l

    def _paint_swatch(self, btn, hex_color):
        prov = getattr(btn, "_swatch_prov", None)
        if prov is None:
            prov = Gtk.CssProvider()
            btn.get_style_context().add_provider(prov, Gtk.STYLE_PROVIDER_PRIORITY_USER)
            btn._swatch_prov = prov
        prov.load_from_data(f"button {{ background-color: {hex_color}; background-image: none; }}".encode())

    def _open_color_popover(self, swatch_btn, entry):
        pop = Gtk.Popover.new(swatch_btn)
        pop.set_position(Gtk.PositionType.BOTTOM)

        vbox = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        vbox.set_border_width(8)

        chooser = Gtk.ColorChooserWidget()
        chooser.set_property("show-editor", True)
        chooser.set_use_alpha(False)
        chooser.set_rgba(rgba_from_hex(entry.get_text().strip()))
        vbox.pack_start(chooser, True, True, 0)

        # Быстрые цвета (swatches)
        sw_fb = Gtk.FlowBox()
        sw_fb.set_selection_mode(Gtk.SelectionMode.NONE)
        sw_fb.set_min_children_per_line(9)
        sw_fb.set_max_children_per_line(9)
        sw_fb.set_row_spacing(4)
        sw_fb.set_column_spacing(4)
        for hx in QUICK_SWATCHES:
            sb = Gtk.Button()
            sb.get_style_context().add_class("mini-swatch")
            self._paint_swatch(sb, hx)
            sb.connect("clicked", lambda _, c=hx: chooser.set_rgba(rgba_from_hex(c)))
            sw_fb.add(sb)
        vbox.pack_start(sw_fb, False, False, 0)

        ok_btn = Gtk.Button(label=self.t["pick_ok"])
        ok_btn.get_style_context().add_class("primary-btn")

        def _confirm(_):
            hx = hex_from_rgba(chooser.get_rgba())
            entry.set_text(hx)
            self._paint_swatch(swatch_btn, hx)
            pop.popdown()

        ok_btn.connect("clicked", _confirm)
        vbox.pack_start(ok_btn, False, False, 0)

        pop.add(vbox)
        pop.show_all()
        pop.popup()

    # ─── Вкладка 1: Главная и Календарь ──────────────────────────────────────
    def _page_home(self):
        t = self.t
        sw = Gtk.ScrolledWindow()
        sw.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)

        grid = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=16)
        grid.set_border_width(18)
        grid.set_homogeneous(True)

        # Левая колонка: Часы + Календарь на всю высоту
        left = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        cal_card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        cal_card.get_style_context().add_class("card")
        cal_card.pack_start(self._sec_lbl(t["calendar_title"]), False, False, 0)

        now = datetime.datetime.now()
        self.big_clock_lbl = Gtk.Label(label=now.strftime("%H:%M:%S"), xalign=0)
        self.big_clock_lbl.get_style_context().add_class("big-clock")
        cal_card.pack_start(self.big_clock_lbl, False, False, 0)

        self.big_date_lbl = Gtk.Label(label=now.strftime("%A, %d %B %Y"), xalign=0)
        self.big_date_lbl.get_style_context().add_class("big-date")
        cal_card.pack_start(self.big_date_lbl, False, False, 0)

        cal = Gtk.Calendar()
        cal_card.pack_start(cal, True, True, 0)
        left.pack_start(cal_card, True, True, 0)
        grid.pack_start(left, True, True, 0)

        # Правая колонка: Полные системные настройки
        right = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)

        c1 = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        c1.get_style_context().add_class("card")
        c1.pack_start(self._sec_lbl(t["modes_title"]), False, False, 0)

        cur_mode = open(MODE_FILE).read().strip() if os.path.isfile(MODE_FILE) else "tiling"
        m_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        m_row.set_homogeneous(True)
        for mk, ml in [("tiling", t["mode_tiling"]), ("floating", t["mode_floating"])]:
            b = Gtk.Button(label=ml)
            b.get_style_context().add_class("act-btn")
            if mk == cur_mode:
                b.get_style_context().add_class("active")
            b.connect("clicked", self._on_win_mode, mk)
            self.mode_btns[mk] = b
            m_row.pack_start(b, True, True, 0)
        c1.pack_start(m_row, False, False, 0)

        c1.pack_start(self._sec_lbl(t["waybar_title"]), False, False, 0)
        wb_pos = open(WAYBAR_POS_FILE).read().strip() if os.path.isfile(WAYBAR_POS_FILE) else "top"
        p_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        p_row.set_homogeneous(True)
        for pk, pl in [("top", t["wb_top"]), ("bottom", t["wb_bottom"]), ("hide", t["wb_hide"])]:
            b = Gtk.Button(label=pl)
            b.get_style_context().add_class("act-btn")
            if pk == wb_pos or (pk == "hide" and wb_pos == "hidden"):
                b.get_style_context().add_class("active")
            b.connect("clicked", self._on_wb_pos, pk)
            self.pos_btns[pk] = b
            p_row.pack_start(b, True, True, 0)
        c1.pack_start(p_row, False, False, 0)

        c1.pack_start(self._sec_lbl(t["wireless_title"]), False, False, 0)
        w_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        w_row.set_homogeneous(True)
        wifi_on = "Soft blocked: no" in run_out("rfkill list wifi")
        bt_on = "Soft blocked: no" in run_out("rfkill list bluetooth")
        eco_on = run_out("powerprofilesctl get") == "power-saver"

        b_wf = Gtk.Button(label=t["wifi"] + " ▸")
        b_wf.get_style_context().add_class("act-btn")
        if wifi_on:
            b_wf.get_style_context().add_class("active")
        b_wf.connect("clicked", lambda _: self._switch_tab(None, "wifi"))
        w_row.pack_start(b_wf, True, True, 0)

        b_bt = Gtk.Button(label=t["bt"] + " ▸")
        b_bt.get_style_context().add_class("act-btn")
        if bt_on:
            b_bt.get_style_context().add_class("active")
        b_bt.connect("clicked", lambda _: self._switch_tab(None, "bt"))
        w_row.pack_start(b_bt, True, True, 0)

        for wl, is_on, cmd in [
            (t["airplane"], (not wifi_on and not bt_on), "rfkill unblock all" if (not wifi_on and not bt_on) else "rfkill block all"),
            (t["power"], eco_on, "powerprofilesctl set balanced" if eco_on else "powerprofilesctl set power-saver"),
        ]:
            b = Gtk.Button(label=wl)
            b.get_style_context().add_class("act-btn")
            if is_on:
                b.get_style_context().add_class("active")
            b.connect("clicked", lambda btn, c=cmd: (btn.get_style_context().add_class("active") if not btn.get_style_context().has_class("active") else btn.get_style_context().remove_class("active"), run_bg(c)))
            w_row.pack_start(b, True, True, 0)
        c1.pack_start(w_row, False, False, 0)
        right.pack_start(c1, True, True, 0)

        # Карточка 2: Медиа, Громкость, Аудиовыход и Яркость
        c2 = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        c2.get_style_context().add_class("card")
        c2.pack_start(self._sec_lbl(t["music_title"]), False, False, 0)

        track = run_out("playerctl metadata title") or t["no_music"]
        m_top = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        m_lbl = Gtk.Label(label=track[:38], xalign=0)
        m_top.pack_start(m_lbl, True, True, 0)
        for ico, cmd in [("⏮", "playerctl previous"), ("⏯", "playerctl play-pause"), ("⏭", "playerctl next")]:
            b = Gtk.Button(label=ico)
            b.get_style_context().add_class("act-btn")
            b.connect("clicked", lambda _, c=cmd: run_bg(c))
            m_top.pack_start(b, False, False, 0)
        c2.pack_start(m_top, False, False, 0)

        try:
            cur_vol = int(run_out(f'bash "{script_path("audio_output.sh")}" volume'))
        except Exception:
            cur_vol = 50
        v_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        v_btn = Gtk.Button(label="󰕾")
        v_btn.get_style_context().add_class("act-btn")
        v_btn.connect("clicked", lambda _: run_bg(f'bash "{script_path("audio_output.sh")}" mute'))
        v_row.pack_start(v_btn, False, False, 0)
        v_scale = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, 0, 100, 2)
        v_scale.set_value(cur_vol)
        v_scale.set_draw_value(False)
        v_lbl = Gtk.Label(label=f"{cur_vol}%")
        v_scale.connect("value-changed", lambda s: (v_lbl.set_text(f"{int(s.get_value())}%"), run_bg(f'bash "{script_path("audio_output.sh")}" set_vol {int(s.get_value())}')))
        v_row.pack_start(v_scale, True, True, 0)
        v_row.pack_end(v_lbl, False, False, 0)
        c2.pack_start(v_row, False, False, 0)

        c2.pack_start(self._sec_lbl(t["output_title"]), False, False, 0)
        combo = Gtk.ComboBoxText()
        try:
            sinks = json.loads(run_out(f'bash "{script_path("audio_output.sh")}" list') or "[]")
        except Exception:
            sinks = []
        def_sink = run_out(f'bash "{script_path("audio_output.sh")}" default')
        act_i = 0
        for i, s in enumerate(sinks):
            combo.append(s.get("name", ""), s.get("desc", s.get("name", ""))[:42])
            if s.get("name") == def_sink:
                act_i = i
        if sinks:
            combo.set_active(act_i)
        combo.connect("changed", lambda cb: run_bg(f'bash "{script_path("audio_output.sh")}" set "{cb.get_active_id()}"') if cb.get_active_id() else None)
        c2.pack_start(combo, False, False, 0)

        c2.pack_start(self._sec_lbl(t["bright_title"]), False, False, 0)
        b_match = re.search(r"(\d+)%", run_out("brightnessctl -m"))
        cur_b = int(b_match.group(1)) if b_match else 70
        b_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        b_row.pack_start(Gtk.Label(label="☀"), False, False, 0)
        b_scale = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, 5, 100, 2)
        b_scale.set_value(cur_b)
        b_scale.set_draw_value(False)
        b_lbl = Gtk.Label(label=f"{cur_b}%")
        b_scale.connect("value-changed", lambda s: (b_lbl.set_text(f"{int(s.get_value())}%"), run_bg(f"brightnessctl set {int(s.get_value())}%")))
        b_row.pack_start(b_scale, True, True, 0)
        b_row.pack_end(b_lbl, False, False, 0)
        c2.pack_start(b_row, False, False, 0)

        right.pack_start(c2, True, True, 0)
        grid.pack_start(right, True, True, 0)

        sw.add(grid)
        return sw

    def _on_win_mode(self, btn, mk):
        for b in self.mode_btns.values():
            b.get_style_context().remove_class("active")
        btn.get_style_context().add_class("active")
        run_bg(f'bash "{script_path("window_mode.sh")}" {mk}')

    def _on_wb_pos(self, btn, pk):
        for b in self.pos_btns.values():
            b.get_style_context().remove_class("active")
        btn.get_style_context().add_class("active")
        run_bg(f'bash "{script_path("waybar_position.sh")}" {pk}')

    # ─── Вкладка 2: Полноценный редактор темы и палитра цветов ───────────────
    def _page_theme(self):
        t = self.t
        sw = Gtk.ScrolledWindow()
        sw.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)

        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=14)
        box.set_border_width(18)

        top_card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        top_card.get_style_context().add_class("card")
        top_card.pack_start(self._sec_lbl(t["profiles_title"]), False, False, 0)

        cur_prof = open(PROFILE_FILE).read().strip() if os.path.isfile(PROFILE_FILE) else "main"
        p_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        p_row.set_homogeneous(True)
        for pk, pl in [("main", "💻 Classic (Main)"), ("cybrdots", "⚡ Cyberpunk (Cybrdots)"), ("macos", "🍎 macOS (Glass)")]:
            b = Gtk.Button(label=pl)
            b.get_style_context().add_class("act-btn")
            if pk == cur_prof:
                b.get_style_context().add_class("active")
            b.connect("clicked", self._on_profile_click, pk)
            self.prof_btns[pk] = b
            p_row.pack_start(b, True, True, 0)
        top_card.pack_start(p_row, False, False, 0)

        top_card.pack_start(self._sec_lbl(t["presets_title"]), False, False, 0)
        cur_th = open(THEME_FILE).read().strip() if os.path.isfile(THEME_FILE) else "black_solid"
        fb = Gtk.FlowBox()
        fb.set_selection_mode(Gtk.SelectionMode.NONE)
        fb.set_min_children_per_line(4)
        fb.set_max_children_per_line(6)
        fb.set_row_spacing(6)
        fb.set_column_spacing(6)
        for cat, sub, lbl in STYLE_PRESETS:
            tk = f"{cat}_{sub}"
            b = Gtk.Button(label=lbl)
            b.get_style_context().add_class("act-btn")
            if tk == cur_th:
                b.get_style_context().add_class("active")
            b.connect("clicked", self._on_preset_click, cat, sub, tk)
            self.preset_btns[tk] = b
            fb.add(b)
        top_card.pack_start(fb, False, False, 0)
        box.pack_start(top_card, False, False, 0)

        ed_card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        ed_card.get_style_context().add_class("card")

        ed_hdr = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        ed_hdr.pack_start(self._sec_lbl(t["custom_colors_title"]), True, True, 0)

        btn_reset = Gtk.Button(label=t["reset_colors"])
        btn_reset.get_style_context().add_class("act-btn")
        btn_reset.connect("clicked", self._on_reset_colors)
        ed_hdr.pack_end(btn_reset, False, False, 0)

        btn_apply = Gtk.Button(label=t["apply_colors"])
        btn_apply.get_style_context().add_class("primary-btn")
        btn_apply.connect("clicked", self._on_apply_colors)
        ed_hdr.pack_end(btn_apply, False, False, 0)
        ed_card.pack_start(ed_hdr, False, False, 0)

        cols_grid = Gtk.Grid()
        cols_grid.set_column_spacing(20)
        cols_grid.set_row_spacing(14)
        cols_grid.set_column_homogeneous(True)

        for idx, (grp_key, fields) in enumerate(COLOR_GROUPS):
            gbox = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
            gbox.pack_start(self._sec_lbl(t[grp_key]), False, False, 0)

            for field_key, lbl_ru, lbl_en in fields:
                row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
                lbl = Gtk.Label(label=(lbl_ru if self.lang == "ru" else lbl_en), xalign=0)
                lbl.get_style_context().add_class("color-row-lbl")
                row.pack_start(lbl, True, True, 0)

                cur_hex = str(self.custom_theme.get(field_key, "#ffffff"))
                entry = Gtk.Entry()
                entry.set_text(cur_hex)
                entry.set_width_chars(8)
                entry.get_style_context().add_class("hex-entry")

                swatch = Gtk.Button()
                swatch.get_style_context().add_class("swatch-btn")
                self._paint_swatch(swatch, cur_hex)
                swatch.connect("clicked", lambda btn, e=entry: self._open_color_popover(btn, e))
                entry.connect("changed", lambda e, b=swatch: self._paint_swatch(b, e.get_text().strip()) if re.match(r"^#[0-9a-fA-F]{6}$", e.get_text().strip()) else None)

                self.color_widgets[field_key] = (swatch, entry)
                row.pack_end(swatch, False, False, 0)
                row.pack_end(entry, False, False, 0)
                gbox.pack_start(row, False, False, 0)

            cols_grid.attach(gbox, idx % 2, idx // 2, 1, 1)

        ed_card.pack_start(cols_grid, False, False, 0)

        ed_card.pack_start(self._sec_lbl(t["geom_title"]), False, False, 0)
        g_grid = Gtk.Grid()
        g_grid.set_column_spacing(20)
        g_grid.set_row_spacing(8)
        g_grid.set_column_homogeneous(True)

        geom_specs = [
            ("rounding", "Закругление углов", "Rounding", 0, 24, 1),
            ("border_size", "Толщина рамки", "Border Size", 0, 6, 1),
            ("gaps_in", "Внутренние отступы", "Gaps In", 0, 20, 1),
            ("gaps_out", "Внешние отступы", "Gaps Out", 0, 30, 1),
            ("active_opacity", "Прозрачность активного", "Active Opacity", 0.5, 1.0, 0.02),
            ("inactive_opacity", "Прозрачность неактивного", "Inactive Opacity", 0.4, 1.0, 0.02),
        ]
        for idx, (gk, lru, len_, lo, hi, step) in enumerate(geom_specs):
            r = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
            r.pack_start(Gtk.Label(label=(lru if self.lang == "ru" else len_), xalign=0), False, False, 0)
            sc = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, lo, hi, step)
            sc.set_value(float(self.custom_theme.get(gk, lo)))
            sc.set_digits(2 if step < 1 else 0)
            self.geom_scales[gk] = (sc, step < 1)
            r.pack_start(sc, True, True, 0)
            g_grid.attach(r, idx % 2, idx // 2, 1, 1)

        ed_card.pack_start(g_grid, False, False, 0)
        box.pack_start(ed_card, False, False, 0)

        sw.add(box)
        return sw

    def _on_profile_click(self, btn, target):
        for b in self.prof_btns.values():
            b.get_style_context().remove_class("active")
        btn.get_style_context().add_class("active")
        sw_script = script_path("switch.sh")
        if not os.path.isfile(sw_script):
            sw_script = os.path.join(HOME, "hyprland_dots", "switch.sh")
        run_bg(f'bash "{sw_script}" {target}')

    def _on_preset_click(self, btn, cat, sub, tk):
        for b in self.preset_btns.values():
            b.get_style_context().remove_class("active")
        btn.get_style_context().add_class("active")
        self.custom_theme["enabled"] = False
        run_bg(f'bash "{script_path("theme_ctl.sh")}" set {cat} {sub}')
        GLib.timeout_add(200, lambda: (self._apply_css(), False)[1])

    def _on_apply_colors(self, _):
        payload = dict(self.custom_theme)
        payload["enabled"] = True
        for key, (swatch, entry) in self.color_widgets.items():
            txt = entry.get_text().strip()
            if re.match(r"^#[0-9a-fA-F]{6}$", txt):
                payload[key] = txt.lower()
                self._paint_swatch(swatch, txt.lower())
        for gk, (sc, is_float) in self.geom_scales.items():
            payload[gk] = round(sc.get_value(), 2) if is_float else int(round(sc.get_value()))

        self.custom_theme = payload
        self._apply_css()

        raw = json.dumps(payload)
        subprocess.Popen(
            ["bash", script_path("custom_theme_ctl.sh"), "apply", raw],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            start_new_session=True,
        )

    def _on_reset_colors(self, _):
        subprocess.Popen(
            ["bash", script_path("custom_theme_ctl.sh"), "reset"],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            start_new_session=True,
        )
        self.custom_theme["enabled"] = False
        GLib.timeout_add(250, lambda: (self._apply_css(), False)[1])

    # ─── Вкладка 3: Полноценные настройки Wi-Fi (nmcli) ──────────────────────
    def _page_wifi(self):
        t = self.t
        root = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        root.set_border_width(18)

        card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        card.get_style_context().add_class("card")

        top = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        top.pack_start(self._sec_lbl(t["wifi_title"]), True, True, 0)

        self.wifi_toggle_btn = Gtk.Button(label=t["wifi_on"])
        self.wifi_toggle_btn.get_style_context().add_class("act-btn")
        self.wifi_toggle_btn.connect("clicked", self._wifi_toggle_power)
        top.pack_end(self.wifi_toggle_btn, False, False, 0)

        self.wifi_scan_btn = Gtk.Button(label=t["wifi_scan"])
        self.wifi_scan_btn.get_style_context().add_class("primary-btn")
        self.wifi_scan_btn.connect("clicked", lambda _: self._wifi_refresh(rescan=True))
        top.pack_end(self.wifi_scan_btn, False, False, 0)
        card.pack_start(top, False, False, 0)

        self.wifi_status_lbl = Gtk.Label(label="", xalign=0)
        self.wifi_status_lbl.get_style_context().add_class("badge-muted")
        card.pack_start(self.wifi_status_lbl, False, False, 0)

        # Встроенная панель ввода пароля (появляется при выборе защищённой сети)
        self.wifi_pass_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        self.wifi_pass_lbl = Gtk.Label(label="", xalign=0)
        self.wifi_pass_entry = Gtk.Entry()
        self.wifi_pass_entry.set_visibility(False)
        self.wifi_pass_entry.set_placeholder_text(t["wifi_pass_ph"])
        self.wifi_pass_ok = Gtk.Button(label=t["wifi_connect"])
        self.wifi_pass_ok.get_style_context().add_class("primary-btn")
        self.wifi_pass_ok.connect("clicked", self._wifi_connect_with_pass)
        self.wifi_pass_entry.connect("activate", self._wifi_connect_with_pass)
        self.wifi_pass_box.pack_start(self.wifi_pass_lbl, False, False, 0)
        self.wifi_pass_box.pack_start(self.wifi_pass_entry, True, True, 0)
        self.wifi_pass_box.pack_start(self.wifi_pass_ok, False, False, 0)
        self.wifi_pass_box.set_no_show_all(True)
        card.pack_start(self.wifi_pass_box, False, False, 0)
        self._wifi_target_ssid = None

        sw = Gtk.ScrolledWindow()
        sw.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        self.wifi_list_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        sw.add(self.wifi_list_box)
        card.pack_start(sw, True, True, 0)

        root.pack_start(card, True, True, 0)
        return root

    def _wifi_toggle_power(self, _):
        state = run_out("LC_ALL=C nmcli radio wifi")
        new_st = "off" if state == "enabled" else "on"
        run_out(f"LC_ALL=C nmcli radio wifi {new_st}")
        self._wifi_refresh(rescan=False)

    def _wifi_refresh(self, rescan=False):
        t = self.t
        if rescan:
            self.wifi_scan_btn.set_label(t["wifi_scanning"])
            self.wifi_scan_btn.set_sensitive(False)

        def _worker():
            enabled = run_out("LC_ALL=C nmcli radio wifi") == "enabled"
            if rescan and enabled:
                run_out("LC_ALL=C nmcli dev wifi rescan", timeout=8)
            raw = run_out("LC_ALL=C nmcli -t -f ACTIVE,SSID,SIGNAL,SECURITY dev wifi list", timeout=6) if enabled else ""
            saved_raw = run_out("LC_ALL=C nmcli -t -f NAME,TYPE connection show", timeout=4)
            saved_set = set()
            for line in saved_raw.splitlines():
                parts = line.rsplit(":", 1)
                if len(parts) == 2 and "wireless" in parts[1]:
                    saved_set.add(parts[0])
            ip_out = run_out("LC_ALL=C nmcli -t -f IP4.ADDRESS dev show | head -n 1")
            nets = []
            seen = set()
            for line in raw.splitlines():
                parts = line.split(":")
                if len(parts) < 4:
                    continue
                active = parts[0] == "yes"
                ssid = parts[1].strip()
                if not ssid or ssid in seen:
                    continue
                seen.add(ssid)
                sig = int(parts[2]) if parts[2].isdigit() else 0
                sec = parts[3].strip()
                nets.append({"active": active, "ssid": ssid, "signal": sig, "sec": sec, "saved": ssid in saved_set})
            nets.sort(key=lambda x: (not x["active"], -x["signal"]))
            GLib.idle_add(self._wifi_render, enabled, nets, ip_out)

        threading.Thread(target=_worker, daemon=True).start()

    def _wifi_render(self, enabled, nets, ip_out):
        t = self.t
        self.wifi_scan_btn.set_label(t["wifi_scan"])
        self.wifi_scan_btn.set_sensitive(True)
        self.wifi_toggle_btn.set_label(t["wifi_on"] if enabled else t["wifi_off"])
        if enabled:
            self.wifi_toggle_btn.get_style_context().add_class("active")
        else:
            self.wifi_toggle_btn.get_style_context().remove_class("active")

        for child in self.wifi_list_box.get_children():
            self.wifi_list_box.remove(child)

        if not enabled:
            self.wifi_status_lbl.set_text(t["wifi_off"])
            return False

        act = next((n for n in nets if n["active"]), None)
        if act:
            self.wifi_status_lbl.set_text(f"{t['wifi_connected']}: {act['ssid']} ({act['signal']}%)  {ip_out}")
        else:
            self.wifi_status_lbl.set_text("")

        if not nets:
            self.wifi_list_box.pack_start(Gtk.Label(label=t["wifi_none"]), False, False, 8)
            self.wifi_list_box.show_all()
            return False

        for n in nets:
            row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
            row.get_style_context().add_class("list-row")

            lock = "🔒 " if n["sec"] and n["sec"] != "--" else ""
            sig = n["signal"]
            bars = "󰤨" if sig >= 75 else ("󰤥" if sig >= 50 else ("󰤢" if sig >= 25 else "󰤟"))
            lbl = Gtk.Label(label=f"{bars}  {lock}{n['ssid']}  ({sig}%)", xalign=0)
            row.pack_start(lbl, True, True, 0)

            if n["active"]:
                b_ok = Gtk.Label(label=t["wifi_connected"])
                b_ok.get_style_context().add_class("badge-ok")
                row.pack_start(b_ok, False, False, 6)

                b_dis = Gtk.Button(label=t["wifi_disconnect"])
                b_dis.get_style_context().add_class("act-btn")
                b_dis.connect("clicked", self._wifi_disconnect, n["ssid"])
                row.pack_end(b_dis, False, False, 0)
            else:
                b_con = Gtk.Button(label=t["wifi_connect"])
                b_con.get_style_context().add_class("primary-btn" if n["saved"] else "act-btn")
                b_con.connect("clicked", self._wifi_connect_click, n)
                row.pack_end(b_con, False, False, 0)

            if n["saved"]:
                b_f = Gtk.Button(label=t["wifi_forget"])
                b_f.get_style_context().add_class("act-btn")
                b_f.connect("clicked", self._wifi_forget, n["ssid"])
                row.pack_end(b_f, False, False, 0)

            self.wifi_list_box.pack_start(row, False, False, 0)

        self.wifi_list_box.show_all()
        return False

    def _wifi_connect_click(self, _, net):
        ssid = net["ssid"]
        if net["saved"] or not net["sec"] or net["sec"] == "--":
            self.wifi_pass_box.hide()
            self.wifi_status_lbl.set_text(f"Подключение к {ssid}...")

            def _w():
                run_out(f'LC_ALL=C nmcli connection up "{ssid}" || LC_ALL=C nmcli dev wifi connect "{ssid}"', timeout=15)
                GLib.idle_add(self._wifi_refresh, False)

            threading.Thread(target=_w, daemon=True).start()
        else:
            self._wifi_target_ssid = ssid
            self.wifi_pass_lbl.set_text(f"🔑 {ssid}:")
            self.wifi_pass_entry.set_text("")
            self.wifi_pass_box.show_all()
            self.wifi_pass_entry.grab_focus()

    def _wifi_connect_with_pass(self, _):
        ssid = self._wifi_target_ssid
        pwd = self.wifi_pass_entry.get_text()
        if not ssid:
            return
        self.wifi_pass_box.hide()
        self.wifi_status_lbl.set_text(f"Подключение к {ssid}...")

        def _w():
            subprocess.run(["nmcli", "dev", "wifi", "connect", ssid, "password", pwd], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=15)
            GLib.idle_add(self._wifi_refresh, False)

        threading.Thread(target=_w, daemon=True).start()

    def _wifi_disconnect(self, _, ssid):
        def _w():
            subprocess.run(["nmcli", "connection", "down", ssid], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=8)
            GLib.idle_add(self._wifi_refresh, False)

        threading.Thread(target=_w, daemon=True).start()

    def _wifi_forget(self, _, ssid):
        def _w():
            subprocess.run(["nmcli", "connection", "delete", ssid], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=8)
            GLib.idle_add(self._wifi_refresh, False)

        threading.Thread(target=_w, daemon=True).start()

    # ─── Вкладка 4: Полноценные настройки Bluetooth (bluetoothctl) ───────────
    def _page_bt(self):
        t = self.t
        root = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        root.set_border_width(18)

        card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        card.get_style_context().add_class("card")

        top = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        top.pack_start(self._sec_lbl(t["bt_title"]), True, True, 0)

        self.bt_toggle_btn = Gtk.Button(label=t["bt_on"])
        self.bt_toggle_btn.get_style_context().add_class("act-btn")
        self.bt_toggle_btn.connect("clicked", self._bt_toggle_power)
        top.pack_end(self.bt_toggle_btn, False, False, 0)

        self.bt_scan_btn = Gtk.Button(label=t["bt_scan"])
        self.bt_scan_btn.get_style_context().add_class("primary-btn")
        self.bt_scan_btn.connect("clicked", self._bt_scan)
        top.pack_end(self.bt_scan_btn, False, False, 0)
        card.pack_start(top, False, False, 0)

        self.bt_status_lbl = Gtk.Label(label="", xalign=0)
        self.bt_status_lbl.get_style_context().add_class("badge-muted")
        card.pack_start(self.bt_status_lbl, False, False, 0)

        sw = Gtk.ScrolledWindow()
        sw.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        self.bt_list_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        sw.add(self.bt_list_box)
        card.pack_start(sw, True, True, 0)

        root.pack_start(card, True, True, 0)
        return root

    def _bt_toggle_power(self, _):
        powered = "Powered: yes" in run_out("bluetoothctl show")
        if powered:
            run_out("bluetoothctl power off")
        else:
            run_out("rfkill unblock bluetooth; bluetoothctl power on")
        self._bt_refresh()

    def _bt_scan(self, _):
        self.bt_scan_btn.set_label(self.t["bt_scanning"])
        self.bt_scan_btn.set_sensitive(False)

        def _w():
            run_out("bluetoothctl --timeout 8 scan on", timeout=11)
            GLib.idle_add(self._bt_refresh)

        threading.Thread(target=_w, daemon=True).start()

    def _bt_refresh(self):
        def _w():
            powered = "Powered: yes" in run_out("bluetoothctl show")
            devs = []
            if powered:
                raw = run_out("bluetoothctl devices")
                for line in raw.splitlines():
                    m = re.match(r"Device\s+([0-9A-Fa-f:]{17})\s+(.*)", line.strip())
                    if not m:
                        continue
                    mac, name = m.group(1), m.group(2).strip()
                    info = run_out(f"bluetoothctl info {mac}")
                    conn = "Connected: yes" in info
                    paired = "Paired: yes" in info
                    ico = "🎧" if ("audio" in info.lower() or "buds" in name.lower() or "head" in name.lower()) else ("🖱" if "mouse" in info.lower() else ("⌨" if "keyboard" in info.lower() else "󰂯"))
                    devs.append({"mac": mac, "name": name, "connected": conn, "paired": paired, "icon": ico})
                devs.sort(key=lambda d: (not d["connected"], not d["paired"], d["name"].lower()))
            GLib.idle_add(self._bt_render, powered, devs)

        threading.Thread(target=_w, daemon=True).start()

    def _bt_render(self, powered, devs):
        t = self.t
        self.bt_scan_btn.set_label(t["bt_scan"])
        self.bt_scan_btn.set_sensitive(True)
        self.bt_toggle_btn.set_label(t["bt_on"] if powered else t["bt_off"])
        if powered:
            self.bt_toggle_btn.get_style_context().add_class("active")
        else:
            self.bt_toggle_btn.get_style_context().remove_class("active")

        for child in self.bt_list_box.get_children():
            self.bt_list_box.remove(child)

        if not powered:
            self.bt_status_lbl.set_text(t["bt_off"])
            return False

        self.bt_status_lbl.set_text(f"{len(devs)} устройств" if self.lang == "ru" else f"{len(devs)} devices")

        if not devs:
            self.bt_list_box.pack_start(Gtk.Label(label=t["bt_none"]), False, False, 8)
            self.bt_list_box.show_all()
            return False

        for d in devs:
            row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
            row.get_style_context().add_class("list-row")

            lbl = Gtk.Label(label=f"{d['icon']}  {d['name']}  ({d['mac']})", xalign=0)
            row.pack_start(lbl, True, True, 0)

            badge = Gtk.Label(label=t["bt_connected"] if d["connected"] else (t["bt_paired"] if d["paired"] else t["bt_new"]))
            badge.get_style_context().add_class("badge-ok" if d["connected"] else "badge-muted")
            row.pack_start(badge, False, False, 6)

            if d["connected"]:
                b_dis = Gtk.Button(label=t["bt_disconnect"])
                b_dis.get_style_context().add_class("act-btn")
                b_dis.connect("clicked", self._bt_action, "disconnect", d["mac"])
                row.pack_end(b_dis, False, False, 0)
            elif d["paired"]:
                b_con = Gtk.Button(label=t["bt_connect"])
                b_con.get_style_context().add_class("primary-btn")
                b_con.connect("clicked", self._bt_action, "connect", d["mac"])
                row.pack_end(b_con, False, False, 0)
            else:
                b_pair = Gtk.Button(label=t["bt_pair"])
                b_pair.get_style_context().add_class("primary-btn")
                b_pair.connect("clicked", self._bt_action, "pair", d["mac"])
                row.pack_end(b_pair, False, False, 0)

            if d["paired"]:
                b_rem = Gtk.Button(label=t["bt_remove"])
                b_rem.get_style_context().add_class("act-btn")
                b_rem.connect("clicked", self._bt_action, "remove", d["mac"])
                row.pack_end(b_rem, False, False, 0)

            self.bt_list_box.pack_start(row, False, False, 0)

        self.bt_list_box.show_all()
        return False

    def _bt_action(self, _, action, mac):
        self.bt_status_lbl.set_text(f"{action} {mac}...")

        def _w():
            if action == "pair":
                run_out(f"bluetoothctl pair {mac}; bluetoothctl trust {mac}; bluetoothctl connect {mac}", timeout=15)
            else:
                run_out(f"bluetoothctl {action} {mac}", timeout=12)
            GLib.idle_add(self._bt_refresh)

        threading.Thread(target=_w, daemon=True).start()

    # ─── Вкладка 5: Мониторы ─────────────────────────────────────────────────
    def _page_monitors(self):
        t = self.t
        sw = Gtk.ScrolledWindow()
        sw.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)

        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=14)
        box.set_border_width(18)

        card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        card.get_style_context().add_class("card")

        top = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        top.pack_start(self._sec_lbl(t["mon_title"]), True, True, 0)
        ref = Gtk.Button(label=t["refresh"])
        ref.get_style_context().add_class("act-btn")
        ref.connect("clicked", self._refresh_monitors_ui)
        top.pack_end(ref, False, False, 0)
        card.pack_start(top, False, False, 0)

        try:
            st = json.loads(run_out(f'bash "{script_path("monitor_ctl.sh")}" status') or "{}")
        except Exception:
            st = {}
        saved = st.get("state", {})
        self.mon_mode = saved.get("mode", "external_primary")
        self.mon_ext_scale = str(saved.get("ext_scale", "auto"))
        self.mon_lap_scale = str(saved.get("laptop_scale", "1"))

        lap = st.get("laptop")
        ext = st.get("external")
        rec = st.get("recommended_ext_scale", "2")

        self.mon_lap_lbl = Gtk.Label(
            label=f"{t['laptop_lbl']}  " + (f"{lap['name']} ({lap['width']}×{lap['height']} @ {lap['scale']}x)" if lap else "—"),
            xalign=0,
        )
        self.mon_ext_lbl = Gtk.Label(
            label=f"{t['ext_lbl']}  " + (f"{ext['name']} {ext.get('model','')} ({ext['width']}×{ext['height']} @ {ext['scale']}x)" if ext else t["no_ext"]),
            xalign=0,
        )
        card.pack_start(self.mon_lap_lbl, False, False, 0)
        card.pack_start(self.mon_ext_lbl, False, False, 0)

        card.pack_start(self._sec_lbl(t["mon_modes"]), False, False, 0)
        for mk, ml in [("external_primary", t["m_ext_primary"]), ("mirror", t["m_mirror"]), ("extend", t["m_extend"])]:
            b = Gtk.Button(label=ml)
            b.set_property("xalign", 0.02)
            b.get_style_context().add_class("act-btn")
            if mk == self.mon_mode:
                b.get_style_context().add_class("active")
            b.connect("clicked", self._sel_mon_mode, mk)
            self.mon_mode_btns[mk] = b
            card.pack_start(b, False, False, 0)

        s_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        s_row.set_homogeneous(True)
        for mk, ml in [("external_only", t["m_ext_only"]), ("laptop_only", t["m_lap_only"])]:
            b = Gtk.Button(label=ml)
            b.get_style_context().add_class("act-btn")
            if mk == self.mon_mode:
                b.get_style_context().add_class("active")
            b.connect("clicked", self._sel_mon_mode, mk)
            self.mon_mode_btns[mk] = b
            s_row.pack_start(b, True, True, 0)
        card.pack_start(s_row, False, False, 0)

        card.pack_start(self._sec_lbl(t["ext_scale"]), False, False, 0)
        es_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        es_row.set_homogeneous(True)
        for val, lbl in [("auto", f"{t['auto']} ({rec}x)"), ("1", "1.0x"), ("1.25", "1.25x"), ("1.5", "1.5x"), ("1.75", "1.75x"), ("2", "2.0x")]:
            b = Gtk.Button(label=lbl)
            b.get_style_context().add_class("act-btn")
            if val == self.mon_ext_scale:
                b.get_style_context().add_class("active")
            b.connect("clicked", self._sel_mon_ext_scale, val)
            self.mon_ext_scale_btns[val] = b
            es_row.pack_start(b, True, True, 0)
        card.pack_start(es_row, False, False, 0)

        card.pack_start(self._sec_lbl(t["lap_scale"]), False, False, 0)
        ls_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        ls_row.set_homogeneous(True)
        for val, lbl in [("1", "1.0x"), ("1.25", "1.25x"), ("1.5", "1.5x")]:
            b = Gtk.Button(label=lbl)
            b.get_style_context().add_class("act-btn")
            if val == self.mon_lap_scale:
                b.get_style_context().add_class("active")
            b.connect("clicked", self._sel_mon_lap_scale, val)
            self.mon_lap_scale_btns[val] = b
            ls_row.pack_start(b, True, True, 0)
        card.pack_start(ls_row, False, False, 0)

        ap = Gtk.Button(label=t["apply_mon"])
        ap.get_style_context().add_class("primary-btn")
        ap.connect("clicked", lambda _: run_bg(f'bash "{script_path("monitor_ctl.sh")}" apply {self.mon_mode} {self.mon_ext_scale} {self.mon_lap_scale}'))
        card.pack_start(ap, False, False, 6)

        box.pack_start(card, False, False, 0)
        sw.add(box)
        return sw

    def _sel_mon_mode(self, btn, mk):
        self.mon_mode = mk
        for b in self.mon_mode_btns.values():
            b.get_style_context().remove_class("active")
        btn.get_style_context().add_class("active")

    def _sel_mon_ext_scale(self, btn, val):
        self.mon_ext_scale = val
        for b in self.mon_ext_scale_btns.values():
            b.get_style_context().remove_class("active")
        btn.get_style_context().add_class("active")

    def _sel_mon_lap_scale(self, btn, val):
        self.mon_lap_scale = val
        for b in self.mon_lap_scale_btns.values():
            b.get_style_context().remove_class("active")
        btn.get_style_context().add_class("active")

    def _refresh_monitors_ui(self, _):
        try:
            st = json.loads(run_out(f'bash "{script_path("monitor_ctl.sh")}" status') or "{}")
        except Exception:
            return
        lap = st.get("laptop")
        ext = st.get("external")
        if lap:
            self.mon_lap_lbl.set_text(f"{self.t['laptop_lbl']}  {lap['name']} ({lap['width']}×{lap['height']} @ {lap['scale']}x)")
        if ext:
            self.mon_ext_lbl.set_text(f"{self.t['ext_lbl']}  {ext['name']} {ext.get('model','')} ({ext['width']}×{ext['height']} @ {ext['scale']}x)")
        else:
            self.mon_ext_lbl.set_text(f"{self.t['ext_lbl']}  {self.t['no_ext']}")

    # ─── Вкладка 6: Обои ─────────────────────────────────────────────────────
    def _page_wallpapers(self):
        sw = Gtk.ScrolledWindow()
        sw.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)

        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        box.set_border_width(18)

        files = []
        for ext in ("*.jpg", "*.jpeg", "*.png", "*.webp", "*.JPG", "*.PNG"):
            files += glob.glob(os.path.join(WALLPAPER_DIR, ext))
        files = sorted(set(files))

        if not files:
            box.pack_start(Gtk.Label(label=self.t["wp_empty"]), False, False, 12)
            sw.add(box)
            return sw

        try:
            cur_idx = int(open(WP_IDX_FILE).read().strip())
        except Exception:
            cur_idx = -1

        fb = Gtk.FlowBox()
        fb.set_selection_mode(Gtk.SelectionMode.NONE)
        fb.set_min_children_per_line(4)
        fb.set_max_children_per_line(5)
        fb.set_row_spacing(8)
        fb.set_column_spacing(8)

        for idx, path in enumerate(files):
            btn = Gtk.Button()
            btn.get_style_context().add_class("wp-btn")
            if idx == cur_idx:
                btn.get_style_context().add_class("active-wp")
            img = Gtk.Image.new_from_icon_name("image-loading", Gtk.IconSize.DIALOG)
            btn.add(img)
            btn.set_tooltip_text(os.path.basename(path))
            btn.connect("clicked", self._on_wp_click, path, idx)
            self.wp_btns.append(btn)
            fb.add(btn)
            threading.Thread(target=self._load_wp_thumb, args=(path, img), daemon=True).start()

        box.pack_start(fb, True, True, 0)
        sw.add(box)
        return sw

    def _load_wp_thumb(self, path, img):
        tp = os.path.join(THUMB_DIR, "big_" + os.path.basename(path) + ".png")
        try:
            if not os.path.exists(tp):
                pb = GdkPixbuf.Pixbuf.new_from_file_at_scale(path, 200, 118, False)
                pb.savev(tp, "png", [], [])
            else:
                pb = GdkPixbuf.Pixbuf.new_from_file(tp)
            GLib.idle_add(lambda: (img.set_from_pixbuf(pb), False)[1])
        except Exception:
            pass

    def _on_wp_click(self, btn, path, idx):
        for b in self.wp_btns:
            b.get_style_context().remove_class("active-wp")
        btn.get_style_context().add_class("active-wp")
        try:
            open(WP_IDX_FILE, "w").write(str(idx))
            open(os.path.join(CACHE_DIR, "current_wallpaper"), "w").write(path)
        except Exception:
            pass
        run_bg(f'pkill swaybg 2>/dev/null; sleep 0.15; nohup swaybg -i "{path}" -m stretch </dev/null &>/dev/null &')


def main():
    with open(PID_FILE, "w") as f:
        f.write(str(os.getpid()))

    def _sig_exit(*_):
        try:
            if os.path.isfile(PID_FILE):
                os.remove(PID_FILE)
        except Exception:
            pass
        GLib.idle_add(Gtk.main_quit)

    signal.signal(signal.SIGTERM, _sig_exit)
    signal.signal(signal.SIGINT, _sig_exit)

    ClockControlCenter()
    Gtk.main()


if __name__ == "__main__":
    main()
