-- Hyprland Lua Theme: New Year Snow (v0.57+)
hl.config({
    general = {
        gaps_in = 6,
        gaps_out = 12,
        border_size = 1,
        col = {
            active_border = { colors = { "rgb(7dd3fc)", "rgb(f43f5e)", "rgb(fbbf24)" }, angle = 45 },
            inactive_border = "rgba(334155aa)",
        },
        layout = "dwindle",
    },
    decoration = {
        rounding = 14,
        active_opacity = 0.96,
        inactive_opacity = 0.88,
        fullscreen_opacity = 1.0,
        blur = {
            enabled = true,
            size = 6,
            passes = 3,
            vibrancy = 0.25,
            contrast = 1.08,
        },
        shadow = {
            enabled = true,
            range = 7,
            render_power = 4,
            color = "rgba(7dd3fc22)",
        },
    },
})
