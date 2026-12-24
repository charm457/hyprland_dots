#!/usr/bin/env bash
# ==============================================================================
# lock_screen.sh — Запуск кастомного экрана блокировки (hyprlock)
#   lock_screen.sh        — немедленная блокировка (Win+L / кнопка в настройках)
#   lock_screen.sh --boot — автоблокировка при старте Hyprland (только если включён SDDM autologin)
# ==============================================================================

CACHE_DIR="${XDG_CACHE_HOME:-$HOME/.cache}"
mkdir -p "$CACHE_DIR"

# Обновляем симлинк на текущие обои для фона hyprlock (надёжнее screenshot при старте!)
if [[ -f "$CACHE_DIR/current_wallpaper" ]]; then
    WP=$(cat "$CACHE_DIR/current_wallpaper")
    if [[ -f "$WP" ]]; then
        ln -sf "$WP" "$CACHE_DIR/lock_wallpaper"
    fi
fi

if [[ "${1:-}" == "--boot" ]]; then
    # Запускаем при старте только если настроен наш SDDM autologin
    [[ ! -f "/etc/sddm.conf.d/zz-hyprlock-autologin.conf" ]] && exit 0
    sleep 0.25
fi

if command -v hyprlock &>/dev/null; then
    pgrep -x hyprlock &>/dev/null && exit 0
    exec hyprlock --grace 0 --immediate-render --no-fade-in >> /tmp/hyprlock.log 2>&1
elif command -v swaylock &>/dev/null; then
    exec swaylock -f -c 0a0a0f
else
    loginctl lock-session 2>/dev/null || true
fi
