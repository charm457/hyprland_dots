#!/usr/bin/env bash
# ==============================================================================
# theme_ctl.sh — Контроллер стилей и тем оформления
# ==============================================================================

HYPR_DIR="${XDG_CONFIG_HOME:-$HOME/.config}/hypr"
WAYBAR_DIR="${XDG_CONFIG_HOME:-$HOME/.config}/waybar"
KITTY_DIR="${XDG_CONFIG_HOME:-$HOME/.config}/kitty"
CACHE_DIR="${XDG_CACHE_HOME:-$HOME/.cache}"
THEME_CACHE="$CACHE_DIR/sidebar_theme"
WALLPAPER_CACHE="$CACHE_DIR/current_wallpaper"

mkdir -p "$CACHE_DIR"

get_current_theme() {
    if [[ -f "$THEME_CACHE" ]]; then
        cat "$THEME_CACHE"
    else
        echo "black_solid"
    fi
}

menu_icon() {
    local cur
    cur=$(get_current_theme)
    if [[ "$cur" == macos* ]]; then
        echo ""
    elif [[ "$cur" == cyber* || "$cur" == "cybrcore" ]]; then
        echo "󰊠"
    elif [[ "$cur" == white* ]]; then
        echo "󰄛"
    else
        echo "󰣇"
    fi
}

apply_theme() {
    local category="$1"
    local substyle="$2"
    local theme_key="${category}_${substyle}"

    local hypr_theme="$HYPR_DIR/themes/$category/$substyle.conf"
    local waybar_theme="$WAYBAR_DIR/themes/${theme_key}.css"
    local kitty_theme="$KITTY_DIR/themes/${theme_key}.conf"

    if [[ ! -f "$hypr_theme" ]]; then
        echo "Ошибка: конфиг Hyprland не найден: $hypr_theme"
        return 1
    fi

    # 1. Hyprland конфиг темы (поддержка классического .conf и нового Lua формата в Hyprland 0.57+)
    cp "$hypr_theme" "$HYPR_DIR/current_theme.conf"
    local hypr_theme_lua="$HYPR_DIR/themes/$category/$substyle.lua"
    if [[ -f "$hypr_theme_lua" ]]; then
        cp -f "$hypr_theme_lua" "$HYPR_DIR/current_theme.lua"
    fi
    if command -v hyprctl &>/dev/null; then
        hyprctl reload &>/dev/null
    fi

    # 2. Waybar CSS (копируем файл целиком, чтобы GTK не кэшировал импорты)
    # При смене подтемы меняем ТОЛЬКО style.css, waybar config остаётся от текущего профиля
    if [[ -f "$waybar_theme" ]]; then
        cp -f "$waybar_theme" "$WAYBAR_DIR/style.css"
        # Перезагрузка стилей: SIGUSR2 для reload конфига+стилей, с фолбэком на рестарт
        if pgrep -x waybar &>/dev/null; then
            pkill -SIGUSR2 -x waybar 2>/dev/null || {
                # Фолбэк: полный перезапуск если сигнал не сработал
                killall -9 waybar 2>/dev/null || pkill -9 -x waybar 2>/dev/null || true
                sleep 0.3
                nohup waybar </dev/null &>/dev/null &
            }
        else
            nohup waybar </dev/null &>/dev/null &
        fi
    fi

    # 3. Kitty конфиг темы (копируем файл напрямую, исключая сбои относительных путей)
    if [[ -f "$kitty_theme" ]]; then
        cp -f "$kitty_theme" "$KITTY_DIR/theme.conf"
        # 1. Мгновенное обновление через remote-control
        kitty @ set-colors --all "$KITTY_DIR/theme.conf" &>/dev/null || true
        # 2. Сигнал SIGUSR1 всем запущенным процессам Kitty
        pkill -SIGUSR1 -x kitty 2>/dev/null || true
        pkill -SIGUSR1 -f kitty 2>/dev/null || true
    fi

    # 4. Сохраняем активную тему
    echo "$theme_key" > "$THEME_CACHE"

    # 5. Уведомление
    local lang_cache="$CACHE_DIR/dots_lang"
    local app_lang="ru"
    [[ -f "$lang_cache" ]] && app_lang=$(cat "$lang_cache")

    if command -v notify-send &>/dev/null; then
        if [[ "$app_lang" == "en" ]]; then
            notify-send -a "Theme Controller" -i preferences-desktop-theme "Theme Applied: ${category^}" "Style: ${substyle^}" -t 2000
        else
            notify-send -a "Стиль оформления" -i preferences-desktop-theme "Стиль: ${category^}" "Подстиль: ${substyle^}" -t 2000
        fi
    fi

    echo "Theme applied: $theme_key"
}

case "${1:-get}" in
    set)
        apply_theme "$2" "$3" "$4"
        ;;
    get)
        get_current_theme
        ;;
    menu_icon)
        menu_icon
        ;;
    list)
        echo "Доступные стили:"
        echo "  black  -> solid, stealth, glass"
        echo "  white  -> clean, glass, latte"
        echo "  macos  -> glass, dark, light"
        echo "  cyber  -> neon, nord"
        ;;
    *)
        echo "Использование: $0 [set <категория> <подстиль> [--with-wallpaper] | get | menu_icon | list]"
        exit 1
        ;;
esac
