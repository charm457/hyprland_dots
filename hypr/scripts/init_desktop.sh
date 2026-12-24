#!/usr/bin/env bash
# ==============================================================================
# init_desktop.sh — Безопасный автозапуск компонентов рабочего стола
# Работает как на чистой установке, так и на готовой системе
# ==============================================================================

HYPR_DIR="${XDG_CONFIG_HOME:-$HOME/.config}/hypr"
CACHE_DIR="${XDG_CACHE_HOME:-$HOME/.cache}"
WALLPAPERS_DIR="$HOME/wallpapers"
mkdir -p "$CACHE_DIR"

# 1. Запуск Polkit агента аутентификации (проверяем популярные пути)
start_polkit() {
    local agents=(
        "/usr/lib/polkit-gnome/polkit-gnome-authentication-agent-1"
        "/usr/libexec/polkit-gnome-authentication-agent-1"
        "/usr/lib/hyprpolkitagent/hyprpolkitagent"
        "/usr/lib/polkit-kde-authentication-agent-1"
        "/usr/lib/mate-polkit/polkit-mate-authentication-agent-1"
        "/usr/bin/lxpolkit"
    )

    for agent in "${agents[@]}"; do
        if [[ -x "$agent" ]]; then
            pkill -f "$(basename "$agent")" 2>/dev/null || true
            "$agent" &
            return 0
        fi
    done
}

# 2. Инициализация обоев с защитой от сбоев
start_wallpaper() {
    pkill swaybg 2>/dev/null || true
    sleep 0.2

    local wp=""

    # Проверяем кэш
    if [[ -f "$CACHE_DIR/current_wallpaper" ]]; then
        local cached
        cached=$(cat "$CACHE_DIR/current_wallpaper")
        if [[ -f "$cached" ]]; then
            wp="$cached"
        fi
    fi

    # Проверяем папку ~/wallpapers/
    if [[ -z "$wp" && -d "$WALLPAPERS_DIR" ]]; then
        wp=$(find "$WALLPAPERS_DIR" -maxdepth 1 -type f \( -iname "*.png" -o -iname "*.jpg" -o -iname "*.jpeg" -o -iname "*.webp" \) 2>/dev/null | head -n 1)
    fi

    if [[ -n "$wp" && -f "$wp" ]]; then
        echo "$wp" > "$CACHE_DIR/current_wallpaper"
        swaybg -i "$wp" -m stretch &
    else
        # Безопасный фоллбэк: стильный черный сплошной фон
        swaybg -c "#0a0a0a" &
    fi
}

# 3. Инициализация активной темы / профиля
init_theme() {
    local active_profile=""
    if [[ -f "$CACHE_DIR/active_profile" ]]; then
        active_profile=$(tr -d '[:space:]' < "$CACHE_DIR/active_profile")
    fi

    local cur=""
    if [[ -f "$CACHE_DIR/sidebar_theme" ]]; then
        cur=$(tr -d '[:space:]' < "$CACHE_DIR/sidebar_theme")
    fi

    # Фолбэк для пустого кэша с учётом активного профиля
    if [[ -z "$cur" ]]; then
        if [[ "$active_profile" == "macos" ]]; then
            cur="macos_glass"
        else
            cur="black_solid"
        fi
    fi

    local cat="${cur%%_*}"
    local sub="${cur#*_}"
    if [[ -z "$cat" || -z "$sub" || "$cat" == "$sub" ]]; then
        if [[ "$active_profile" == "macos" ]]; then
            cat="macos"
            sub="glass"
        else
            cat="black"
            sub="solid"
        fi
    fi

    "$HYPR_DIR/scripts/theme_ctl.sh" set "$cat" "$sub" &>/dev/null || true

    # Если включена пользовательская палитра из Центра Управления — применяем поверх
    if [[ -f "$CACHE_DIR/custom_theme.json" ]] && grep -q '"enabled": true' "$CACHE_DIR/custom_theme.json" 2>/dev/null; then
        "$HYPR_DIR/scripts/custom_theme_ctl.sh" apply "$(cat "$CACHE_DIR/custom_theme.json")" &>/dev/null || true
    fi
}

# Запуск служб
start_polkit &
start_wallpaper &
"$HYPR_DIR/scripts/lock_screen.sh" --boot &
init_theme
"$HYPR_DIR/scripts/monitor_ctl.sh" auto &>/dev/null || true
"$HYPR_DIR/scripts/window_mode.sh" init &>/dev/null || true

# Сетевой апплет
if command -v nm-applet &>/dev/null; then
    pkill nm-applet 2>/dev/null || true
    nm-applet --indicator &
fi

# Уведомления (Dunst / Mako / SwayNC)
if command -v dunst &>/dev/null; then
    pkill dunst 2>/dev/null || true
    dunst &
elif command -v mako &>/dev/null; then
    pkill mako 2>/dev/null || true
    mako &
elif command -v swaync &>/dev/null; then
    pkill swaync 2>/dev/null || true
    swaync &
fi

# Панель Waybar (строго один экземпляр)
killall -9 waybar 2>/dev/null || pkill -9 -x waybar 2>/dev/null || true
sleep 0.3
waybar &

# Боковая панель Sidebar и фоновый демон Центра Управления (мгновенное открытие по клику на часы)
if [[ -f "$HYPR_DIR/sidebar/sidebar.py" ]]; then
    pkill -f "sidebar.py" 2>/dev/null || true
    sleep 1.0
    python3 "$HYPR_DIR/sidebar/sidebar.py" &>> /tmp/sidebar.log &
fi
if [[ -f "$HYPR_DIR/scripts/clock_center.py" ]]; then
    if [[ -f "$CACHE_DIR/clock_center.pid" ]]; then
        kill "$(cat "$CACHE_DIR/clock_center.pid")" 2>/dev/null || true
        rm -f "$CACHE_DIR/clock_center.pid"
    fi
    python3 "$HYPR_DIR/scripts/clock_center.py" &>> /tmp/clock_center.log &
fi
if [[ -f "$HYPR_DIR/scripts/auto_layout.py" ]]; then
    if [[ -f "$CACHE_DIR/auto_layout.pid" ]]; then
        kill "$(cat "$CACHE_DIR/auto_layout.pid")" 2>/dev/null || true
        rm -f "$CACHE_DIR/auto_layout.pid"
    fi
    python3 "$HYPR_DIR/scripts/auto_layout.py" &>> /tmp/auto_layout.log &
fi
if [[ -f "$HYPR_DIR/scripts/snow_overlay.py" && -f "$CACHE_DIR/snow_config.json" ]] && grep -q '"enabled": true' "$CACHE_DIR/snow_config.json" 2>/dev/null; then
    (
        # Ждём завершения hyprlock на старте, чтобы snow_overlay гарантированно появился после разблокировки
        sleep 0.8
        while pgrep -x hyprlock &>/dev/null; do
            sleep 0.4
        done
        sleep 0.3
        if [[ -f "$CACHE_DIR/snow_overlay.pid" ]]; then
            kill "$(cat "$CACHE_DIR/snow_overlay.pid")" 2>/dev/null || true
            rm -f "$CACHE_DIR/snow_overlay.pid"
        fi
        python3 "$HYPR_DIR/scripts/snow_overlay.py" &>> /tmp/snow_overlay.log &
    ) &
fi
