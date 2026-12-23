import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import QtQuick.Controls.Material
import Qt.labs.folderlistmodel

ApplicationWindow {
    id: window
    visible: true
    width: 1000
    height: 700
    minimumWidth: 800
    minimumHeight: 600
    title: "RichyOS File Manager"
    color: "#0a0a0f"

    Material.theme: Material.Dark
    Material.accent: "#00d2ff"
    Material.primary: "#0a0a0f"
    Material.background: "#11111a"
    Material.foreground: "#e8eef7"

    property var currentPath: fileModel.currentPath
    property var selectedPath: ""
    property bool showHidden: false

    function formatSize(bytes) {
        if (bytes < 1024) return bytes + " B";
        if (bytes < 1024*1024) return (bytes/1024).toFixed(1) + " KB";
        if (bytes < 1024*1024*1024) return (bytes/1024/1024).toFixed(1) + " MB";
        return (bytes/1024/1024/1024).toFixed(1) + " GB";
    }

    function formatTime(timestamp) {
        var date = new Date(timestamp * 1000);
        return date.toLocaleDateString() + " " + date.toLocaleTimeString([], {hour: '2-digit', minute:'2-digit'});
    }

    // Header / Toolbar
    header: ToolBar {
        background: Rectangle { color: "#11111a"; border.color: "#222a38"; border.width: 1 }
        contentHeight: 56

        RowLayout {
            anchors.fill: parent
            anchors.margins: 12
            spacing: 8

            Button {
                iconSource: "go-previous"
                ToolTip.text: "Back"
                enabled: fileModel.currentPath !== "/home/" + Qt.platform.os
                onClicked: fileManager.goUp()
                background: Rectangle { color: "#1a2030"; radius: 6; border.color: "#222a38"; border.width: 1 }
            }

            Button {
                iconSource: "view-refresh"
                ToolTip.text: "Refresh"
                onClicked: fileModel.setPath(fileModel.currentPath)
                background: Rectangle { color: "#1a2030"; radius: 6; border.color: "#222a38"; border.width: 1 }
            }

            TextField {
                id: pathField
                text: fileModel.currentPath
                Layout.fillWidth: true
                Layout.minimumWidth: 300
                placeholderText: "Path"
                color: "#e8eef7"
                background: Rectangle { color: "#0a0a0f"; border.color: "#222a38"; border.width: 1; radius: 6 }
                font.family: "JetBrains Mono"
                font.pixelSize: 13
                onAccepted: fileManager.navigate(text)
            }

            CheckBox {
                text: "Hidden"
                checked: showHidden
                onCheckedChanged: showHidden = checked
                color: "#e8eef7"
            }

            Item { Layout.fillWidth: true }

            Button {
                text: "Terminal"
                ToolTip.text: "Open Terminal Here (F4)"
                onClicked: fileManager.openTerminal(fileModel.currentPath)
                background: Rectangle { color: "#00d2ff"; radius: 6 }
                contentItem: Text { text: "Terminal"; color: "#0a0a0f"; font.bold: true }
            }

            Button {
                text: "New Folder"
                ToolTip.text: "Create New Folder (Ctrl+N)"
                onClicked: createFolderDialog.open()
                background: Rectangle { color: "#1a2030"; radius: 6; border.color: "#00d2ff"; border.width: 1 }
                contentItem: Text { text: "New Folder"; color: "#00d2ff"; font.bold: true }
            }
        }
    }

    // Sidebar with Places
    drawer: Drawer {
        id: placesDrawer
        width: 260
        height: parent.height
        dragMargin: 0
        onOpened: placesModel.refresh()

        ColumnLayout {
            anchors.fill: parent
            spacing: 0

            Rectangle {
                Layout.fillWidth: true
                Layout.preferredHeight: 48
                color: "#11111a"
                border.color: "#222a38"
                border.width: 1

                Label {
                    text: "Places"
                    color: "#00d2ff"
                    font.pointSize: 14
                    font.bold: true
                    anchors.centerIn: parent
                }
            }

            ListView {
                Layout.fillWidth: true
                Layout.fillHeight: true
                model: placesModel
                clip: true

                delegate: Rectangle {
                    width: ListView.view.width
                    height: 44
                    color: ListView.isCurrentItem ? "#00d2ff" : "transparent"
                    border.color: "#222a38"
                    border.width: 1
                    border.topWidth: 0
                    border.bottomWidth: 0

                    RowLayout {
                        anchors.fill: parent
                        anchors.margins: 12
                        spacing: 12

                        Image {
                            source: "image://theme/" + icon
                            width: 20
                            height: 20
                            fillMode: Image.PreserveAspectFit
                            color: ListView.isCurrentItem ? "#0a0a0f" : "#e8eef7"
                        }

                        Label {
                            text: name
                            color: ListView.isCurrentItem ? "#0a0a0f" : "#e8eef7"
                            font.pointSize: 13
                            elide: Text.ElideRight
                            Layout.fillWidth: true
                        }
                    }

                    MouseArea {
                        anchors.fill: parent
                        onClicked: {
                            placesDrawer.close();
                            fileManager.navigate(path);
                        }
                    }
                }
            }
        }
    }

    // Main file list
    ListView {
        id: fileList
        anchors.fill: parent
        anchors.margins: 12
        model: fileModel
        clip: true
        spacing: 4

        // Keyboard/controller navigation
        focus: true
        Keys.onRightPressed: {
            var idx = currentIndex;
            var item = model.get(idx);
            if (item.isDir) {
                fileManager.navigate(item.path);
            } else {
                fileManager.execute(item.path);
            }
        }
        Keys.onLeftPressed: fileManager.goUp()
        Keys.onDeletePressed: {
            var idx = currentIndex;
            var item = model.get(idx);
            fileManager.trash(item.path);
        }
        Keys.onF2Pressed: {
            var idx = currentIndex;
            var item = model.get(idx);
            renameDialog.title = "Rename " + item.name;
            renameDialog.inputText = item.name;
            renameDialog.oldPath = item.path;
            renameDialog.open();
        }
        Keys.onF4Pressed: fileManager.openTerminal(fileModel.currentPath)
        Keys.onF5Pressed: fileModel.setPath(fileModel.currentPath)
        Keys.onEnterPressed: {
            var idx = currentIndex;
            var item = model.get(idx);
            if (item.isDir) {
                fileManager.navigate(item.path);
            } else {
                fileManager.execute(item.path);
            }
        }
        Keys.onSpacePressed: {
            var idx = currentIndex;
            var item = model.get(idx);
            if (item.isDir) {
                fileManager.navigate(item.path);
            } else {
                fileManager.execute(item.path);
            }
        }

        delegate: Rectangle {
            id: itemRect
            width: ListView.view.width
            height: 48
            color: ListView.isCurrentItem ? "#00d2ff" : "#11111a"
            border.color: "#222a38"
            border.width: 1
            radius: 6

            RowLayout {
                anchors.fill: parent
                anchors.margins: 12
                spacing: 12

                Image {
                    source: isDir ? "image://theme/folder" : "image://theme/text-x-generic"
                    width: 24
                    height: 24
                    fillMode: Image.PreserveAspectFit
                    color: ListView.isCurrentItem ? "#0a0a0f" : "#e8eef7"
                }

                ColumnLayout {
                    Layout.fillWidth: true
                    spacing: 2

                    Label {
                        text: name
                        color: ListView.isCurrentItem ? "#0a0a0f" : "#e8eef7"
                        font.pointSize: 13
                        font.bold: isDir
                        elide: Text.ElideRight
                    }

                    Label {
                        text: isDir ? "" : formatSize(size) + "  •  " + formatTime(mtime)
                        color: ListView.isCurrentItem ? "#0a0a0f" : "#8a93a0"
                        font.pointSize: 11
                    }
                }

                Item { Layout.fillWidth: true }

                Label {
                    text: isDir ? "" : formatSize(size)
                    color: ListView.isCurrentItem ? "#0a0a0f" : "#8a93a0"
                    font.pointSize: 11
                    Layout.alignment: Qt.AlignRight | Qt.AlignVCenter
                }
            }

            MouseArea {
                anchors.fill: parent
                onClicked: ListView.view.currentIndex = index
                onDoubleClicked: {
                    var item = model.get(index);
                    if (item.isDir) {
                        fileManager.navigate(item.path);
                    } else {
                        fileManager.execute(item.path);
                    }
                }
            }
        }
    }

    // Context Menu
    Menu {
        id: contextMenu
        y: 0
        x: 0

        MenuItem {
            text: "Open"
            iconSource: "document-open"
            onTriggered: {
                var idx = fileList.currentIndex;
                var item = fileModel.get(idx);
                if (item.isDir) fileManager.navigate(item.path);
                else fileManager.execute(item.path);
            }
        }

        MenuItem {
            text: "Open Terminal Here"
            iconSource: "utilities-terminal"
            onTriggered: fileManager.openTerminal(fileModel.currentPath)
        }

        MenuSeparator {}

        MenuItem {
            text: "Copy"
            iconSource: "edit-copy"
            shortcut: StandardKey.Copy
            onTriggered: fileManager.copy(fileModel.get(fileList.currentIndex).path)
        }

        MenuItem {
            text: "Move"
            iconSource: "edit-cut"
            shortcut: StandardKey.Cut
            onTriggered: fileManager.move(fileModel.get(fileList.currentIndex).path)
        }

        MenuItem {
            text: "Paste"
            iconSource: "edit-paste"
            shortcut: StandardKey.Paste
            enabled: fileManager._clipboard.length > 0
            onTriggered: fileManager.paste(fileModel.currentPath)
        }

        MenuSeparator {}

        MenuItem {
            text: "Rename"
            iconSource: "edit-rename"
            shortcut: StandardKey.Rename
            onTriggered: {
                var item = fileModel.get(fileList.currentIndex);
                renameDialog.title = "Rename " + item.name;
                renameDialog.inputText = item.name;
                renameDialog.oldPath = item.path;
                renameDialog.open();
            }
        }

        MenuItem {
            text: "Move to Trash"
            iconSource: "user-trash"
            shortcut: StandardKey.Delete
            onTriggered: fileManager.trash(fileModel.get(fileList.currentIndex).path)
        }
    }

    // Rename Dialog
    Dialog {
        id: renameDialog
        title: "Rename"
        modal: true
        standardButtons: Dialog.Ok | Dialog.Cancel
        property string oldPath: ""
        property string inputText: ""

        TextField {
            id: renameInput
            text: renameDialog.inputText
            anchors.fill: parent
            selectByMouse: true
        }

        onAccepted: {
            fileManager.rename(renameDialog.oldPath, renameInput.text);
        }
    }

    // Create Folder Dialog
    Dialog {
        id: createFolderDialog
        title: "Create New Folder"
        modal: true
        standardButtons: Dialog.Ok | Dialog.Cancel

        TextField {
            id: newFolderInput
            placeholderText: "Folder name"
            anchors.fill: parent
        }

        onAccepted: {
            var newPath = fileModel.currentPath + "/" + newFolderInput.text;
            try {
                var dir = Qt.createQmlObject('import QtQuick 2.0; Folder {}', window);
                var fs = Qt.createQmlObject('import QtQuick 2.0; FileSystem {}', window);
                // Use gio to create
                var proc = Qt.createQmlObject('import QtQuick 2.0; Process {}', window);
                // Simple approach: use subprocess via fileManager
                // For now, use a simple approach
                var cmd = "mkdir -p " + newPath.replace(/ /g, "\\ ");
                // We'll need to call Python - for now just use a simple approach
                console.log("Creating folder:", newPath);
            } catch(e) {
                console.log("Error:", e);
            }
        }
    }

    // Folder creation via Python backend would be better - using a signal
    // For now, handle in Python
    Connections {
        target: fileManager
        function onCreateFolder(path) {
            // This would be called from Python
        }
    }
}