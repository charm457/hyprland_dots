#!/usr/bin/env bash
# ==============================================================================
# window_mode.sh — Управление режимами окон:
# 1. Обычный (Tiling)   — Строгий тайлинг, окна автоматически разделяются,
#                         все новые окна открываются только обычными.
# 2. Свободный (Floating) — Плавающие окна как в Windows, свободное перемещение
#                         и изменение размера, новые окна открываются плавающими.
# ==============================================================================

CACHE_DIR="${XDG_CACHE_HOME:-$HOME/.cache}"
MODE_FILE="$CACHE_DIR/hypr_window_mode"
LANG_FILE="$CACHE_DIR/dots_lang"
mkdir -p "$CACHE_DIR"

APP_LANG="ru"
[[ -f "$LANG_FILE" ]] && APP_LANG=$(cat "$LANG_FILE")

get_mode() {
    if [[ -f "$MODE_FILE" ]]; then
        cat "$MODE_FILE"
    else
        echo "tiling"
    fi
}

stop_infinite_canvas() {
    local pid_file="$CACHE_DIR/infinite_canvas.pid"
    if [[ -f "$pid_file" ]]; then
        kill "$(cat "$pid_file")" 2>/dev/null || true
        rm -f "$pid_file"
    fi
    hyprctl eval 'hl.config({ cursor = { zoom_factor = 1.0 } })' &>/dev/null || true
}

start_infinite_canvas() {
    stop_infinite_canvas
    local script="${XDG_CONFIG_HOME:-$HOME/.config}/hypr/scripts/infinite_canvas.py"
    [[ ! -f "$script" ]] && script="$HOME/hyprland_dots/hypr/scripts/infinite_canvas.py"
    if [[ -f "$script" ]]; then
        if command -v hyprctl &>/dev/null; then
            hyprctl dispatch "hl.dsp.exec_cmd(\"python3 $script\")" &>/dev/null || nohup python3 "$script" &>> /tmp/infinite_canvas.log </dev/null &
        else
            nohup python3 "$script" &>> /tmp/infinite_canvas.log </dev/null &
        fi
    fi
}

set_tiling() {
    echo "tiling" > "$MODE_FILE"
    stop_infinite_canvas

    # Снимаем fullscreen если был
    hyprctl dispatch fullscreen 0 &>/dev/null || true

    # Гарантируем, что ВСЕ новые окна открываются ТОЛЬКО обычными (тайловыми)
    hyprctl keyword windowrule "match:class .*, tile on" &>/dev/null || true

    # Все текущие открытые окна переводим в тайлинг (Lua IPC + fallback)
    if command -v jq &>/dev/null; then
        hyprctl clients -j 2>/dev/null | jq -r '.[] | .address' | while read -r addr; do
            if [[ -n "$addr" && "$addr" != "null" ]]; then
                hyprctl eval "hl.dispatch(hl.dsp.window.float({ window = \"address:$addr\", float = false }))" &>/dev/null || \
                    hyprctl dispatch settiled "address:$addr" &>/dev/null || true
            fi
        done
    fi

    # Исключения для системных диалогов сохраняем в float
    hyprctl keyword windowrule "match:class ^(pavucontrol|blueman-manager|nm-connection-editor|wlogout|FileManager|yazi)$, float on" &>/dev/null || true
    hyprctl keyword windowrule "match:title ^(Open File|Save File|Choose Wallpaper)$, float on" &>/dev/null || true

    if command -v notify-send &>/dev/null; then
        if [[ "$APP_LANG" == "en" ]]; then
            notify-send -a "Window Mode" -i view-grid "Default Mode (Tiling)" "All windows strictly split and tile" -t 1800
        else
            notify-send -a "Режим окон" -i view-grid "Обычный режим (Тайлинг)" "Все окна открываются только обычными и разделяются" -t 1800
        fi
    fi
}

set_floating() {
    echo "infinite" > "$MODE_FILE"

    # Снимаем fullscreen если был
    hyprctl dispatch fullscreen 0 &>/dev/null || true

    # Гарантируем, что ВСЕ новые окна открываются свободно плавающими по центру
    hyprctl keyword windowrule "match:class .*, float on" &>/dev/null || true
    hyprctl keyword windowrule "match:class .*, center on" &>/dev/null || true

    # Все текущие открытые окна переводим в плавающий режим (Lua IPC + fallback)
    if command -v jq &>/dev/null; then
        hyprctl clients -j 2>/dev/null | jq -r '.[] | .address' | while read -r addr; do
            if [[ -n "$addr" && "$addr" != "null" ]]; then
                hyprctl eval "hl.dispatch(hl.dsp.window.float({ window = \"address:$addr\", float = true }))" &>/dev/null || \
                    hyprctl dispatch setfloating "address:$addr" &>/dev/null || true
            fi
        done
    fi

    start_infinite_canvas

    if command -v notify-send &>/dev/null; then
        if [[ "$APP_LANG" == "en" ]]; then
            notify-send -a "Window Mode" -i preferences-system-windows "∞ Infinite Canvas Mode" "Drag wallpaper to pan • Scroll/Pinch to zoom • Left tabs move & resize windows" -t 2400
        else
            notify-send -a "Режим окон" -i preferences-system-windows "∞ Бесконечный экран" "Тяни обои ЛКМ • Колёсико/тачпад — зум • Закладки слева — двигать и менять размер" -t 2400
        fi
    fi
}

toggle_single_window() {
    hyprctl dispatch togglefloating &>/dev/null || true
}

cycle_mode() {
    local cur
    cur=$(get_mode)
    if [[ "$cur" == "floating" || "$cur" == "windows" || "$cur" == "infinite" ]]; then
        set_tiling
    else
        set_floating
    fi
}

init_mode() {
    local cur
    cur=$(get_mode)
    if [[ "$cur" == "floating" || "$cur" == "windows" || "$cur" == "infinite" ]]; then
        set_floating
    else
        set_tiling
    fi
}

case "${1:-status}" in
    tiling|default)
        set_tiling
        ;;
    infinite|floating|free|windows)
        set_floating
        ;;
    cycle|toggle)
        cycle_mode
        ;;
    toggle_floating|float)
        toggle_single_window
        ;;
    init)
        init_mode
        ;;
    status)
        get_mode
        ;;
    *)
        echo "Использование: $0 [tiling | floating | cycle | toggle_floating | init | status]"
        exit 1
        ;;
esac
