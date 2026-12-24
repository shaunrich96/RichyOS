import QtQuick

// One icon: a cover picture (a file path) or a theme icon when there is one, else the category's own icon.
// The icons bring their own shape and shadow, so nothing is drawn behind them.
Item {
    id: t
    property string glyph: "apps"
    property string icon: ""
    readonly property bool cover: icon.charAt(0) === "/"
    readonly property bool hasArt: art.status === Image.Ready

    Image {
        id: art
        anchors.fill: parent
        source: t.icon === "" ? "" : (t.cover ? "file://" + t.icon : "image://theme/" + t.icon)
        visible: t.hasArt
        fillMode: Image.PreserveAspectFit        // a cover is shown whole: boxes come in every shape
        mipmap: true
        sourceSize: Qt.size(256, 256)
        asynchronous: true
    }
    Image {
        anchors.fill: parent
        visible: !t.hasArt
        source: "image://theme/richy-" + t.glyph
        fillMode: Image.PreserveAspectFit
        sourceSize: Qt.size(256, 256)
    }
}
