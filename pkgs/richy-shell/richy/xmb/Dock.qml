import QtQuick
import "Palette.js" as Palette

// macOS-style dock: icons magnify under the pointer; clicking one opens its XMB list above it.
Item {
    id: dock
    objectName: "dock"
    property var cats: []
    property int openIndex: -1
    property real base: 56
    property real gap: 14
    property real pad: 18
    property real maxScale: 1.6
    property real reach: 150
    property real mouseX: -1000
    readonly property bool hovered: hit.containsMouse
    readonly property real slot: base + gap
    signal activated(int index, real centerX)

    width: pad * 2 + cats.length * slot - gap
    height: base + 34

    readonly property real peakScale: {
        var m = 1
        for (var i = 0; i < cats.length; i++) m = Math.max(m, scaleAt(i))
        return m
    }

    function scaleAt(i) {
        if (!hovered) return 1
        var d = Math.abs(pad + i * slot + base / 2 - mouseX)
        return d >= reach ? 1 : 1 + (maxScale - 1) * 0.5 * (1 + Math.cos(Math.PI * d / reach))
    }
    function offsetAt(i) {
        var before = 0, total = 0
        for (var j = 0; j < cats.length; j++) {
            var e = (scaleAt(j) - 1) * base
            total += e
            if (j < i) before += e
        }
        return before + (scaleAt(i) - 1) * base / 2 - total / 2
    }
    function centerOf(i) { return pad + i * slot + base / 2 + offsetAt(i) }

    Rectangle {                              // the glass shelf
        anchors.fill: parent
        radius: 26
        color: "#8c03060d"
        border.color: "#8000e5ff"
        border.width: 1
        Rectangle {
            anchors { fill: parent; margins: 1 }
            radius: parent.radius - 1
            gradient: Gradient {
                GradientStop { position: 0.0; color: "#33ffffff" }
                GradientStop { position: 0.5; color: "#0affffff" }
                GradientStop { position: 1.0; color: "#00ffffff" }
            }
        }
    }

    MouseArea {
        id: hit
        anchors { left: parent.left; right: parent.right; bottom: parent.bottom }
        height: parent.height + 80
        hoverEnabled: true
        onPositionChanged: (m) => dock.mouseX = m.x
        onExited: dock.mouseX = -1000
        onClicked: (m) => {
            for (var i = 0; i < cats.length; i++)
                if (Math.abs(dock.centerOf(i) - m.x) < dock.base * dock.scaleAt(i) / 2) { dock.activated(i, dock.centerOf(i)); return }
        }
    }

    Repeater {
        model: dock.cats
        delegate: Item {
            id: cell
            required property int index
            required property var modelData
            readonly property real s: dock.scaleAt(index)
            width: dock.base; height: dock.base
            x: dock.pad + index * dock.slot + dock.offsetAt(index)
            y: dock.height - dock.base - 16
            scale: s
            transformOrigin: Item.Bottom
            Behavior on scale { NumberAnimation { duration: 90; easing.type: Easing.OutQuad } }

            Tile {
                anchors.fill: parent
                glyph: cell.modelData.icon
                tint: Palette.catTint(cell.modelData.id)
            }
            Rectangle {                      // "open" indicator dot
                visible: dock.openIndex === cell.index
                width: 5; height: 5; radius: 3; color: "#00e5ff"
                anchors { horizontalCenter: parent.horizontalCenter; top: parent.bottom; topMargin: 5 }
            }
            Rectangle {                      // hover label
                visible: dock.hovered && cell.s > 1.3
                anchors { horizontalCenter: parent.horizontalCenter; bottom: parent.top; bottomMargin: 8 }
                width: label.width + 20; height: 26; radius: 8
                color: "#d9050a14"; border.color: "#6600e5ff"
                Text { id: label; anchors.centerIn: parent; text: cell.modelData.title; color: "white"
                       font.family: Palette.BODY_FONT; font.pixelSize: 13; scale: 1 / Math.max(cell.s, 1) }
            }
        }
    }
}
