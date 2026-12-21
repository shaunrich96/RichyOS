// Plasma desktop scripting: one macOS-style top bar, no bottom panel (the XMB dock replaces it).
var existing = panels();
for (var i = 0; i < existing.length; i++) {
    existing[i].remove();
}

var bar = new Panel();
bar.location = "top";
bar.height = 28;
bar.hiding = "none";

var menu = bar.addWidget("org.kde.plasma.kickoff");
menu.currentConfigGroup = ["General"];
menu.writeConfig("icon", "arcadia-logo");

bar.addWidget("org.kde.plasma.appmenu");
bar.addWidget("org.kde.plasma.panelspacer");
bar.addWidget("org.kde.plasma.systemtray");
bar.addWidget("org.kde.plasma.digitalclock");

var desks = desktops();
for (var d = 0; d < desks.length; d++) {
    var clock = desks[d].addWidget("org.kde.plasma.digitalclock", 80, 80, 360, 200);
    clock.currentConfigGroup = ["Appearance"];
    clock.writeConfig("showDate", "true");
}
