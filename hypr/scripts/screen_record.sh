#!/usr/bin/env bash
# ==============================================================================
# screen_record.sh — Запись экрана (весь экран или выделенная область) в ~/Videos
# Поддерживает wf-recorder, wl-screenrec, gpu-screen-recorder
# Использование:
#   screen_record.sh full     — старт/стоп записи всего экрана
#   screen_record.sh area     — старт/стоп записи выделенной области (slurp)
#   screen_record.sh stop     — остановить запись
#   screen_record.sh waybar   — JSON индикатор ● REC для Waybar
# ==============================================================================

set -u

CACHE_DIR="${XDG_CACHE_HOME:-$HOME/.cache}"
PID_FILE="$CACHE_DIR/screen_record.pid"
START_FILE="$CACHE_DIR/screen_record.start"
OUT_FILE_CACHE="$CACHE_DIR/screen_record.path"
VIDEOS_DIR="$HOME/Videos"
mkdir -p "$CACHE_DIR" "$VIDEOS_DIR"

is_recording() {
    [[ -f "$PID_FILE" ]] && kill -0 "$(cat "$PID_FILE")" 2>/dev/null
}

stop_recording() {
    if is_recording; then
        local pid
        pid=$(cat "$PID_FILE")
        kill -INT "$pid" 2>/dev/null || kill "$pid" 2>/dev/null || true
        sleep 0.4
        kill -9 "$pid" 2>/dev/null || true
    fi
    rm -f "$PID_FILE" "$START_FILE"
    local saved=""
    [[ -f "$OUT_FILE_CACHE" ]] && saved=$(cat "$OUT_FILE_CACHE")
    rm -f "$OUT_FILE_CACHE"
    if [[ -n "$saved" && -f "$saved" ]]; then
        command -v notify-send &>/dev/null && notify-send -a "Запись экрана" -i video-x-generic "🎬 Запись сохранена" "$(basename "$saved")" -t 3500
    else
        command -v notify-send &>/dev/null && notify-send -a "Запись экрана" -i video-x-generic "⏹ Запись остановлена" -t 2000
    fi
}

start_recording() {
    local mode="${1:-full}"
    if is_recording; then
        stop_recording
        exit 0
    fi

    local rec_tool=""
    if command -v wf-recorder &>/dev/null; then
        rec_tool="wf-recorder"
    elif command -v wl-screenrec &>/dev/null; then
        rec_tool="wl-screenrec"
    elif command -v gpu-screen-recorder &>/dev/null; then
        rec_tool="gpu-screen-recorder"
    fi

    if [[ -z "$rec_tool" ]]; then
        command -v notify-send &>/dev/null && notify-send -u critical -a "Запись экрана" -i dialog-warning \
            "Установите wf-recorder" "Выполните: sudo pacman -S wf-recorder" -t 5000
        echo "Missing recorder: install wf-recorder"
        exit 1
    fi

    local geom=""
    if [[ "$mode" == "area" ]]; then
        if ! command -v slurp &>/dev/null; then
            command -v notify-send &>/dev/null && notify-send -a "Запись экрана" "Не найден slurp" -t 2500
            exit 1
        fi
        geom=$(slurp 2>/dev/null || true)
        [[ -z "$geom" ]] && exit 0
    fi

    local out="$VIDEOS_DIR/Record_$(date +'%Y-%m-%d_%H-%M-%S').mp4"
    echo "$out" > "$OUT_FILE_CACHE"
    date +%s > "$START_FILE"

    if [[ "$rec_tool" == "wf-recorder" ]]; then
        if [[ -n "$geom" ]]; then
            nohup wf-recorder -g "$geom" -f "$out" </dev/null &>/tmp/screen_record.log &
        else
            nohup wf-recorder -f "$out" </dev/null &>/tmp/screen_record.log &
        fi
    elif [[ "$rec_tool" == "wl-screenrec" ]]; then
        if [[ -n "$geom" ]]; then
            nohup wl-screenrec -g "$geom" -f "$out" </dev/null &>/tmp/screen_record.log &
        else
            nohup wl-screenrec -f "$out" </dev/null &>/tmp/screen_record.log &
        fi
    else
        nohup gpu-screen-recorder -w screen -f 60 -o "$out" </dev/null &>/tmp/screen_record.log &
    fi

    echo $! > "$PID_FILE"
    command -v notify-send &>/dev/null && notify-send -a "Запись экрана" -i media-record "● Идёт запись экрана" "Клик по ● REC в Waybar остановит запись" -t 2500
}

waybar_status() {
    if is_recording; then
        local start_ts now elapsed mins secs
        start_ts=$(cat "$START_FILE" 2>/dev/null || date +%s)
        now=$(date +%s)
        elapsed=$(( now - start_ts ))
        (( elapsed < 0 )) && elapsed=0
        mins=$(( elapsed / 60 ))
        secs=$(( elapsed % 60 ))
        printf '{"text":"● REC %02d:%02d","tooltip":"Идёт запись экрана (ЛКМ — остановить)","class":"recording"}\n' "$mins" "$secs"
    else
        printf '{"text":"","class":"idle"}\n'
    fi
}

case "${1:-waybar}" in
    full)   start_recording full ;;
    area)   start_recording area ;;
    stop)   stop_recording ;;
    waybar) waybar_status ;;
    status) is_recording && echo "recording" || echo "idle" ;;
    *)
        echo "Usage: $0 [full | area | stop | waybar | status]"
        exit 1
        ;;
esac
