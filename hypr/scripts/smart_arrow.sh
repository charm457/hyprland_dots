#!/usr/bin/env bash
# ==============================================================================
# smart_arrow.sh — Умные стрелки Win + Вверх / Вниз:
#   - В режиме «∞ Бесконечный экран»: Win+Up приближает, Win+Down отдаляет (камеру, без изменения размера окон)
#   - В обычном режиме (Тайлинг): переключает фокус окон вверх / вниз
# ==============================================================================

DIR="${1:-up}"
CACHE_DIR="${XDG_CACHE_HOME:-$HOME/.cache}"
MODE_FILE="$CACHE_DIR/hypr_window_mode"
PID_FILE="$CACHE_DIR/infinite_canvas.pid"
CMD_FILE="$CACHE_DIR/infinite_canvas.cmd"

CUR_MODE="tiling"
[[ -f "$MODE_FILE" ]] && CUR_MODE=$(tr -d '[:space:]' < "$MODE_FILE")

if [[ "$CUR_MODE" == "infinite" && -f "$PID_FILE" ]] && kill -0 "$(cat "$PID_FILE")" 2>/dev/null; then
    if [[ "$DIR" == "up" ]]; then
        echo "zoom_in" > "$CMD_FILE"
    else
        echo "zoom_out" > "$CMD_FILE"
    fi
    kill -USR1 "$(cat "$PID_FILE")" 2>/dev/null || true
    exit 0
fi

# Обычный режим — фокус вверх / вниз
hyprctl eval "hl.dispatch(hl.dsp.focus({ direction = \"$DIR\" }))" &>/dev/null || \
    hyprctl dispatch movefocus "${DIR:0:1}" &>/dev/null || true
