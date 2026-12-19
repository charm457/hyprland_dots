#!/usr/bin/env python3
"""
monitor_popup.py — Выдвижное окошко настройки 2-х мониторов из модуля часов Waybar (GtkLayerShell)
Открывается при клике по времени в Waybar:
- Показывает подключённые мониторы (ноутбук + внешний)
- Выбор режима:
  * Внешний главный (вкладки 1..9 на внешнем, 1 закреплённая на ноуте)
  * Транслировать туда (Дублирование / Mirror)
  * Расширенный (2 независимых экрана)
  * Только внешний / Только ноутбук
- Выбор размера интерфейса (scale) для внешнего монитора и ноутбука
"""
import gi
import json
import os
import signal
import subprocess
import sys

gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
gi.require_version("GtkLayerShell", "0.1")
from gi.repository import Gtk, Gdk, GLib, GtkLayerShell

HOME = os.path.expanduser("~")
CONFIG_DIR = os.environ.get("XDG_CONFIG_HOME", os.path.join(HOME, ".config"))
CACHE_DIR = os.environ.get("XDG_CACHE_HOME", os.path.join(HOME, ".cache"))
SCRIPTS_DIR = os.path.join(CONFIG_DIR, "hypr", "scripts")
PID_FILE = os.path.join(CACHE_DIR, "monitor_popup.pid")
THEME_FILE = os.path.join(CACHE_DIR, "sidebar_theme")
LANG_FILE = os.path.join(CACHE_DIR, "dots_lang")
WAYBAR_POS_FILE = os.path.join(CACHE_DIR, "waybar_position")
PROFILE_FILE = os.path.join(CACHE_DIR, "active_profile")

os.makedirs(CACHE_DIR, exist_ok=True)

LOCALES = {
    "ru": {
        "title": "🖥  МОНИТОРЫ И ЭКРАНЫ",
        "laptop_lbl": "💻 Ноутбук:",
        "ext_lbl": "🖥 Внешний:",
        "no_ext": "Не подключён (подключите HDMI / DP)",
        "mode_title": "РЕЖИМ РАБОТЫ 2-Х МОНИТОРОВ",
        "mode_ext_primary": "★ Внешний — главный (вкладки 1–9 там, 1 на ноуте)",
        "mode_ext_primary_tip": "Все рабочие столы 1–9 переключаются на внешнем мониторе, на ноутбуке остаётся 1 закреплённая вкладка (10)",
        "mode_mirror": "📺 Транслировать туда (Дублировать экран)",
        "mode_mirror_tip": "Одинаковое изображение с ноутбука транслируется на внешний монитор",
        "mode_extend": "◫ Расширенный (2 независимых экрана)",
        "mode_extend_tip": "Внешний монитор справа от ноутбука, независимые рабочие столы",
        "mode_ext_only": "🖥 Только внешний",
        "mode_lap_only": "💻 Только ноутбук",
        "ext_scale_title": "РАЗМЕР ИНТЕРФЕЙСА (ВНЕШНИЙ МОНИТОР)",
        "ext_scale_hint": "Авто подбирает масштаб 1:1 как на ноутбуке (для 4K → 2.0x)",
        "lap_scale_title": "МАСШТАБ НОУТБУКА",
        "apply_btn": "✔ Применить настройки",
        "refresh_btn": "↻",
        "close_btn": "✕",
        "auto": "Авто",
    },
    "en": {
        "title": "🖥  DISPLAY & MONITORS",
        "laptop_lbl": "💻 Laptop:",
        "ext_lbl": "🖥 External:",
        "no_ext": "Not connected (plug in HDMI / DP)",
        "mode_title": "DUAL MONITOR MODE",
        "mode_ext_primary": "★ External Primary (workspaces 1–9 there, 1 on laptop)",
        "mode_ext_primary_tip": "Workspaces 1–9 switch on external monitor; laptop keeps 1 pinned workspace (10)",
        "mode_mirror": "📺 Mirror / Cast to External",
        "mode_mirror_tip": "Mirror laptop display onto the external monitor",
        "mode_extend": "◫ Extended (2 independent screens)",
        "mode_extend_tip": "External monitor placed to the right of the laptop",
        "mode_ext_only": "🖥 External Only",
        "mode_lap_only": "💻 Laptop Only",
        "ext_scale_title": "INTERFACE SIZE (EXTERNAL SCALE)",
        "ext_scale_hint": "Auto matches laptop UI size (e.g. 2.0x for 4K)",
        "lap_scale_title": "LAPTOP SCALE",
        "apply_btn": "✔ Apply Display Settings",
        "refresh_btn": "↻",
        "close_btn": "✕",
        "auto": "Auto",
    },
}

CSS_DARK = """
* {
    transition: none;
    font-family: "JetBrainsMono Nerd Font", "SF Pro Display", sans-serif;
}
window {
    background-color: #09090b;
    color: #ffffff;
    border-radius: 14px;
    border: 1px solid #2a2a30;
}
.root-box {
    background-color: #09090b;
    color: #ffffff;
}
.header-lbl {
    color: #ffffff;
    font-size: 12px;
    font-weight: bold;
    letter-spacing: 0.6px;
}
.icon-btn {
    background-color: #16161a;
    color: #aaaaaa;
    border: 1px solid #26262c;
    border-radius: 6px;
    padding: 2px 8px;
    font-size: 11px;
    min-height: 24px;
}
.icon-btn:hover {
    background-color: #26262e;
    color: #ffffff;
}
.info-card {
    background-color: #111115;
    border: 1px solid #202026;
    border-radius: 10px;
    padding: 8px 10px;
}
.info-key {
    color: #888892;
    font-size: 10px;
    font-weight: bold;
}
.info-val {
    color: #f0f0f5;
    font-size: 10px;
}
.info-warn {
    color: #f59e0b;
    font-size: 10px;
}
.sec-lbl {
    color: #777782;
    font-size: 9px;
    font-weight: bold;
    letter-spacing: 0.8px;
    margin-top: 6px;
}
.hint-lbl {
    color: #666672;
    font-size: 9px;
}
.choice-btn {
    background-color: #121216;
    color: #b4b4be;
    border: 1px solid #22222a;
    border-radius: 8px;
    padding: 6px 10px;
    font-size: 11px;
    min-height: 28px;
}
.choice-btn:hover {
    background-color: #1d1d24;
    color: #ffffff;
    border-color: #3a3a46;
}
.choice-btn.active {
    background-color: #ffffff;
    color: #000000;
    border: 1px solid #ffffff;
    font-weight: bold;
}
.scale-btn {
    background-color: #121216;
    color: #b4b4be;
    border: 1px solid #22222a;
    border-radius: 7px;
    padding: 4px 6px;
    font-size: 10px;
    min-height: 26px;
}
.scale-btn:hover {
    background-color: #1d1d24;
    color: #ffffff;
}
.scale-btn.active {
    background-color: #ffffff;
    color: #000000;
    border: 1px solid #ffffff;
    font-weight: bold;
}
.apply-btn {
    background-color: #ffffff;
    color: #000000;
    border: none;
    border-radius: 9px;
    padding: 7px 12px;
    font-size: 11px;
    font-weight: bold;
    min-height: 32px;
    margin-top: 4px;
}
.apply-btn:hover {
    background-color: #dcdce2;
}
"""

CSS_LIGHT = """
* {
    transition: none;
    font-family: "JetBrainsMono Nerd Font", "SF Pro Display", sans-serif;
}
window {
    background-color: #ffffff;
    color: #111111;
    border-radius: 14px;
    border: 1px solid #d2d2da;
}
.root-box {
    background-color: #ffffff;
    color: #111111;
}
.header-lbl {
    color: #111111;
    font-size: 12px;
    font-weight: bold;
    letter-spacing: 0.6px;
}
.icon-btn {
    background-color: #f0f0f5;
    color: #444444;
    border: 1px solid #dcdce4;
    border-radius: 6px;
    padding: 2px 8px;
    font-size: 11px;
    min-height: 24px;
}
.icon-btn:hover {
    background-color: #e2e2ea;
    color: #000000;
}
.info-card {
    background-color: #f6f6fa;
    border: 1px solid #e2e2ea;
    border-radius: 10px;
    padding: 8px 10px;
}
.info-key {
    color: #666672;
    font-size: 10px;
    font-weight: bold;
}
.info-val {
    color: #111118;
    font-size: 10px;
}
.info-warn {
    color: #b45309;
    font-size: 10px;
}
.sec-lbl {
    color: #777782;
    font-size: 9px;
    font-weight: bold;
    letter-spacing: 0.8px;
    margin-top: 6px;
}
.hint-lbl {
    color: #666672;
    font-size: 9px;
}
.choice-btn {
    background-color: #f3f3f8;
    color: #33333c;
    border: 1px solid #dcdce6;
    border-radius: 8px;
    padding: 6px 10px;
    font-size: 11px;
    min-height: 28px;
}
.choice-btn:hover {
    background-color: #e6e6ee;
    color: #000000;
}
.choice-btn.active {
    background-color: #111111;
    color: #ffffff;
    border: 1px solid #111111;
    font-weight: bold;
}
.scale-btn {
    background-color: #f3f3f8;
    color: #33333c;
    border: 1px solid #dcdce6;
    border-radius: 7px;
    padding: 4px 6px;
    font-size: 10px;
    min-height: 26px;
}
.scale-btn:hover {
    background-color: #e6e6ee;
    color: #000000;
}
.scale-btn.active {
    background-color: #111111;
    color: #ffffff;
    border: 1px solid #111111;
    font-weight: bold;
}
.apply-btn {
    background-color: #111111;
    color: #ffffff;
    border: none;
    border-radius: 9px;
    padding: 7px 12px;
    font-size: 11px;
    font-weight: bold;
    min-height: 32px;
    margin-top: 4px;
}
.apply-btn:hover {
    background-color: #333338;
}
"""


def get_lang():
    try:
        if os.path.isfile(LANG_FILE):
            l = open(LANG_FILE).read().strip()
            if l in LOCALES:
                return l
    except Exception:
        pass
    return "ru"


def is_light():
    try:
        if os.path.isfile(THEME_FILE):
            th = open(THEME_FILE).read().strip()
            return th.startswith("white") or th == "macos_light"
    except Exception:
        pass
    return False


def get_waybar_pos():
    try:
        if os.path.isfile(WAYBAR_POS_FILE):
            v = open(WAYBAR_POS_FILE).read().strip()
            if v in ("top", "bottom"):
                return v
    except Exception:
        pass
    return "top"


def get_profile():
    try:
        if os.path.isfile(PROFILE_FILE):
            return open(PROFILE_FILE).read().strip()
    except Exception:
        pass
    return "main"


def get_monitor_ctl():
    candidates = [
        os.path.join(SCRIPTS_DIR, "monitor_ctl.sh"),
        os.path.join(HOME, "hyprland_dots", "hypr", "scripts", "monitor_ctl.sh"),
    ]
    for c in candidates:
        if os.path.isfile(c):
            return c
    return candidates[0]


def fetch_status():
    ctl = get_monitor_ctl()
    try:
        out = subprocess.check_output(["bash", ctl, "status"], stderr=subprocess.DEVNULL, timeout=3).decode().strip()
        return json.loads(out)
    except Exception:
        return {"laptop": None, "external": None, "recommended_ext_scale": "2", "state": {}}


class MonitorPopup:
    def __init__(self):
        self.lang = get_lang()
        self.t = LOCALES[self.lang]
        self.status = fetch_status()
        st = self.status.get("state", {})
        self.sel_mode = st.get("mode", "external_primary")
        self.sel_ext_scale = str(st.get("ext_scale", "auto"))
        self.sel_lap_scale = str(st.get("laptop_scale", "1"))

        self.mode_btns = {}
        self.ext_scale_btns = {}
        self.lap_scale_btns = {}

        self.window = Gtk.Window(type=Gtk.WindowType.TOPLEVEL)
        self.window.set_title("monitor-popup")
        self.window.set_size_request(380, -1)
        self.window.set_app_paintable(True)
        self.window.connect("draw", self._on_draw)
        self.window.connect("destroy", self._quit)
        self.window.connect("key-press-event", self._on_key)

        GtkLayerShell.init_for_window(self.window)
        GtkLayerShell.set_layer(self.window, GtkLayerShell.Layer.OVERLAY)
        GtkLayerShell.set_namespace(self.window, "monitor-popup")
        GtkLayerShell.set_keyboard_mode(self.window, GtkLayerShell.KeyboardMode.ON_DEMAND)

        # Выдвигается прямо из часов: сверху по центру (или справа в macOS)
        pos = get_waybar_pos()
        prof = get_profile()
        if pos == "bottom":
            GtkLayerShell.set_anchor(self.window, GtkLayerShell.Edge.BOTTOM, True)
            GtkLayerShell.set_margin(self.window, GtkLayerShell.Edge.BOTTOM, 48)
        else:
            GtkLayerShell.set_anchor(self.window, GtkLayerShell.Edge.TOP, True)
            GtkLayerShell.set_margin(self.window, GtkLayerShell.Edge.TOP, 46)

        if prof == "macos":
            GtkLayerShell.set_anchor(self.window, GtkLayerShell.Edge.RIGHT, True)
            GtkLayerShell.set_margin(self.window, GtkLayerShell.Edge.RIGHT, 14)

        css_prov = Gtk.CssProvider()
        css_prov.load_from_data((CSS_LIGHT if is_light() else CSS_DARK).encode())
        Gtk.StyleContext.add_provider_for_screen(
            Gdk.Screen.get_default(), css_prov, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION
        )

        self._build_ui()
        self.window.show_all()

    def _on_draw(self, widget, cr):
        if is_light():
            cr.set_source_rgb(1.0, 1.0, 1.0)
        else:
            cr.set_source_rgb(0.035, 0.035, 0.043)
        cr.paint()
        return False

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

    def _build_ui(self):
        t = self.t
        root = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        root.get_style_context().add_class("root-box")
        root.set_border_width(12)

        # Заголовок
        top = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        hdr = Gtk.Label(label=t["title"], xalign=0)
        hdr.get_style_context().add_class("header-lbl")
        top.pack_start(hdr, True, True, 0)

        btn_ref = Gtk.Button(label=t["refresh_btn"])
        btn_ref.get_style_context().add_class("icon-btn")
        btn_ref.connect("clicked", self._on_refresh)
        top.pack_start(btn_ref, False, False, 0)

        btn_close = Gtk.Button(label=t["close_btn"])
        btn_close.get_style_context().add_class("icon-btn")
        btn_close.connect("clicked", self._quit)
        top.pack_start(btn_close, False, False, 0)
        root.pack_start(top, False, False, 0)

        # Карточка обнаруженных мониторов
        card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        card.get_style_context().add_class("info-card")

        lap = self.status.get("laptop")
        ext = self.status.get("external")

        lap_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        k1 = Gtk.Label(label=t["laptop_lbl"], xalign=0)
        k1.get_style_context().add_class("info-key")
        lap_txt = f"{lap['name']}  ({lap['width']}×{lap['height']} @ {lap['scale']}x)" if lap else "—"
        self.lap_info_lbl = Gtk.Label(label=lap_txt, xalign=0)
        self.lap_info_lbl.get_style_context().add_class("info-val")
        lap_row.pack_start(k1, False, False, 0)
        lap_row.pack_start(self.lap_info_lbl, True, True, 0)
        card.pack_start(lap_row, False, False, 0)

        ext_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        k2 = Gtk.Label(label=t["ext_lbl"], xalign=0)
        k2.get_style_context().add_class("info-key")
        if ext:
            model = ext.get("model") or ""
            ext_txt = f"{ext['name']} {model} ({ext['width']}×{ext['height']} @ {ext['scale']}x)"
            self.ext_info_lbl = Gtk.Label(label=ext_txt, xalign=0)
            self.ext_info_lbl.get_style_context().add_class("info-val")
        else:
            self.ext_info_lbl = Gtk.Label(label=t["no_ext"], xalign=0)
            self.ext_info_lbl.get_style_context().add_class("info-warn")
        ext_row.pack_start(k2, False, False, 0)
        ext_row.pack_start(self.ext_info_lbl, True, True, 0)
        card.pack_start(ext_row, False, False, 0)

        root.pack_start(card, False, False, 0)

        # Режимы работы
        m_lbl = Gtk.Label(label=t["mode_title"], xalign=0)
        m_lbl.get_style_context().add_class("sec-lbl")
        root.pack_start(m_lbl, False, False, 0)

        main_modes = [
            ("external_primary", t["mode_ext_primary"], t["mode_ext_primary_tip"]),
            ("mirror", t["mode_mirror"], t["mode_mirror_tip"]),
            ("extend", t["mode_extend"], t["mode_extend_tip"]),
        ]
        for key, label, tip in main_modes:
            btn = Gtk.Button(label=label)
            btn.set_property("xalign", 0.03)
            btn.set_tooltip_text(tip)
            btn.get_style_context().add_class("choice-btn")
            if key == self.sel_mode:
                btn.get_style_context().add_class("active")
            btn.connect("clicked", self._on_select_mode, key)
            self.mode_btns[key] = btn
            root.pack_start(btn, False, False, 0)

        single_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        single_row.set_homogeneous(True)
        for key, label in [("external_only", t["mode_ext_only"]), ("laptop_only", t["mode_lap_only"])]:
            btn = Gtk.Button(label=label)
            btn.get_style_context().add_class("choice-btn")
            if key == self.sel_mode:
                btn.get_style_context().add_class("active")
            btn.connect("clicked", self._on_select_mode, key)
            self.mode_btns[key] = btn
            single_row.pack_start(btn, True, True, 0)
        root.pack_start(single_row, False, False, 0)

        # Масштаб внешнего монитора
        es_lbl = Gtk.Label(label=t["ext_scale_title"], xalign=0)
        es_lbl.get_style_context().add_class("sec-lbl")
        root.pack_start(es_lbl, False, False, 0)

        rec = self.status.get("recommended_ext_scale", "2")
        es_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=4)
        es_row.set_homogeneous(True)
        for val, lbl in [
            ("auto", f"{t['auto']} ({rec}x)"),
            ("1", "1.0x"),
            ("1.25", "1.25x"),
            ("1.5", "1.5x"),
            ("1.75", "1.75x"),
            ("2", "2.0x"),
        ]:
            btn = Gtk.Button(label=lbl)
            btn.get_style_context().add_class("scale-btn")
            if val == self.sel_ext_scale:
                btn.get_style_context().add_class("active")
            btn.connect("clicked", self._on_select_ext_scale, val)
            self.ext_scale_btns[val] = btn
            es_row.pack_start(btn, True, True, 0)
        root.pack_start(es_row, False, False, 0)

        hint = Gtk.Label(label=t["ext_scale_hint"], xalign=0)
        hint.get_style_context().add_class("hint-lbl")
        root.pack_start(hint, False, False, 0)

        # Масштаб ноутбука
        ls_lbl = Gtk.Label(label=t["lap_scale_title"], xalign=0)
        ls_lbl.get_style_context().add_class("sec-lbl")
        root.pack_start(ls_lbl, False, False, 0)

        ls_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=4)
        ls_row.set_homogeneous(True)
        for val, lbl in [("1", "1.0x"), ("1.25", "1.25x"), ("1.5", "1.5x")]:
            btn = Gtk.Button(label=lbl)
            btn.get_style_context().add_class("scale-btn")
            if val == self.sel_lap_scale:
                btn.get_style_context().add_class("active")
            btn.connect("clicked", self._on_select_lap_scale, val)
            self.lap_scale_btns[val] = btn
            ls_row.pack_start(btn, True, True, 0)
        root.pack_start(ls_row, False, False, 0)

        # Кнопка применить
        apply_btn = Gtk.Button(label=t["apply_btn"])
        apply_btn.get_style_context().add_class("apply-btn")
        apply_btn.connect("clicked", self._on_apply)
        root.pack_start(apply_btn, False, False, 0)

        self.window.add(root)

    def _on_select_mode(self, btn, key):
        self.sel_mode = key
        for b in self.mode_btns.values():
            b.get_style_context().remove_class("active")
        btn.get_style_context().add_class("active")

    def _on_select_ext_scale(self, btn, val):
        self.sel_ext_scale = val
        for b in self.ext_scale_btns.values():
            b.get_style_context().remove_class("active")
        btn.get_style_context().add_class("active")

    def _on_select_lap_scale(self, btn, val):
        self.sel_lap_scale = val
        for b in self.lap_scale_btns.values():
            b.get_style_context().remove_class("active")
        btn.get_style_context().add_class("active")

    def _on_refresh(self, _):
        self.status = fetch_status()
        lap = self.status.get("laptop")
        ext = self.status.get("external")
        if lap:
            self.lap_info_lbl.set_text(f"{lap['name']}  ({lap['width']}×{lap['height']} @ {lap['scale']}x)")
        if ext:
            model = ext.get("model") or ""
            self.ext_info_lbl.set_text(f"{ext['name']} {model} ({ext['width']}×{ext['height']} @ {ext['scale']}x)")
            self.ext_info_lbl.get_style_context().remove_class("info-warn")
            self.ext_info_lbl.get_style_context().add_class("info-val")
        else:
            self.ext_info_lbl.set_text(self.t["no_ext"])

    def _on_apply(self, _):
        ctl = get_monitor_ctl()
        subprocess.Popen(
            ["bash", ctl, "apply", self.sel_mode, self.sel_ext_scale, self.sel_lap_scale],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            start_new_session=True,
        )
        GLib.timeout_add(300, self._quit)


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

    MonitorPopup()
    Gtk.main()


if __name__ == "__main__":
    main()
