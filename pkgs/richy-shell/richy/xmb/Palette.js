.pragma library

// [top, bottom, wave tint] per month: black with a neon blue glow that drifts a little through the year.
var MONTHS = [
    ["#0b2c7a", "#000000", "#7ad0ff"],  // Jan
    ["#0e3489", "#000000", "#6fc6ff"],  // Feb
    ["#103a96", "#000000", "#66d9ff"],  // Mar
    ["#0a3f9e", "#000000", "#5ec2ff"],  // Apr
    ["#0a4aa6", "#000000", "#75dcff"],  // May
    ["#0b52ad", "#000000", "#52b8ff"],  // Jun
    ["#0a5cb5", "#000000", "#4de8ff"],  // Jul
    ["#0a62b8", "#000000", "#5ae0ff"],  // Aug
    ["#0b4fb0", "#000000", "#66ccff"],  // Sep
    ["#1040a8", "#000000", "#7fb8ff"],  // Oct
    ["#1236a0", "#000000", "#8ac4ff"],  // Nov
    ["#0d2f8c", "#000000", "#70d0ff"],  // Dec
];

var DISPLAY_FONT = "Orbitron";   // titles, clock
var BODY_FONT = "Exo 2";         // everything else
var NEON = "#00e5ff";

function month(m) { return MONTHS[((m % 12) + 12) % 12]; }

var TINTS = { games: "#2f6bff", windows: "#00b4ff", retro: "#7a5cff", apps: "#00e5ff", settings: "#5f7ea8",
              power: "#ff3b6b", running: "#19c9ff", recent: "#3fa9ff" };
function catTint(id) { return TINTS[id] || "#7d7d85"; }

var HINTS = {
    games: "No Steam games found yet. Install or sign in to Steam and they will show up here.",
    windows: "No Windows programs yet. Double-click any .exe or .msi, or use Settings > Run Windows Program.",
    retro: "No ROMs found. Drop them into ~/Games/ROMs/<system>/ (nes, snes, gb, gbc, gba, nds, genesis, n64, ps1, ps2, psp, vita, gamecube, wii, xbox).",
    apps: "No applications found.",
    running: "Nothing is running."
};
function hintFor(id) { return HINTS[id] || ""; }
