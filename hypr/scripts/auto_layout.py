#!/usr/bin/env python3
"""
auto_layout.py — Умный автоматический переключатель раскладки EN ↔ RU для Wayland/Hyprland
Возможности:
1. Авто-режим (≥ 10 символов подряд): если набранный текст явно в ошибочной раскладке
   (проверка по биграммам/гласным EN vs RU), автоматически стирает его, вставляет
   переведённый вариант и переключает раскладку клавиатуры.
2. Мгновенная замена при смене языка (Alt+Shift / switchxkblayout): если ты только что
   печатал текст и переключил раскладку (на RU или EN), демон сразу переделывает
   свеженабранный текст на тот язык, на который ты переключился!
3. Включается и выключается из основных настроек (~/.cache/auto_layout.json).
"""
import json
import os
import select
import signal
import socket
import subprocess
import sys
import threading
import time

import evdev
from evdev import ecodes

HOME = os.path.expanduser("~")
CACHE_DIR = os.environ.get("XDG_CACHE_HOME", os.path.join(HOME, ".cache"))
PID_FILE = os.path.join(CACHE_DIR, "auto_layout.pid")
CFG_FILE = os.path.join(CACHE_DIR, "auto_layout.json")
os.makedirs(CACHE_DIR, exist_ok=True)

# ─── Карта клавиш (scancode -> (en_norm, en_shift, ru_norm, ru_shift)) ────────
KEYMAP = {
    ecodes.KEY_GRAVE:      ("`", "~", "ё", "Ё"),
    ecodes.KEY_1:          ("1", "!", "1", "!"),
    ecodes.KEY_2:          ("2", "@", "2", "\""),
    ecodes.KEY_3:          ("3", "#", "3", "№"),
    ecodes.KEY_4:          ("4", "$", "4", ";"),
    ecodes.KEY_5:          ("5", "%", "5", "%"),
    ecodes.KEY_6:          ("6", "^", "6", ":"),
    ecodes.KEY_7:          ("7", "&", "7", "?"),
    ecodes.KEY_8:          ("8", "*", "8", "*"),
    ecodes.KEY_9:          ("9", "(", "9", "("),
    ecodes.KEY_0:          ("0", ")", "0", ")"),
    ecodes.KEY_MINUS:      ("-", "_", "-", "_"),
    ecodes.KEY_EQUAL:      ("=", "+", "=", "+"),
    ecodes.KEY_Q:          ("q", "Q", "й", "Й"),
    ecodes.KEY_W:          ("w", "W", "ц", "Ц"),
    ecodes.KEY_E:          ("e", "E", "у", "У"),
    ecodes.KEY_R:          ("r", "R", "к", "К"),
    ecodes.KEY_T:          ("t", "T", "е", "Е"),
    ecodes.KEY_Y:          ("y", "Y", "н", "Н"),
    ecodes.KEY_U:          ("u", "U", "г", "Г"),
    ecodes.KEY_I:          ("i", "I", "ш", "Ш"),
    ecodes.KEY_O:          ("o", "O", "щ", "Щ"),
    ecodes.KEY_P:          ("p", "P", "з", "З"),
    ecodes.KEY_LEFTBRACE:  ("[", "{", "х", "Х"),
    ecodes.KEY_RIGHTBRACE: ("]", "}", "ъ", "Ъ"),
    ecodes.KEY_A:          ("a", "A", "ф", "Ф"),
    ecodes.KEY_S:          ("s", "S", "ы", "Ы"),
    ecodes.KEY_D:          ("d", "D", "в", "В"),
    ecodes.KEY_F:          ("f", "F", "а", "А"),
    ecodes.KEY_G:          ("g", "G", "п", "П"),
    ecodes.KEY_H:          ("h", "H", "р", "Р"),
    ecodes.KEY_J:          ("j", "J", "о", "О"),
    ecodes.KEY_K:          ("k", "K", "л", "Л"),
    ecodes.KEY_L:          ("l", "L", "д", "Д"),
    ecodes.KEY_SEMICOLON:  (";", ":", "ж", "Ж"),
    ecodes.KEY_APOSTROPHE: ("'", "\"", "э", "Э"),
    ecodes.KEY_Z:          ("z", "Z", "я", "Я"),
    ecodes.KEY_X:          ("x", "X", "ч", "Ч"),
    ecodes.KEY_C:          ("c", "C", "с", "С"),
    ecodes.KEY_V:          ("v", "V", "м", "М"),
    ecodes.KEY_B:          ("b", "B", "и", "И"),
    ecodes.KEY_N:          ("n", "N", "т", "Т"),
    ecodes.KEY_M:          ("m", "M", "ь", "Ь"),
    ecodes.KEY_COMMA:      (",", "<", "б", "Б"),
    ecodes.KEY_DOT:        (".", ">", "ю", "Ю"),
    ecodes.KEY_SLASH:      ("/", "?", ".", ","),
    ecodes.KEY_SPACE:      (" ", " ", " ", " "),
}

EN_VOWELS = set("aeiouy")
RU_VOWELS = set("аеёиоуыэюя")

EN_BIGRAMS = {
    "th", "he", "in", "er", "an", "re", "on", "at", "en", "nd", "ti", "es", "or",
    "te", "of", "ed", "is", "it", "al", "ar", "st", "to", "nt", "ng", "se", "ha",
    "as", "ou", "io", "le", "ve", "co", "me", "de", "hi", "ri", "ro", "ic", "ne",
    "ea", "ra", "ce", "li", "ch", "ll", "be", "ma", "si", "om", "ur", "wo", "lo",
    "el", "la", "pr", "tr", "sh", "wh", "pl", "gr", "cr", "br", "fr", "dr", "sp",
}
RU_BIGRAMS = {
    "ст", "но", "то", "на", "ен", "ов", "ни", "ра", "во", "ко", "пр", "ри", "ве",
    "ет", "ка", "ак", "де", "ел", "ла", "по", "не", "от", "за", "ть", "ся", "ро",
    "ре", "го", "ос", "ли", "ол", "ер", "та", "ал", "ор", "ин", "ан", "ом", "ес",
    "ло", "ва", "да", "те", "об", "ем", "ие", "ны", "од", "ск", "ам", "ме", "мо",
    "ле", "ми", "ит", "пе", "че", "ви", "до", "тр", "чт", "мы", "вы", "бы", "же",
}
RU_BAD_STARTS = set("ъьы")


def score_language(text, lang):
    """Оценивает естественность текста на EN или RU (чем выше, тем естественнее)."""
    s = text.lower()
    words = [w for w in s.split() if w]
    if not words:
        return -10.0

    score = 0.0
    for w in words:
        if lang == "ru":
            letters = [c for c in w if "а" <= c <= "я" or c == "ё"]
            bad_punct = sum(1 for c in w if c in ";[]'`~")
            score -= bad_punct * 4.0
            if not letters:
                score -= 2.0
                continue
            if w[0] in RU_BAD_STARTS:
                score -= 3.5
            vowels = sum(1 for c in letters if c in RU_VOWELS)
            if len(letters) >= 3 and vowels == 0:
                score -= 3.0
            else:
                score += vowels * 0.6
            for i in range(len(letters) - 1):
                bg = letters[i] + letters[i + 1]
                if bg in RU_BIGRAMS:
                    score += 1.5
        else:
            letters = [c for c in w if "a" <= c <= "z"]
            bad_punct = sum(1 for c in w if c in ";[]'`,.")
            # Если знаки препинания в середине слова (как 'ghbdtn,' или 'vj;yj') — явный признак RU на EN
            mid_punct = sum(1 for c in w[:-1] if c in ";[]'`,.")
            score -= mid_punct * 5.0
            score -= bad_punct * 1.2
            if not letters:
                score -= 2.0
                continue
            vowels = sum(1 for c in letters if c in EN_VOWELS)
            if len(letters) >= 3 and vowels == 0:
                score -= 3.5
            else:
                score += vowels * 0.6
            for i in range(len(letters) - 1):
                bg = letters[i] + letters[i + 1]
                if bg in EN_BIGRAMS:
                    score += 1.5
    return score


def should_auto_convert(en_text, ru_text, cur_lang):
    """Возвращает True, если текст на cur_lang явно ошибочен и на другом языке естественен."""
    s_en = score_language(en_text, "en")
    s_ru = score_language(ru_text, "ru")
    if cur_lang == "en":
        return (s_ru - s_en) >= 3.5 and s_ru > 1.5
    else:
        return (s_en - s_ru) >= 3.5 and s_en > 1.5


def load_cfg():
    cfg = {"enabled": True, "auto_10_chars": True, "convert_on_switch": True}
    if os.path.isfile(CFG_FILE):
        try:
            cfg.update(json.load(open(CFG_FILE)))
        except Exception:
            pass
    return cfg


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


def is_terminal_active():
    try:
        out = subprocess.check_output(["hyprctl", "activewindow", "-j"], stderr=subprocess.DEVNULL, timeout=1.0).decode()
        cls = (json.loads(out).get("class") or "").lower()
        return any(t in cls for t in ("kitty", "alacritty", "foot", "wezterm", "konsole"))
    except Exception:
        return False


def wl_paste():
    try:
        return subprocess.check_output(["wl-paste", "-n"], stderr=subprocess.DEVNULL, timeout=0.8).decode(errors="ignore")
    except Exception:
        return ""


def wl_copy(text):
    try:
        p = subprocess.Popen(["wl-copy"], stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        p.communicate(input=text.encode("utf-8"), timeout=0.8)
    except Exception:
        pass


def ydo_key(*codes):
    env = dict(os.environ)
    env.setdefault("YDOTOOL_SOCKET", f"/run/user/{os.getuid()}/.ydotool_socket")
    subprocess.run(["ydotool", "key", "-d", "2", *codes], env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def find_real_keyboards():
    devs = []
    for path in evdev.list_devices():
        try:
            d = evdev.InputDevice(path)
            name = (d.name or "").lower()
            if "ydotool" in name or "power button" in name or "video bus" in name or "speaker" in name:
                d.close()
                continue
            caps = d.capabilities()
            if ecodes.EV_KEY in caps:
                keys = set(caps[ecodes.EV_KEY])
                if ecodes.KEY_A in keys and ecodes.KEY_SPACE in keys and ecodes.KEY_ENTER in keys:
                    devs.append(d)
                else:
                    d.close()
            else:
                d.close()
        except Exception:
            pass
    return devs


class AutoLayoutDaemon:
    def __init__(self):
        self.running = True
        self.busy = False
        self.cfg = load_cfg()
        self.cur_layout = get_active_layout()
        self.buf = []  # список (en_char, ru_char)
        self.buf_lang = self.cur_layout
        self.last_type_ts = 0.0
        self.shift_down = False
        self.ctrl_down = False
        self.alt_down = False
        self.meta_down = False
        self.lock = threading.Lock()

    def reload_cfg(self, *_):
        self.cfg = load_cfg()

    def clear_buf(self):
        self.buf.clear()

    def replace_typed_text(self, target_lang, switch_kbd=True):
        with self.lock:
            if self.busy or not self.buf:
                return
            count = len(self.buf)
            target_text = "".join(item[1] if target_lang == "ru" else item[0] for item in self.buf)
            self.buf.clear()
            self.busy = True

        try:
            old_clip = wl_paste()
            # Стираем набранные N символов через Backspace (keycode 14)
            bs_codes = []
            for _ in range(count):
                bs_codes.extend(["14:1", "14:0"])
            if bs_codes:
                ydo_key(*bs_codes)
            time.sleep(0.04)

            wl_copy(target_text)
            time.sleep(0.03)

            if is_terminal_active():
                ydo_key("29:1", "42:1", "47:1", "47:0", "42:0", "29:0")
            else:
                ydo_key("29:1", "47:1", "47:0", "29:0")

            if switch_kbd:
                idx = "1" if target_lang == "ru" else "0"
                subprocess.run(["hyprctl", "switchxkblayout", "all", idx], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                self.cur_layout = target_lang

            time.sleep(0.18)
            if old_clip:
                wl_copy(old_clip)

            badge = "EN → RU" if target_lang == "ru" else "RU → EN"
            subprocess.Popen(
                ["notify-send", "-a", "Автораскладка", "-i", "preferences-desktop-keyboard", f"Заменено ({badge})", target_text[:50], "-t", "1200"],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
        finally:
            time.sleep(0.12)
            self.busy = False

    def _socket_listener(self):
        """Слушает события Hyprland: смена окна (сброс буфера) и смена раскладки (мгновенная замена!)."""
        sig = os.environ.get("HYPRLAND_INSTANCE_SIGNATURE", "")
        xdg = os.environ.get("XDG_RUNTIME_DIR", f"/run/user/{os.getuid()}")
        sock_path = os.path.join(xdg, "hypr", sig, ".socket2.sock")
        if not sig or not os.path.exists(sock_path):
            return
        try:
            s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
            s.connect(sock_path)
            buf = ""
            while self.running:
                chunk = s.recv(4096)
                if not chunk:
                    break
                buf += chunk.decode(errors="ignore")
                while "\n" in buf:
                    line, buf = buf.split("\n", 1)
                    if line.startswith(("activewindow>>", "workspace>>")):
                        with self.lock:
                            self.clear_buf()
                    elif line.startswith("activelayout>>"):
                        # Формат: activelayout>>keyboard_name,Layout Name
                        payload = line.split(">>", 1)[1]
                        if "ydotool" in payload.lower():
                            continue
                        new_lang = "ru" if "rus" in payload.lower() else "en"
                        prev_lang = self.cur_layout
                        self.cur_layout = new_lang
                        if (
                            not self.busy
                            and new_lang != prev_lang
                            and self.cfg.get("enabled", True)
                            and self.cfg.get("convert_on_switch", True)
                            and len(self.buf) >= 2
                            and (time.monotonic() - self.last_type_ts) < 8.0
                            and self.buf_lang == prev_lang
                        ):
                            # Пользователь только что печатал и переключил язык -> сразу переделываем текст!
                            threading.Thread(
                                target=lambda nl=new_lang: (time.sleep(0.14), self.replace_typed_text(nl, switch_kbd=False)),
                                daemon=True,
                            ).start()
        except Exception:
            pass

    def run(self):
        threading.Thread(target=self._socket_listener, daemon=True).start()
        devs = find_real_keyboards()
        if not devs:
            print("No real keyboard devices found", file=sys.stderr)
            return

        while self.running:
            r, _, _ = select.select(devs, [], [], 0.5)
            for dev in r:
                try:
                    for ev in dev.read():
                        if ev.type != ecodes.EV_KEY:
                            continue
                        code, val = ev.code, ev.value

                        # Модификаторы
                        if code in (ecodes.KEY_LEFTSHIFT, ecodes.KEY_RIGHTSHIFT):
                            self.shift_down = val != 0
                            continue
                        if code in (ecodes.KEY_LEFTCTRL, ecodes.KEY_RIGHTCTRL):
                            self.ctrl_down = val != 0
                            continue
                        if code in (ecodes.KEY_LEFTALT, ecodes.KEY_RIGHTALT):
                            self.alt_down = val != 0
                            continue
                        if code in (ecodes.KEY_LEFTMETA, ecodes.KEY_RIGHTMETA):
                            self.meta_down = val != 0
                            continue

                        if val != 1 or self.busy:
                            continue

                        if not self.cfg.get("enabled", True):
                            self.clear_buf()
                            continue

                        # Любая комбинация с Ctrl/Alt/Super сбрасывает буфер
                        if self.ctrl_down or self.alt_down or self.meta_down:
                            if not (self.alt_down and self.shift_down):
                                self.clear_buf()
                            continue

                        if code == ecodes.KEY_BACKSPACE:
                            if self.buf:
                                self.buf.pop()
                            continue

                        if code in (ecodes.KEY_ENTER, ecodes.KEY_KPENTER, ecodes.KEY_ESC, ecodes.KEY_TAB,
                                    ecodes.KEY_LEFT, ecodes.KEY_RIGHT, ecodes.KEY_UP, ecodes.KEY_DOWN,
                                    ecodes.KEY_HOME, ecodes.KEY_END):
                            self.clear_buf()
                            continue

                        if code in KEYMAP:
                            now = time.monotonic()
                            if now - self.last_type_ts > 8.0:
                                self.clear_buf()
                            if not self.buf:
                                self.buf_lang = self.cur_layout
                            en_n, en_s, ru_n, ru_s = KEYMAP[code]
                            ch_en = en_s if self.shift_down else en_n
                            ch_ru = ru_s if self.shift_down else ru_n
                            self.buf.append((ch_en, ch_ru))
                            self.last_type_ts = now

                            # Автопроверка при >= 10 символах подряд (если не в терминале, чтобы не ломать bash-команды)
                            if (
                                self.cfg.get("auto_10_chars", True)
                                and len(self.buf) >= 10
                                and not is_terminal_active()
                            ):
                                en_str = "".join(x[0] for x in self.buf)
                                ru_str = "".join(x[1] for x in self.buf)
                                if should_auto_convert(en_str, ru_str, self.buf_lang):
                                    target = "ru" if self.buf_lang == "en" else "en"
                                    threading.Thread(
                                        target=self.replace_typed_text,
                                        args=(target, True),
                                        daemon=True,
                                    ).start()
                except Exception:
                    pass

        for d in devs:
            try:
                d.close()
            except Exception:
                pass


def main():
    if len(sys.argv) > 1 and sys.argv[1] == "test":
        samples = [
            ("ghbdtn rfr ltkf", "привет как дела", "en"),
            ("hello world test", "руддщ цщкдв еуые", "en"),
            ("руддщ цщкдв", "hello world", "ru"),
            ("привет как дела", "ghbdtn rfr ltkf", "ru"),
            ("vj;yj gjghj,jdfnm", "можно попробовать", "en"),
        ]
        for a, b, cur in samples:
            en_t, ru_t = (a, b) if cur == "en" else (b, a)
            print(f"[{cur}] '{a}' -> auto={should_auto_convert(en_t, ru_t, cur)} (en={score_language(en_t,'en'):.1f}, ru={score_language(ru_t,'ru'):.1f})")
        return

    with open(PID_FILE, "w") as f:
        f.write(str(os.getpid()))

    daemon = AutoLayoutDaemon()

    def _stop(*_):
        daemon.running = False
        try:
            if os.path.isfile(PID_FILE):
                os.remove(PID_FILE)
        except Exception:
            pass

    signal.signal(signal.SIGTERM, _stop)
    signal.signal(signal.SIGINT, _stop)
    signal.signal(signal.SIGUSR1, daemon.reload_cfg)
    daemon.run()


if __name__ == "__main__":
    main()
