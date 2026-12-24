import QtQuick
import QtQuick.Window
import "Palette.js" as Palette

Window {
    id: win
    width: 1280
    height: 720
    // truly full screen in the menu, so that the desktop's top bar doesn't cover its edge; the dock is maximised by a KWin rule
    visibility: mode === "full" ? Window.FullScreen : Window.Windowed
    color: "transparent"
    flags: Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint
    title: "RichyOS XMB"

    property string mode: "dock"            // "dock" (macOS-style) or "full" (classic XMB)
    property int cat: 0
    property int sel: 0
    property bool popupOpen: false
    property real popupX: width / 2
    property var categories: host ? host.categories : []
    readonly property var currentItems: (categories.length && cat < categories.length) ? categories[cat].items : []

    function launchItem(it) {
        host.launch(it.argv)
        popupOpen = false
        if (mode === "full") mode = "dock"
    }
    // The categories can change under us (the first launched game adds a Recent row in front; the once-a-minute reload can add
    // or remove others), so the open category is remembered by its id and found again after every change, never by position.
    property string catId: ""
    function indexOfCat(id, fallback) {
        for (var k = 0; k < categories.length; k++) if (categories[k].id === id) return k
        return fallback
    }
    onCatChanged: catId = (cat >= 0 && cat < categories.length) ? categories[cat].id : ""
    onCategoriesChanged: {
        if (catId === "" || categories.length === 0) return
        var k = indexOfCat(catId, Math.min(cat, categories.length - 1))
        if (k !== cat) cat = k
    }
    function openCategory(i, cx) {
        if (popupOpen && cat === i) { host.sound("back"); popupOpen = false; return }
        var wanted = (i >= 0 && i < categories.length) ? categories[i].id : ""     // the one that was clicked, in the list the dock shows
        host.reload()
        cat = wanted ? indexOfCat(wanted, i) : i
        sel = 0; popupX = cx; popupOpen = true
        host.sound("open")
        keys.forceActiveFocus()
    }
    function toggleFull() {
        if (mode === "full") { host.sound("back"); mode = "dock"; return }
        host.sound("open")
        popupOpen = false
        host.reload()
        sel = 0
        mode = "full"
        requestActivate()
        keys.forceActiveFocus()
    }
    // Moving with the keys or a pad ticks, but only when something moved; passing the pointer over things stays quiet.
    function moveTo(i) { if (i !== sel) { sel = i; host.sound("move") } }
    function moveToCategory(i) { if (i !== cat) host.sound("category"); cat = i; sel = 0 }
    function updateMask() {
        if (!host) return
        if (mode === "full") { host.setInputRects([]); return }
        var r = [[dock.x - 30, dock.y - 90, dock.width + 60, dock.height + 110]]
        if (popupOpen) r.push([popup.x, popup.y, popup.width, popup.height])
        host.setInputRects(r)
    }
    onModeChanged: updateMask()
    onPopupOpenChanged: updateMask()
    onWidthChanged: updateMask()
    onHeightChanged: updateMask()
    Component.onCompleted: updateMask()
    Connections { target: host; function onToggleRequested() { win.toggleFull() } }

    Item {
        id: keys
        anchors.fill: parent
        focus: true
        Keys.onPressed: (e) => {
            if (!(win.mode === "full" || win.popupOpen)) return
            var n = win.currentItems.length
            if (e.key === Qt.Key_Down) win.moveTo(Math.min(win.sel + 1, Math.max(n - 1, 0)))
            else if (e.key === Qt.Key_Up) win.moveTo(Math.max(win.sel - 1, 0))
            else if (e.key === Qt.Key_Left || e.key === Qt.Key_Right) {
                var c = Math.max(0, Math.min(win.categories.length - 1, win.cat + (e.key === Qt.Key_Left ? -1 : 1)))
                win.moveToCategory(c)
                if (win.mode === "dock") win.popupX = dock.x + dock.centerOf(c)
            }
            else if ((e.key === Qt.Key_Return || e.key === Qt.Key_Enter) && n > 0) win.launchItem(win.currentItems[win.sel])
            else if (e.key === Qt.Key_Escape || e.key === Qt.Key_Backspace) {
                host.sound("back")
                if (win.mode === "full") win.mode = "dock"; else win.popupOpen = false
            }
            else return
            e.accepted = true
        }
    }

    FullView {
        anchors.fill: parent
        visible: opacity > 0.01
        opacity: win.mode === "full" ? 1 : 0
        Behavior on opacity { NumberAnimation { duration: 200 } }
        cats: win.categories
        cat: win.cat
        sel: win.sel
        onChosen: (item) => win.launchItem(item)
        onCategoryClicked: (i) => win.moveToCategory(i)
        onItemHovered: (i) => win.sel = i
    }

    Dock {
        id: dock
        visible: win.mode === "dock"
        anchors.horizontalCenter: parent.horizontalCenter
        anchors.bottom: parent.bottom
        anchors.bottomMargin: 14
        cats: win.categories
        openIndex: win.popupOpen ? win.cat : -1
        onActivated: (i, cx) => win.openCategory(i, dock.x + cx)
        onWidthChanged: win.updateMask()
    }

    DockList {
        id: popup
        visible: win.popupOpen && win.mode === "dock"
        x: Math.max(12, Math.min(win.width - width - 12, win.popupX - width / 2))
        y: dock.y - height - 40
        items: win.currentItems
        hint: win.categories.length ? Palette.hintFor(win.categories[win.cat].id) : ""
        glyph: win.categories.length ? win.categories[win.cat].icon : "apps"
        current: win.sel
        onChosen: (item) => win.launchItem(item)
        onHoveredIndex: (i) => win.sel = i
        onHeightChanged: win.updateMask()
        onXChanged: win.updateMask()
    }
}
