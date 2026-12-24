#!/usr/bin/env python3
"""
clock_center.py — Полноэкранный всплывающий Центр Управления (GtkLayerShell)
Работает как фоновый демон (SIGUSR1 -> мгновенное открытие/скрытие за <10 мс!).
- 100% высоты под/над Waybar, exclusive_zone=0 (окна под ним не двигаются)
- Вкладки:
  1. Главная и Календарь (живые часы, календарь, системный монитор CPU/RAM/Батарея,
     быстрые действия, плеер, громкость, аудиовыход, яркость, режимы окон, Waybar)
  2. Тема и Цвета (Classic / macOS, пресеты + палитра цветов для любого объекта)
  3. Wi-Fi Сети (nmcli)
  4. Bluetooth (bluetoothctl)
  5. Мониторы (2 экрана)
  6. Обои (компактная сетка миниатюр)
  7. Горячие клавиши (с поиском)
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

import cairo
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

KEYBINDS_DATA = [
    ("Super + Return", "Терминал Kitty", "Launch Kitty Terminal"),
    ("Super + Space / D", "Меню приложений (Rofi)", "App Launcher (Rofi)"),
    ("Super + E", "Менеджер файлов (Smart)", "File Manager (Smart)"),
    ("Super + Shift + E", "Yazi (TUI проводник)", "Yazi File Manager"),
    ("Super + P", "Боковая панель (Сайдбар)", "Toggle Sidebar"),
    ("Клик по часам", "Полноэкранный Центр Управления", "Fullscreen Control Center"),
    ("Super + Q", "Закрыть активное окно", "Close Active Window"),
    ("Super + W", "Режим окон: Тайлинг ↔ Свободный", "Cycle Tiling ↔ Floating"),
    ("Super + V", "Окно: Плавающее / Плитка", "Toggle Float / Tile"),
    ("Super + F", "Полный экран", "Fullscreen"),
    ("Super + H / U", "Скрыть окно в фон / Показать", "Hide / Show Scratchpad"),
    ("Super + Shift + S", "Скриншот области", "Screenshot Area"),
    ("Print", "Скриншот всего экрана", "Screenshot Fullscreen"),
    ("Super + Alt + P", "Позиция Waybar", "Cycle Waybar Position"),
    ("Super + ] / [", "Следующие / предыдущие обои", "Next / Prev Wallpaper"),
    ("Super + Shift + Space", "Перевести текст при ошибке раскладки (EN ↔ RU)", "Fix Wrong Keyboard Layout (Line/Selection)"),
    ("Super + Alt + Space", "Перевести последнее слово (EN ↔ RU)", "Fix Wrong Keyboard Layout (Last Word)"),
    ("Super + 1..0", "Переключить рабочий стол 1..10", "Switch Workspace 1..10"),
    ("Super + Shift + 1..0", "Перенести окно на стол 1..10", "Move Window to Workspace"),
    ("Super + ЛКМ / ПКМ", "Тянуть / менять размер окна", "Drag / Resize Window"),
]

LOCALES = {
    "ru": {
        "title": "✦  ЦЕНТР УПРАВЛЕНИЯ",
        "tab_home": "📅  Главная и Календарь",
        "tab_theme": "🎨  Тема и Цвета",
        "tab_wifi": "󰤨  Wi-Fi Сети",
        "tab_bt": "󰂯  Bluetooth",
        "tab_monitors": "🖥  Мониторы (2 экрана)",
        "tab_wallpapers": "🖼  Обои",
        "tab_tasks": "📊  Диспетчер задач",
        "tab_tools": "🛠  Система и Заметки",
        "tab_keys": "⌨  Горячие клавиши",
        "close": "✕  Скрыть (Esc)",
        "lock_btn": "🔒 Заблокировать",
        "lang_btn": "🌐 EN",
        "calendar_title": "КАЛЕНДАРЬ И ВРЕМЯ",
        "sysmon_title": "СОСТОЯНИЕ СИСТЕМЫ",
        "quick_title": "БЫСТРЫЕ ДЕЙСТВИЯ",
        "qa_area": "󰹑 Область",
        "qa_full": " Экран",
        "qa_rec": "🎬 Запись",
        "qa_rec_area": "🎥 Зап.обл",
        "qa_files": "󰉋 Файлы",
        "qa_lock": "🔒 Блок",
        "qa_sleep": "󰤄 Сон",
        "qa_reboot": "󰜉 Ребут",
        "qa_power": "⏻ Выкл",
        "timer_title": "⏱ ТАЙМЕР",
        "timer_min_ph": "мин",
        "modes_title": "РЕЖИМ ОКОН",
        "mode_tiling": "▦ Тайлинг",
        "mode_floating": "∞ Бесконечный",
        "minimap_toggle": "🗺 Мини-карта (∞)",
        "autolayout_title": "ПЕРЕВОД ВЫДЕЛЕННОГО ТЕКСТА (ALT + SHIFT)",
        "al_on_switch": "⇄ Переводить выделенный текст при Alt+Shift",
        "tasks_title": "📊 ДИСПЕТЧЕР ЗАДАЧ",
        "tasks_search": "Фильтр по имени процесса или PID...",
        "tasks_sort_cpu": "По CPU",
        "tasks_sort_mem": "По RAM",
        "tasks_term": "Завершить",
        "tasks_kill": "Убить",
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
        "output_title": "ВЫВОД ЗВУКА",
        "bright_title": "ЯРКОСТЬ",
        "no_music": "Ничего не играет",
        "profiles_title": "ПРОФИЛЬ ОКРУЖЕНИЯ",
        "presets_title": "ГОТОВЫЕ ПРЕСЕТЫ ТЕМ",
        "custom_colors_title": "РЕДАКТОР ЦВЕТОВ (НАЖМИТЕ НА ЦВЕТ ДЛЯ ПАЛИТРЫ)",
        "geom_title": "ГЕОМЕТРИЯ И ПРОЗРАЧНОСТЬ ОКОН",
        "apply_colors": "✔ Применить цвета",
        "reset_colors": "↺ Сбросить",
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
        "bt_scan": "↻ Поиск (8с)",
        "bt_scanning": "Поиск...",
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
        "keys_search": "Поиск горячих клавиш...",
        "snow_title": "❄️ НОВОГОДНИЙ СНЕГ (ПОВЕРХ ОКОН И WAYBAR)",
        "snow_toggle": "❄️ Снег",
        "snow_drifts": "🏔 Сугробы снизу окон",
        "snow_wb": "❄ Снег на Waybar",
        "snow_count": "Количество снежинок",
        "snow_speed": "Скорость падения",
        "tools_perf": "ПРОФИЛЬ ПРОИЗВОДИТЕЛЬНОСТИ CPU",
        "perf_eco": "󰁹 Эко",
        "perf_bal": "⚖ Баланс",
        "perf_max": "🚀 Максимум",
        "tools_modes": "РЕЖИМЫ И УТИЛИТЫ",
        "dnd_btn": "🔕 Не беспокоить (DND)",
        "night_btn": "🌙 Ночной свет (Тёплый)",
        "tools_maint": "ПЕРЕЗАГРУЗКА И ОБСЛУЖИВАНИЕ",
        "reload_wb": "↻ Перезагрузить Waybar",
        "reload_hypr": "↻ Перезагрузить Hyprland",
        "clear_cache": "🧹 Очистить кэш миниатюр",
        "notes_title": "📝 БЫСТРЫЕ ЗАМЕТКИ (АВТОСОХРАНЕНИЕ)",
    },
    "en": {
        "title": "✦  CONTROL CENTER",
        "tab_home": "📅  Dashboard & Calendar",
        "tab_theme": "🎨  Theme & Colors",
        "tab_wifi": "󰤨  Wi-Fi Networks",
        "tab_bt": "󰂯  Bluetooth",
        "tab_monitors": "🖥  Dual Monitors",
        "tab_wallpapers": "🖼  Wallpapers",
        "tab_tasks": "📊  Task Manager",
        "tab_tools": "🛠  System & Notes",
        "tab_keys": "⌨  Keybindings",
        "close": "✕  Hide (Esc)",
        "lock_btn": "🔒 Lock",
        "lang_btn": "🌐 RU",
        "calendar_title": "CALENDAR & TIME",
        "sysmon_title": "SYSTEM STATUS",
        "quick_title": "QUICK ACTIONS",
        "qa_area": "󰹑 Area Shot",
        "qa_full": " Full Shot",
        "qa_rec": "🎬 Record",
        "qa_rec_area": "🎥 Rec Area",
        "qa_files": "󰉋 Files",
        "qa_lock": "🔒 Lock",
        "qa_sleep": "󰤄 Sleep",
        "qa_reboot": "󰜉 Reboot",
        "qa_power": "⏻ Power Off",
        "timer_title": "⏱ TIMER",
        "timer_min_ph": "min",
        "modes_title": "WINDOW MODE",
        "mode_tiling": "▦ Tiling",
        "mode_floating": "∞ Infinite",
        "minimap_toggle": "🗺 Minimap (∞)",
        "autolayout_title": "SELECTED TEXT CONVERT (ALT + SHIFT)",
        "al_on_switch": "⇄ Convert selected text on Alt+Shift",
        "tasks_title": "📊 TASK MANAGER",
        "tasks_search": "Filter by process name or PID...",
        "tasks_sort_cpu": "By CPU",
        "tasks_sort_mem": "By RAM",
        "tasks_term": "End",
        "tasks_kill": "Kill",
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
        "bright_title": "BRIGHTNESS",
        "no_music": "Nothing Playing",
        "profiles_title": "ENVIRONMENT PROFILE",
        "presets_title": "THEME PRESETS",
        "custom_colors_title": "FULL COLOR EDITOR (CLICK ANY COLOR FOR PALETTE)",
        "geom_title": "WINDOW GEOMETRY & OPACITY",
        "apply_colors": "✔ Apply Colors",
        "reset_colors": "↺ Reset",
        "pick_ok": "✔ Select Color",
        "grp_hypr": "🪟 Hyprland Windows",
        "grp_waybar": "📊 Waybar Panel",
        "grp_kitty": "💻 Kitty Terminal",
        "grp_ui": "🎨 Control Center UI",
        "wifi_title": "WI-FI NETWORKS",
        "wifi_on": "Wi-Fi Enabled",
        "wifi_off": "Wi-Fi Disabled",
        "wifi_scan": "↻ Scan",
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
        "bt_scan": "↻ Scan (8s)",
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
        "keys_search": "Search keybindings...",
        "snow_title": "❄️ NEW YEAR SNOW (OVER WINDOWS & WAYBAR)",
        "snow_toggle": "❄️ Snow Effect",
        "snow_drifts": "🏔 Window Bottom Snow",
        "snow_wb": "❄ Waybar Snow",
        "snow_count": "Snowflake Count",
        "snow_speed": "Fall Speed",
        "tools_perf": "CPU PERFORMANCE PROFILE",
        "perf_eco": "󰁹 Power Saver",
        "perf_bal": "⚖ Balanced",
        "perf_max": "🚀 Performance",
        "tools_modes": "MODES & UTILITIES",
        "dnd_btn": "🔕 Do Not Disturb",
        "night_btn": "🌙 Night Light",
        "tools_maint": "MAINTENANCE & RELOAD",
        "reload_wb": "↻ Reload Waybar",
        "reload_hypr": "↻ Reload Hyprland",
        "clear_cache": "🧹 Clear Thumbnail Cache",
        "notes_title": "📝 QUICK NOTES (AUTOSAVE)",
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
    ("newyear", "snow", "🎄 New Year Snow"),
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


def run_out(cmd, timeout=4):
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
    p = os.path.join(CACHE_DIR, "custom_theme.json")
    if os.path.isfile(p):
        try:
            return json.load(open(p))
        except Exception:
            pass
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


def read_sys_stats():
    """Быстрое чтение CPU, RAM, Battery, Uptime напрямую из /proc и /sys (без субпроцессов)."""
    cpu_pct = 0.0
    try:
        with open("/proc/loadavg") as f:
            load1 = float(f.read().split()[0])
        cores = os.cpu_count() or 1
        cpu_pct = min(100.0, (load1 / cores) * 100.0)
    except Exception:
        pass

    ram_pct, ram_txt = 0.0, "—"
    try:
        mem = {}
        with open("/proc/meminfo") as f:
            for line in f:
                k, v = line.split(":", 1)
                mem[k.strip()] = int(v.strip().split()[0])
        total = mem.get("MemTotal", 1)
        avail = mem.get("MemAvailable", 0)
        used = max(0, total - avail)
        ram_pct = (used / total) * 100.0
        ram_txt = f"{used / 1048576:.1f} / {total / 1048576:.1f} GB"
    except Exception:
        pass

    bat_pct, bat_txt = 100.0, "AC"
    for bdir in glob.glob("/sys/class/power_supply/BAT*"):
        try:
            cap = int(open(os.path.join(bdir, "capacity")).read().strip())
            st = open(os.path.join(bdir, "status")).read().strip()
            bat_pct = float(cap)
            bat_txt = f"{cap}% ({st})"
            break
        except Exception:
            pass

    up_txt = "—"
    try:
        secs = int(float(open("/proc/uptime").read().split()[0]))
        h, m = divmod(secs // 60, 60)
        up_txt = f"{h}h {m}m"
    except Exception:
        pass

    return cpu_pct, ram_pct, ram_txt, bat_pct, bat_txt, up_txt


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
        bg, card, fg, acc, acc_fg, brd, muted = "#f2f3f7", "#ffffff", "#111116", "#111116", "#ffffff", "#dcdce6", "#666676"
    else:
        bg, card, fg, acc, acc_fg, brd, muted = "#08080c", "#12121a", "#f4f4f8", "#ffffff", "#000000", "#242432", "#88889a"

    return f"""
* {{
    transition: none;
    font-family: "JetBrainsMono Nerd Font", "SF Pro Display", sans-serif;
}}
window {{
    background-color: transparent;
    color: {fg};
    border: none;
}}
.shell-root {{
    background-color: {bg};
    color: {fg};
    border-radius: 14px;
    border: 1px solid {brd};
}}
.top-header {{
    background-color: {card};
    border-bottom: 1px solid {brd};
    border-radius: 14px 14px 0 0;
    padding: 10px 20px;
}}
.app-title {{
    font-size: 14px;
    font-weight: bold;
    color: {fg};
    letter-spacing: 1px;
}}
.live-clock-small {{
    font-size: 12px;
    font-weight: bold;
    color: {muted};
}}
.nav-rail {{
    background-color: {card};
    border-right: 1px solid {brd};
    padding: 14px 10px;
    min-width: 226px;
}}
.nav-btn {{
    background-color: transparent;
    color: {muted};
    border: 1px solid transparent;
    border-radius: 10px;
    padding: 10px 12px;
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
    letter-spacing: 1.1px;
    margin-bottom: 4px;
}}
.big-clock {{
    font-size: 48px;
    font-weight: bold;
    color: {fg};
}}
.big-date {{
    font-size: 13px;
    color: {muted};
    margin-bottom: 6px;
}}
calendar {{
    background-color: {bg};
    color: {fg};
    border: 1px solid {brd};
    border-radius: 10px;
    padding: 6px;
    font-size: 12px;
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
    padding: 7px 10px;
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
    padding: 8px 14px;
    font-size: 11px;
    font-weight: bold;
}}
.primary-btn:hover {{
    opacity: 0.88;
}}
.key-pill {{
    background-color: {card};
    color: {acc};
    border: 1px solid {brd};
    border-radius: 7px;
    padding: 3px 9px;
    font-size: 11px;
    font-weight: bold;
}}
progressbar trough {{
    background-color: {bg};
    border: 1px solid {brd};
    border-radius: 5px;
    min-height: 7px;
}}
progressbar progress {{
    background-color: {acc};
    border-radius: 5px;
    min-height: 7px;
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
        self.visible = False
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
        self._wp_loaded = False

        self.window = Gtk.Window(type=Gtk.WindowType.TOPLEVEL)
        self.window.set_title("clock-control-center")
        self.window.connect("destroy", self._quit)
        self.window.connect("key-press-event", self._on_key)

        # Прозрачный RGBA visual для скруглённых углов как у обычных окон Hyprland
        screen = self.window.get_screen()
        vis = screen.get_rgba_visual()
        if vis and screen.is_composited():
            self.window.set_visual(vis)
        self.window.set_app_paintable(True)
        self.window.connect("draw", self._on_window_draw)

        # LayerShell: TOP + exclusive_zone=0 + margin=10 со всех сторон (точно как обычное окно с gaps_out=10!)
        GtkLayerShell.init_for_window(self.window)
        GtkLayerShell.set_layer(self.window, GtkLayerShell.Layer.TOP)
        GtkLayerShell.set_namespace(self.window, "clock-control-center")
        GtkLayerShell.set_exclusive_zone(self.window, 0)
        GtkLayerShell.set_keyboard_mode(self.window, GtkLayerShell.KeyboardMode.NONE)

        GtkLayerShell.set_anchor(self.window, GtkLayerShell.Edge.TOP, True)
        GtkLayerShell.set_anchor(self.window, GtkLayerShell.Edge.BOTTOM, True)
        GtkLayerShell.set_anchor(self.window, GtkLayerShell.Edge.LEFT, True)
        GtkLayerShell.set_anchor(self.window, GtkLayerShell.Edge.RIGHT, True)
        GtkLayerShell.set_margin(self.window, GtkLayerShell.Edge.TOP, 10)
        GtkLayerShell.set_margin(self.window, GtkLayerShell.Edge.BOTTOM, 10)
        GtkLayerShell.set_margin(self.window, GtkLayerShell.Edge.LEFT, 10)
        GtkLayerShell.set_margin(self.window, GtkLayerShell.Edge.RIGHT, 10)

        self.css_provider = Gtk.CssProvider()
        Gtk.StyleContext.add_provider_for_screen(
            Gdk.Screen.get_default(), self.css_provider, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION
        )
        self._apply_css()

        self._build_ui()
        GLib.timeout_add(1000, self._tick_clock)
        GLib.timeout_add(2500, self._tick_tasks)

    def _on_window_draw(self, _, cr):
        cr.set_operator(cairo.OPERATOR_SOURCE)
        cr.set_source_rgba(0, 0, 0, 0)
        cr.paint()
        cr.set_operator(cairo.OPERATOR_OVER)
        return False

    def _apply_css(self):
        self.css_provider.load_from_data(build_css(self.custom_theme).encode())

    def toggle(self):
        GLib.idle_add(self._do_toggle)

    def _hide_window(self):
        GtkLayerShell.set_keyboard_mode(self.window, GtkLayerShell.KeyboardMode.NONE)
        self.window.hide()
        self.visible = False

    def _do_toggle(self):
        if self.visible:
            self._hide_window()
        else:
            self.custom_theme = load_custom_theme()
            self._apply_css()
            # EXCLUSIVE гарантирует, что Escape всегда закроет настройки, даже если перешёл на другой стол!
            GtkLayerShell.set_keyboard_mode(self.window, GtkLayerShell.KeyboardMode.EXCLUSIVE)
            self.window.show_all()
            self.visible = True
            self._refresh_home_async()
            if self.stack.get_visible_child_name() == "tasks":
                self._refresh_tasks()
        return False

    def _on_key(self, _, event):
        if event.keyval == Gdk.KEY_Escape:
            self._hide_window()
            return True
        return False

    def _quit(self, *_):
        try:
            if os.path.isfile(PID_FILE):
                os.remove(PID_FILE)
        except Exception:
            pass
        Gtk.main_quit()

    def _tick_clock(self):
        if not self.visible:
            return True
        now = datetime.datetime.now()
        self.big_clock_lbl.set_text(now.strftime("%H:%M:%S"))
        self.big_date_lbl.set_text(now.strftime("%A, %d %B %Y"))
        self.hdr_clock_lbl.set_text(now.strftime("%H:%M  •  %d.%m.%Y"))
        cpu, ram_p, ram_t, bat_p, bat_t, up = read_sys_stats()
        self.cpu_bar.set_fraction(cpu / 100.0)
        self.cpu_lbl.set_text(f"CPU  {int(cpu)}%")
        self.ram_bar.set_fraction(ram_p / 100.0)
        self.ram_lbl.set_text(f"RAM  {ram_t}")
        self.bat_bar.set_fraction(bat_p / 100.0)
        self.bat_lbl.set_text(f"BAT  {bat_t}  •  ↑ {up}")
        if hasattr(self, "timer_live_lbl"):
            try:
                tst = json.loads(run_out(f'bash "{script_path("timer_ctl.sh")}" status', timeout=1) or "{}")
                st_name = tst.get("state", "idle")
                fmt = tst.get("formatted", "00:00")
                if st_name == "running":
                    self.timer_live_lbl.set_text(f"⏱ {fmt}")
                elif st_name == "paused":
                    self.timer_live_lbl.set_text(f"⏸ {fmt}")
                else:
                    self.timer_live_lbl.set_text("⏱ 00:00")
            except Exception:
                pass
        return True

    def _refresh_home_async(self):
        def _w():
            track = run_out("playerctl metadata title") or self.t["no_music"]
            try:
                vol = int(run_out(f'bash "{script_path("audio_output.sh")}" volume'))
            except Exception:
                vol = 50
            b_m = re.search(r"(\d+)%", run_out("brightnessctl -m"))
            bright = int(b_m.group(1)) if b_m else 70
            try:
                sinks = json.loads(run_out(f'bash "{script_path("audio_output.sh")}" list') or "[]")
            except Exception:
                sinks = []
            def_sink = run_out(f'bash "{script_path("audio_output.sh")}" default')
            GLib.idle_add(self._apply_home_state, track, vol, bright, sinks, def_sink)

        threading.Thread(target=_w, daemon=True).start()

    def _apply_home_state(self, track, vol, bright, sinks, def_sink):
        self.track_lbl.set_text(track[:38])
        if not self.vol_scale.has_grab():
            self.vol_scale.set_value(vol)
            self.vol_lbl.set_text(f"{vol}%")
        if not self.bright_scale.has_grab():
            self.bright_scale.set_value(bright)
            self.bright_lbl.set_text(f"{bright}%")
        if sinks:
            self.sink_combo.handler_block_by_func(self._on_sink_change)
            self.sink_combo.remove_all()
            act_i = 0
            for i, s in enumerate(sinks):
                self.sink_combo.append(s.get("name", ""), s.get("desc", s.get("name", ""))[:40])
                if s.get("name") == def_sink:
                    act_i = i
            self.sink_combo.set_active(act_i)
            self.sink_combo.handler_unblock_by_func(self._on_sink_change)
        return False

    def _on_sink_change(self, cb):
        sid = cb.get_active_id()
        if sid:
            run_bg(f'bash "{script_path("audio_output.sh")}" set "{sid}"')

    def _build_ui(self):
        t = self.t
        root = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        root.get_style_context().add_class("shell-root")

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
        btn_close.connect("clicked", lambda _: self._hide_window())
        hdr.pack_end(btn_close, False, False, 0)

        btn_lock = Gtk.Button(label=t["lock_btn"])
        btn_lock.get_style_context().add_class("act-btn")
        btn_lock.connect("clicked", lambda _: (self._hide_window(), run_bg(f'bash "{script_path("lock_screen.sh")}"')))
        hdr.pack_end(btn_lock, False, False, 0)
        root.pack_start(hdr, False, False, 0)

        body = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=0)

        nav = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        nav.get_style_context().add_class("nav-rail")

        self.stack = Gtk.Stack()
        self.stack.set_transition_type(Gtk.StackTransitionType.CROSSFADE)
        self.stack.set_transition_duration(90)

        pages = [
            ("home", t["tab_home"], self._page_home()),
            ("theme", t["tab_theme"], self._page_theme()),
            ("wifi", t["tab_wifi"], self._page_wifi()),
            ("bt", t["tab_bt"], self._page_bt()),
            ("monitors", t["tab_monitors"], self._page_monitors()),
            ("wallpapers", t["tab_wallpapers"], self._page_wallpapers()),
            ("tasks", t["tab_tasks"], self._page_tasks()),
            ("tools", t["tab_tools"], self._page_tools()),
            ("keys", t["tab_keys"], self._page_keys()),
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
        elif key == "monitors":
            self._refresh_monitors_ui(None)
        elif key == "wallpapers" and not self._wp_loaded:
            self._populate_wallpapers()
        elif key == "tasks":
            self._refresh_tasks()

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

        grid = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=14)
        grid.set_border_width(16)
        grid.set_homogeneous(True)

        # Левая колонка: Часы + Календарь + Системный монитор
        left = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)

        cal_card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        cal_card.get_style_context().add_class("card")
        cal_card.pack_start(self._sec_lbl(t["calendar_title"]), False, False, 0)

        now = datetime.datetime.now()
        self.big_clock_lbl = Gtk.Label(label=now.strftime("%H:%M:%S"), xalign=0)
        self.big_clock_lbl.get_style_context().add_class("big-clock")
        cal_card.pack_start(self.big_clock_lbl, False, False, 0)

        self.big_date_lbl = Gtk.Label(label=now.strftime("%A, %d %B %Y"), xalign=0)
        self.big_date_lbl.get_style_context().add_class("big-date")
        cal_card.pack_start(self.big_date_lbl, False, False, 0)

        # Микротаймер прямо под часами (всегда виден без прокрутки!)
        t_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        for mins, lbl in [(1, "1m"), (5, "5m"), (10, "10m"), (25, "25m")]:
            b = Gtk.Button(label=lbl)
            b.get_style_context().add_class("act-btn")
            b.connect("clicked", lambda _, s=mins * 60: run_bg(f'bash "{script_path("timer_ctl.sh")}" start {s}'))
            t_row.pack_start(b, True, True, 0)

        t_entry = Gtk.Entry()
        t_entry.set_placeholder_text(t["timer_min_ph"])
        t_entry.set_width_chars(4)
        t_entry.get_style_context().add_class("hex-entry")

        def _start_custom_timer(_):
            txt = t_entry.get_text().strip()
            if txt.isdigit() and int(txt) > 0:
                run_bg(f'bash "{script_path("timer_ctl.sh")}" start {int(txt) * 60}')
                t_entry.set_text("")

        t_entry.connect("activate", _start_custom_timer)
        t_row.pack_start(t_entry, False, False, 0)

        b_tgo = Gtk.Button(label="▶")
        b_tgo.get_style_context().add_class("primary-btn")
        b_tgo.connect("clicked", _start_custom_timer)
        t_row.pack_start(b_tgo, False, False, 0)

        b_tpause = Gtk.Button(label="⏸")
        b_tpause.get_style_context().add_class("act-btn")
        b_tpause.connect("clicked", lambda _: run_bg(f'bash "{script_path("timer_ctl.sh")}" toggle_pause'))
        t_row.pack_start(b_tpause, False, False, 0)

        b_tstop = Gtk.Button(label="⏹")
        b_tstop.get_style_context().add_class("act-btn")
        b_tstop.connect("clicked", lambda _: run_bg(f'bash "{script_path("timer_ctl.sh")}" stop'))
        t_row.pack_start(b_tstop, False, False, 0)

        cal_card.pack_start(self._sec_lbl(t["timer_title"]), False, False, 0)
        self.timer_live_lbl = Gtk.Label(label="⏱ 00:00", xalign=0)
        self.timer_live_lbl.get_style_context().add_class("live-clock-small")
        cal_card.pack_start(self.timer_live_lbl, False, False, 0)
        cal_card.pack_start(t_row, False, False, 4)

        cal_card.pack_start(Gtk.Calendar(), True, True, 0)
        left.pack_start(cal_card, True, True, 0)

        # Карточка системного монитора
        mon_card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        mon_card.get_style_context().add_class("card")
        mon_card.pack_start(self._sec_lbl(t["sysmon_title"]), False, False, 0)

        self.cpu_lbl = Gtk.Label(label="CPU", xalign=0)
        self.cpu_bar = Gtk.ProgressBar()
        self.ram_lbl = Gtk.Label(label="RAM", xalign=0)
        self.ram_bar = Gtk.ProgressBar()
        self.bat_lbl = Gtk.Label(label="BAT", xalign=0)
        self.bat_bar = Gtk.ProgressBar()
        for l, b in [(self.cpu_lbl, self.cpu_bar), (self.ram_lbl, self.ram_bar), (self.bat_lbl, self.bat_bar)]:
            l.get_style_context().add_class("badge-muted")
            mon_card.pack_start(l, False, False, 0)
            mon_card.pack_start(b, False, False, 0)
        left.pack_start(mon_card, False, False, 0)

        grid.pack_start(left, True, True, 0)

        # Правая колонка: Быстрые действия + Система + Медиа/Звук/Яркость
        right = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)

        # Быстрые действия
        qa_card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        qa_card.get_style_context().add_class("card")
        qa_card.pack_start(self._sec_lbl(t["quick_title"]), False, False, 0)
        qa_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        qa_row.set_homogeneous(True)
        for lbl, cmd in [
            (t["qa_area"], f'bash "{script_path("screenshot.sh")}" area'),
            (t["qa_full"], f'bash "{script_path("screenshot.sh")}" full'),
            (t["qa_rec"], f'bash "{script_path("screen_record.sh")}" full'),
            (t["qa_rec_area"], f'bash "{script_path("screen_record.sh")}" area'),
            (t["qa_files"], f'bash "{script_path("file_manager.sh")}"'),
            (t["qa_lock"], f'bash "{script_path("lock_screen.sh")}"'),
            (t["qa_sleep"], "systemctl suspend"),
            (t["qa_reboot"], "systemctl reboot"),
            (t["qa_power"], "systemctl poweroff"),
        ]:
            b = Gtk.Button(label=lbl)
            b.get_style_context().add_class("act-btn")
            b.connect("clicked", lambda _, c=cmd: (self._hide_window(), run_bg(c)))
            qa_row.pack_start(b, True, True, 0)
        qa_card.pack_start(qa_row, False, False, 0)
        right.pack_start(qa_card, False, False, 0)

        # Режим окон + Waybar + Связь
        c1 = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        c1.get_style_context().add_class("card")
        c1.pack_start(self._sec_lbl(t["modes_title"]), False, False, 0)

        cur_mode = open(MODE_FILE).read().strip() if os.path.isfile(MODE_FILE) else "tiling"
        if cur_mode in ("infinite", "free", "windows"):
            cur_mode = "floating"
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

        mm_cfg_path = os.path.join(CACHE_DIR, "infinite_canvas.json")
        mm_on = False
        if os.path.isfile(mm_cfg_path):
            try:
                mm_on = bool(json.load(open(mm_cfg_path)).get("show_minimap", False))
            except Exception:
                pass
        self.minimap_btn = Gtk.Button(label=t["minimap_toggle"])
        self.minimap_btn.get_style_context().add_class("act-btn")
        if mm_on:
            self.minimap_btn.get_style_context().add_class("active")
        self.minimap_btn.connect("clicked", self._on_toggle_minimap)
        m_row.pack_start(self.minimap_btn, True, True, 0)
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
        b_wf = Gtk.Button(label=t["wifi"] + " ▸")
        b_wf.get_style_context().add_class("act-btn")
        b_wf.connect("clicked", lambda _: self._switch_tab(None, "wifi"))
        w_row.pack_start(b_wf, True, True, 0)

        b_bt = Gtk.Button(label=t["bt"] + " ▸")
        b_bt.get_style_context().add_class("act-btn")
        b_bt.connect("clicked", lambda _: self._switch_tab(None, "bt"))
        w_row.pack_start(b_bt, True, True, 0)

        b_air = Gtk.Button(label=t["airplane"])
        b_air.get_style_context().add_class("act-btn")
        b_air.connect("clicked", lambda btn: run_bg("rfkill unblock all" if btn.get_style_context().has_class("active") else "rfkill block all"))
        w_row.pack_start(b_air, True, True, 0)

        b_eco = Gtk.Button(label=t["power"])
        b_eco.get_style_context().add_class("act-btn")
        b_eco.connect("clicked", lambda btn: run_bg("powerprofilesctl set balanced" if btn.get_style_context().has_class("active") else "powerprofilesctl set power-saver"))
        w_row.pack_start(b_eco, True, True, 0)
        c1.pack_start(w_row, False, False, 0)

        # Перевод выделенного текста по Alt+Shift
        c1.pack_start(self._sec_lbl(t["autolayout_title"]), False, False, 0)
        al_cfg = self._load_autolayout_cfg()
        self.al_sw_btn = Gtk.Button(label=t["al_on_switch"])
        self.al_sw_btn.get_style_context().add_class("act-btn")
        if al_cfg.get("enabled", True) and al_cfg.get("convert_on_switch", True):
            self.al_sw_btn.get_style_context().add_class("active")
        self.al_sw_btn.connect("clicked", self._on_toggle_autolayout, "convert_on_switch")
        c1.pack_start(self.al_sw_btn, False, False, 0)

        right.pack_start(c1, True, True, 0)

        # Медиа, Громкость, Аудиовыход, Яркость
        c2 = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        c2.get_style_context().add_class("card")
        c2.pack_start(self._sec_lbl(t["music_title"]), False, False, 0)

        m_top = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        self.track_lbl = Gtk.Label(label=t["no_music"], xalign=0)
        m_top.pack_start(self.track_lbl, True, True, 0)
        for ico, cmd in [("⏮", "playerctl previous"), ("⏯", "playerctl play-pause"), ("⏭", "playerctl next")]:
            b = Gtk.Button(label=ico)
            b.get_style_context().add_class("act-btn")
            b.connect("clicked", lambda _, c=cmd: run_bg(c))
            m_top.pack_start(b, False, False, 0)
        c2.pack_start(m_top, False, False, 0)

        v_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        v_btn = Gtk.Button(label="󰕾")
        v_btn.get_style_context().add_class("act-btn")
        v_btn.connect("clicked", lambda _: run_bg(f'bash "{script_path("audio_output.sh")}" mute'))
        v_row.pack_start(v_btn, False, False, 0)
        self.vol_scale = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, 0, 100, 2)
        self.vol_scale.set_draw_value(False)
        self.vol_lbl = Gtk.Label(label="50%")
        self.vol_scale.connect("value-changed", lambda s: (self.vol_lbl.set_text(f"{int(s.get_value())}%"), run_bg(f'bash "{script_path("audio_output.sh")}" set_vol {int(s.get_value())}')))
        v_row.pack_start(self.vol_scale, True, True, 0)
        v_row.pack_end(self.vol_lbl, False, False, 0)
        c2.pack_start(v_row, False, False, 0)

        c2.pack_start(self._sec_lbl(t["output_title"]), False, False, 0)
        self.sink_combo = Gtk.ComboBoxText()
        self.sink_combo.connect("changed", self._on_sink_change)
        c2.pack_start(self.sink_combo, False, False, 0)

        c2.pack_start(self._sec_lbl(t["bright_title"]), False, False, 0)
        b_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        b_row.pack_start(Gtk.Label(label="☀"), False, False, 0)
        self.bright_scale = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, 5, 100, 2)
        self.bright_scale.set_draw_value(False)
        self.bright_lbl = Gtk.Label(label="70%")
        self.bright_scale.connect("value-changed", lambda s: (self.bright_lbl.set_text(f"{int(s.get_value())}%"), run_bg(f"brightnessctl set {int(s.get_value())}%")))
        b_row.pack_start(self.bright_scale, True, True, 0)
        b_row.pack_end(self.bright_lbl, False, False, 0)
        c2.pack_start(b_row, False, False, 0)

        right.pack_start(c2, True, True, 0)
        grid.pack_start(right, True, True, 0)

        sw.add(grid)
        return sw

    def _load_autolayout_cfg(self):
        p = os.path.join(CACHE_DIR, "auto_layout.json")
        cfg = {"enabled": True, "convert_on_switch": True}
        if os.path.isfile(p):
            try:
                cfg.update(json.load(open(p)))
            except Exception:
                pass
        return cfg

    def _on_toggle_autolayout(self, btn, field):
        p = os.path.join(CACHE_DIR, "auto_layout.json")
        pid_p = os.path.join(CACHE_DIR, "auto_layout.pid")
        cfg = self._load_autolayout_cfg()
        new_val = not bool(cfg.get("convert_on_switch", True))
        cfg["convert_on_switch"] = new_val
        cfg["enabled"] = new_val
        with open(p, "w") as f:
            json.dump(cfg, f, indent=2)
        if new_val:
            btn.get_style_context().add_class("active")
        else:
            btn.get_style_context().remove_class("active")

        alive = False
        if os.path.isfile(pid_p):
            try:
                pid = int(open(pid_p).read().strip())
                os.kill(pid, signal.SIGUSR1)
                alive = True
            except Exception:
                pass
        if new_val and not alive:
            run_bg(f'hyprctl dispatch \'hl.dsp.exec_cmd("python3 {script_path("auto_layout.py")}")\'')

    def _on_win_mode(self, btn, mk):
        for b in self.mode_btns.values():
            b.get_style_context().remove_class("active")
        btn.get_style_context().add_class("active")
        run_bg(f'bash "{script_path("window_mode.sh")}" {mk}')

    def _on_toggle_minimap(self, btn):
        cfg_path = os.path.join(CACHE_DIR, "infinite_canvas.json")
        cmd_path = os.path.join(CACHE_DIR, "infinite_canvas.cmd")
        pid_path = os.path.join(CACHE_DIR, "infinite_canvas.pid")
        cfg = {"show_minimap": False}
        if os.path.isfile(cfg_path):
            try:
                cfg.update(json.load(open(cfg_path)))
            except Exception:
                pass
        cfg["show_minimap"] = not bool(cfg.get("show_minimap", False))
        with open(cfg_path, "w") as f:
            json.dump(cfg, f)
        if cfg["show_minimap"]:
            btn.get_style_context().add_class("active")
        else:
            btn.get_style_context().remove_class("active")
        if os.path.isfile(pid_path):
            try:
                pid = int(open(pid_path).read().strip())
                open(cmd_path, "w").write("reload_cfg")
                os.kill(pid, signal.SIGUSR1)
            except Exception:
                pass

    def _on_wb_pos(self, btn, pk):
        for b in self.pos_btns.values():
            b.get_style_context().remove_class("active")
        btn.get_style_context().add_class("active")
        run_bg(f'bash "{script_path("waybar_position.sh")}" {pk}')

    # ─── Вкладка 2: Тема и Цвета (только Classic / macOS + Палитра) ──────────
    def _page_theme(self):
        t = self.t
        sw = Gtk.ScrolledWindow()
        sw.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)

        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=14)
        box.set_border_width(16)

        top_card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        top_card.get_style_context().add_class("card")
        top_card.pack_start(self._sec_lbl(t["profiles_title"]), False, False, 0)

        cur_prof = open(PROFILE_FILE).read().strip() if os.path.isfile(PROFILE_FILE) else "main"
        p_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        p_row.set_homogeneous(True)
        for pk, pl in [("main", "💻 Classic (Main)"), ("macos", "🍎 macOS (Glass)")]:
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
        fb.set_min_children_per_line(5)
        fb.set_max_children_per_line(5)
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

        # 1.5 Карточка Новогоднего снега (эффект поверх окон и Waybar)
        snow_card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        snow_card.get_style_context().add_class("card")
        snow_card.pack_start(self._sec_lbl(t["snow_title"]), False, False, 0)

        scfg = self._load_snow_cfg()
        s_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        s_row.set_homogeneous(True)

        self.snow_en_btn = Gtk.Button(label=t["snow_toggle"])
        self.snow_en_btn.get_style_context().add_class("act-btn")
        if scfg.get("enabled", False):
            self.snow_en_btn.get_style_context().add_class("active")
        self.snow_en_btn.connect("clicked", self._on_snow_toggle, "enabled")
        s_row.pack_start(self.snow_en_btn, True, True, 0)

        self.snow_drifts_btn = Gtk.Button(label=t["snow_drifts"])
        self.snow_drifts_btn.get_style_context().add_class("act-btn")
        if scfg.get("drifts", True):
            self.snow_drifts_btn.get_style_context().add_class("active")
        self.snow_drifts_btn.connect("clicked", self._on_snow_toggle, "drifts")
        s_row.pack_start(self.snow_drifts_btn, True, True, 0)

        self.snow_wb_btn = Gtk.Button(label=t["snow_wb"])
        self.snow_wb_btn.get_style_context().add_class("act-btn")
        if scfg.get("waybar_snow", True):
            self.snow_wb_btn.get_style_context().add_class("active")
        self.snow_wb_btn.connect("clicked", self._on_snow_toggle, "waybar_snow")
        s_row.pack_start(self.snow_wb_btn, True, True, 0)
        snow_card.pack_start(s_row, False, False, 0)

        s_sliders = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=16)
        s_sliders.set_homogeneous(True)

        c_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        c_box.pack_start(Gtk.Label(label=t["snow_count"]), False, False, 0)
        sc_cnt = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, 20, 180, 5)
        sc_cnt.set_value(float(scfg.get("count", 75)))
        sc_cnt.set_digits(0)
        sc_cnt.connect("value-changed", lambda s: self._update_snow_param("count", int(s.get_value())))
        c_box.pack_start(sc_cnt, True, True, 0)
        s_sliders.pack_start(c_box, True, True, 0)

        sp_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        sp_box.pack_start(Gtk.Label(label=t["snow_speed"]), False, False, 0)
        sc_spd = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, 0.4, 2.2, 0.1)
        sc_spd.set_value(float(scfg.get("speed", 1.0)))
        sc_spd.set_digits(1)
        sc_spd.connect("value-changed", lambda s: self._update_snow_param("speed", round(s.get_value(), 2)))
        sp_box.pack_start(sc_spd, True, True, 0)
        s_sliders.pack_start(sp_box, True, True, 0)

        snow_card.pack_start(s_sliders, False, False, 0)
        box.pack_start(snow_card, False, False, 0)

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

    def _load_snow_cfg(self):
        p = os.path.join(CACHE_DIR, "snow_config.json")
        cfg = {"enabled": False, "count": 75, "speed": 1.0, "drifts": True, "waybar_snow": True}
        if os.path.isfile(p):
            try:
                cfg.update(json.load(open(p)))
            except Exception:
                pass
        return cfg

    def _apply_snow_cfg(self, cfg):
        p = os.path.join(CACHE_DIR, "snow_config.json")
        pid_p = os.path.join(CACHE_DIR, "snow_overlay.pid")
        with open(p, "w") as f:
            json.dump(cfg, f, indent=2)
        alive = False
        if os.path.isfile(pid_p):
            try:
                pid = int(open(pid_p).read().strip())
                os.kill(pid, signal.SIGUSR1)
                alive = True
            except Exception:
                pass
        if cfg.get("enabled") and not alive:
            run_bg(f'hyprctl dispatch \'hl.dsp.exec_cmd("python3 {script_path("snow_overlay.py")}")\'')

    def _on_snow_toggle(self, btn, field):
        cfg = self._load_snow_cfg()
        cfg[field] = not bool(cfg.get(field, False))
        if cfg[field]:
            btn.get_style_context().add_class("active")
        else:
            btn.get_style_context().remove_class("active")
        self._apply_snow_cfg(cfg)

    def _update_snow_param(self, field, val):
        cfg = self._load_snow_cfg()
        cfg[field] = val
        self._apply_snow_cfg(cfg)

    def _on_preset_click(self, btn, cat, sub, tk):
        for b in self.preset_btns.values():
            b.get_style_context().remove_class("active")
        btn.get_style_context().add_class("active")
        self.custom_theme["enabled"] = False
        run_bg(f'bash "{script_path("theme_ctl.sh")}" set {cat} {sub}')
        # При выборе Новогодней темы автоматически включаем снег!
        if cat == "newyear":
            cfg = self._load_snow_cfg()
            cfg["enabled"] = True
            if hasattr(self, "snow_en_btn"):
                self.snow_en_btn.get_style_context().add_class("active")
            self._apply_snow_cfg(cfg)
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

    # ─── Вкладка 3: Wi-Fi (nmcli) ────────────────────────────────────────────
    def _page_wifi(self):
        t = self.t
        root = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        root.set_border_width(16)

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
        run_out(f"LC_ALL=C nmcli radio wifi {'off' if state == 'enabled' else 'on'}")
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
            saved_set = {l.rsplit(":", 1)[0] for l in saved_raw.splitlines() if ":" in l and "wireless" in l.rsplit(":", 1)[1]}
            ip_out = run_out("LC_ALL=C nmcli -t -f IP4.ADDRESS dev show | head -n 1")
            nets, seen = [], set()
            for line in raw.splitlines():
                parts = line.split(":")
                if len(parts) < 4:
                    continue
                ssid = parts[1].strip()
                if not ssid or ssid in seen:
                    continue
                seen.add(ssid)
                nets.append({
                    "active": parts[0] == "yes",
                    "ssid": ssid,
                    "signal": int(parts[2]) if parts[2].isdigit() else 0,
                    "sec": parts[3].strip(),
                    "saved": ssid in saved_set,
                })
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
        self.wifi_status_lbl.set_text(f"{t['wifi_connected']}: {act['ssid']} ({act['signal']}%)  {ip_out}" if act else "")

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
            row.pack_start(Gtk.Label(label=f"{bars}  {lock}{n['ssid']}  ({sig}%)", xalign=0), True, True, 0)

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
            threading.Thread(target=lambda: (run_out(f'LC_ALL=C nmcli connection up "{ssid}" || LC_ALL=C nmcli dev wifi connect "{ssid}"', timeout=15), GLib.idle_add(self._wifi_refresh, False)), daemon=True).start()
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
        threading.Thread(target=lambda: (subprocess.run(["nmcli", "dev", "wifi", "connect", ssid, "password", pwd], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=15), GLib.idle_add(self._wifi_refresh, False)), daemon=True).start()

    def _wifi_disconnect(self, _, ssid):
        threading.Thread(target=lambda: (subprocess.run(["nmcli", "connection", "down", ssid], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=8), GLib.idle_add(self._wifi_refresh, False)), daemon=True).start()

    def _wifi_forget(self, _, ssid):
        threading.Thread(target=lambda: (subprocess.run(["nmcli", "connection", "delete", ssid], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=8), GLib.idle_add(self._wifi_refresh, False)), daemon=True).start()

    # ─── Вкладка 4: Bluetooth (bluetoothctl) ─────────────────────────────────
    def _page_bt(self):
        t = self.t
        root = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        root.set_border_width(16)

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
        run_out("bluetoothctl power off" if powered else "rfkill unblock bluetooth; bluetoothctl power on")
        self._bt_refresh()

    def _bt_scan(self, _):
        self.bt_scan_btn.set_label(self.t["bt_scanning"])
        self.bt_scan_btn.set_sensitive(False)
        threading.Thread(target=lambda: (run_out("bluetoothctl --timeout 8 scan on", timeout=11), GLib.idle_add(self._bt_refresh)), daemon=True).start()

    def _bt_refresh(self):
        def _w():
            powered = "Powered: yes" in run_out("bluetoothctl show")
            devs = []
            if powered:
                for line in run_out("bluetoothctl devices").splitlines():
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
            row.pack_start(Gtk.Label(label=f"{d['icon']}  {d['name']}  ({d['mac']})", xalign=0), True, True, 0)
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
        cmd = f"bluetoothctl pair {mac}; bluetoothctl trust {mac}; bluetoothctl connect {mac}" if action == "pair" else f"bluetoothctl {action} {mac}"
        threading.Thread(target=lambda: (run_out(cmd, timeout=15), GLib.idle_add(self._bt_refresh)), daemon=True).start()

    # ─── Вкладка 5: Мониторы ─────────────────────────────────────────────────
    def _page_monitors(self):
        t = self.t
        sw = Gtk.ScrolledWindow()
        sw.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)

        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=14)
        box.set_border_width(16)

        card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        card.get_style_context().add_class("card")

        top = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        top.pack_start(self._sec_lbl(t["mon_title"]), True, True, 0)
        ref = Gtk.Button(label=t["refresh"])
        ref.get_style_context().add_class("act-btn")
        ref.connect("clicked", self._refresh_monitors_ui)
        top.pack_end(ref, False, False, 0)
        card.pack_start(top, False, False, 0)

        self.mon_mode = "external_primary"
        self.mon_ext_scale = "auto"
        self.mon_lap_scale = "1"
        self.mon_lap_lbl = Gtk.Label(label=f"{t['laptop_lbl']}  ...", xalign=0)
        self.mon_ext_lbl = Gtk.Label(label=f"{t['ext_lbl']}  ...", xalign=0)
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
            b.connect("clicked", self._sel_mon_mode, mk)
            self.mon_mode_btns[mk] = b
            s_row.pack_start(b, True, True, 0)
        card.pack_start(s_row, False, False, 0)

        card.pack_start(self._sec_lbl(t["ext_scale"]), False, False, 0)
        es_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        es_row.set_homogeneous(True)
        for val, lbl in [("auto", t["auto"]), ("1", "1.0x"), ("1.25", "1.25x"), ("1.5", "1.5x"), ("1.75", "1.75x"), ("2", "2.0x")]:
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
        def _w():
            try:
                st = json.loads(run_out(f'bash "{script_path("monitor_ctl.sh")}" status') or "{}")
            except Exception:
                st = {}
            GLib.idle_add(self._apply_mon_ui, st)

        threading.Thread(target=_w, daemon=True).start()

    def _apply_mon_ui(self, st):
        lap = st.get("laptop")
        ext = st.get("external")
        if lap:
            self.mon_lap_lbl.set_text(f"{self.t['laptop_lbl']}  {lap['name']} ({lap['width']}×{lap['height']} @ {lap['scale']}x)")
        if ext:
            self.mon_ext_lbl.set_text(f"{self.t['ext_lbl']}  {ext['name']} {ext.get('model','')} ({ext['width']}×{ext['height']} @ {ext['scale']}x)")
        else:
            self.mon_ext_lbl.set_text(f"{self.t['ext_lbl']}  {self.t['no_ext']}")
        return False

    # ─── Вкладка 6: Компактная галерея обоев (136x80, 6-7 в ряд) ─────────────
    def _page_wallpapers(self):
        sw = Gtk.ScrolledWindow()
        sw.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        self.wp_container = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        self.wp_container.set_border_width(16)
        sw.add(self.wp_container)
        return sw

    def _populate_wallpapers(self):
        self._wp_loaded = True
        files = []
        for ext in ("*.jpg", "*.jpeg", "*.png", "*.webp", "*.JPG", "*.PNG"):
            files += glob.glob(os.path.join(WALLPAPER_DIR, ext))
        files = sorted(set(files))

        if not files:
            self.wp_container.pack_start(Gtk.Label(label=self.t["wp_empty"]), False, False, 12)
            self.wp_container.show_all()
            return

        try:
            cur_idx = int(open(WP_IDX_FILE).read().strip())
        except Exception:
            cur_idx = -1

        fb = Gtk.FlowBox()
        fb.set_selection_mode(Gtk.SelectionMode.NONE)
        fb.set_min_children_per_line(6)
        fb.set_max_children_per_line(7)
        fb.set_row_spacing(6)
        fb.set_column_spacing(6)

        for idx, path in enumerate(files):
            btn = Gtk.Button()
            btn.get_style_context().add_class("wp-btn")
            if idx == cur_idx:
                btn.get_style_context().add_class("active-wp")
            img = Gtk.Image.new_from_icon_name("image-loading", Gtk.IconSize.BUTTON)
            btn.add(img)
            btn.set_tooltip_text(os.path.basename(path))
            btn.connect("clicked", self._on_wp_click, path, idx)
            self.wp_btns.append(btn)
            fb.add(btn)
            threading.Thread(target=self._load_wp_thumb, args=(path, img), daemon=True).start()

        self.wp_container.pack_start(fb, True, True, 0)
        self.wp_container.show_all()

    def _load_wp_thumb(self, path, img):
        tp = os.path.join(THUMB_DIR, "sm_" + os.path.basename(path) + ".png")
        try:
            if not os.path.exists(tp):
                pb = GdkPixbuf.Pixbuf.new_from_file_at_scale(path, 136, 80, False)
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

    # ─── Вкладка 6.2: Диспетчер задач ────────────────────────────────────────
    def _page_tasks(self):
        t = self.t
        self.task_sort = "cpu"
        root = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        root.set_border_width(16)

        card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        card.get_style_context().add_class("card")

        top = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        top.pack_start(self._sec_lbl(t["tasks_title"]), True, True, 0)

        self.tasks_summary_lbl = Gtk.Label(label="")
        self.tasks_summary_lbl.get_style_context().add_class("badge-muted")
        top.pack_start(self.tasks_summary_lbl, False, False, 8)

        self.task_sort_cpu_btn = Gtk.Button(label=t["tasks_sort_cpu"])
        self.task_sort_cpu_btn.get_style_context().add_class("act-btn")
        self.task_sort_cpu_btn.get_style_context().add_class("active")
        self.task_sort_cpu_btn.connect("clicked", self._set_task_sort, "cpu")
        top.pack_start(self.task_sort_cpu_btn, False, False, 0)

        self.task_sort_mem_btn = Gtk.Button(label=t["tasks_sort_mem"])
        self.task_sort_mem_btn.get_style_context().add_class("act-btn")
        self.task_sort_mem_btn.connect("clicked", self._set_task_sort, "mem")
        top.pack_start(self.task_sort_mem_btn, False, False, 0)

        ref_btn = Gtk.Button(label=t["refresh"])
        ref_btn.get_style_context().add_class("primary-btn")
        ref_btn.connect("clicked", lambda _: self._refresh_tasks())
        top.pack_end(ref_btn, False, False, 0)
        card.pack_start(top, False, False, 0)

        self.tasks_search = Gtk.Entry()
        self.tasks_search.set_placeholder_text(t["tasks_search"])
        self.tasks_search.get_style_context().add_class("hex-entry")
        self.tasks_search.connect("changed", lambda _: self._refresh_tasks())
        card.pack_start(self.tasks_search, False, False, 0)

        sw = Gtk.ScrolledWindow()
        sw.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        self.tasks_list_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=5)
        sw.add(self.tasks_list_box)
        card.pack_start(sw, True, True, 0)

        root.pack_start(card, True, True, 0)
        return root

    def _set_task_sort(self, _, mode):
        self.task_sort = mode
        if mode == "cpu":
            self.task_sort_cpu_btn.get_style_context().add_class("active")
            self.task_sort_mem_btn.get_style_context().remove_class("active")
        else:
            self.task_sort_mem_btn.get_style_context().add_class("active")
            self.task_sort_cpu_btn.get_style_context().remove_class("active")
        self._refresh_tasks()

    def _tick_tasks(self):
        if self.visible and self.stack.get_visible_child_name() == "tasks":
            self._refresh_tasks()
        return True

    def _refresh_tasks(self):
        q = self.tasks_search.get_text().strip().lower() if hasattr(self, "tasks_search") else ""
        sort_flag = "-pcpu" if getattr(self, "task_sort", "cpu") == "cpu" else "-rss"

        def _w():
            raw = run_out(f"ps -eo pid,pcpu,rss,comm --sort={sort_flag} --no-headers | head -n 60", timeout=2)
            rows = []
            for line in raw.splitlines():
                parts = line.split(None, 3)
                if len(parts) < 4:
                    continue
                pid, pcpu, rss_kb, comm = parts
                if q and q not in comm.lower() and q not in pid:
                    continue
                mem_mb = int(rss_kb) / 1024.0 if rss_kb.isdigit() else 0.0
                rows.append((pid, comm, pcpu, mem_mb))
                if len(rows) >= 40:
                    break
            cpu, _, ram_t, _, _, _ = read_sys_stats()
            GLib.idle_add(self._render_tasks, rows, cpu, ram_t)

        threading.Thread(target=_w, daemon=True).start()

    def _render_tasks(self, rows, cpu, ram_t):
        t = self.t
        self.tasks_summary_lbl.set_text(f"CPU {int(cpu)}%  •  RAM {ram_t}  •  {len(rows)} proc")
        for child in self.tasks_list_box.get_children():
            self.tasks_list_box.remove(child)

        for pid, comm, pcpu, mem_mb in rows:
            row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
            row.get_style_context().add_class("list-row")

            lbl_name = Gtk.Label(label=f"{comm}  (PID {pid})", xalign=0)
            row.pack_start(lbl_name, True, True, 0)

            lbl_stats = Gtk.Label(label=f"CPU {pcpu}%   •   {mem_mb:.0f} MB")
            lbl_stats.get_style_context().add_class("badge-muted")
            row.pack_start(lbl_stats, False, False, 8)

            b_term = Gtk.Button(label=f"✕ {t['tasks_term']}")
            b_term.get_style_context().add_class("act-btn")
            b_term.connect("clicked", lambda _, p=pid: (run_bg(f"kill {p}"), GLib.timeout_add(300, lambda: (self._refresh_tasks(), False)[1])))
            row.pack_end(b_term, False, False, 0)

            b_kill = Gtk.Button(label=f"⚡ {t['tasks_kill']}")
            b_kill.get_style_context().add_class("act-btn")
            b_kill.connect("clicked", lambda _, p=pid: (run_bg(f"kill -9 {p}"), GLib.timeout_add(300, lambda: (self._refresh_tasks(), False)[1])))
            row.pack_end(b_kill, False, False, 0)

            self.tasks_list_box.pack_start(row, False, False, 0)

        self.tasks_list_box.show_all()
        return False

    # ─── Вкладка 6.5: Система, Питание и Быстрые заметки ─────────────────────
    def _page_tools(self):
        t = self.t
        sw = Gtk.ScrolledWindow()
        sw.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)

        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=14)
        box.set_border_width(16)

        # 1. Профиль производительности CPU
        c_perf = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        c_perf.get_style_context().add_class("card")
        c_perf.pack_start(self._sec_lbl(t["tools_perf"]), False, False, 0)
        cur_p = run_out("powerprofilesctl get") or "balanced"
        p_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        p_row.set_homogeneous(True)
        perf_btns = {}

        def _set_perf(btn, prof):
            for b in perf_btns.values():
                b.get_style_context().remove_class("active")
            btn.get_style_context().add_class("active")
            run_bg(f"powerprofilesctl set {prof}")

        for pk, pl in [("power-saver", t["perf_eco"]), ("balanced", t["perf_bal"]), ("performance", t["perf_max"])]:
            b = Gtk.Button(label=pl)
            b.get_style_context().add_class("act-btn")
            if pk == cur_p:
                b.get_style_context().add_class("active")
            b.connect("clicked", _set_perf, pk)
            perf_btns[pk] = b
            p_row.pack_start(b, True, True, 0)
        c_perf.pack_start(p_row, False, False, 0)

        # 2. Режимы DND и Ночной свет
        c_perf.pack_start(self._sec_lbl(t["tools_modes"]), False, False, 0)
        u_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        u_row.set_homogeneous(True)

        dnd_btn = Gtk.Button(label=t["dnd_btn"])
        dnd_btn.get_style_context().add_class("act-btn")
        if run_out("dunstctl is-paused") == "true":
            dnd_btn.get_style_context().add_class("active")

        def _toggle_dnd(btn):
            run_bg("dunstctl set-paused toggle")
            if btn.get_style_context().has_class("active"):
                btn.get_style_context().remove_class("active")
            else:
                btn.get_style_context().add_class("active")

        dnd_btn.connect("clicked", _toggle_dnd)
        u_row.pack_start(dnd_btn, True, True, 0)

        night_btn = Gtk.Button(label=t["night_btn"])
        night_btn.get_style_context().add_class("act-btn")
        if run_out("pgrep -x hyprsunset"):
            night_btn.get_style_context().add_class("active")

        def _toggle_night(btn):
            if btn.get_style_context().has_class("active"):
                btn.get_style_context().remove_class("active")
                run_bg("pkill -x hyprsunset")
            else:
                btn.get_style_context().add_class("active")
                run_bg("hyprsunset -t 4200")

        night_btn.connect("clicked", _toggle_night)
        u_row.pack_start(night_btn, True, True, 0)
        c_perf.pack_start(u_row, False, False, 0)

        # 3. Перезагрузка и очистка
        c_perf.pack_start(self._sec_lbl(t["tools_maint"]), False, False, 0)
        m_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        m_row.set_homogeneous(True)
        for lbl, cmd in [
            (t["reload_wb"], 'pkill -9 -x waybar; sleep 0.3; hyprctl dispatch \'hl.dsp.exec_cmd("waybar")\''),
            (t["reload_hypr"], "hyprctl reload"),
            (t["clear_cache"], f'rm -rf "{THUMB_DIR}"/*'),
        ]:
            b = Gtk.Button(label=lbl)
            b.get_style_context().add_class("act-btn")
            b.connect("clicked", lambda _, c=cmd: run_bg(c))
            m_row.pack_start(b, True, True, 0)
        c_perf.pack_start(m_row, False, False, 0)
        box.pack_start(c_perf, False, False, 0)

        # 4. Быстрые заметки с автосохранением
        c_notes = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        c_notes.get_style_context().add_class("card")
        c_notes.pack_start(self._sec_lbl(t["notes_title"]), False, False, 0)

        notes_path = os.path.join(CACHE_DIR, "quick_notes.txt")
        tv = Gtk.TextView()
        tv.set_wrap_mode(Gtk.WrapMode.WORD_CHAR)
        tv.set_size_request(-1, 220)
        buf = tv.get_buffer()
        if os.path.isfile(notes_path):
            try:
                buf.set_text(open(notes_path).read())
            except Exception:
                pass

        def _save_notes(b):
            s, e = b.get_bounds()
            try:
                with open(notes_path, "w") as f:
                    f.write(b.get_text(s, e, True))
            except Exception:
                pass

        buf.connect("changed", _save_notes)
        nsw = Gtk.ScrolledWindow()
        nsw.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        nsw.add(tv)
        c_notes.pack_start(nsw, True, True, 0)
        box.pack_start(c_notes, True, True, 0)

        sw.add(box)
        return sw

    # ─── Вкладка 7: Горячие клавиши с поиском ────────────────────────────────
    def _page_keys(self):
        root = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        root.set_border_width(16)

        card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        card.get_style_context().add_class("card")

        search = Gtk.Entry()
        search.set_placeholder_text(self.t["keys_search"])
        search.get_style_context().add_class("hex-entry")
        card.pack_start(search, False, False, 0)

        sw = Gtk.ScrolledWindow()
        sw.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        rows_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        key_rows = []

        for combo, desc_ru, desc_en in KEYBINDS_DATA:
            desc = desc_ru if self.lang == "ru" else desc_en
            row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
            row.get_style_context().add_class("list-row")
            k_lbl = Gtk.Label(label=combo)
            k_lbl.get_style_context().add_class("key-pill")
            d_lbl = Gtk.Label(label=desc, xalign=0)
            row.pack_start(k_lbl, False, False, 0)
            row.pack_start(d_lbl, True, True, 0)
            rows_box.pack_start(row, False, False, 0)
            key_rows.append((row, (combo + " " + desc).lower()))

        def _filter(e):
            q = e.get_text().strip().lower()
            for r, hay in key_rows:
                r.set_visible(not q or q in hay)

        search.connect("changed", _filter)
        sw.add(rows_box)
        card.pack_start(sw, True, True, 0)
        root.pack_start(card, True, True, 0)
        return root


_center = None


def main():
    global _center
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
    GLib.unix_signal_add(GLib.PRIORITY_HIGH, signal.SIGUSR1, lambda: (_center.toggle() if _center else None) or True)

    _center = ClockControlCenter()
    if "--show" in sys.argv:
        _center.toggle()
    Gtk.main()


if __name__ == "__main__":
    main()
