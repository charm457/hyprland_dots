#!/usr/bin/env bash
# ==============================================================================
# layout_convert.sh — Умный конвертер текста при ошибке раскладки (EN ↔ RU)
# Аналог Punto Switcher для Wayland / Hyprland (через wl-clipboard + ydotool)
# Использование:
#   layout_convert.sh line  — выделенный текст, или вся строка до курсора (Shift+Home)
#   layout_convert.sh word  — последнее слово до курсора (Ctrl+Shift+Left)
#   layout_convert.sh test "ghbdtn rfr ltkf" — тест конвертации в stdout
# ==============================================================================

set -u

MODE="${1:-line}"
export YDOTOOL_SOCKET="${YDOTOOL_SOCKET:-/run/user/$(id -u)/.ydotool_socket}"

python3 - "$MODE" "${2:-}" <<'PYEOF'
import json
import os
import subprocess
import sys
import time

EN_CHARS = "`qwertyuiop[]asdfghjkl;'zxcvbnm,./~QWERTYUIOP{}ASDFGHJKL:\"ZXCVBNM<>?@#$^&"
RU_CHARS = "ёйцукенгшщзхъфывапролджэячсмитьбю.ЁЙЦУКЕНГШЩЗХЪФЫВАПРОЛДЖЭЯЧСМИТЬБЮ,\"№;:?"

EN_TO_RU = str.maketrans(EN_CHARS, RU_CHARS)
RU_TO_EN = str.maketrans(RU_CHARS, EN_CHARS)

LATIN_SET = set("abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ")
CYR_SET = set("абвгдеёжзийклмнопрстуфхцчшщъыьэюяАБВГДЕЁЖЗИЙКЛМНОПРСТУФХЦЧШЩЪЫЬЭЮЯ")


def convert_text(text):
    lat = sum(1 for c in text if c in LATIN_SET)
    cyr = sum(1 for c in text if c in CYR_SET)
    if lat == 0 and cyr == 0:
        return text, None
    if lat >= cyr:
        return text.translate(EN_TO_RU), "ru"
    else:
        return text.translate(RU_TO_EN), "en"


def ydo_key(*codes):
    env = dict(os.environ)
    env.setdefault("YDOTOOL_SOCKET", f"/run/user/{os.getuid()}/.ydotool_socket")
    subprocess.run(["ydotool", "key", *codes], env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def wl_paste(primary=False):
    args = ["wl-paste", "-n"]
    if primary:
        args.append("-p")
    try:
        return subprocess.check_output(args, stderr=subprocess.DEVNULL, timeout=1.0).decode(errors="ignore")
    except Exception:
        return ""


def wl_copy(text):
    try:
        p = subprocess.Popen(["wl-copy"], stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        p.communicate(input=text.encode("utf-8"), timeout=1.0)
    except Exception:
        pass


def is_terminal_active():
    try:
        out = subprocess.check_output(["hyprctl", "activewindow", "-j"], stderr=subprocess.DEVNULL, timeout=1.0).decode()
        cls = (json.loads(out).get("class") or "").lower()
        return any(t in cls for t in ("kitty", "alacritty", "foot", "wezterm", "konsole", "gnome-terminal"))
    except Exception:
        return False


def switch_layout(target):
    # layout = us,ru -> 0 = us (en), 1 = ru
    idx = "1" if target == "ru" else "0"
    subprocess.run(["hyprctl", "switchxkblayout", "all", idx], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def main():
    mode = sys.argv[1] if len(sys.argv) > 1 else "line"
    if mode == "test":
        sample = sys.argv[2] if len(sys.argv) > 2 else "ghbdtn rfr ltkf"
        res, target = convert_text(sample)
        print(f"{sample}  -->  {res}  (layout={target})")
        return

    # Даём пользователю отпустить модификаторы (Super/Shift/Alt), чтобы они не мешали синтетическим клавишам
    time.sleep(0.18)

    old_clip = wl_paste(primary=False)
    marker = "__LAYOUT_CONV_EMPTY__"
    wl_copy(marker)

    is_term = is_terminal_active()

    def copy_selection():
        if is_term:
            # Ctrl+Shift+C (29=LCtrl, 42=LShift, 46=C)
            ydo_key("29:1", "42:1", "46:1", "46:0", "42:0", "29:0")
        else:
            # Ctrl+C
            ydo_key("29:1", "46:1", "46:0", "29:0")
        time.sleep(0.08)
        txt = wl_paste(primary=False)
        return "" if txt == marker else txt

    # 1. Пробуем скопировать уже выделенный текст
    selected = copy_selection()

    # 2. Если ничего не выделено — выделяем автоматически
    if not selected:
        if mode == "word":
            # Ctrl+Shift+Left (29=LCtrl, 42=LShift, 105=Left)
            ydo_key("29:1", "42:1", "105:1", "105:0", "42:0", "29:0")
        else:
            # Shift+Home (42=LShift, 102=Home) — вся текущая строка до курсора
            ydo_key("42:1", "102:1", "102:0", "42:0")
        time.sleep(0.06)
        selected = copy_selection()

    if not selected:
        if old_clip and old_clip != marker:
            wl_copy(old_clip)
        return

    converted, target = convert_text(selected)
    if not target or converted == selected:
        if old_clip and old_clip != marker:
            wl_copy(old_clip)
        return

    wl_copy(converted)
    time.sleep(0.05)

    # Вставляем исправленный текст поверх выделения
    if is_term:
        # Ctrl+Shift+V (29=LCtrl, 42=LShift, 47=V)
        ydo_key("29:1", "42:1", "47:1", "47:0", "42:0", "29:0")
    else:
        # Ctrl+V
        ydo_key("29:1", "47:1", "47:0", "29:0")

    # Переключаем раскладку клавиатуры на нужную
    switch_layout(target)

    # Восстанавливаем предыдущий буфер обмена
    time.sleep(0.25)
    if old_clip and old_clip != marker:
        wl_copy(old_clip)

    badge = "EN → RU" if target == "ru" else "RU → EN"
    subprocess.Popen(
        ["notify-send", "-a", "Раскладка", "-i", "preferences-desktop-keyboard", f"Переведено ({badge})", converted[:60], "-t", "1400"],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )


if __name__ == "__main__":
    main()
PYEOF
