#!/usr/bin/env bash
# ==============================================================================
# timer_ctl.sh — Микротаймер / Помодоро для Waybar (справа от часов) и Центра Управления
# Использование:
#   timer_ctl.sh start <seconds>   — запустить таймер
#   timer_ctl.sh stop              — остановить и скрыть из Waybar
#   timer_ctl.sh toggle_pause      — пауза / продолжить
#   timer_ctl.sh status            — оставшиеся секунды и состояние (JSON)
#   timer_ctl.sh waybar            — JSON для custom/timer в Waybar
# ==============================================================================

set -u

CACHE_DIR="${XDG_CACHE_HOME:-$HOME/.cache}"
STATE_FILE="$CACHE_DIR/micro_timer.json"
mkdir -p "$CACHE_DIR"

python3 - "$STATE_FILE" "$@" <<'PYEOF'
import json
import os
import subprocess
import sys
import time

STATE_FILE = sys.argv[1]
args = sys.argv[2:]
cmd = args[0] if args else "waybar"


def load_state():
    if os.path.isfile(STATE_FILE):
        try:
            return json.load(open(STATE_FILE))
        except Exception:
            pass
    return {"state": "idle", "end": 0, "remaining": 0, "notified": False}


def save_state(st):
    with open(STATE_FILE, "w") as f:
        json.dump(st, f)


def fmt_time(sec):
    sec = max(0, int(sec))
    h, rem = divmod(sec, 3600)
    m, s = divmod(rem, 60)
    if h > 0:
        return f"{h:02d}:{m:02d}:{s:02d}"
    return f"{m:02d}:{s:02d}"


def notify_done():
    subprocess.Popen(
        [
            "notify-send",
            "-u", "critical",
            "-a", "Таймер",
            "-i", "alarm-symbolic",
            "⏱ Время вышло!",
            "Таймер завершил отсчёт",
            "-t", "6000",
        ],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    # Лёгкий звуковой сигнал, если есть paplay / bell
    for snd in (
        "/usr/share/sounds/freedesktop/stereo/complete.oga",
        "/usr/share/sounds/freedesktop/stereo/alarm-clock-elapsed.oga",
    ):
        if os.path.isfile(snd):
            subprocess.Popen(["paplay", snd], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            break


def main():
    st = load_state()
    now = time.time()

    if cmd == "start":
        secs = int(args[1]) if len(args) > 1 and args[1].isdigit() else 300
        if secs <= 0:
            secs = 60
        st = {"state": "running", "end": now + secs, "remaining": secs, "notified": False}
        save_state(st)
        print(f"Timer started: {fmt_time(secs)}")

    elif cmd == "stop":
        st = {"state": "idle", "end": 0, "remaining": 0, "notified": False}
        save_state(st)
        print("Timer stopped")

    elif cmd == "toggle_pause":
        if st.get("state") == "running":
            rem = max(0, int(round(st.get("end", 0) - now)))
            st = {"state": "paused", "end": 0, "remaining": rem, "notified": False}
            save_state(st)
        elif st.get("state") == "paused":
            rem = max(1, int(st.get("remaining", 0)))
            st = {"state": "running", "end": now + rem, "remaining": rem, "notified": False}
            save_state(st)
        else:
            # Быстрый старт на 5 минут по ЛКМ на микротаймер ⏱ в Waybar
            st = {"state": "running", "end": now + 300, "remaining": 300, "notified": False}
            save_state(st)

    elif cmd == "status":
        state = st.get("state", "idle")
        rem = 0
        if state == "running":
            rem = max(0, int(round(st.get("end", 0) - now)))
            if rem == 0:
                state = "idle"
        elif state == "paused":
            rem = max(0, int(st.get("remaining", 0)))
        print(json.dumps({"state": state, "remaining": rem, "formatted": fmt_time(rem)}))

    elif cmd == "waybar":
        state = st.get("state", "idle")
        if state == "running":
            rem = int(round(st.get("end", 0) - now))
            if rem <= 0:
                if not st.get("notified"):
                    notify_done()
                st = {"state": "idle", "end": 0, "remaining": 0, "notified": True}
                save_state(st)
                print(json.dumps({
                    "text": "⏱",
                    "tooltip": "Микротаймер\nЛКМ: старт 5 мин\nНастроить: клик по часам",
                    "class": "idle",
                }))
            else:
                cls = "urgent" if rem <= 10 else "running"
                print(json.dumps({
                    "text": f"⏱ {fmt_time(rem)}",
                    "tooltip": "Таймер активен\nЛКМ: пауза/продолжить\nПКМ: остановить",
                    "class": cls,
                }))
        elif state == "paused":
            rem = max(0, int(st.get("remaining", 0)))
            print(json.dumps({
                "text": f"⏸ {fmt_time(rem)}",
                "tooltip": "Таймер на паузе\nЛКМ: продолжить\nПКМ: остановить",
                "class": "paused",
            }))
        else:
            print(json.dumps({
                "text": "⏱",
                "tooltip": "Микротаймер\nЛКМ: старт 5 мин\nНастроить: клик по часам",
                "class": "idle",
            }))


if __name__ == "__main__":
    main()
PYEOF
