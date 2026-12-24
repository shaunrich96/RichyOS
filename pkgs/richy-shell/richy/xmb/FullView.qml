import QtQuick
import "Palette.js" as Palette

// Full-screen XMB: month-coloured waves, a horizontal row of categories, a vertical list of items.
Item {
    id: fv
    property var cats: []
    property int cat: 0
    property int sel: 0
    property var palette: Palette.month(new Date().getMonth())
    signal chosen(var item)
    signal categoryClicked(int i)
    signal itemHovered(int i)

    readonly property var items: (cats.length && cat < cats.length) ? cats[cat].items : []
    readonly property real rowY: height * 0.30
    readonly property real anchorX: width * 0.20

    Rectangle {
        anchors.fill: parent
        gradient: Gradient {
            GradientStop { position: 0.0; color: fv.palette[0] }
            GradientStop { position: 1.0; color: fv.palette[1] }
        }
    }
    Waves { anchors.fill: parent; tint: fv.palette[2] }

    Column {                                    // clock
        anchors { right: parent.right; top: parent.top; margins: 40 }
        spacing: 2
        Text { id: clock; anchors.right: parent.right; color: "white"; font.family: Palette.DISPLAY_FONT; font.pixelSize: 38; font.weight: Font.Light
               text: Qt.formatTime(new Date(), "h:mm AP") }
        Text { id: date; anchors.right: parent.right; color: "#ccffffff"; font.family: Palette.BODY_FONT; font.pixelSize: 15
               text: Qt.formatDate(new Date(), "dddd, d MMMM") }
        Timer { interval: 1000; running: fv.visible; repeat: true
                onTriggered: { clock.text = Qt.formatTime(new Date(), "h:mm AP"); date.text = Qt.formatDate(new Date(), "dddd, d MMMM") } }
    }

    Repeater {
        model: fv.cats
        delegate: Item {
            id: c
            required property int index
            required property var modelData
            readonly property bool cur: index === fv.cat
            readonly property real size: cur ? 96 : 62
            width: size; height: size
            x: fv.anchorX + (index - fv.cat) * 148 - size / 2 + (index > fv.cat ? 30 : 0)
            y: fv.rowY - size / 2
            opacity: cur ? 1 : 0.75
            Behavior on x { NumberAnimation { duration: 220; easing.type: Easing.OutCubic } }
            Behavior on width { NumberAnimation { duration: 220; easing.type: Easing.OutCubic } }
            Behavior on height { NumberAnimation { duration: 220; easing.type: Easing.OutCubic } }
            Tile { anchors.fill: parent; glyph: c.modelData.icon }
            Text {
                visible: c.cur
                anchors { horizontalCenter: parent.horizontalCenter; top: parent.bottom; topMargin: 10 }
                text: c.modelData.title; color: "white"; font.family: Palette.DISPLAY_FONT; font.pixelSize: 20
            }
            MouseArea { anchors.fill: parent; onClicked: fv.categoryClicked(c.index) }
        }
    }

    Text {
        visible: fv.items.length === 0 && fv.cats.length > 0
        x: fv.anchorX - 40; y: fv.rowY + 120; width: 560
        text: fv.cats.length ? Palette.hintFor(fv.cats[fv.cat].id) : ""
        wrapMode: Text.WordWrap; color: "#ccffffff"; font.family: Palette.BODY_FONT; font.pixelSize: 17
    }

    Repeater {
        model: fv.items
        delegate: Item {
            id: it
            required property int index
            required property var modelData
            readonly property int d: index - fv.sel
            readonly property bool cur: d === 0
            width: 600; height: 68
            x: fv.anchorX - 48
            y: fv.rowY + 112 + d * 76
            opacity: d < 0 ? 0 : Math.max(0, 1 - d * 0.12)
            visible: opacity > 0.01
            Behavior on y { NumberAnimation { duration: 180; easing.type: Easing.OutCubic } }
            Behavior on opacity { NumberAnimation { duration: 180 } }
            Tile {
                id: tile
                width: it.cur ? 62 : 50; height: it.modelData.icon.charAt(0) === "/" ? width * 1.16 : width
                anchors.verticalCenter: parent.verticalCenter
                glyph: fv.cats[fv.cat].icon; icon: it.modelData.icon
            }
            Column {
                anchors { left: tile.right; leftMargin: 18; verticalCenter: parent.verticalCenter }
                Text { text: it.modelData.title; color: "white"; font.family: Palette.BODY_FONT; font.pixelSize: it.cur ? 24 : 19
                       font.weight: it.cur ? Font.Medium : Font.Normal }
                Text { text: it.modelData.subtitle; color: "#bbffffff"; font.family: Palette.BODY_FONT; font.pixelSize: 13; visible: text !== "" }
            }
            MouseArea {
                anchors.fill: parent; hoverEnabled: true
                onEntered: fv.itemHovered(it.index)
                onClicked: fv.chosen(it.modelData)
            }
        }
    }

    Image {                                     // the selected game's cover, large
        id: bigCover
        readonly property string art: fv.sel >= 0 && fv.sel < fv.items.length && fv.items[fv.sel].icon.charAt(0) === "/" ? fv.items[fv.sel].icon : ""
        objectName: "bigCover"
        anchors { right: parent.right; rightMargin: parent.width * 0.07; bottom: parent.bottom; bottomMargin: parent.height * 0.12 }
        width: parent.width * 0.24; height: parent.height * 0.46
        source: art === "" ? "" : "file://" + art
        sourceSize: Qt.size(800, 800)
        fillMode: Image.PreserveAspectFit
        horizontalAlignment: Image.AlignRight
        asynchronous: true; mipmap: true
        opacity: status === Image.Ready ? 1 : 0
        Behavior on opacity { NumberAnimation { duration: 180 } }
    }

    Text {
        anchors { horizontalCenter: parent.horizontalCenter; bottom: parent.bottom; bottomMargin: 24 }
        color: "#99ffffff"; font.family: Palette.BODY_FONT; font.pixelSize: 13
        text: "Up / Down  Select        Left / Right  Category        Enter  Launch        Esc  Back to dock"
    }
}
