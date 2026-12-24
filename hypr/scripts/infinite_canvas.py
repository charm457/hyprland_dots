#!/usr/bin/env python3
"""
infinite_canvas.py — Режим «∞ Бесконечный экран» для Hyprland 0.57+ (Lua IPC)
Возможности:
- При входе в режим все открытые окна автоматически отдаляются (обзор холста ~72%)
- Новые окна открываются по центру того места, куда смотрит пользователь
- Зажать ЛКМ на обоях и тянуть -> плавное панорамирование всего бесконечного экрана
- Колёсико мыши на обоях, сжатие/разведение 2 пальцами на тачпаде,
  а также Win + Влево/Вправо -> отдаление и приближение
- Полупрозрачная «закладка» слева от КАЖДОГО видимого окна:
  * В покое почти прозрачная (0.20), при наведении становится яркой (0.96)
  * За ручку (⋮⋮) можно передвигать окно
  * Кнопки + / − и колёсико мыши на закладке увеличивают / уменьшают окно
  * Кнопка ✕ закрывает окно
- Мини-карта (HUD) по умолчанию СКРЫТА; включается/выключается в Центре Управления
"""
import json
import os
import signal
import socket
import subprocess
import sys
import threading
import time

import cairo
import gi

gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
gi.require_version("GtkLayerShell", "0.1")
from gi.repository import Gtk, Gdk, GLib, GtkLayerShell

HOME = os.path.expanduser("~")
CACHE_DIR = os.environ.get("XDG_CACHE_HOME", os.path.join(HOME, ".cache"))
PID_FILE = os.path.join(CACHE_DIR, "infinite_canvas.pid")
CFG_FILE = os.path.join(CACHE_DIR, "infinite_canvas.json")
CMD_FILE = os.path.join(CACHE_DIR, "infinite_canvas.cmd")
os.makedirs(CACHE_DIR, exist_ok=True)


def hypr_eval(lua_code):
    if not lua_code:
        return
    try:
        subprocess.run(
            ["hyprctl", "eval", lua_code],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            timeout=1.5,
        )
    except Exception:
        pass


def hypr_json(*args):
    try:
        out = subprocess.check_output(["hyprctl", *args, "-j"], stderr=subprocess.DEVNULL, timeout=1.5).decode()
        return json.loads(out)
    except Exception:
        return None


def load_cfg():
    cfg = {"show_minimap": False}
    if os.path.isfile(CFG_FILE):
        try:
            cfg.update(json.load(open(CFG_FILE)))
        except Exception:
            pass
    return cfg


TAB_CSS = """
window {
    background-color: transparent;
}
.tab-pill {
    background-color: rgba(16, 16, 22, 0.92);
    border: 1px solid rgba(255, 255, 255, 0.28);
    border-right: none;
    border-radius: 10px 0px 0px 10px;
    padding: 3px 2px;
}
.tab-drag {
    color: rgba(255, 255, 255, 0.9);
    font-size: 11px;
    font-weight: bold;
    padding: 2px 0px;
}
.tab-btn {
    background-color: transparent;
    color: rgba(255, 255, 255, 0.92);
    border: none;
    border-radius: 5px;
    padding: 0px;
    min-width: 20px;
    min-height: 20px;
    font-size: 11px;
    font-weight: bold;
}
.tab-btn:hover {
    background-color: rgba(255, 255, 255, 0.24);
    color: #ffffff;
}
.tab-close:hover {
    background-color: rgba(255, 69, 58, 0.88);
    color: #ffffff;
}
.hud-box {
    background-color: rgba(12, 12, 18, 0.88);
    border: 1px solid rgba(255, 255, 255, 0.18);
    border-radius: 12px;
    padding: 6px 8px;
}
.hud-btn {
    background-color: rgba(255, 255, 255, 0.08);
    color: #ffffff;
    border: 1px solid rgba(255, 255, 255, 0.14);
    border-radius: 6px;
    padding: 2px 7px;
    font-size: 10px;
    font-weight: bold;
    min-height: 20px;
}
.hud-btn:hover {
    background-color: rgba(255, 255, 255, 0.22);
}
.hud-lbl {
    color: rgba(255, 255, 255, 0.82);
    font-size: 10px;
    font-weight: bold;
}
"""


class WindowTab:
    """Полупрозрачная закладка слева от каждого видимого окна."""

    WIDTH = 26
    HEIGHT = 114

    def __init__(self, addr, controller):
        self.addr = addr
        self.ctrl = controller
        self.dragging = False
        self.drag_start_root = (0.0, 0.0)
        self.win_start_pos = (0, 0)
        self.last_pos = (-9999, -9999)

        self.win = Gtk.Window(type=Gtk.WindowType.TOPLEVEL)
        self.win.set_title(f"canvas-tab-{addr}")
        self.win.set_decorated(False)
        self.win.set_size_request(self.WIDTH, self.HEIGHT)
        self.win.set_opacity(0.22)

        screen = self.win.get_screen()
        vis = screen.get_rgba_visual()
        if vis and screen.is_composited():
            self.win.set_visual(vis)
        self.win.set_app_paintable(True)
        self.win.connect("draw", self._on_draw_clear)

        GtkLayerShell.init_for_window(self.win)
        GtkLayerShell.set_layer(self.win, GtkLayerShell.Layer.TOP)
        GtkLayerShell.set_namespace(self.win, "canvas-tab")
        GtkLayerShell.set_exclusive_zone(self.win, 0)
        GtkLayerShell.set_keyboard_mode(self.win, GtkLayerShell.KeyboardMode.NONE)
        GtkLayerShell.set_anchor(self.win, GtkLayerShell.Edge.TOP, True)
        GtkLayerShell.set_anchor(self.win, GtkLayerShell.Edge.LEFT, True)

        self.win.add_events(
            Gdk.EventMask.ENTER_NOTIFY_MASK
            | Gdk.EventMask.LEAVE_NOTIFY_MASK
            | Gdk.EventMask.SCROLL_MASK
        )
        self.win.connect("enter-notify-event", self._on_enter)
        self.win.connect("leave-notify-event", self._on_leave)
        self.win.connect("scroll-event", self._on_scroll)

        pill = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        pill.get_style_context().add_class("tab-pill")

        drag_ev = Gtk.EventBox()
        drag_ev.add_events(
            Gdk.EventMask.BUTTON_PRESS_MASK
            | Gdk.EventMask.BUTTON_RELEASE_MASK
            | Gdk.EventMask.POINTER_MOTION_MASK
        )
        drag_lbl = Gtk.Label(label="⋮⋮")
        drag_lbl.get_style_context().add_class("tab-drag")
        drag_ev.add(drag_lbl)
        drag_ev.set_tooltip_text("Зажать ЛКМ и передвигать окно")
        drag_ev.connect("button-press-event", self._on_drag_start)
        drag_ev.connect("motion-notify-event", self._on_drag_move)
        drag_ev.connect("button-release-event", self._on_drag_end)
        pill.pack_start(drag_ev, True, True, 0)

        b_plus = Gtk.Button(label="+")
        b_plus.get_style_context().add_class("tab-btn")
        b_plus.set_tooltip_text("Увеличить окно")
        b_plus.connect("clicked", lambda _: self.ctrl.resize_window_by(self.addr, 1.12))
        pill.pack_start(b_plus, False, False, 0)

        b_minus = Gtk.Button(label="−")
        b_minus.get_style_context().add_class("tab-btn")
        b_minus.set_tooltip_text("Уменьшить окно")
        b_minus.connect("clicked", lambda _: self.ctrl.resize_window_by(self.addr, 0.89))
        pill.pack_start(b_minus, False, False, 0)

        b_close = Gtk.Button(label="✕")
        b_close.get_style_context().add_class("tab-btn")
        b_close.get_style_context().add_class("tab-close")
        b_close.set_tooltip_text("Закрыть окно")
        b_close.connect("clicked", lambda _: hypr_eval(f'hl.dispatch(hl.dsp.window.close({{ window = "address:{self.addr}" }}))'))
        pill.pack_start(b_close, False, False, 0)

        self.win.add(pill)
        self.win.show_all()

    def _on_draw_clear(self, _, cr):
        cr.set_operator(cairo.OPERATOR_SOURCE)
        cr.set_source_rgba(0, 0, 0, 0)
        cr.paint()
        cr.set_operator(cairo.OPERATOR_OVER)
        return False

    def _on_enter(self, *_):
        self.win.set_opacity(0.96)
        return False

    def _on_leave(self, _, ev):
        if not self.dragging and ev.detail != Gdk.NotifyType.INFERIOR:
            self.win.set_opacity(0.22)
        return False

    def _on_scroll(self, _, ev):
        if ev.direction == Gdk.ScrollDirection.UP:
            self.ctrl.resize_window_by(self.addr, 1.08)
        elif ev.direction == Gdk.ScrollDirection.DOWN:
            self.ctrl.resize_window_by(self.addr, 0.92)
        return True

    def _on_drag_start(self, _, ev):
        if ev.button != 1:
            return False
        self.dragging = True
        self.win.set_opacity(0.98)
        self.drag_start_root = (ev.x_root, ev.y_root)
        rect = self.ctrl.get_client_rect(self.addr)
        if rect:
            self.win_start_pos = (rect[0], rect[1])
        hypr_eval(f'hl.dispatch(hl.dsp.focus({{ window = "address:{self.addr}" }}))')
        return True

    def _on_drag_move(self, _, ev):
        if not self.dragging:
            return False
        dx = int(ev.x_root - self.drag_start_root[0])
        dy = int(ev.y_root - self.drag_start_root[1])
        nx = self.win_start_pos[0] + dx
        ny = self.win_start_pos[1] + dy
        self.ctrl.move_window_exact(self.addr, nx, ny)
        self.update_position(nx, ny)
        return True

    def _on_drag_end(self, *_):
        self.dragging = False
        self.ctrl.sync_world_from_clients()
        return True

    def update_position(self, wx, wy):
        mx = max(0, int(wx) - self.WIDTH)
        my = max(4, int(wy) + 12)
        if (mx, my) != self.last_pos:
            self.last_pos = (mx, my)
            GtkLayerShell.set_margin(self.win, GtkLayerShell.Edge.LEFT, mx)
            GtkLayerShell.set_margin(self.win, GtkLayerShell.Edge.TOP, my)

    def destroy(self):
        try:
            self.win.destroy()
        except Exception:
            pass


class InfiniteCanvas:
    def __init__(self):
        self.cam_x = 0.0
        self.cam_y = 0.0
        self.zoom = 1.0
        self.world = {}  # addr -> {"wx": float, "wy": float, "bw": int, "bh": int, "ws": int}
        self.tabs = {}   # addr -> WindowTab
        self.panning = False
        self.pan_start = (0.0, 0.0)
        self.cam_start = (0.0, 0.0)
        self.last_apply_ts = 0.0
        self.pinch_base_zoom = 1.0
        self.mon_w = 1920
        self.mon_h = 1080
        self.mon_name = "eDP-1"
        self.mon_pos = "0x0"
        self.base_scale = 1.0
        self.active_ws = 1
        self._running = True
        self.cfg = load_cfg()

        css_prov = Gtk.CssProvider()
        css_prov.load_from_data(TAB_CSS.encode())
        Gtk.StyleContext.add_provider_for_screen(
            Gdk.Screen.get_default(), css_prov, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION
        )

        self._capture_base_monitor()
        self._build_canvas_layer()
        self._build_hud()
        self.sync_world_from_clients()

        # При входе в Бесконечный экран переводим окна в floating без изменения их размера и без смены monitor scale
        GLib.timeout_add(150, self._initial_setup)

        threading.Thread(target=self._listen_hypr_socket, daemon=True).start()
        GLib.timeout_add(250, self._periodic_sync)

    def _capture_base_monitor(self):
        mons = hypr_json("monitors") or []
        for m in mons:
            if m.get("focused"):
                sc = float(m.get("scale", 1.0) or 1.0)
                self.mon_w = int(m.get("width", 1920) / sc)
                self.mon_h = int(m.get("height", 1080) / sc)
                self.active_ws = int(m.get("activeWorkspace", {}).get("id", 1))
                return

    def _initial_setup(self):
        clients = hypr_json("clients") or []
        cmds = []
        for c in clients:
            if c.get("mapped") and not c.get("hidden") and not c.get("floating"):
                a = c.get("address")
                if a:
                    cmds.append(f'hl.dispatch(hl.dsp.window.float({{ window = "address:{a}", float = true }}))')
        if cmds:
            hypr_eval("; ".join(cmds))
        self.sync_world_from_clients()
        self._refresh_tabs()
        return False

    def _update_monitor_metrics(self):
        mons = hypr_json("monitors") or []
        for m in mons:
            if m.get("focused"):
                sc = float(m.get("scale", 1.0) or 1.0)
                self.mon_w = int(m.get("width", 1920) / sc)
                self.mon_h = int(m.get("height", 1080) / sc)
                self.active_ws = int(m.get("activeWorkspace", {}).get("id", 1))
                return

    def _build_canvas_layer(self):
        self.canvas_win = Gtk.Window(type=Gtk.WindowType.TOPLEVEL)
        self.canvas_win.set_title("infinite-canvas-bg")
        self.canvas_win.set_decorated(False)

        screen = self.canvas_win.get_screen()
        vis = screen.get_rgba_visual()
        if vis and screen.is_composited():
            self.canvas_win.set_visual(vis)
        self.canvas_win.set_app_paintable(True)
        self.canvas_win.connect("draw", self._on_canvas_draw)

        GtkLayerShell.init_for_window(self.canvas_win)
        GtkLayerShell.set_layer(self.canvas_win, GtkLayerShell.Layer.BOTTOM)
        GtkLayerShell.set_namespace(self.canvas_win, "infinite-canvas")
        GtkLayerShell.set_exclusive_zone(self.canvas_win, 0)
        GtkLayerShell.set_keyboard_mode(self.canvas_win, GtkLayerShell.KeyboardMode.NONE)
        for edge in (GtkLayerShell.Edge.TOP, GtkLayerShell.Edge.BOTTOM, GtkLayerShell.Edge.LEFT, GtkLayerShell.Edge.RIGHT):
            GtkLayerShell.set_anchor(self.canvas_win, edge, True)
            GtkLayerShell.set_margin(self.canvas_win, edge, 0)

        self.canvas_win.add_events(
            Gdk.EventMask.BUTTON_PRESS_MASK
            | Gdk.EventMask.BUTTON_RELEASE_MASK
            | Gdk.EventMask.POINTER_MOTION_MASK
            | Gdk.EventMask.SCROLL_MASK
        )
        self.canvas_win.connect("button-press-event", self._on_pan_start)
        self.canvas_win.connect("motion-notify-event", self._on_pan_move)
        self.canvas_win.connect("button-release-event", self._on_pan_end)
        self.canvas_win.connect("scroll-event", self._on_canvas_scroll)

        self.canvas_win.show_all()

    def _on_canvas_draw(self, _, cr):
        cr.set_operator(cairo.OPERATOR_SOURCE)
        cr.set_source_rgba(0, 0, 0, 0.004)
        cr.paint()
        cr.set_operator(cairo.OPERATOR_OVER)
        return False

    def _build_hud(self):
        """Мини-карта (HUD): скрыта по умолчанию, включается в настройках Центра Управления."""
        self.hud_win = Gtk.Window(type=Gtk.WindowType.TOPLEVEL)
        self.hud_win.set_title("infinite-canvas-hud")
        self.hud_win.set_decorated(False)
        self.hud_win.set_opacity(0.55)

        screen = self.hud_win.get_screen()
        vis = screen.get_rgba_visual()
        if vis and screen.is_composited():
            self.hud_win.set_visual(vis)
        self.hud_win.set_app_paintable(True)
        self.hud_win.connect("draw", self._on_hud_clear)

        GtkLayerShell.init_for_window(self.hud_win)
        GtkLayerShell.set_layer(self.hud_win, GtkLayerShell.Layer.TOP)
        GtkLayerShell.set_namespace(self.hud_win, "infinite-hud")
        GtkLayerShell.set_exclusive_zone(self.hud_win, 0)
        GtkLayerShell.set_keyboard_mode(self.hud_win, GtkLayerShell.KeyboardMode.NONE)
        GtkLayerShell.set_anchor(self.hud_win, GtkLayerShell.Edge.BOTTOM, True)
        GtkLayerShell.set_anchor(self.hud_win, GtkLayerShell.Edge.RIGHT, True)
        GtkLayerShell.set_margin(self.hud_win, GtkLayerShell.Edge.BOTTOM, 14)
        GtkLayerShell.set_margin(self.hud_win, GtkLayerShell.Edge.RIGHT, 14)

        self.hud_win.add_events(Gdk.EventMask.ENTER_NOTIFY_MASK | Gdk.EventMask.LEAVE_NOTIFY_MASK)
        self.hud_win.connect("enter-notify-event", lambda *_: (self.hud_win.set_opacity(0.96), False)[1])
        self.hud_win.connect("leave-notify-event", lambda _, e: (self.hud_win.set_opacity(0.55) if e.detail != Gdk.NotifyType.INFERIOR else None, False)[1])

        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=5)
        box.get_style_context().add_class("hud-box")

        self.minimap = Gtk.DrawingArea()
        self.minimap.set_size_request(156, 86)
        self.minimap.connect("draw", self._draw_minimap)
        self.minimap.add_events(Gdk.EventMask.BUTTON_PRESS_MASK)
        self.minimap.connect("button-press-event", self._on_minimap_click)
        box.pack_start(self.minimap, False, False, 0)

        ctrl = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=4)
        self.zoom_lbl = Gtk.Label(label="∞ 100%")
        self.zoom_lbl.get_style_context().add_class("hud-lbl")
        ctrl.pack_start(self.zoom_lbl, True, True, 0)

        for lbl, fn in [
            ("−", lambda _: self.set_zoom(self.zoom - 0.12)),
            ("+", lambda _: self.set_zoom(self.zoom + 0.12)),
            ("⌂", lambda _: self.reset_view()),
        ]:
            b = Gtk.Button(label=lbl)
            b.get_style_context().add_class("hud-btn")
            b.connect("clicked", fn)
            ctrl.pack_start(b, False, False, 0)
        box.pack_start(ctrl, False, False, 0)

        self.hud_win.add(box)
        self._apply_hud_visibility()

    def _apply_hud_visibility(self):
        if self.cfg.get("show_minimap", False):
            self.hud_win.show_all()
        else:
            self.hud_win.hide()

    def _on_hud_clear(self, _, cr):
        cr.set_operator(cairo.OPERATOR_SOURCE)
        cr.set_source_rgba(0, 0, 0, 0)
        cr.paint()
        cr.set_operator(cairo.OPERATOR_OVER)
        return False

    def _draw_minimap(self, widget, cr):
        w = widget.get_allocated_width()
        h = widget.get_allocated_height()
        cr.set_source_rgba(0.05, 0.05, 0.08, 0.9)
        cr.rectangle(0, 0, w, h)
        cr.fill()

        scale = 0.022
        cx, cy = w / 2.0, h / 2.0
        for st in list(self.world.values()):
            if st.get("ws") != self.active_ws:
                continue
            rx = cx + (st["wx"] - self.cam_x) * scale
            ry = cy + (st["wy"] - self.cam_y) * scale
            rw = max(4, st["bw"] * scale)
            rh = max(3, st["bh"] * scale)
            cr.set_source_rgba(1.0, 1.0, 1.0, 0.55)
            cr.rectangle(rx, ry, rw, rh)
            cr.fill()

        vw = (self.mon_w / min(1.0, self.zoom)) * scale
        vh = (self.mon_h / min(1.0, self.zoom)) * scale
        cr.set_source_rgba(0.2, 0.85, 1.0, 0.9)
        cr.set_line_width(1.2)
        cr.rectangle(cx - vw / 2.0, cy - vh / 2.0, vw, vh)
        cr.stroke()
        return False

    def _on_minimap_click(self, widget, ev):
        w = widget.get_allocated_width()
        h = widget.get_allocated_height()
        scale = 0.022
        self.cam_x += (ev.x - w / 2.0) / scale
        self.cam_y += (ev.y - h / 2.0) / scale
        self._apply_world_transform()
        return True

    # ─── Внешние команды через SIGUSR1 (Win+Left/Right зум, toggle minimap) ──
    def handle_external_cmd(self):
        GLib.idle_add(self._process_cmd_file)
        return True

    def _process_cmd_file(self):
        if os.path.isfile(CMD_FILE):
            try:
                cmd = open(CMD_FILE).read().strip()
                os.remove(CMD_FILE)
            except Exception:
                cmd = ""
            if cmd == "zoom_out":
                self.set_zoom(self.zoom - 0.12)
            elif cmd == "zoom_in":
                self.set_zoom(self.zoom + 0.12)
            elif cmd == "reset":
                self.reset_view()
            elif cmd == "reload_cfg":
                self.cfg = load_cfg()
                self._apply_hud_visibility()
        return False

    # ─── Панорамирование ЛКМ по обоям ────────────────────────────────────────
    def _on_pan_start(self, _, ev):
        if ev.button != 1:
            return False
        self.sync_world_from_clients()
        self.panning = True
        self.pan_start = (ev.x_root, ev.y_root)
        self.cam_start = (self.cam_x, self.cam_y)
        return True

    def _on_pan_move(self, _, ev):
        if not self.panning:
            return False
        now = time.monotonic()
        if now - self.last_apply_ts < 0.016:
            return True
        self.last_apply_ts = now

        dx = (ev.x_root - self.pan_start[0]) / min(1.0, self.zoom)
        dy = (ev.y_root - self.pan_start[1]) / min(1.0, self.zoom)
        self.cam_x = self.cam_start[0] - dx
        self.cam_y = self.cam_start[1] - dy
        self._apply_world_transform()
        return True

    def _on_pan_end(self, *_):
        self.panning = False
        self._refresh_tabs()
        return True

    # ─── Зум колёсиком мыши на обоях ─────────────────────────────────────────
    def _on_canvas_scroll(self, _, ev):
        delta = 0.0
        if ev.direction == Gdk.ScrollDirection.UP:
            delta = 0.12
        elif ev.direction == Gdk.ScrollDirection.DOWN:
            delta = -0.12
        if delta != 0.0:
            self.set_zoom(self.zoom + delta)
        return True

    def set_zoom(self, new_zoom):
        # Чистый нативный GPU-зум Hyprland (1.0 .. 3.0) без трогания monitor scale и без ресайза окон
        new_zoom = max(1.0, min(3.0, round(new_zoom, 2)))
        self.zoom = new_zoom
        self.zoom_lbl.set_text(f"∞ {int(self.zoom * 100)}%")
        hypr_eval(f"hl.config({{ cursor = {{ zoom_factor = {self.zoom:.2f} }} }})")

    def reset_view(self):
        self.cam_x = 0.0
        self.cam_y = 0.0
        self.set_zoom(1.0)
        self._apply_world_transform()

    # ─── Мировые координаты и Lua batch-трансформация ────────────────────────
    def sync_world_from_clients(self):
        clients = hypr_json("clients") or []
        cz = min(1.0, self.zoom)
        cx, cy = self.mon_w / 2.0, self.mon_h / 2.0
        alive = set()
        for c in clients:
            if not c.get("mapped") or c.get("hidden"):
                continue
            addr = c.get("address")
            if not addr:
                continue
            alive.add(addr)
            x, y = c.get("at", [0, 0])
            w, h = c.get("size", [800, 600])
            ws = int(c.get("workspace", {}).get("id", 1))
            wx = self.cam_x + (x - cx) / cz
            wy = self.cam_y + (y - cy) / cz
            bw = int(round(w / cz))
            bh = int(round(h / cz))
            self.world[addr] = {"wx": wx, "wy": wy, "bw": bw, "bh": bh, "ws": ws}
        for old in list(self.world.keys()):
            if old not in alive:
                self.world.pop(old, None)
        if self.cfg.get("show_minimap"):
            self.minimap.queue_draw()

    def _apply_world_transform(self):
        # Панорамируем только позиции окон (move), их размер НЕ меняется!
        cx, cy = self.mon_w / 2.0, self.mon_h / 2.0
        lua_cmds = []
        for addr, st in list(self.world.items()):
            if st.get("ws") != self.active_ws:
                continue
            sx = int(round(cx + (st["wx"] - self.cam_x)))
            sy = int(round(cy + (st["wy"] - self.cam_y)))
            lua_cmds.append(f'hl.dispatch(hl.dsp.window.move({{ x = {sx}, y = {sy}, window = "address:{addr}" }}))')
            if addr in self.tabs:
                self.tabs[addr].update_position(sx, sy)
        if lua_cmds:
            hypr_eval("; ".join(lua_cmds))
        if self.cfg.get("show_minimap"):
            self.minimap.queue_draw()

    def get_client_rect(self, addr):
        clients = hypr_json("clients") or []
        for c in clients:
            if c.get("address") == addr:
                at = c.get("at", [0, 0])
                sz = c.get("size", [800, 600])
                return at[0], at[1], sz[0], sz[1]
        return None

    def move_window_exact(self, addr, x, y):
        hypr_eval(f'hl.dispatch(hl.dsp.window.move({{ x = {int(x)}, y = {int(y)}, window = "address:{addr}" }}))')

    def resize_window_by(self, addr, factor):
        rect = self.get_client_rect(addr)
        if not rect:
            return
        x, y, w, h = rect
        nw = max(260, min(self.mon_w - 40, int(round(w * factor))))
        nh = max(180, min(self.mon_h - 60, int(round(h * factor))))
        nx = x - (nw - w) // 2
        ny = y - (nh - h) // 2
        hypr_eval(
            f'hl.dispatch(hl.dsp.window.resize({{ x = {nw}, y = {nh}, window = "address:{addr}" }})); '
            f'hl.dispatch(hl.dsp.window.move({{ x = {nx}, y = {ny}, window = "address:{addr}" }}))'
        )
        self.sync_world_from_clients()
        if addr in self.tabs:
            self.tabs[addr].update_position(nx, ny)

    def _refresh_tabs(self):
        clients = hypr_json("clients") or []
        visible_addrs = set()
        for c in clients:
            if not c.get("mapped") or c.get("hidden") or c.get("fullscreen"):
                continue
            if int(c.get("workspace", {}).get("id", -1)) != self.active_ws:
                continue
            addr = c.get("address")
            if not addr:
                continue
            x, y = c.get("at", [0, 0])
            w, h = c.get("size", [0, 0])
            if x + w > 20 and x < self.mon_w - 20 and y + h > 20 and y < self.mon_h - 20:
                visible_addrs.add(addr)
                if addr not in self.tabs:
                    self.tabs[addr] = WindowTab(addr, self)
                if not self.tabs[addr].dragging:
                    self.tabs[addr].update_position(x, y)

        for old in list(self.tabs.keys()):
            if old not in visible_addrs:
                self.tabs.pop(old).destroy()

    def _periodic_sync(self):
        if not self._running:
            return False
        if not self.panning:
            self._update_monitor_metrics()
            self._refresh_tabs()
            if self.cfg.get("show_minimap"):
                self.minimap.queue_draw()
        return True

    def _on_new_window(self, addr_short):
        addr = f"0x{addr_short}" if not addr_short.startswith("0x") else addr_short
        hypr_eval(
            f'hl.dispatch(hl.dsp.window.float({{ window = "address:{addr}", float = true }})); '
            f'hl.dispatch(hl.dsp.focus({{ window = "address:{addr}" }})); '
            f'hl.dispatch(hl.dsp.window.center({{ window = "address:{addr}" }}))'
        )
        GLib.timeout_add(120, lambda: (self.sync_world_from_clients(), self._refresh_tabs(), False)[2])

    def _listen_hypr_socket(self):
        sig = os.environ.get("HYPRLAND_INSTANCE_SIGNATURE", "")
        xdg = os.environ.get("XDG_RUNTIME_DIR", f"/run/user/{os.getuid()}")
        sock_path = os.path.join(xdg, "hypr", sig, ".socket2.sock")
        if not sig or not os.path.exists(sock_path):
            return
        try:
            s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
            s.connect(sock_path)
            buf = ""
            while self._running:
                chunk = s.recv(4096)
                if not chunk:
                    break
                buf += chunk.decode(errors="ignore")
                while "\n" in buf:
                    line, buf = buf.split("\n", 1)
                    if line.startswith("openwindow>>"):
                        parts = line.split(">>", 1)[1].split(",")
                        if parts:
                            GLib.idle_add(self._on_new_window, parts[0])
                    elif line.startswith(("closewindow>>", "workspace>>", "movewindow>>")):
                        GLib.idle_add(self._refresh_tabs)
        except Exception:
            pass

    def shutdown(self):
        self._running = False
        hypr_eval("hl.config({ cursor = { zoom_factor = 1.0 } })")
        for tab in list(self.tabs.values()):
            tab.destroy()
        self.tabs.clear()
        try:
            self.hud_win.destroy()
            self.canvas_win.destroy()
        except Exception:
            pass
        try:
            if os.path.isfile(PID_FILE):
                os.remove(PID_FILE)
        except Exception:
            pass
        Gtk.main_quit()


def main():
    with open(PID_FILE, "w") as f:
        f.write(str(os.getpid()))

    app = InfiniteCanvas()

    def _exit(*_):
        GLib.idle_add(app.shutdown)

    signal.signal(signal.SIGTERM, _exit)
    signal.signal(signal.SIGINT, _exit)
    GLib.unix_signal_add(GLib.PRIORITY_HIGH, signal.SIGUSR1, app.handle_external_cmd)
    Gtk.main()


if __name__ == "__main__":
    main()
