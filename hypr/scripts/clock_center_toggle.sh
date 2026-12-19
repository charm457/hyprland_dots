#!/usr/bin/env bash
# ==============================================================================
# clock_center_toggle.sh — Открыть/закрыть полноэкранный Центр Управления из часов
# Поверх всех окон, но не поверх Waybar, без сдвига открытых окон!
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
        kill "$PID" 2>/dev/null || true
        rm -f "$PID_FILE"
        exit 0
    fi
    rm -f "$PID_FILE"
fi

if [[ -f "$SCRIPT" ]]; then
    python3 "$SCRIPT" &>> /tmp/clock_center.log &
fi
