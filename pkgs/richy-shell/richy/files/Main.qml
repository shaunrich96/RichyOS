import QtQuick
import QtQuick.Window
import "../xmb/Palette.js" as Palette

Window {
    id: win
    width: 1180
    height: 720
    minimumWidth: 820
    minimumHeight: 520
    visible: false
    color: "#05080f"
    title: host ? "Files \u2014 " + host.pathName : "Files"

    property int cur: 0
    property var selection: []
    property string zone: "list"
    property int placeSel: 0
    property string promptKind: ""
    property string promptTitle: ""
    property alias promptText: promptField.text
    property int promptTarget: -1
    property bool pathEditing: false
    property alias pathText: pathField.text
    property var entries: host ? host.entries : []
    property var places: host ? host.places : []
    readonly property color dim: "#6f8bab"
    readonly property color panel: "#0b1424"
    readonly property var tints: ({ folder: "#2f6bff", image: "#19c9ff", video: "#7a5cff", audio: "#ff8a3b", rom: "#00e5ff",
                                    windows: "#00b4ff", archive: "#d1a000", android: "#3ddc84", text: "#7d8aa5", file: "#4d6a8c" })
    readonly property var badges: ({ folder: "DIR", image: "IMG", video: "VID", audio: "AUD", rom: "ROM", windows: "EXE",
                                     archive: "ZIP", android: "APK", text: "TXT", file: "FILE" })

    function isSelected(i) { return selection.indexOf(i) >= 0 }
    function toggleSel(i) {
        var s = selection.slice(), at = s.indexOf(i)
        if (at >= 0) s.splice(at, 1); else s.push(i)
        s.sort(function (a, b) { return a - b })
        selection = s
    }
    function targets() { return selection.length > 0 ? selection : (entries.length > 0 ? [cur] : []) }
    function clampCur() { cur = Math.max(0, Math.min(cur, entries.length - 1)) }
    function refocus() { keys.forceActiveFocus() }
    function openPrompt(kind, title, text, target) {
        promptKind = kind; promptTitle = title; promptText = text; promptTarget = target === undefined ? -1 : target
        if (kind === "empty") keys.forceActiveFocus()
        else { promptField.forceActiveFocus(); promptField.selectAll() }
    }
    function closePrompt() { promptKind = ""; refocus() }
    function acceptPrompt() {
        var ok = true
        if (promptKind === "newfolder") {
            var name = promptText
            ok = host.newFolder(name)
            if (ok) cur = host.indexOf(name)
        } else if (promptKind === "rename") {
            var nn = promptText
            ok = host.rename(promptTarget, nn)
            if (ok) cur = host.indexOf(nn)
        } else if (promptKind === "empty") {
            host.emptyTrash(); selection = []; clampCur()
        }
        if (ok) closePrompt()
    }
    function startRename() {
        if (entries.length === 0 || host.inTrash) return
        var e = entries[cur]
        openPrompt("rename", "Rename", e.name, cur)
    }
    function trashSelected() {
        if (entries.length === 0) return
        host.trashItems(targets()); selection = []; clampCur()
    }
    function goTo(path) { zone = "list"; host.go(path) }
    function currentPlaceIndex() {
        for (var i = 0; i < places.length; i++) if (places[i].path === host.path) return i
        return 0
    }

    onVisibleChanged: if (visible) refocus()
    Connections { target: host; function onPathChanged() { win.selection = []; win.cur = host.focusIndex() } }
    Connections { target: host; function onEmptyTrashRequested() { win.openPrompt("empty", "Empty the trash?", "", -1) } }
    Connections { target: host; function onChanged() { win.selection = []; win.clampCur() } }   // rows are indices: a reorder would point them at other files

    Item {
        id: keys
        anchors.fill: parent
        focus: true
        Keys.onPressed: (e) => {
            var ctrl = (e.modifiers & Qt.ControlModifier) !== 0
            var shift = (e.modifiers & Qt.ShiftModifier) !== 0
            var alt = (e.modifiers & Qt.AltModifier) !== 0
            var last = Math.max(entries.length - 1, 0)
            if (win.promptKind === "empty") {
                if (e.key === Qt.Key_Return || e.key === Qt.Key_Enter) win.acceptPrompt()
                else if (e.key === Qt.Key_Escape) win.closePrompt()
                else return
                e.accepted = true
                return
            }
            if (win.zone === "places") {
                var lastPlace = Math.max(places.length - 1, 0)
                if (e.key === Qt.Key_Down) win.placeSel = Math.min(win.placeSel + 1, lastPlace)
                else if (e.key === Qt.Key_Up) win.placeSel = Math.max(win.placeSel - 1, 0)
                else if (e.key === Qt.Key_Home) win.placeSel = 0
                else if (e.key === Qt.Key_End) win.placeSel = lastPlace
                else if (e.key === Qt.Key_Return || e.key === Qt.Key_Enter) win.goTo(places[win.placeSel].path)
                else if (e.key === Qt.Key_Right || e.key === Qt.Key_Escape) win.zone = "list"
                else return
                e.accepted = true
                return
            }
            if (ctrl && e.key === Qt.Key_A) win.selection = entries.map(function (_, i) { return i })
            else if (ctrl && shift && e.key === Qt.Key_N) win.openPrompt("newfolder", "New folder", "", -1)
            else if (ctrl && e.key === Qt.Key_C) host.copyItems(win.targets())
            else if (ctrl && e.key === Qt.Key_X) host.cutItems(win.targets())
            else if (ctrl && e.key === Qt.Key_V) host.paste()
            else if (ctrl && e.key === Qt.Key_H) host.toggleHidden()
            else if (ctrl && e.key === Qt.Key_L) { win.pathEditing = true; pathField.text = host.path; pathField.forceActiveFocus(); pathField.selectAll() }
            else if (ctrl && e.key === Qt.Key_R || e.key === Qt.Key_F5) host.refresh()
            else if (ctrl && (e.key === Qt.Key_Q || e.key === Qt.Key_W)) win.close()
            else if (alt && e.key === Qt.Key_Left) host.back()
            else if (alt && e.key === Qt.Key_Right) host.forward()
            else if (alt && e.key === Qt.Key_Up) host.up()
            else if (e.key === Qt.Key_Down) win.cur = Math.min(win.cur + 1, last)
            else if (e.key === Qt.Key_Up) win.cur = Math.max(win.cur - 1, 0)
            else if (e.key === Qt.Key_PageDown) win.cur = Math.min(win.cur + 8, last)
            else if (e.key === Qt.Key_PageUp) win.cur = Math.max(win.cur - 8, 0)
            else if (e.key === Qt.Key_Home) win.cur = 0
            else if (e.key === Qt.Key_End) win.cur = last
            else if (e.key === Qt.Key_Left) { win.placeSel = win.currentPlaceIndex(); win.zone = "places" }
            else if (e.key === Qt.Key_Return || e.key === Qt.Key_Enter) host.activate(win.cur)
            else if (e.key === Qt.Key_Backspace) host.up()
            else if (e.key === Qt.Key_Space) { if (entries.length > 0) win.toggleSel(win.cur) }
            else if (e.key === Qt.Key_Delete) win.trashSelected()
            else if (e.key === Qt.Key_F2) win.startRename()
            else if (e.key === Qt.Key_Escape) { if (win.selection.length > 0) win.selection = []; else host.up() }
            else return
            e.accepted = true
        }
    }

    component Pill: Rectangle {
        property string label: ""
        property bool active: true
        signal clicked()
        height: 32; width: txt.implicitWidth + 28; radius: 9
        color: "transparent"
        border.color: active ? "#244566" : "#14202f"; border.width: 1
        opacity: active ? 1 : 0.45
        Text { id: txt; anchors.centerIn: parent; text: parent.label; color: parent.active ? "#cfe6ff" : win.dim
               font.family: Palette.DISPLAY_FONT; font.pixelSize: 10; font.letterSpacing: 1 }
        MouseArea { anchors.fill: parent; enabled: parent.active; onClicked: parent.clicked() }
    }
    component NavButton: Rectangle {
        property string glyph: ""
        property bool active: true
        signal clicked()
        width: 38; height: 38; radius: 10; color: "transparent"
        border.color: active ? "#244566" : "#14202f"; border.width: 1; opacity: active ? 1 : 0.4
        Text { anchors.centerIn: parent; text: parent.glyph; color: Palette.NEON; font.pixelSize: 20 }
        MouseArea { anchors.fill: parent; enabled: parent.active; onClicked: parent.clicked() }
    }

    // ---- top bar --------------------------------------------------------------------------------
    Item {
        id: top
        x: 0; y: 0; width: parent.width; height: 108
        Row {
            x: 20; y: 14; spacing: 8
            NavButton { glyph: "\u2039"; active: host && host.canBack; onClicked: host.back() }
            NavButton { glyph: "\u203a"; active: host && host.canForward; onClicked: host.forward() }
            NavButton { glyph: "\u2191"; onClicked: host.up() }
        }
        Rectangle {
            x: 156; y: 14; width: parent.width - 156 - 20; height: 38; radius: 10
            color: "#0d1422"; border.color: win.pathEditing ? Palette.NEON : "#1f3550"; border.width: 1
            Text { visible: !win.pathEditing; x: 14; anchors.verticalCenter: parent.verticalCenter
                   width: parent.width - 28; elide: Text.ElideMiddle
                   text: host ? (host.inTrash ? "Trash" : host.path) : ""; color: "#eaf6ff"
                   font.family: Palette.BODY_FONT; font.pixelSize: 16 }
            TextInput {
                id: pathField
                visible: win.pathEditing
                x: 14; anchors.verticalCenter: parent.verticalCenter; width: parent.width - 28
                color: "#eaf6ff"; selectionColor: "#2200e5ff"; clip: true
                font.family: Palette.BODY_FONT; font.pixelSize: 16
                Keys.onPressed: (e) => {
                    if (e.key === Qt.Key_Return || e.key === Qt.Key_Enter) { win.pathEditing = false; host.go(text); win.refocus() }
                    else if (e.key === Qt.Key_Escape) { win.pathEditing = false; win.refocus() }
                    else return
                    e.accepted = true
                }
            }
            MouseArea { anchors.fill: parent; enabled: !win.pathEditing
                        onClicked: { win.pathEditing = true; pathField.text = host.path; pathField.forceActiveFocus(); pathField.selectAll() } }
        }
        Row {
            x: 20; y: 62; spacing: 8
            Pill { label: "+ FOLDER"; active: host && !host.inTrash; onClicked: win.openPrompt("newfolder", "New folder", "", -1) }
            Pill { label: "CUT"; active: host && !host.inTrash && win.entries.length > 0; onClicked: host.cutItems(win.targets()) }
            Pill { label: "COPY"; active: host && !host.inTrash && win.entries.length > 0; onClicked: host.copyItems(win.targets()) }
            Pill { label: host && host.clipCount > 0 ? "PASTE (" + host.clipCount + ")" : "PASTE"
                   active: host && !host.inTrash && host.clipCount > 0; onClicked: host.paste() }
            Pill { label: "RENAME"; active: host && !host.inTrash && win.entries.length > 0; onClicked: win.startRename() }
            Pill { label: "TRASH"; active: host && !host.inTrash && win.entries.length > 0; onClicked: win.trashSelected() }
            Pill { visible: host && host.inTrash; label: "RESTORE"; active: win.entries.length > 0
                   onClicked: { host.restoreSelected(win.targets()); win.selection = [] } }
            Pill { visible: host && host.inTrash; label: "EMPTY TRASH"; active: win.entries.length > 0; onClicked: host.askEmptyTrash() }
        }
        Pill { anchors.right: parent.right; anchors.rightMargin: 20; y: 62
               label: host && host.showHidden ? "HIDDEN: SHOWN" : "HIDDEN: OFF"; onClicked: host.toggleHidden() }
        Rectangle { x: 20; y: parent.height - 1; width: parent.width - 40; height: 1; color: "#16304d" }
    }

    // ---- places ---------------------------------------------------------------------------------
    Item {
        id: sidebar
        x: 20; y: top.height + 10; width: 210; height: parent.height - top.height - 10 - footer.height - 8
        ListView {
            id: placeList
            anchors.fill: parent
            clip: true
            interactive: false
            model: win.places
            delegate: Rectangle {
                readonly property bool here: host && modelData.path === host.path
                width: placeList.width; height: 42; radius: 10
                color: here ? "#16304d" : "transparent"
                border.color: win.zone === "places" && index === win.placeSel ? Palette.NEON : "transparent"; border.width: 1
                Rectangle { x: 8; anchors.verticalCenter: parent.verticalCenter; width: 24; height: 24; radius: 6
                            color: "#101c2e"; border.color: "#244566"; border.width: 1
                            Text { anchors.centerIn: parent; text: modelData.label.charAt(0); color: Palette.NEON
                                   font.family: Palette.DISPLAY_FONT; font.pixelSize: 12 } }
                Text { x: 42; width: parent.width - 50; anchors.verticalCenter: parent.verticalCenter; elide: Text.ElideRight
                       text: modelData.label; color: here ? "#eaf6ff" : "#a9c4e0"; font.family: Palette.BODY_FONT; font.pixelSize: 16 }
                MouseArea { anchors.fill: parent; onClicked: win.goTo(modelData.path) }
            }
        }
    }
    Rectangle { x: 240; y: top.height + 10; width: 1; height: sidebar.height; color: "#16304d" }

    // ---- list -----------------------------------------------------------------------------------
    Item {
        id: listArea
        x: 252; y: top.height + 10; width: parent.width - 252 - 20; height: sidebar.height
        Item {
            id: cols
            width: parent.width; height: 28
            component Col: Text {
                property string sortKey: ""
                color: host && host.sortBy === sortKey ? Palette.NEON : win.dim
                font.family: Palette.DISPLAY_FONT; font.pixelSize: 10; font.letterSpacing: 1.5
                anchors.verticalCenter: parent.verticalCenter
                MouseArea { anchors.fill: parent; onClicked: host.setSort(parent.sortKey) }
            }
            Col { x: 54; sortKey: "name"; text: "NAME" + (host && host.sortBy === "name" ? (host.sortReverse ? "  \u25b2" : "  \u25bc") : "") }
            Col { x: parent.width - 330; width: 90; sortKey: "size"; horizontalAlignment: Text.AlignRight
                  text: "SIZE" + (host && host.sortBy === "size" ? (host.sortReverse ? "  \u25b2" : "  \u25bc") : "") }
            Col { x: parent.width - 220; width: 210; sortKey: "modified"; horizontalAlignment: Text.AlignRight
                  text: "MODIFIED" + (host && host.sortBy === "modified" ? (host.sortReverse ? "  \u25b2" : "  \u25bc") : "") }
        }
        ListView {
            id: list
            y: cols.height; width: parent.width; height: parent.height - cols.height
            clip: true
            model: win.entries
            currentIndex: win.cur
            highlightMoveDuration: 0
            onCurrentIndexChanged: positionViewAtIndex(currentIndex, ListView.Contain)
            delegate: Rectangle {
                width: list.width; height: 44; radius: 8
                color: win.isSelected(index) ? "#12365a" : (index % 2 ? "#08101c" : "transparent")
                border.color: index === win.cur && win.zone === "list" ? Palette.NEON : "transparent"; border.width: 1
                opacity: modelData.hidden ? 0.6 : 1
                Rectangle {
                    x: 8; anchors.verticalCenter: parent.verticalCenter; width: 34; height: 28; radius: 7
                    color: "#101c2e"; border.color: win.tints[modelData.kind] || "#4d6a8c"; border.width: 1
                    Text { anchors.centerIn: parent; text: win.badges[modelData.kind] || "FILE"
                           color: win.tints[modelData.kind] || "#4d6a8c"; font.family: Palette.DISPLAY_FONT; font.pixelSize: 8 }
                }
                Column {
                    x: 54; width: parent.width - 54 - 340; anchors.verticalCenter: parent.verticalCenter
                    Text { width: parent.width; text: modelData.name; elide: Text.ElideMiddle; color: "#eaf6ff"
                           font.family: Palette.BODY_FONT; font.pixelSize: 17 }
                    Text { visible: modelData.original !== ""; width: parent.width; text: "from " + modelData.original
                           elide: Text.ElideMiddle; color: win.dim; font.family: Palette.BODY_FONT; font.pixelSize: 11 }
                }
                Text { x: parent.width - 330; width: 90; horizontalAlignment: Text.AlignRight; anchors.verticalCenter: parent.verticalCenter
                       text: modelData.sizeText; color: win.dim; font.family: Palette.BODY_FONT; font.pixelSize: 14 }
                Text { x: parent.width - 220; width: 210; horizontalAlignment: Text.AlignRight; anchors.verticalCenter: parent.verticalCenter
                       text: modelData.modifiedText; color: win.dim; font.family: Palette.BODY_FONT; font.pixelSize: 14 }
                MouseArea {
                    anchors.fill: parent
                    onClicked: { win.zone = "list"; win.cur = index }
                    onDoubleClicked: { win.cur = index; host.activate(index) }
                }
            }
            Text { visible: win.entries.length === 0; anchors.centerIn: parent
                   text: host && host.inTrash ? "The trash is empty" : "This folder is empty"
                   color: win.dim; font.family: Palette.BODY_FONT; font.pixelSize: 17 }
        }
    }

    // ---- footer ---------------------------------------------------------------------------------
    Item {
        id: footer
        x: 0; y: parent.height - height; width: parent.width; height: 44
        Rectangle { x: 20; width: parent.width - 40; height: 1; color: "#16304d" }
        Text { x: 20; anchors.verticalCenter: parent.verticalCenter
               text: (host ? host.summary : "") + (win.selection.length > 0 ? "  \u00b7  " + win.selection.length + " selected" : "")
               color: win.dim; font.family: Palette.BODY_FONT; font.pixelSize: 13 }
        Text { anchors.horizontalCenter: parent.horizontalCenter; anchors.verticalCenter: parent.verticalCenter
               text: "Enter/A open   Space select   Esc/B up   Del trash   F2 rename   \u2190 places"
               color: "#4d6a8c"; font.family: Palette.BODY_FONT; font.pixelSize: 12 }
        Text { anchors.right: parent.right; anchors.rightMargin: 20; anchors.verticalCenter: parent.verticalCenter
               width: 340; horizontalAlignment: Text.AlignRight; elide: Text.ElideRight
               text: host ? host.lastMessage : ""; color: Palette.NEON; font.family: Palette.BODY_FONT; font.pixelSize: 13 }
    }

    // ---- prompt ---------------------------------------------------------------------------------
    Rectangle {
        anchors.fill: parent
        visible: win.promptKind !== ""
        color: "#cc000000"
        MouseArea { anchors.fill: parent }
        Rectangle {
            width: 520; height: win.promptKind === "empty" ? 200 : 210; radius: 18
            x: (parent.width - width) / 2; y: (parent.height - height) / 2
            color: "#f2060a12"; border.color: win.promptKind === "empty" ? "#ff3b6b" : Palette.NEON; border.width: 1
            Text { x: 28; y: 22; width: parent.width - 56; text: win.promptTitle; elide: Text.ElideRight; color: "#eaf6ff"
                   font.family: Palette.DISPLAY_FONT; font.pixelSize: 19 }
            Text { visible: win.promptKind === "empty"; x: 28; y: 66; width: parent.width - 56; wrapMode: Text.WordWrap
                   text: "Everything in the trash is deleted for good. This cannot be undone."
                   color: win.dim; font.family: Palette.BODY_FONT; font.pixelSize: 15 }
            Rectangle {
                visible: win.promptKind !== "empty"
                x: 28; y: 70; width: parent.width - 56; height: 46; radius: 10
                color: "#0d1422"; border.color: Palette.NEON; border.width: 1
                TextInput {
                    id: promptField
                    anchors.fill: parent; anchors.margins: 12
                    color: "#eaf6ff"; selectionColor: "#2200e5ff"; clip: true
                    font.family: Palette.BODY_FONT; font.pixelSize: 18
                    Keys.onPressed: (e) => {
                        if (e.key === Qt.Key_Return || e.key === Qt.Key_Enter) win.acceptPrompt()
                        else if (e.key === Qt.Key_Escape) win.closePrompt()
                        else return
                        e.accepted = true
                    }
                }
            }
            Row {
                anchors.horizontalCenter: parent.horizontalCenter; y: parent.height - 66; spacing: 14
                Rectangle {
                    width: 150; height: 42; radius: 10; color: "#16304d"
                    border.color: win.promptKind === "empty" ? "#ff3b6b" : Palette.NEON; border.width: 1
                    Text { anchors.centerIn: parent; text: win.promptKind === "empty" ? "EMPTY TRASH" : "OK"; color: "#eaf6ff"
                           font.family: Palette.DISPLAY_FONT; font.pixelSize: 12; font.letterSpacing: 1 }
                    MouseArea { anchors.fill: parent; onClicked: win.acceptPrompt() }
                }
                Rectangle {
                    width: 120; height: 42; radius: 10; color: "transparent"; border.color: "#1f3550"; border.width: 1
                    Text { anchors.centerIn: parent; text: "CANCEL"; color: win.dim
                           font.family: Palette.DISPLAY_FONT; font.pixelSize: 12; font.letterSpacing: 1 }
                    MouseArea { anchors.fill: parent; onClicked: win.closePrompt() }
                }
            }
        }
    }
}
