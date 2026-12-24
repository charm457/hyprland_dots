#!/usr/bin/env python3
"""
snow_overlay.py — Новогодний эффект падающих снежинок поверх окон и Waybar (GtkLayerShell)
- Layer.OVERLAY + пустой input_shape_combine_region (100% click-through: клики проходят сквозь снег!)
- Маленькие снежинки (крупинки + 6-лучевые звёздочки) летят по всему экрану поверх окон
- Отдельные снежинки и лёгкая снежная кромка на панели Waybar
- Пушистые сугробы снизу экрана + тонкий лежащий снег по нижней кромке видимых окон
- Управляется из Центра Управления (~/.cache/snow_config.json + SIGUSR1)
"""
import json
import math
import os
import random
import signal
import subprocess
import sys

import cairo
import gi

gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
gi.require_version("GtkLayerShell", "0.1")
from gi.repository import Gtk, Gdk, GLib, GtkLayerShell

HOME = os.path.expanduser("~")
CACHE_DIR = os.environ.get("XDG_CACHE_HOME", os.path.join(HOME, ".cache"))
PID_FILE = os.path.join(CACHE_DIR, "snow_overlay.pid")
CFG_FILE = os.path.join(CACHE_DIR, "snow_config.json")
os.makedirs(CACHE_DIR, exist_ok=True)


def load_cfg():
    cfg = {
        "enabled": True,
        "count": 75,
        "speed": 1.0,
        "drifts": True,
        "waybar_snow": True,
    }
    if os.path.isfile(CFG_FILE):
        try:
            cfg.update(json.load(open(CFG_FILE)))
        except Exception:
            pass
    return cfg


class Snowflake:
    __slots__ = ("x", "y", "r", "vy", "vx", "phase", "wobble", "alpha", "star", "angle", "spin", "wb_only")

    def __init__(self, w, h, random_y=True, wb_only=False):
        self.wb_only = wb_only
        self.reset(w, h, random_y)

    def reset(self, w, h, random_y=False):
        self.x = random.uniform(0, max(1, w))
        if self.wb_only:
            self.y = random.uniform(0, 44) if random_y else random.uniform(-10, 0)
            self.r = random.uniform(1.6, 2.8)
            self.vy = random.uniform(0.30, 0.75)
            self.alpha = random.uniform(0.45, 0.80)
            self.star = True
        else:
            self.y = random.uniform(0, max(1, h)) if random_y else random.uniform(-16, -2)
            self.r = random.uniform(1.8, 3.8)
            self.vy = random.uniform(0.45, 1.45) * (0.70 + self.r * 0.08)
            self.alpha = random.uniform(0.32, 0.78)
            self.star = True
        self.vx = random.uniform(-0.25, 0.25)
        self.phase = random.uniform(0, math.tau)
        self.wobble = random.uniform(0.25, 0.9)
        self.angle = random.uniform(0, math.tau)
        self.spin = random.uniform(-0.03, 0.03)


class SnowOverlay:
    def __init__(self):
        self.cfg = load_cfg()
        self.w = 1920
        self.h = 1080
        self._sized = False
        self.tick = 0
        self.drift_grow = 0.25  # постепенно нарастает от 0.25 до 1.0
        self.win_bottoms = []   # [(x, y, w), ...] нижние кромки видимых окон
        self.flakes = []

        self.win = Gtk.Window(type=Gtk.WindowType.TOPLEVEL)
        self.win.set_title("snow-overlay")
        self.win.set_decorated(False)
        self.win.set_accept_focus(False)

        screen = self.win.get_screen()
        vis = screen.get_rgba_visual()
        if vis and screen.is_composited():
            self.win.set_visual(vis)
        self.win.set_app_paintable(True)

        GtkLayerShell.init_for_window(self.win)
        GtkLayerShell.set_layer(self.win, GtkLayerShell.Layer.OVERLAY)
        GtkLayerShell.set_namespace(self.win, "snow-overlay")
        GtkLayerShell.set_exclusive_zone(self.win, -1)  # перекрывает весь экран включая Waybar
        GtkLayerShell.set_keyboard_mode(self.win, GtkLayerShell.KeyboardMode.NONE)
        for edge in (GtkLayerShell.Edge.TOP, GtkLayerShell.Edge.BOTTOM, GtkLayerShell.Edge.LEFT, GtkLayerShell.Edge.RIGHT):
            GtkLayerShell.set_anchor(self.win, edge, True)
            GtkLayerShell.set_margin(self.win, edge, 0)

        self.area = Gtk.DrawingArea()
        self.area.connect("draw", self._on_draw)
        self.win.add(self.area)
        self.win.connect("realize", self._make_click_through)
        self.win.connect("size-allocate", self._on_resize)
        self.win.show_all()
        self._make_click_through()

        self._rebuild_flakes()
        self._refresh_window_ledges()

        GLib.timeout_add(33, self._step)  # ~30 FPS
        GLib.timeout_add(1500, self._refresh_window_ledges)

    def _make_click_through(self, *_):
        try:
            empty = cairo.Region()
            self.win.input_shape_combine_region(empty)
            if self.win.get_window():
                self.win.get_window().input_shape_combine_region(empty, 0, 0)
        except Exception:
            pass

    def _on_resize(self, _, alloc):
        if alloc.width > 100 and alloc.height > 100:
            changed = (not self._sized) or abs(alloc.width - self.w) > 40 or abs(alloc.height - self.h) > 40
            self.w = alloc.width
            self.h = alloc.height
            self._make_click_through()
            if changed:
                self._sized = True
                self._rebuild_flakes()

    def _rebuild_flakes(self):
        n = max(15, min(220, int(self.cfg.get("count", 75))))
        wb_n = max(8, n // 4) if self.cfg.get("waybar_snow", True) else 0
        self.flakes = [Snowflake(self.w, self.h, random_y=True, wb_only=False) for _ in range(n)]
        self.flakes += [Snowflake(self.w, self.h, random_y=True, wb_only=True) for _ in range(wb_n)]

    def reload_cfg(self, *_):
        GLib.idle_add(self._do_reload)
        return True

    def _do_reload(self):
        self.cfg = load_cfg()
        if not self.cfg.get("enabled", True):
            self.shutdown()
            return False
        self._rebuild_flakes()
        return False

    def _refresh_window_ledges(self):
        if not self.cfg.get("drifts", True):
            self.win_bottoms = []
            return True
        try:
            mons = json.loads(subprocess.check_output(["hyprctl", "monitors", "-j"], stderr=subprocess.DEVNULL, timeout=1.0).decode())
            active_ws = None
            for m in mons:
                if m.get("focused"):
                    active_ws = m.get("activeWorkspace", {}).get("id")
                    break
            clients = json.loads(subprocess.check_output(["hyprctl", "clients", "-j"], stderr=subprocess.DEVNULL, timeout=1.0).decode())
            ledges = []
            for c in clients:
                if not c.get("mapped") or c.get("hidden") or c.get("fullscreen"):
                    continue
                if active_ws is not None and c.get("workspace", {}).get("id") != active_ws:
                    continue
                x, y = c.get("at", [0, 0])
                w, h = c.get("size", [0, 0])
                if w > 120 and h > 80:
                    ledges.append((x, y + h, w))
            self.win_bottoms = ledges
        except Exception:
            pass
        return True

    def _step(self):
        self.tick += 1
        spd = max(0.3, min(2.5, float(self.cfg.get("speed", 1.0))))
        if self.drift_grow < 1.0:
            self.drift_grow = min(1.0, self.drift_grow + 0.0008)

        t = self.tick * 0.03
        for f in self.flakes:
            f.y += f.vy * spd
            f.x += (f.vx + math.sin(t + f.phase) * f.wobble) * spd
            f.angle += f.spin
            limit_y = 44 if f.wb_only else (self.h - 4)
            if f.y > limit_y or f.x < -20 or f.x > self.w + 20:
                f.reset(self.w, self.h, random_y=False)

        self.area.queue_draw()
        return True

    def _draw_star(self, cr, x, y, r, angle, alpha):
        cr.save()
        cr.translate(x, y)
        cr.rotate(angle)
        cr.set_source_rgba(0.95, 0.98, 1.0, alpha)
        cr.set_line_width(max(0.55, r * 0.16))
        cr.set_line_cap(cairo.LINE_CAP_ROUND)
        for _ in range(6):
            cr.move_to(0, 0)
            cr.line_to(r, 0)
            if r >= 2.2:
                cr.move_to(r * 0.52, 0)
                cr.line_to(r * 0.78, r * 0.24)
                cr.move_to(r * 0.52, 0)
                cr.line_to(r * 0.78, -r * 0.24)
            cr.rotate(math.pi / 3.0)
        cr.stroke()
        cr.restore()

    def _draw_snowdrift_strip(self, cr, x0, y_base, width, height, alpha_top):
        """Рисует мягкую волнистую полоску пушистого снега."""
        if width <= 20 or height <= 1:
            return
        cr.save()
        cr.move_to(x0, y_base)
        steps = max(8, int(width / 36))
        for i in range(steps + 1):
            px = x0 + (width * i / steps)
            wave = (
                math.sin(px * 0.015) * height * 0.35
                + math.cos(px * 0.041 + 1.2) * height * 0.20
            )
            # мягкое скругление по краям
            edge_k = 1.0
            if i == 0 or i == steps:
                edge_k = 0.15
            elif i == 1 or i == steps - 1:
                edge_k = 0.65
            py = y_base - max(1.5, (height * 0.72 + wave) * edge_k)
            cr.line_to(px, py)
        cr.line_to(x0 + width, y_base)
        cr.close_path()

        pat = cairo.LinearGradient(0, y_base - height, 0, y_base)
        pat.add_color_stop_rgba(0.0, 0.95, 0.98, 1.0, alpha_top)
        pat.add_color_stop_rgba(1.0, 0.85, 0.94, 1.0, min(0.92, alpha_top + 0.18))
        cr.set_source(pat)
        cr.fill()
        cr.restore()

    def _on_draw(self, _, cr):
        cr.set_operator(cairo.OPERATOR_SOURCE)
        cr.set_source_rgba(0, 0, 0, 0)
        cr.paint()
        cr.set_operator(cairo.OPERATOR_OVER)

        # 1. Лёгкая снежная кромка на нижней границе Waybar
        if self.cfg.get("waybar_snow", True):
            self._draw_snowdrift_strip(cr, 14, 42, self.w - 28, 3.0 * self.drift_grow, 0.36)

        # 2. Тонкий пушистый снег, лежащий по нижней кромке открытых окон и внизу экрана
        if self.cfg.get("drifts", True):
            for wx, wy_bot, ww in self.win_bottoms:
                if wy_bot < self.h - 10:
                    self._draw_snowdrift_strip(cr, wx + 12, wy_bot, ww - 24, 3.5 * self.drift_grow, 0.42)
            # Тонкая кромка сугробов в самом низу экрана
            self._draw_snowdrift_strip(cr, 0, self.h, self.w, 6.5 * self.drift_grow, 0.50)

        # 3. Падающие резные снежинки поверх всего (Waybar + окна)
        for f in self.flakes:
            self._draw_star(cr, f.x, f.y, f.r, f.angle, f.alpha)

        return False

    def shutdown(self):
        try:
            self.win.destroy()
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

    app = SnowOverlay()

    def _exit(*_):
        GLib.idle_add(app.shutdown)

    signal.signal(signal.SIGTERM, _exit)
    signal.signal(signal.SIGINT, _exit)
    signal.signal(signal.SIGUSR1, app.reload_cfg)
    Gtk.main()


if __name__ == "__main__":
    main()
