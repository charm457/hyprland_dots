#!/usr/bin/env bash
# ==============================================================================
# clock_center_toggle.sh — Мгновенное открытие/скрытие Центра Управления (SIGUSR1)
# ==============================================================================

export WAYLAND_DISPLAY="${WAYLAND_DISPLAY:-wayland-1}"
export XDG_RUNTIME_DIR="${XDG_RUNTIME_DIR:-/run/user/$(id -u)}"
export DBUS_SESSION_BUS_ADDRESS="${DBUS_SESSION_BUS_ADDRESS:-unix:path=/run/user/$(id -u)/bus}"
export GDK_BACKEND=wayland

PID_FILE="${XDG_CACHE_HOME:-$HOME/.cache}/clock_center.pid"
SCRIPT="${XDG_CONFIG_HOME:-$HOME/.config}/hypr/scripts/clock_center.py"
REPO_SCRIPT="$HOME/hyprland_dots/hypr/scripts/clock_center.py"

if [[ -f "$REPO_SCRIPT" && ( ! -f "$SCRIPT" || "$REPO_SCRIPT" -nt "$SCRIPT" ) ]]; then
    mkdir -p "$(dirname "$SCRIPT")"
    cp -f "$REPO_SCRIPT" "$SCRIPT"
    chmod +x "$SCRIPT"
fi

[[ ! -f "$SCRIPT" && -f "$REPO_SCRIPT" ]] && SCRIPT="$REPO_SCRIPT"

if [[ -f "$PID_FILE" ]]; then
    PID=$(cat "$PID_FILE")
    if kill -0 "$PID" 2>/dev/null; then
        # Если файл скрипта обновился — перезапускаем демон
        if [[ -f "$SCRIPT" && "$SCRIPT" -nt "$PID_FILE" ]]; then
            kill -9 "$PID" 2>/dev/null || true
            rm -f "$PID_FILE"
            sleep 0.15
            python3 "$SCRIPT" --show &>> /tmp/clock_center.log &
            exit 0
        fi
        # Мгновенное переключение видимости через SIGUSR1 (<10 мс!)
        kill -USR1 "$PID"
        exit 0
    fi
    rm -f "$PID_FILE"
fi

if [[ -f "$SCRIPT" ]]; then
    python3 "$SCRIPT" --show &>> /tmp/clock_center.log &
fi
