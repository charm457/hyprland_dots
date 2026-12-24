#!/usr/bin/env bash
# ==============================================================================
# setup_boot_lock.sh — Включает/выключает наш hyprlock вместо экрана входа SDDM
# Использование:
#   sudo bash setup_boot_lock.sh enable [username]
#   sudo bash setup_boot_lock.sh disable
# ==============================================================================

set -euo pipefail

ACTION="${1:-enable}"
TARGET_USER="${2:-${SUDO_USER:-$USER}}"
CONF_PATH="/etc/sddm.conf.d/zz-hyprlock-autologin.conf"

if [[ $EUID -ne 0 ]]; then
    echo "Запустите с sudo: sudo bash $0 $ACTION $TARGET_USER"
    exit 1
fi

if [[ "$ACTION" == "disable" ]]; then
    rm -f "$CONF_PATH"
    echo "✔ SDDM autologin отключён — возвращён стандартный экран входа SDDM."
    exit 0
fi

mkdir -p /etc/sddm.conf.d
cat > "$CONF_PATH" <<EOF
# Авто-вход в Hyprland с немедленной блокировкой через наш кастомный hyprlock
[Autologin]
User=${TARGET_USER}
Session=hyprland
Relogin=false
EOF

# Авторазблокировка gnome-keyring при вводе пароля в hyprlock (убирает окно "Ваша связка ключей не была разблокирована")
if [[ -f /etc/pam.d/hyprlock ]] && ! grep -q "pam_gnome_keyring.so" /etc/pam.d/hyprlock; then
    echo "auth        optional    pam_gnome_keyring.so" >> /etc/pam.d/hyprlock
    echo "✔ Добавлена авторазблокировка gnome-keyring в /etc/pam.d/hyprlock"
fi

echo "✔ Включён авто-вход SDDM для '${TARGET_USER}' -> Hyprland + наш hyprlock при старте!"
echo "  Файл: $CONF_PATH"
echo "  Для отката: sudo bash $0 disable"
