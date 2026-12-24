// Plasma desktop scripting: one macOS-style top bar, no bottom panel (the XMB dock replaces it).
var existing = panels();
for (var i = 0; i < existing.length; i++) {
    existing[i].remove();
}

// 12-hour time and a date like 25/12/2026, whatever the system language would do
function setClock(clock) {
    clock.currentConfigGroup = ["Appearance"];
    clock.writeConfig("showDate", "true");
    clock.writeConfig("use24hFormat", "0");
    clock.writeConfig("dateFormat", "custom");
    clock.writeConfig("customDateFormat", "dd/MM/yyyy");
}

var bar = new Panel();
bar.location = "top";
bar.height = 28;
bar.hiding = "none";

var menu = bar.addWidget("org.kde.plasma.kickoff");
menu.currentConfigGroup = ["General"];
menu.writeConfig("icon", "richy-logo");

bar.addWidget("org.kde.plasma.appmenu");
bar.addWidget("org.kde.plasma.panelspacer");
bar.addWidget("org.kde.plasma.systemtray");
setClock(bar.addWidget("org.kde.plasma.digitalclock"));

var desks = desktops();
for (var d = 0; d < desks.length; d++) {
    setClock(desks[d].addWidget("org.kde.plasma.digitalclock", 80, 80, 360, 200));
}
