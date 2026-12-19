#!/usr/bin/env bash
# Проксирует клик по часам Waybar на полноэкранный всплывающий Центр Управления
DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
if [[ -x "$DIR/clock_center_toggle.sh" ]]; then
    exec bash "$DIR/clock_center_toggle.sh" "$@"
else
    exec bash "$HOME/.config/hypr/scripts/clock_center_toggle.sh" "$@"
fi
