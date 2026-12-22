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
    readonly property var chips: ({ game: "GAME", app: "APP", windows: "WINDOWS", setting: "SETTING",
                                    power: "POWER", file: "FILE", calc: "CALC", web: "WEB", item: "" })

    function openSearch() {
        host.reindex()
        field.text = ""
        sel = 0
        host.query("")
        visible = true
        requestActivate()
        field.forceActiveFocus()
    }
    function closeSearch() { visible = false }
    function toggle() { if (visible) closeSearch(); else openSearch() }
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
        MouseArea { anchors.fill: parent; onClicked: win.closeSearch() }
    }

    Rectangle {
        id: panel
        width: Math.min(780, win.width - 80)
        height: bar.height + (win.results.length > 0 ? list.height + 22 : 0) + 20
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
                    if (e.key === Qt.Key_Down) win.sel = Math.min(win.sel + 1, Math.max(win.results.length - 1, 0))
                    else if (e.key === Qt.Key_Up) win.sel = Math.max(win.sel - 1, 0)
                    else if (e.key === Qt.Key_Return || e.key === Qt.Key_Enter) win.activateCurrent()
                    else if (e.key === Qt.Key_Escape) win.closeSearch()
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
            x: 14
            y: bar.y + bar.height + 10
            width: panel.width - 28
            height: Math.min(win.results.length, 9) * 56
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
                    color: "#101c2e"
                    border.color: "#244566"; border.width: 1
                    Image {
                        id: ico
                        anchors.fill: parent; anchors.margins: 3
                        asynchronous: false
                        sourceSize.width: 64; sourceSize.height: 64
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
    }
}
