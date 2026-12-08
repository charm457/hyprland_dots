#!/usr/bin/env bash
# ==============================================================================
# monitor_ctl.sh — Управление двумя мониторами в Hyprland
# Режимы:
#   external_primary — Внешний главный (вкладки 1..9 там, на ноуте только 10)
#   mirror           — Транслировать экран ноутбука на внешний (дублирование)
#   extend           — Расширенный (два независимых экрана)
#   external_only    — Только внешний монитор
#   laptop_only      — Только экран ноутбука
#   auto             — Автоматический подбор масштаба внешнего монитора под ноут
# ==============================================================================

set -u

HYPR_DIR="${XDG_CONFIG_HOME:-$HOME/.config}/hypr"
CACHE_DIR="${XDG_CACHE_HOME:-$HOME/.cache}"
STATE_FILE="$CACHE_DIR/monitor_state.json"
MON_CONF="$HYPR_DIR/monitors.conf"
MON_LUA="$HYPR_DIR/monitors.lua"
mkdir -p "$HYPR_DIR" "$CACHE_DIR"

python3 - "$@" <<'PYEOF'
import json
import os
import subprocess
import sys

HYPR_DIR = os.path.join(os.environ.get("XDG_CONFIG_HOME", os.path.expanduser("~/.config")), "hypr")
CACHE_DIR = os.environ.get("XDG_CACHE_HOME", os.path.expanduser("~/.cache"))
STATE_FILE = os.path.join(CACHE_DIR, "monitor_state.json")
MON_CONF = os.path.join(HYPR_DIR, "monitors.conf")
MON_LUA = os.path.join(HYPR_DIR, "monitors.lua")


def run_cmd(args):
    try:
        return subprocess.check_output(args, stderr=subprocess.DEVNULL, timeout=3).decode().strip()
    except Exception:
        return ""


def hyprctl(*args):
    try:
        subprocess.run(["hyprctl", *args], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=3)
    except Exception:
        pass


def get_monitors():
    raw = run_cmd(["hyprctl", "monitors", "all", "-j"])
    if not raw:
        return []
    try:
        return json.loads(raw)
    except Exception:
        return []


def classify_monitors(monitors):
    laptop = None
    externals = []
    for m in monitors:
        name = m.get("name", "")
        if name.startswith(("eDP", "LVDS", "DSI")):
            if laptop is None:
                laptop = m
            else:
                externals.append(m)
        else:
            externals.append(m)
    if laptop is None and monitors:
        laptop = monitors[0]
        externals = monitors[1:]
    ext = externals[0] if externals else None
    return laptop, ext, externals


def recommend_scale(laptop, ext):
    """Подбирает масштаб внешнего монитора так, чтобы размер интерфейса совпадал с ноутбуком."""
    if not ext:
        return "1"
    w = ext.get("width", 1920)
    lw = laptop.get("width", 1920) if laptop else 1920
    if lw <= 0:
        lw = 1920
    ratio = w / lw
    if ratio >= 1.9:
        return "2"
    elif ratio >= 1.5:
        return "1.5"
    elif ratio >= 1.25:
        return "1.25"
    return "1"


def load_state():
    if os.path.isfile(STATE_FILE):
        try:
            with open(STATE_FILE, "r") as f:
                return json.load(f)
        except Exception:
            pass
    return {"mode": "extend", "ext_scale": "auto", "laptop_scale": "1"}


def save_state(state):
    try:
        with open(STATE_FILE, "w") as f:
            json.dump(state, f, indent=2, ensure_ascii=False)
    except Exception:
        pass


def write_configs(mode, laptop_name, ext_name, ext_scale, laptop_scale):
    conf_lines = [
        "# Автоматически сгенерировано monitor_ctl.sh",
        f"# mode={mode} laptop={laptop_name} ext={ext_name} ext_scale={ext_scale} laptop_scale={laptop_scale}",
        "",
    ]
    lua_lines = [
        "-- Автоматически сгенерировано monitor_ctl.sh (Hyprland Lua v0.57+)",
        f"-- mode={mode} laptop={laptop_name} ext={ext_name}",
        "",
    ]

    def lua_scale_val(s):
        return '"auto"' if str(s) == "auto" else str(s)

    if mode == "mirror" and ext_name:
        conf_lines.append(f"monitor = {laptop_name}, preferred, 0x0, {laptop_scale}")
        conf_lines.append(f"monitor = {ext_name}, preferred, auto, {ext_scale}, mirror, {laptop_name}")

        lua_lines.append(
            f'hl.monitor({{ output = "{laptop_name}", mode = "preferred", position = "0x0", scale = {lua_scale_val(laptop_scale)} }})'
        )
        lua_lines.append(
            f'hl.monitor({{ output = "{ext_name}", mode = "preferred", position = "auto", scale = {lua_scale_val(ext_scale)}, mirror = "{laptop_name}" }})'
        )

    elif mode == "external_primary" and ext_name:
        conf_lines.append(f"monitor = {ext_name}, preferred, 0x0, {ext_scale}")
        conf_lines.append(f"monitor = {laptop_name}, preferred, auto-right, {laptop_scale}")
        conf_lines.append("")
        conf_lines.append("# Вкладки 1..9 на главном внешнем мониторе, на ноутбуке закреплена только одна (10)")
        conf_lines.append(f"workspace = 1, monitor:{ext_name}, default:true")
        for ws in range(2, 10):
            conf_lines.append(f"workspace = {ws}, monitor:{ext_name}")
        conf_lines.append(f"workspace = 10, monitor:{laptop_name}, default:true, persistent:true")

        lua_lines.append(
            f'hl.monitor({{ output = "{ext_name}", mode = "preferred", position = "0x0", scale = {lua_scale_val(ext_scale)} }})'
        )
        lua_lines.append(
            f'hl.monitor({{ output = "{laptop_name}", mode = "preferred", position = "auto-right", scale = {lua_scale_val(laptop_scale)} }})'
        )
        lua_lines.append(f'hl.workspace_rule({{ workspace = "1", monitor = "{ext_name}", default = true }})')
        for ws in range(2, 10):
            lua_lines.append(f'hl.workspace_rule({{ workspace = "{ws}", monitor = "{ext_name}" }})')
        lua_lines.append(
            f'hl.workspace_rule({{ workspace = "10", monitor = "{laptop_name}", default = true, persistent = true }})'
        )

    elif mode == "external_only" and ext_name:
        conf_lines.append(f"monitor = {ext_name}, preferred, 0x0, {ext_scale}")
        conf_lines.append(f"monitor = {laptop_name}, disable")

        lua_lines.append(
            f'hl.monitor({{ output = "{ext_name}", mode = "preferred", position = "0x0", scale = {lua_scale_val(ext_scale)} }})'
        )
        lua_lines.append(f'hl.monitor({{ output = "{laptop_name}", disabled = true }})')

    elif mode == "laptop_only":
        conf_lines.append(f"monitor = {laptop_name}, preferred, 0x0, {laptop_scale}")
        if ext_name:
            conf_lines.append(f"monitor = {ext_name}, disable")

        lua_lines.append(
            f'hl.monitor({{ output = "{laptop_name}", mode = "preferred", position = "0x0", scale = {lua_scale_val(laptop_scale)} }})'
        )
        if ext_name:
            lua_lines.append(f'hl.monitor({{ output = "{ext_name}", disabled = true }})')

    else:  # extend
        conf_lines.append(f"monitor = {laptop_name}, preferred, 0x0, {laptop_scale}")
        if ext_name:
            conf_lines.append(f"monitor = {ext_name}, preferred, auto-right, {ext_scale}")
        else:
            conf_lines.append(f"monitor = , preferred, auto, {ext_scale}")

        lua_lines.append(
            f'hl.monitor({{ output = "{laptop_name}", mode = "preferred", position = "0x0", scale = {lua_scale_val(laptop_scale)} }})'
        )
        if ext_name:
            lua_lines.append(
                f'hl.monitor({{ output = "{ext_name}", mode = "preferred", position = "auto-right", scale = {lua_scale_val(ext_scale)} }})'
            )
        else:
            lua_lines.append(
                f'hl.monitor({{ output = "", mode = "preferred", position = "auto", scale = {lua_scale_val(ext_scale)} }})'
            )

    with open(MON_CONF, "w") as f:
        f.write("\n".join(conf_lines) + "\n")
    with open(MON_LUA, "w") as f:
        f.write("\n".join(lua_lines) + "\n")


def apply_mode(mode, ext_scale, laptop_scale):
    monitors = get_monitors()
    laptop, ext, _ = classify_monitors(monitors)
    laptop_name = laptop["name"] if laptop else "eDP-1"
    ext_name = ext["name"] if ext else ""

    eff_ext_scale = recommend_scale(laptop, ext) if ext_scale == "auto" else str(ext_scale)
    eff_lap_scale = str(laptop_scale or "1")

    write_configs(mode, laptop_name, ext_name, eff_ext_scale, eff_lap_scale)
    save_state({
        "mode": mode,
        "ext_scale": str(ext_scale),
        "effective_ext_scale": eff_ext_scale,
        "laptop_scale": eff_lap_scale,
        "laptop": laptop_name,
        "external": ext_name,
    })

    # Мгновенное применение через hyprctl
    if mode == "mirror" and ext_name:
        hyprctl("keyword", "monitor", f"{laptop_name},preferred,0x0,{eff_lap_scale}")
        hyprctl("keyword", "monitor", f"{ext_name},preferred,auto,{eff_ext_scale},mirror,{laptop_name}")
    elif mode == "external_primary" and ext_name:
        hyprctl("keyword", "monitor", f"{ext_name},preferred,0x0,{eff_ext_scale}")
        hyprctl("keyword", "monitor", f"{laptop_name},preferred,auto-right,{eff_lap_scale}")
        hyprctl("keyword", "workspace", f"1,monitor:{ext_name},default:true")
        for ws in range(2, 10):
            hyprctl("keyword", "workspace", f"{ws},monitor:{ext_name}")
        hyprctl("keyword", "workspace", f"10,monitor:{laptop_name},default:true,persistent:true")
        # Переносим открытые рабочие столы 1..9 на внешний, 10 — на ноут
        for ws in range(1, 10):
            hyprctl("dispatch", "moveworkspacetomonitor", f"{ws} {ext_name}")
        hyprctl("dispatch", "moveworkspacetomonitor", f"10 {laptop_name}")
        hyprctl("dispatch", "focusmonitor", laptop_name)
        hyprctl("dispatch", "workspace", "10")
        hyprctl("dispatch", "focusmonitor", ext_name)
        hyprctl("dispatch", "workspace", "1")
    elif mode == "external_only" and ext_name:
        hyprctl("keyword", "monitor", f"{ext_name},preferred,0x0,{eff_ext_scale}")
        hyprctl("keyword", "monitor", f"{laptop_name},disable")
    elif mode == "laptop_only":
        hyprctl("keyword", "monitor", f"{laptop_name},preferred,0x0,{eff_lap_scale}")
        if ext_name:
            hyprctl("keyword", "monitor", f"{ext_name},disable")
    else:  # extend
        hyprctl("keyword", "monitor", f"{laptop_name},preferred,0x0,{eff_lap_scale}")
        if ext_name:
            hyprctl("keyword", "monitor", f"{ext_name},preferred,auto-right,{eff_ext_scale}")
            # Снимаем жёсткую привязку workspace 10 к ноуту, если была
            hyprctl("keyword", "workspace", f"10,monitor:{laptop_name},persistent:false")

    # Перезапускаем обои swaybg, чтобы растянулись на новый масштаб
    wp_cache = os.path.join(CACHE_DIR, "current_wallpaper")
    if os.path.isfile(wp_cache):
        wp = open(wp_cache).read().strip()
        if wp and os.path.isfile(wp):
            subprocess.Popen(
                f'pkill swaybg 2>/dev/null; sleep 0.15; nohup swaybg -i "{wp}" -m stretch </dev/null &>/dev/null &',
                shell=True,
                start_new_session=True,
            )

    # Уведомление
    lang_file = os.path.join(CACHE_DIR, "dots_lang")
    lang = open(lang_file).read().strip() if os.path.isfile(lang_file) else "ru"
    titles = {
        "external_primary": ("Внешний монитор — главный" if lang == "ru" else "External Monitor Primary"),
        "mirror": ("Трансляция (Дублирование)" if lang == "ru" else "Mirror Display"),
        "extend": ("Расширенный экран" if lang == "ru" else "Extended Display"),
        "external_only": ("Только внешний монитор" if lang == "ru" else "External Only"),
        "laptop_only": ("Только ноутбук" if lang == "ru" else "Laptop Only"),
    }
    title = titles.get(mode, mode)
    body = f"{ext_name or laptop_name}: scale {eff_ext_scale}x"
    subprocess.Popen(
        ["notify-send", "-a", "Monitors", "-i", "video-display", title, body, "-t", "2200"],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    print(f"Applied mode={mode}, ext_scale={eff_ext_scale}, laptop_scale={eff_lap_scale}")


def main():
    args = sys.argv[1:]
    cmd = args[0] if args else "status"

    if cmd == "status":
        monitors = get_monitors()
        laptop, ext, externals = classify_monitors(monitors)
        state = load_state()
        out = {
            "laptop": laptop,
            "external": ext,
            "externals": externals,
            "recommended_ext_scale": recommend_scale(laptop, ext),
            "state": state,
        }
        print(json.dumps(out, ensure_ascii=False))
    elif cmd == "apply":
        mode = args[1] if len(args) > 1 else "extend"
        ext_scale = args[2] if len(args) > 2 else "auto"
        laptop_scale = args[3] if len(args) > 3 else "1"
        apply_mode(mode, ext_scale, laptop_scale)
    elif cmd == "auto":
        state = load_state()
        monitors = get_monitors()
        laptop, ext, _ = classify_monitors(monitors)
        if ext:
            mode = state.get("mode", "extend")
            ext_scale = state.get("ext_scale", "auto")
            lap_scale = state.get("laptop_scale", "1")
            apply_mode(mode, ext_scale, lap_scale)
        else:
            apply_mode("laptop_only", "1", state.get("laptop_scale", "1"))
    else:
        print("Usage: monitor_ctl.sh [status | auto | apply <mode> <ext_scale> <laptop_scale>]")
        sys.exit(1)


if __name__ == "__main__":
    main()
PYEOF
