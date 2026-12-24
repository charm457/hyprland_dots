#!/usr/bin/env python3
"""
auto_layout.py — Конвертация ВЫДЕЛЕННОГО текста при смене раскладки (Alt + Shift)
- Не перехватывает обычный ввод и не меняет текст без выделения!
- Слушает событие activelayout>> из сокета Hyprland (.socket2.sock).
- Если при нажатии Alt+Shift у пользователя выделен текст (Wayland primary selection),
  он мгновенно переводится на новую раскладку (EN ↔ RU) и вставляется на место выделенного.
- Включается/выключается в Центре Управления (~/.cache/auto_layout.json).
"""
import json
import os
import signal
import socket
import subprocess
import sys
import time

HOME = os.path.expanduser("~")
CACHE_DIR = os.environ.get("XDG_CACHE_HOME", os.path.join(HOME, ".cache"))
PID_FILE = os.path.join(CACHE_DIR, "auto_layout.pid")
CFG_FILE = os.path.join(CACHE_DIR, "auto_layout.json")
os.makedirs(CACHE_DIR, exist_ok=True)

EN_CHARS = "`qwertyuiop[]asdfghjkl;'zxcvbnm,./~QWERTYUIOP{}ASDFGHJKL:\"ZXCVBNM<>?@#$^&"
RU_CHARS = "ёйцукенгшщзхъфывапролджэячсмитьбю.ЁЙЦУКЕНГШЩЗХЪФЫВАПРОЛДЖЭЯЧСМИТЬБЮ,\"№;:?"

EN_TO_RU = str.maketrans(EN_CHARS, RU_CHARS)
RU_TO_EN = str.maketrans(RU_CHARS, EN_CHARS)

LATIN_SET = set("abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ")
CYR_SET = set("абвгдеёжзийклмнопрстуфхцчшщъыьэюяАБВГДЕЁЖЗИЙКЛМНОПРСТУФХЦЧШЩЪЫЬЭЮЯ")


def load_cfg():
    cfg = {"enabled": True, "convert_on_switch": True}
    if os.path.isfile(CFG_FILE):
        try:
            cfg.update(json.load(open(CFG_FILE)))
        except Exception:
            pass
    return cfg


def wl_paste(primary=False):
    args = ["wl-paste", "-n"]
    if primary:
        args.append("-p")
    try:
        return subprocess.check_output(args, stderr=subprocess.DEVNULL, timeout=0.8).decode(errors="ignore")
    except Exception:
        return ""


def wl_copy(text, primary=False):
    args = ["wl-copy"]
    if primary:
        args.append("-p")
    try:
        p = subprocess.Popen(args, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        p.communicate(input=text.encode("utf-8"), timeout=0.8)
    except Exception:
        pass


def wl_clear_primary():
    subprocess.run(["wl-copy", "-p", "-c"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def is_terminal_active():
    try:
        out = subprocess.check_output(["hyprctl", "activewindow", "-j"], stderr=subprocess.DEVNULL, timeout=0.8).decode()
        cls = (json.loads(out).get("class") or "").lower()
        return any(t in cls for t in ("kitty", "alacritty", "foot", "wezterm", "konsole"))
    except Exception:
        return False


def ydo_key(*codes):
    env = dict(os.environ)
    env.setdefault("YDOTOOL_SOCKET", f"/run/user/{os.getuid()}/.ydotool_socket")
    subprocess.run(["ydotool", "key", *codes], env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def get_active_layout():
    try:
        out = subprocess.check_output(["hyprctl", "devices", "-j"], stderr=subprocess.DEVNULL, timeout=1.0).decode()
        data = json.loads(out)
        for k in data.get("keyboards", []):
            name = (k.get("name") or "").lower()
            if "ydotool" in name or "power" in name or "video" in name:
                continue
            km = (k.get("active_keymap") or "").lower()
            if "rus" in km:
                return "ru"
            if "eng" in km or "us" in km:
                return "en"
    except Exception:
        pass
    return "en"


class SelectedLayoutSwitcher:
    def __init__(self):
        self.running = True
        self.cfg = load_cfg()
        self.cur_layout = get_active_layout()
        self.last_switch_ts = 0.0

    def reload_cfg(self, *_):
        self.cfg = load_cfg()

    def convert_selection(self, target_lang):
        if not self.cfg.get("enabled", True) or not self.cfg.get("convert_on_switch", True):
            return

        # Ждём отпускания Alt+Shift и синхронизируем виртуальную клавиатуру ydotool с новой раскладкой,
        # чтобы Ctrl+C от ydotoold НИКОГДА не сбрасывал раскладку обратно на EN!
        time.sleep(0.18)
        idx = "1" if target_lang == "ru" else "0"
        subprocess.run(["hyprctl", "switchxkblayout", "ydotoold-virtual-device", idx], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

        # Проверяем ТОЛЬКО реально выделенный прямо сейчас текст через Ctrl+C с маркером
        # (не используем wl-paste -p, т.к. primary selection хранит старое выделение после снятия!)
        old_clip = wl_paste(primary=False)
        marker = "__HYPR_NO_SELECTION_MARKER__"
        wl_copy(marker, primary=False)
        time.sleep(0.03)

        is_term = is_terminal_active()
        if is_term:
            # В терминале только Ctrl+Shift+C (никогда не шлём Ctrl+C!)
            ydo_key("29:1", "42:1", "46:1", "46:0", "42:0", "29:0")
        else:
            # В обычных приложениях Ctrl+C
            ydo_key("29:1", "46:1", "46:0", "29:0")
        time.sleep(0.07)

        selected = wl_paste(primary=False)
        if not selected or selected == marker or not selected.strip():
            if old_clip and old_clip != marker:
                wl_copy(old_clip, primary=False)
            return

        lat = sum(1 for c in selected if c in LATIN_SET)
        cyr = sum(1 for c in selected if c in CYR_SET)

        # Переводим только если выделенный текст реально на противоположном языке
        if target_lang == "ru":
            if lat == 0 or lat < cyr:
                if old_clip and old_clip != marker:
                    wl_copy(old_clip, primary=False)
                return
            converted = selected.translate(EN_TO_RU)
        else:
            if cyr == 0 or cyr < lat:
                if old_clip and old_clip != marker:
                    wl_copy(old_clip, primary=False)
                return
            converted = selected.translate(RU_TO_EN)

        if converted == selected:
            if old_clip and old_clip != marker:
                wl_copy(old_clip, primary=False)
            return

        wl_copy(converted, primary=False)
        time.sleep(0.04)

        if is_term:
            ydo_key("29:1", "42:1", "47:1", "47:0", "42:0", "29:0")
        else:
            ydo_key("29:1", "47:1", "47:0", "29:0")

        time.sleep(0.22)
        if old_clip and old_clip != marker:
            wl_copy(old_clip, primary=False)

        badge = "EN → RU" if target_lang == "ru" else "RU → EN"
        subprocess.Popen(
            ["notify-send", "-a", "Раскладка", "-i", "preferences-desktop-keyboard", f"Выделение переведено ({badge})", converted[:50], "-t", "1200"],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )

    def run(self):
        sig = os.environ.get("HYPRLAND_INSTANCE_SIGNATURE", "")
        xdg = os.environ.get("XDG_RUNTIME_DIR", f"/run/user/{os.getuid()}")
        sock_path = os.path.join(xdg, "hypr", sig, ".socket2.sock")
        if not sig or not os.path.exists(sock_path):
            return

        s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        s.connect(sock_path)
        s.settimeout(1.0)
        buf = ""
        while self.running:
            try:
                chunk = s.recv(4096)
                if not chunk:
                    break
                buf += chunk.decode(errors="ignore")
                while "\n" in buf:
                    line, buf = buf.split("\n", 1)
                    if line.startswith("activelayout>>"):
                        payload = line.split(">>", 1)[1]
                        if "ydotool" in payload.lower():
                            continue
                        new_lang = "ru" if "rus" in payload.lower() else "en"
                        now = time.monotonic()
                        if new_lang != self.cur_layout and (now - self.last_switch_ts) > 0.35:
                            self.cur_layout = new_lang
                            self.last_switch_ts = now
                            self.convert_selection(new_lang)
            except socket.timeout:
                continue
            except Exception:
                break
        try:
            s.close()
        except Exception:
            pass


def main():
    with open(PID_FILE, "w") as f:
        f.write(str(os.getpid()))

    app = SelectedLayoutSwitcher()

    def _stop(*_):
        app.running = False
        try:
            if os.path.isfile(PID_FILE):
                os.remove(PID_FILE)
        except Exception:
            pass

    signal.signal(signal.SIGTERM, _stop)
    signal.signal(signal.SIGINT, _stop)
    signal.signal(signal.SIGUSR1, app.reload_cfg)
    app.run()


if __name__ == "__main__":
    main()
