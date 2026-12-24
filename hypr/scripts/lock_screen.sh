#!/usr/bin/env bash
# ==============================================================================
# lock_screen.sh — Запуск кастомного экрана блокировки (hyprlock)
#   lock_screen.sh        — немедленная блокировка (Win+L / кнопка в настройках)
#   lock_screen.sh --boot — автоблокировка при старте Hyprland (только если включён SDDM autologin)
# ==============================================================================

if [[ "${1:-}" == "--boot" ]]; then
    # Запускаем при старте только если настроен наш SDDM autologin (чтобы не вводить пароль дважды!)
    [[ ! -f "/etc/sddm.conf.d/zz-hyprlock-autologin.conf" ]] && exit 0
    # Короткая пауза, чтобы swaybg успел отрисовать обои под размытие hyprlock
    sleep 0.35
fi

if command -v hyprlock &>/dev/null; then
    pgrep -x hyprlock &>/dev/null && exit 0
    exec hyprlock --immediate
elif command -v swaylock &>/dev/null; then
    exec swaylock -f -c 0a0a0f
else
    loginctl lock-session 2>/dev/null || true
fi
