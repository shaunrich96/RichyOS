import QtQuick
import "Palette.js" as Palette

// The XMB-style vertical list that pops up above a dock icon (also used by the full view).
Rectangle {
    id: list
    property var items: []
    property string hint: ""
    property string glyph: "apps"
    property int current: 0
    signal chosen(var item)
    signal hoveredIndex(int i)

    readonly property bool covers: items.some((i) => i.icon.charAt(0) === "/")
    readonly property int rowH: covers ? 76 : 54
    width: 360
    height: Math.min(Math.max(items.length, 1), covers ? 6 : 7) * rowH + 16
    radius: 20
    color: "#e6050810"
    border.color: "#7000e5ff"
    border.width: 1

    Text {
        visible: list.items.length === 0
        anchors { fill: parent; margins: 20 }
        text: list.hint
        wrapMode: Text.WordWrap
        color: "#b3ffffff"
        font.family: Palette.BODY_FONT; font.pixelSize: 15
        verticalAlignment: Text.AlignVCenter
    }

    ListView {
        id: view
        anchors { fill: parent; margins: 10 }
        clip: true
        model: list.items
        currentIndex: list.current
        highlightMoveDuration: 120
        spacing: 4
        onCurrentIndexChanged: positionViewAtIndex(currentIndex, ListView.Contain)
        delegate: Rectangle {
            id: row
            required property int index
            required property var modelData
            width: view.width; height: list.rowH - 4
            radius: 12
            color: index === list.current ? "#3300e5ff" : "transparent"
            border.color: index === list.current ? "#66ffffff" : "transparent"
            Tile {
                id: tile
                x: 8; anchors.verticalCenter: parent.verticalCenter
                width: list.covers ? 48 : 38; height: list.covers ? 62 : 38
                glyph: list.glyph; icon: row.modelData.icon
            }
            Column {
                anchors { left: tile.right; leftMargin: 12; right: parent.right; rightMargin: 10; verticalCenter: parent.verticalCenter }
                Text { width: parent.width; text: row.modelData.title; color: "white"; elide: Text.ElideRight
                       font.family: Palette.BODY_FONT; font.pixelSize: 16; font.weight: Font.Medium }
                Text { width: parent.width; text: row.modelData.subtitle; color: "#99ffffff"; elide: Text.ElideRight
                       font.family: Palette.BODY_FONT; font.pixelSize: 12; visible: text !== "" }
            }
            MouseArea {
                anchors.fill: parent
                hoverEnabled: true
                onEntered: list.hoveredIndex(row.index)
                onClicked: list.chosen(row.modelData)
            }
        }
    }
}
