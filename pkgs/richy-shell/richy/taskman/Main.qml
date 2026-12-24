import QtQuick
import QtQuick.Window
import "../xmb/Palette.js" as Palette

Window {
    id: win
    width: 1180
    height: 720
    minimumWidth: 800
    minimumHeight: 520
    visible: false
    color: "#05080f"
    title: "Task Manager"

    property int tab: 0
    property int sel: 0
    property string confirmName: ""
    property string confirmKind: ""
    property var confirmId: ""
    property int confirmCount: 1
    property bool confirmForce: false
    property var stats: host ? host.stats : ({})
    property var hist: host ? host.history : ({})
    property var rows: !host ? [] : (tab === 1 ? host.apps : (tab === 2 ? host.procs : []))
    readonly property var tabNames: ["PERFORMANCE", "APPS", "PROCESSES"]
    readonly property color dim: "#6f8bab"
    readonly property color panel: "#0b1424"

    function fmtBytes(n) {
        var u = ["B", "KB", "MB", "GB", "TB"], i = 0
        while (n >= 1024 && i < u.length - 1) { n /= 1024; i++ }
        return (i === 0 ? Math.round(n) : n.toFixed(1)) + " " + u[i]
    }
    function fmtDur(s) {
        var d = Math.floor(s / 86400), h = Math.floor((s % 86400) / 3600), m = Math.floor((s % 3600) / 60)
        return d > 0 ? d + "d " + h + "h" : (h > 0 ? h + "h " + m + "m" : m + "m")
    }
    function maxOf(a) { var m = 1; for (var i = 0; i < a.length; i++) m = Math.max(m, a[i]); return m }

    function setTab(t) { selKey = null; tab = Math.max(0, Math.min(2, t)); sel = 0; cancelConfirm() }
    function cancelConfirm() { confirmName = ""; confirmKind = ""; confirmId = ""; confirmForce = false }
    function askEnd(force) {
        if (tab === 0 || rows.length === 0) return
        var r = rows[Math.min(sel, rows.length - 1)]
        if (r.protected) { host.say(r.protectReason); return }
        confirmName = r.name
        confirmKind = tab === 1 ? "app" : "task"
        confirmId = tab === 1 ? r.id : r.pid
        confirmCount = tab === 1 ? r.count : 1
        confirmForce = force
    }
    function performEnd() {
        if (confirmName === "") return
        if (confirmKind === "app") host.endApp(confirmId, confirmForce)
        else host.endTask(confirmId, confirmForce)
        cancelConfirm()
    }
    onVisibleChanged: if (visible) keys.forceActiveFocus()
    // The rows re-sort every refresh, so the selection follows the item (app id or pid), not its position.
    property var selKey: null
    function keyOf(r) { return tab === 1 ? r.id : r.pid }
    onSelChanged: selKey = rows.length ? keyOf(rows[Math.min(sel, rows.length - 1)]) : null
    onRowsChanged: {
        var k = -1
        if (selKey !== null) for (var i = 0; i < rows.length; i++) if (keyOf(rows[i]) === selKey) { k = i; break }
        if (k < 0) k = Math.min(sel, Math.max(rows.length - 1, 0))
        if (k !== sel) sel = k
        selKey = rows.length ? keyOf(rows[k]) : null
    }

    Item {
        id: keys
        anchors.fill: parent
        focus: true
        Keys.onPressed: (e) => {
            var shift = (e.modifiers & Qt.ShiftModifier) !== 0
            if (win.confirmName !== "") {
                if (e.key === Qt.Key_Return || e.key === Qt.Key_Enter) win.performEnd()
                else if (e.key === Qt.Key_Escape) win.cancelConfirm()
                else if (e.key === Qt.Key_Left || e.key === Qt.Key_Right) win.confirmForce = !win.confirmForce
                else return
                e.accepted = true
                return
            }
            if (e.key === Qt.Key_Right) win.setTab(win.tab + 1)
            else if (e.key === Qt.Key_Left) win.setTab(win.tab - 1)
            else if (e.key === Qt.Key_Down) win.sel = Math.min(win.sel + 1, Math.max(win.rows.length - 1, 0))
            else if (e.key === Qt.Key_Up) win.sel = Math.max(win.sel - 1, 0)
            else if (e.key === Qt.Key_PageDown) win.sel = Math.min(win.sel + 8, Math.max(win.rows.length - 1, 0))
            else if (e.key === Qt.Key_PageUp) win.sel = Math.max(win.sel - 8, 0)
            else if (e.key === Qt.Key_Home) win.sel = 0
            else if (e.key === Qt.Key_End) win.sel = Math.max(win.rows.length - 1, 0)
            else if (e.key === Qt.Key_Delete) win.askEnd(shift)
            else if (e.key === Qt.Key_Return || e.key === Qt.Key_Enter) win.askEnd(false)
            else if (e.key === Qt.Key_Escape) win.close()
            else return
            e.accepted = true
        }
    }

    // ---- header ---------------------------------------------------------------------------------
    Item {
        id: header
        x: 0; y: 0; width: parent.width; height: 76
        Text {
            x: 28; anchors.verticalCenter: parent.verticalCenter
            text: "TASK MANAGER"
            color: Palette.NEON
            font.family: Palette.DISPLAY_FONT; font.pixelSize: 22; font.letterSpacing: 3
        }
        Row {
            anchors.right: parent.right; anchors.rightMargin: 28
            anchors.verticalCenter: parent.verticalCenter
            spacing: 10
            Repeater {
                model: win.tabNames
                Rectangle {
                    width: 168; height: 40; radius: 10
                    color: index === win.tab ? "#16304d" : "transparent"
                    border.color: index === win.tab ? Palette.NEON : "#1f3550"; border.width: 1
                    Text {
                        anchors.centerIn: parent; text: modelData
                        color: index === win.tab ? Palette.NEON : win.dim
                        font.family: Palette.DISPLAY_FONT; font.pixelSize: 12; font.letterSpacing: 1.5
                    }
                    MouseArea { anchors.fill: parent; onClicked: win.setTab(index) }
                }
            }
        }
        Rectangle { x: 28; y: parent.height - 1; width: parent.width - 56; height: 1; color: "#16304d" }
    }

    // ---- performance ----------------------------------------------------------------------------
    Item {
        id: perf
        visible: win.tab === 0
        x: 28; y: header.height + 16
        width: parent.width - 56; height: parent.height - header.height - 16 - footer.height - 10
        property real cardW: (width - 16) / 2
        property real cardH: (height - 16 - 84) / 2

        component Card: Rectangle {
            property string title: ""
            property string big: ""
            property string detail: ""
            width: perf.cardW; height: perf.cardH; radius: 14
            color: win.panel; border.color: "#1f3550"; border.width: 1
            Text { x: 18; y: 14; text: parent.title; color: win.dim
                   font.family: Palette.DISPLAY_FONT; font.pixelSize: 11; font.letterSpacing: 2 }
            Text { anchors.right: parent.right; anchors.rightMargin: 18; y: 8; text: parent.big; color: "#eaf6ff"
                   font.family: Palette.DISPLAY_FONT; font.pixelSize: 26 }
            Text { x: 18; anchors.bottom: parent.bottom; anchors.bottomMargin: 12; text: parent.detail
                   color: win.dim; font.family: Palette.BODY_FONT; font.pixelSize: 13 }
        }

        Card {
            id: cpuCard
            x: 0; y: 0
            title: "CPU"
            big: win.stats.cpu !== undefined ? Math.round(win.stats.cpu) + "%" : ""
            detail: (win.stats.core_count || 1) + " threads"
                    + (win.stats.freq ? "  \u00b7  " + (win.stats.freq / 1000).toFixed(2) + " GHz" : "")
                    + (win.stats.cpu_temp ? "  \u00b7  " + Math.round(win.stats.cpu_temp) + " \u00b0C" : "")
            Spark { x: 18; y: 50; width: parent.width - 36; height: parent.height - 120
                    values: win.hist.cpu || []; maxValue: 100; color: "#00e5ff" }
            Row {
                x: 18; y: parent.height - 62; spacing: 3
                Repeater {
                    model: win.stats.cores || []
                    Rectangle {
                        width: Math.max(4, (cpuCard.width - 36 - 3 * 15) / 16); height: 14; radius: 3
                        color: "#101c2e"; border.color: "#244566"; border.width: 1
                        Rectangle { x: 1; y: 1; height: parent.height - 2
                                    width: Math.max(0, (parent.width - 2) * modelData / 100); radius: 2; color: "#2f6bff" }
                    }
                }
            }
        }
        Card {
            x: perf.cardW + 16; y: 0
            title: "MEMORY"
            big: win.stats.mem_percent !== undefined ? Math.round(win.stats.mem_percent) + "%" : ""
            detail: win.stats.mem_total ? win.fmtBytes(win.stats.mem_used) + " of " + win.fmtBytes(win.stats.mem_total)
                                          + "  \u00b7  swap " + win.fmtBytes(win.stats.swap_used) : ""
            Spark { x: 18; y: 50; width: parent.width - 36; height: parent.height - 90
                    values: win.hist.mem || []; maxValue: 100; color: "#7a5cff" }
        }
        Card {
            x: 0; y: perf.cardH + 16
            title: "NETWORK"
            big: win.stats.net_down !== undefined ? "\u2193 " + win.fmtBytes(win.stats.net_down) + "/s" : ""
            detail: win.stats.net_up !== undefined ? "\u2191 " + win.fmtBytes(win.stats.net_up) + "/s upload" : ""
            Spark { x: 18; y: 50; width: parent.width - 36; height: parent.height - 90
                    values: win.hist.down || []; maxValue: win.maxOf(win.hist.down || [0]); color: "#19c9ff" }
        }
        Card {
            id: diskCard
            x: perf.cardW + 16; y: perf.cardH + 16
            title: "STORAGE"
            Column {
                x: 18; y: 44; width: parent.width - 36; spacing: 12
                Repeater {
                    model: win.stats.disks || []
                    Item {
                        width: parent.width; height: 34
                        Text { text: modelData.mount; color: "#eaf6ff"; font.family: Palette.BODY_FONT; font.pixelSize: 14 }
                        Text { anchors.right: parent.right
                               text: win.fmtBytes(modelData.used) + " / " + win.fmtBytes(modelData.total)
                               color: win.dim; font.family: Palette.BODY_FONT; font.pixelSize: 13 }
                        Rectangle { y: 22; width: parent.width; height: 8; radius: 4; color: "#101c2e"
                            Rectangle { height: parent.height; radius: 4; color: modelData.percent > 90 ? "#ff3b6b" : "#00b4ff"
                                        width: parent.width * Math.min(modelData.percent, 100) / 100 } }
                    }
                }
            }
        }

        Row {                                              // small facts
            x: 0; y: parent.height - 68; spacing: 10
            Repeater {
                model: [
                    { k: "GPU", v: win.stats.gpu !== undefined && win.stats.gpu !== null ? win.stats.gpu + "%" : "n/a" },
                    { k: "TEMP", v: win.stats.cpu_temp ? Math.round(win.stats.cpu_temp) + " \u00b0C" : "n/a" },
                    { k: "BATTERY", v: win.stats.battery ? win.stats.battery.percent + "%" + (win.stats.battery.plugged ? " \u26a1" : "") : "none" },
                    { k: "UPTIME", v: win.stats.uptime ? win.fmtDur(win.stats.uptime) : "" },
                    { k: "LOAD", v: win.stats.load ? win.stats.load[0].toFixed(2) : "" }
                ]
                Rectangle {
                    width: (perf.width - 4 * 10) / 5; height: 60; radius: 12
                    color: win.panel; border.color: "#1f3550"; border.width: 1
                    Text { x: 14; y: 9; text: modelData.k; color: win.dim
                           font.family: Palette.DISPLAY_FONT; font.pixelSize: 10; font.letterSpacing: 2 }
                    Text { x: 14; y: 28; text: modelData.v; color: "#eaf6ff"
                           font.family: Palette.DISPLAY_FONT; font.pixelSize: 19 }
                }
            }
        }
    }

    // ---- apps and processes ---------------------------------------------------------------------
    Item {
        id: listArea
        visible: win.tab !== 0
        x: 28; y: header.height + 12
        width: parent.width - 56; height: parent.height - header.height - 12 - footer.height - 8

        Item {
            id: cols
            width: parent.width; height: 30
            component Col: Text {
                property string sortKey: ""
                color: win.tab === 2 && host && host.sortBy === sortKey ? Palette.NEON : win.dim
                font.family: Palette.DISPLAY_FONT; font.pixelSize: 10; font.letterSpacing: 1.5
                anchors.verticalCenter: parent.verticalCenter
                MouseArea { enabled: win.tab === 2 && parent.sortKey !== ""; anchors.fill: parent
                            onClicked: host.setSort(parent.sortKey) }
            }
            Col { x: 62; text: win.tab === 1 ? "APPLICATION" : "PROCESS"; sortKey: "name" }
            Col { x: parent.width - 520; text: win.tab === 1 ? "PROCESSES" : "PID"; sortKey: "pid"; width: 80; horizontalAlignment: Text.AlignRight }
            Col { x: parent.width - 430; text: win.tab === 1 ? "" : "USER"; width: 110 }
            Col { x: parent.width - 310; text: "CPU"; sortKey: "cpu"; width: 80; horizontalAlignment: Text.AlignRight }
            Col { x: parent.width - 220; text: "MEMORY"; sortKey: "rss"; width: 100; horizontalAlignment: Text.AlignRight }
        }

        ListView {
            id: list
            y: cols.height
            width: parent.width; height: parent.height - cols.height
            clip: true
            model: win.rows
            currentIndex: win.sel
            highlightMoveDuration: 0
            onCurrentIndexChanged: positionViewAtIndex(currentIndex, ListView.Contain)
            delegate: Rectangle {
                width: list.width; height: 48; radius: 10
                color: index === win.sel ? "#16304d" : (index % 2 ? "#08101c" : "transparent")
                border.color: index === win.sel ? Palette.NEON : "transparent"; border.width: 1

                Rectangle {
                    id: tile
                    x: 10; anchors.verticalCenter: parent.verticalCenter
                    width: 32; height: 32; radius: 8; color: ico.status === Image.Ready ? "transparent" : "#101c2e"
                    border.color: "#244566"; border.width: ico.status === Image.Ready ? 0 : 1
                    Image {
                        id: ico
                        anchors.fill: parent
                        sourceSize.width: 96; sourceSize.height: 96; fillMode: Image.PreserveAspectFit
                        source: (win.tab === 1 && modelData.icon) ? "image://theme/" + modelData.icon : ""
                    }
                    Text { visible: ico.status !== Image.Ready; anchors.centerIn: parent
                           text: modelData.name.length ? modelData.name.charAt(0).toUpperCase() : ""
                           color: Palette.NEON; font.family: Palette.DISPLAY_FONT; font.pixelSize: 15 }
                }
                Text {
                    x: 62; width: parent.width - 62 - 540; anchors.verticalCenter: parent.verticalCenter
                    text: modelData.name; elide: Text.ElideRight
                    color: modelData.protected ? "#6f8bab" : "#eaf6ff"
                    font.family: Palette.BODY_FONT; font.pixelSize: 17
                }
                Text { x: parent.width - 520; width: 80; horizontalAlignment: Text.AlignRight
                       anchors.verticalCenter: parent.verticalCenter
                       text: win.tab === 1 ? modelData.count : modelData.pid; color: win.dim
                       font.family: Palette.BODY_FONT; font.pixelSize: 14 }
                Text { x: parent.width - 430; width: 110; anchors.verticalCenter: parent.verticalCenter
                       visible: win.tab === 2; text: win.tab === 2 ? modelData.user : ""; elide: Text.ElideRight
                       color: win.dim; font.family: Palette.BODY_FONT; font.pixelSize: 14 }
                Text { x: parent.width - 310; width: 80; horizontalAlignment: Text.AlignRight
                       anchors.verticalCenter: parent.verticalCenter
                       text: modelData.cpuText; color: modelData.cpu > 50 ? "#ffb347" : "#eaf6ff"
                       font.family: Palette.BODY_FONT; font.pixelSize: 15 }
                Text { x: parent.width - 220; width: 100; horizontalAlignment: Text.AlignRight
                       anchors.verticalCenter: parent.verticalCenter
                       text: modelData.rssText; color: "#eaf6ff"; font.family: Palette.BODY_FONT; font.pixelSize: 15 }
                Rectangle {
                    x: parent.width - 100; anchors.verticalCenter: parent.verticalCenter
                    width: 88; height: 30; radius: 8; visible: !modelData.protected
                    color: "transparent"; border.color: index === win.sel ? "#ff3b6b" : "#3a2a3a"; border.width: 1
                    Text { anchors.centerIn: parent; text: "END TASK"; color: "#ff6b8a"
                           font.family: Palette.DISPLAY_FONT; font.pixelSize: 10; font.letterSpacing: 1 }
                    MouseArea { anchors.fill: parent; onClicked: { win.sel = index; win.askEnd(false) } }
                }
                MouseArea { anchors.fill: parent; z: -1; onClicked: win.sel = index }
            }
        }
    }

    // ---- footer ---------------------------------------------------------------------------------
    Item {
        id: footer
        x: 0; y: parent.height - height; width: parent.width; height: 48
        Rectangle { x: 28; width: parent.width - 56; height: 1; color: "#16304d" }
        Text {
            x: 28; anchors.verticalCenter: parent.verticalCenter
            text: "\u2190 \u2192 tabs   \u2191 \u2193 select   Enter / A  end task   Shift+Del  force quit   Esc / B  back"
            color: win.dim; font.family: Palette.BODY_FONT; font.pixelSize: 13
        }
        Text {
            anchors.right: parent.right; anchors.rightMargin: 28; anchors.verticalCenter: parent.verticalCenter
            text: host ? host.lastMessage : ""; color: Palette.NEON; font.family: Palette.BODY_FONT; font.pixelSize: 14
        }
    }

    // ---- confirmation ---------------------------------------------------------------------------
    Rectangle {
        anchors.fill: parent
        visible: win.confirmName !== ""
        color: "#cc000000"
        MouseArea { anchors.fill: parent }
        Rectangle {
            width: 560; height: 230; radius: 18
            x: (parent.width - width) / 2; y: (parent.height - height) / 2
            color: "#f2060a12"; border.color: win.confirmForce ? "#ff3b6b" : Palette.NEON; border.width: 1
            Text { x: 28; y: 24; width: parent.width - 56; elide: Text.ElideRight
                   text: (win.confirmForce ? "Force quit " : "End ") + win.confirmName + "?"
                   color: "#eaf6ff"; font.family: Palette.DISPLAY_FONT; font.pixelSize: 20 }
            Text { x: 28; y: 70; width: parent.width - 56; wrapMode: Text.WordWrap
                   text: win.confirmForce ? "Force quit stops it immediately. Unsaved work in it will be lost."
                                          : (win.confirmCount > 1 ? "This asks its " + win.confirmCount + " processes to close, like clicking the close button."
                                                                  : "This asks it to close, like clicking the close button.")
                   color: win.dim; font.family: Palette.BODY_FONT; font.pixelSize: 15 }
            Row {
                anchors.horizontalCenter: parent.horizontalCenter; y: parent.height - 70; spacing: 14
                Rectangle {
                    width: 150; height: 44; radius: 10; color: !win.confirmForce ? "#16304d" : "transparent"
                    border.color: !win.confirmForce ? Palette.NEON : "#1f3550"; border.width: 1
                    Text { anchors.centerIn: parent; text: "END TASK"; color: "#eaf6ff"
                           font.family: Palette.DISPLAY_FONT; font.pixelSize: 12; font.letterSpacing: 1 }
                    MouseArea { anchors.fill: parent; onClicked: { win.confirmForce = false; win.performEnd() } }
                }
                Rectangle {
                    width: 150; height: 44; radius: 10; color: win.confirmForce ? "#3a1020" : "transparent"
                    border.color: win.confirmForce ? "#ff3b6b" : "#1f3550"; border.width: 1
                    Text { anchors.centerIn: parent; text: "FORCE QUIT"; color: "#ff6b8a"
                           font.family: Palette.DISPLAY_FONT; font.pixelSize: 12; font.letterSpacing: 1 }
                    MouseArea { anchors.fill: parent; onClicked: { win.confirmForce = true; win.performEnd() } }
                }
                Rectangle {
                    width: 120; height: 44; radius: 10; color: "transparent"; border.color: "#1f3550"; border.width: 1
                    Text { anchors.centerIn: parent; text: "CANCEL"; color: win.dim
                           font.family: Palette.DISPLAY_FONT; font.pixelSize: 12; font.letterSpacing: 1 }
                    MouseArea { anchors.fill: parent; onClicked: win.cancelConfirm() }
                }
            }
        }
    }
}
