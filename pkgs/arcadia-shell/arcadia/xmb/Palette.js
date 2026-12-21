.pragma library

// [top, bottom, wave tint] per month - the XMB changes colour through the year.
var MONTHS = [
    ["#8a6a14", "#1c1405", "#ffe9a3"],  // Jan
    ["#6e3fa3", "#170b27", "#e3caff"],  // Feb
    ["#2f8050", "#08190e", "#c4ffd8"],  // Mar
    ["#b84a82", "#27091a", "#ffd0e8"],  // Apr
    ["#6f9e22", "#162207", "#e6ffb0"],  // May
    ["#2f72b8", "#081830", "#cfe6ff"],  // Jun
    ["#1f93bb", "#07222c", "#c8f4ff"],  // Jul
    ["#22a88c", "#07241c", "#c5fff0"],  // Aug
    ["#cc6e1c", "#271106", "#ffdcb8"],  // Sep
    ["#bb442c", "#270c08", "#ffcfc4"],  // Oct
    ["#7e4e2c", "#1f1109", "#f0d8c4"],  // Nov
    ["#a52840", "#240913", "#ffc9d4"]   // Dec
];

function month(m) { return MONTHS[((m % 12) + 12) % 12]; }

var TINTS = { games: "#4f7fe8", windows: "#2f9bd6", retro: "#e0603c", apps: "#9566d8",
              settings: "#7d7d85", power: "#e0454b", running: "#2fb36b" };
function catTint(id) { return TINTS[id] || "#7d7d85"; }

var HINTS = {
    games: "No Steam games found yet. Install or sign in to Steam and they will show up here.",
    windows: "No Windows programs yet. Double-click any .exe or .msi, or use Settings > Run Windows Program.",
    retro: "No ROMs found. Drop them into ~/Games/ROMs/<system>/ (nes, snes, genesis, n64, ps1, ps2).",
    apps: "No applications found.",
    running: "Nothing is running."
};
function hintFor(id) { return HINTS[id] || ""; }
