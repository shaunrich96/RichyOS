import QtQuick

// A rounded icon tile: item artwork / theme icon when there is one, else the category glyph.
Item {
    id: t
    property string glyph: "apps"
    property string icon: ""
    property color tint: "#8e8e93"
    readonly property bool hasArt: art.status === Image.Ready
    readonly property string src: icon === "" ? "" : (icon.charAt(0) === "/" ? "file://" + icon : "image://theme/" + icon)

    Rectangle {
        anchors.fill: parent
        radius: t.hasArt && t.icon.charAt(0) === "/" ? 6 : t.width * 0.23
        visible: !(t.hasArt && t.icon.charAt(0) === "/")
        gradient: Gradient {
            GradientStop { position: 0.0; color: Qt.lighter(t.tint, 1.28) }
            GradientStop { position: 1.0; color: Qt.darker(t.tint, 1.22) }
        }
        border.color: "#66ffffff"
        border.width: 1
        Rectangle {          // soft top highlight
            anchors { left: parent.left; right: parent.right; top: parent.top; margins: 1 }
            height: parent.height * 0.45
            radius: parent.radius
            gradient: Gradient {
                GradientStop { position: 0.0; color: "#40ffffff" }
                GradientStop { position: 1.0; color: "#00ffffff" }
            }
        }
    }
    Image {
        id: art
        anchors.fill: parent
        anchors.margins: icon.charAt(0) === "/" ? 0 : t.width * 0.12
        source: t.src
        visible: status === Image.Ready
        fillMode: icon.charAt(0) === "/" ? Image.PreserveAspectCrop : Image.PreserveAspectFit
        sourceSize: Qt.size(256, 256)
        asynchronous: true
    }
    Image {
        anchors.centerIn: parent
        width: parent.width * 0.56
        height: width
        visible: !t.hasArt
        source: "assets/" + t.glyph + ".svg"
        sourceSize: Qt.size(128, 128)
    }
}
