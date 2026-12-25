import QtQuick
import QtQuick.Window
import "../xmb/Palette.js" as Palette

Window {
    id: win
    width: 1280
    height: 720
    visible: false
    color: "transparent"
    flags: Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint
    title: "RichyOS Search"

    property var results: host ? host.results : []
    property int sel: 0
    property string queryText: field.text
    // On-screen keyboard for a controller: the pad daemon can only send the arrow keys, Enter, Esc and Tab (the X
    // button), so Tab toggles this keyboard and the arrows and Enter drive it.
    property bool osk: false
    property int oskRow: 0
    property int oskCol: 0
    readonly property var oskRows: [
        ["1", "2", "3", "4", "5", "6", "7", "8", "9", "0"],
        ["q", "w", "e", "r", "t", "y", "u", "i", "o", "p"],
        ["a", "s", "d", "f", "g", "h", "j", "k", "l", "."],
        ["z", "x", "c", "v", "b", "n", "m", "+", "-", "*"],
        ["(", ")", "/", "space", "\u232b", "clear"]]
    readonly property string oskCurrent: oskRows[oskRow][oskCol]
    readonly property var chips: ({ game: "GAME", app: "APP", windows: "WINDOWS", setting: "SETTING",
                                    power: "POWER", file: "FILE", calc: "CALC", web: "WEB", item: "" })

    function moveTo(i) { if (i !== sel) { sel = i; host.sound("move") } }
    function oskMove(dr, dc) {
        host.sound("move")
        if (dr !== 0) {
            oskRow = Math.max(0, Math.min(oskRows.length - 1, oskRow + dr))
            oskCol = Math.min(oskCol, oskRows[oskRow].length - 1)
        } else {
            var n = oskRows[oskRow].length
            oskCol = (oskCol + dc + n) % n
        }
    }
    function oskPress() {
        var k = oskCurrent
        if (k === "space") field.text = field.text + " "
        else if (k === "\u232b") field.text = field.text.slice(0, -1)
        else if (k === "clear") field.text = ""
        else field.text = field.text + k
        field.cursorPosition = field.text.length
    }
    function openSearch() {
        host.sound("open")
        host.reindex()
        field.text = ""
        osk = false; oskRow = 0; oskCol = 0
        sel = 0
        host.query("")
        visible = true
        requestActivate()
        field.forceActiveFocus()
    }
    function closeSearch() { visible = false }
    function cancel() { host.sound("back"); closeSearch() }
    function toggle() { if (visible) cancel(); else openSearch() }
    function activateCurrent() {
        if (results.length === 0) return
        host.activate(Math.min(sel, results.length - 1))
        closeSearch()
    }
    Connections { target: host; function onToggleRequested() { win.toggle() } }
    Connections { target: host; function onResultsChanged() { win.sel = 0 } }

    Rectangle {                                    // scrim: click anywhere outside the panel closes
        anchors.fill: parent
        color: "#000000"
        opacity: 0.5
        MouseArea { anchors.fill: parent; onClicked: win.cancel() }
    }

    Rectangle {
        id: panel
        objectName: "panel"
        width: Math.min(780, win.width - 80)
        height: (win.osk ? oskBox.y + oskBox.height
                         : (win.results.length > 0 ? list.y + list.height : bar.y + bar.height)) + 30                    // room for the button hints
        x: (win.width - width) / 2
        y: Math.round(win.height * 0.14)
        radius: 20
        color: "#f2060a12"
        border.color: Palette.NEON
        border.width: 1
        MouseArea { anchors.fill: parent }          // swallow clicks on the panel itself

        Rectangle {                                 // soft neon glow just inside the border
            anchors.fill: parent; anchors.margins: 1; radius: parent.radius - 1
            color: "transparent"; border.color: "#2200e5ff"; border.width: 3
        }

        Rectangle {
            id: bar
            x: 14; y: 14
            width: panel.width - 28
            height: 58
            radius: 14
            color: "#0d1422"
            border.color: field.activeFocus ? Palette.NEON : "#1f3550"
            border.width: 1

            Text {
                id: glyph
                x: 18
                anchors.verticalCenter: parent.verticalCenter
                text: "\u2315"
                color: Palette.NEON
                font.family: Palette.DISPLAY_FONT
                font.pixelSize: 28
            }
            TextInput {
                id: field
                anchors.left: glyph.right; anchors.leftMargin: 14
                anchors.right: parent.right; anchors.rightMargin: 16
                anchors.verticalCenter: parent.verticalCenter
                color: "#eaf6ff"
                font.family: Palette.BODY_FONT
                font.pixelSize: 24
                selectionColor: "#2200e5ff"
                clip: true
                focus: true
                onTextChanged: host.query(text)
                Keys.onPressed: (e) => {
                    if (e.key === Qt.Key_Tab) { win.osk = !win.osk; win.sel = 0 }
                    else if (win.osk && e.key === Qt.Key_Down) win.oskMove(1, 0)
                    else if (win.osk && e.key === Qt.Key_Up) win.oskMove(-1, 0)
                    else if (win.osk && e.key === Qt.Key_Left) win.oskMove(0, -1)
                    else if (win.osk && e.key === Qt.Key_Right) win.oskMove(0, 1)
                    else if (win.osk && (e.key === Qt.Key_Return || e.key === Qt.Key_Enter)) win.oskPress()
                    else if (win.osk && e.key === Qt.Key_Escape) win.osk = false
                    else if (win.osk && e.text.length > 0 && e.text >= " ") { win.osk = false; return }   // a real keyboard took over
                    else if (e.key === Qt.Key_Down) win.moveTo(Math.min(win.sel + 1, Math.max(win.results.length - 1, 0)))
                    else if (e.key === Qt.Key_Up) win.moveTo(Math.max(win.sel - 1, 0))
                    else if (e.key === Qt.Key_Return || e.key === Qt.Key_Enter) win.activateCurrent()
                    else if (e.key === Qt.Key_Escape) win.cancel()
                    else return
                    e.accepted = true
                }
                Text {
                    visible: field.text.length === 0
                    anchors.verticalCenter: parent.verticalCenter
                    text: "Search apps, games, files\u2026  or type a calculation"
                    color: "#5f7a99"
                    font: field.font
                }
            }
        }

        ListView {
            id: list
            objectName: "list"
            clip: true
            x: 14
            y: bar.y + bar.height + 10
            width: panel.width - 28
            height: Math.min(win.results.length, win.osk ? 3 : 9) * 56      // fewer rows while the keyboard takes the room
            interactive: false
            model: win.results
            currentIndex: win.sel
            delegate: Rectangle {
                width: list.width
                height: 56
                radius: 12
                color: index === win.sel ? "#16304d" : "transparent"
                border.color: index === win.sel ? Palette.NEON : "transparent"
                border.width: 1

                Rectangle {
                    id: tile
                    x: 10; anchors.verticalCenter: parent.verticalCenter
                    width: 38; height: 38; radius: 9
                    readonly property bool framed: ico.status !== Image.Ready || modelData.icon.charAt(0) === "/"
                    color: framed ? "#101c2e" : "transparent"
                    border.color: "#244566"; border.width: framed ? 1 : 0
                    Image {
                        id: ico
                        anchors.fill: parent; anchors.margins: tile.framed ? 3 : 0
                        asynchronous: false
                        sourceSize.width: 128; sourceSize.height: 128
                        fillMode: Image.PreserveAspectFit
                        source: !modelData.icon ? "" : (modelData.icon.charAt(0) === "/" ? "file://" + modelData.icon
                                                                                          : "image://theme/" + modelData.icon)
                    }
                    Text {
                        visible: ico.status !== Image.Ready
                        anchors.centerIn: parent
                        text: modelData.title.length ? modelData.title.charAt(0).toUpperCase() : ""
                        color: Palette.NEON
                        font.family: Palette.DISPLAY_FONT
                        font.pixelSize: 18
                    }
                }
                Column {
                    anchors.left: tile.right; anchors.leftMargin: 14
                    anchors.right: chip.left; anchors.rightMargin: 12
                    anchors.verticalCenter: parent.verticalCenter
                    spacing: 1
                    Text {
                        width: parent.width
                        text: modelData.title
                        elide: Text.ElideRight
                        color: "#eaf6ff"
                        font.family: Palette.BODY_FONT
                        font.pixelSize: 19
                        font.bold: modelData.kind === "calc"
                    }
                    Text {
                        width: parent.width
                        visible: text.length > 0
                        text: modelData.subtitle
                        elide: Text.ElideMiddle
                        color: "#6f8bab"
                        font.family: Palette.BODY_FONT
                        font.pixelSize: 13
                    }
                }
                Text {
                    id: chip
                    anchors.right: parent.right; anchors.rightMargin: 14
                    anchors.verticalCenter: parent.verticalCenter
                    text: win.chips[modelData.kind] || ""
                    color: index === win.sel ? Palette.NEON : "#4d6a8c"
                    font.family: Palette.DISPLAY_FONT
                    font.pixelSize: 11
                    font.letterSpacing: 1.5
                }
                MouseArea {
                    anchors.fill: parent
                    hoverEnabled: true
                    onEntered: win.sel = index
                    onClicked: { win.sel = index; win.activateCurrent() }
                }
            }
        }

        Column {
            id: oskBox
            visible: win.osk
            x: 14
            y: bar.y + bar.height + 10 + (win.results.length > 0 ? list.height + 12 : 0)
            width: panel.width - 28
            spacing: 6
            Repeater {
                model: win.oskRows
                delegate: Row {
                    id: krow
                    property int r: index
                    property var keys: modelData
                    spacing: 6
                    Repeater {
                        model: krow.keys
                        delegate: Rectangle {
                            readonly property bool cur: win.oskRow === krow.r && win.oskCol === index
                            width: (oskBox.width - (krow.keys.length - 1) * 6) / krow.keys.length
                            height: 40
                            radius: 9
                            color: cur ? "#16304d" : "#0d1422"
                            border.color: cur ? Palette.NEON : "#1f3550"
                            border.width: 1
                            Text {
                                anchors.centerIn: parent
                                text: modelData === "space" ? "\u2423  space" : modelData
                                color: parent.cur ? Palette.NEON : "#cfe6ff"
                                font.family: Palette.BODY_FONT
                                font.pixelSize: 19
                            }
                            MouseArea {
                                anchors.fill: parent
                                onClicked: { win.oskRow = krow.r; win.oskCol = index; win.oskPress() }
                            }
                        }
                    }
                }
            }
        }

        Text {                                     // what the pad buttons do right now
            anchors.right: parent.right; anchors.rightMargin: 22
            anchors.bottom: parent.bottom; anchors.bottomMargin: 9
            text: win.osk ? "A  type      X  results      B  back" : "X  keyboard      A  open      B  close"
            color: "#4d6a8c"
            font.family: Palette.DISPLAY_FONT
            font.pixelSize: 11
            font.letterSpacing: 1.2
        }
    }
}
