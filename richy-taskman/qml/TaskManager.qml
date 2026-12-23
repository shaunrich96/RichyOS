import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import QtQuick.Controls.Material

ApplicationWindow {
    id: window
    visible: true
    width: 900
    height: 600
    minimumWidth: 700
    minimumHeight: 500
    title: "RichyOS Task Manager"
    color: "#0a0a0f"

    Material.theme: Material.Dark
    Material.accent: "#00d2ff"
    Material.primary: "#0a0a0f"
    Material.background: "#11111a"
    Material.foreground: "#e8eef7"

    property var processes: processModel.processes
    property var stats: systemStats

    function formatBytes(bytes) {
        if (bytes < 1024) return bytes + " B";
        if (bytes < 1024*1024) return (bytes/1024).toFixed(1) + " KB";
        if (bytes < 1024*1024*1024) return (bytes/1024/1024).toFixed(1) + " MB";
        return (bytes/1024/1024/1024).toFixed(1) + " GB";
    }

    function killProcess(pid) {
        taskManager.killProcess(pid);
    }

    // Top bar with system stats
    header: ToolBar {
        background: Rectangle { color: "#11111a"; border.color: "#222a38"; border.width: 1 }
        contentHeight: 80

        RowLayout {
            anchors.fill: parent
            anchors.margins: 16
            spacing: 24

            // CPU
            ColumnLayout {
                Label { text: "CPU"; color: "#8a93a0"; font.pointSize: 10; Layout.alignment: Qt.AlignHCenter }
                Label {
                    id: cpuLabel
                    text: stats.cpu.toFixed(1) + "%"
                    color: "#00d2ff"
                    font.pointSize: 18
                    font.bold: true
                    Layout.alignment: Qt.AlignHCenter
                }
                ProgressBar {
                    value: stats.cpu / 100
                    Layout.preferredWidth: 80
                    Layout.alignment: Qt.AlignHCenter
                    background: Rectangle { color: "#222a38"; radius: 4 }
                    contentItem: Rectangle { color: "#00d2ff"; radius: 4 }
                }
            }

            // Memory
            ColumnLayout {
                Label { text: "MEMORY"; color: "#8a93a0"; font.pointSize: 10; Layout.alignment: Qt.AlignHCenter }
                Label {
                    id: memLabel
                    text: stats.mem.toFixed(1) + "%"
                    color: "#00d2ff"
                    font.pointSize: 18
                    font.bold: true
                    Layout.alignment: Qt.AlignHCenter
                }
                ProgressBar {
                    value: stats.mem / 100
                    Layout.preferredWidth: 80
                    Layout.alignment: Qt.AlignHCenter
                    background: Rectangle { color: "#222a38"; radius: 4 }
                    contentItem: Rectangle { color: "#00a8c8"; radius: 4 }
                }
            }

            // Disk
            ColumnLayout {
                Label { text: "DISK"; color: "#8a93a0"; font.pointSize: 10; Layout.alignment: Qt.AlignHCenter }
                Label {
                    id: diskLabel
                    text: stats.disk.toFixed(1) + "%"
                    color: "#00d2ff"
                    font.pointSize: 18
                    font.bold: true
                    Layout.alignment: Qt.AlignHCenter
                }
                ProgressBar {
                    value: stats.disk / 100
                    Layout.preferredWidth: 80
                    Layout.alignment: Qt.AlignHCenter
                    background: Rectangle { color: "#222a38"; radius: 4 }
                    contentItem: Rectangle { color: "#0088aa"; radius: 4 }
                }
            }

            Item { Layout.fillWidth: true }

            Button {
                text: "Refresh"
                onClicked: taskManager.refreshAll()
                Material.elevated: true
                background: Rectangle {
                    color: "#00d2ff"
                    radius: 6
                }
                contentItem: Text {
                    text: "Refresh"
                    color: "#0a0a0f"
                    font.bold: true
                }
            }
        }
    }

    // Tab bar
    tabBar: TabBar {
        id: tabBar
        background: Rectangle { color: "#11111a"; border.color: "#222a38"; border.width: 1 }
        TabButton { text: "Processes" }
        TabButton { text: "Performance" }
    }

    StackLayout {
        id: stackLayout
        anchors.fill: parent
        currentIndex: tabBar.currentIndex

        // Processes Tab
        Rectangle {
            color: "transparent"
            ListView {
                anchors.fill: parent
                anchors.margins: 12
                model: processes
                spacing: 4
                clip: true

                delegate: Rectangle {
                    width: ListView.view.width
                    height: 56
                    color: ListView.isCurrentItem ? "#00d2ff" : "#11111a"
                    border.color: "#222a38"
                    border.width: 1
                    radius: 8

                    RowLayout {
                        anchors.fill: parent
                        anchors.margins: 12
                        spacing: 12

                        Label {
                            text: name
                            color: ListView.isCurrentItem ? "#0a0a0f" : "#e8eef7"
                            font.pointSize: 13
                            font.bold: true
                            Layout.fillWidth: true
                            elide: Text.ElideRight
                        }

                        Label {
                            text: "CPU: " + cpu.toFixed(1) + "%"
                            color: ListView.isCurrentItem ? "#0a0a0f" : "#00d2ff"
                            font.pointSize: 11
                            Layout.alignment: Qt.AlignRight | Qt.AlignVCenter
                        }

                        Label {
                            text: "MEM: " + mem.toFixed(1) + "%"
                            color: ListView.isCurrentItem ? "#0a0a0f" : "#00a8c8"
                            font.pointSize: 11
                            Layout.alignment: Qt.AlignRight | Qt.AlignVCenter
                        }

                        Label {
                            text: status
                            color: ListView.isCurrentItem ? "#0a0a0f" : "#8a93a0"
                            font.pointSize: 11
                            Layout.alignment: Qt.AlignRight | Qt.AlignVCenter
                        }

                        Button {
                            text: "End Task"
                            Layout.alignment: Qt.AlignRight | Qt.AlignVCenter
                            visible: ListView.isCurrentItem
                            onClicked: killProcess(pid)
                            background: Rectangle {
                                color: "#ff0055"
                                radius: 4
                            }
                            contentItem: Text {
                                text: "End Task"
                                color: "white"
                                font.bold: true
                            }
                        }
                    }

                    MouseArea {
                        anchors.fill: parent
                        onClicked: ListView.view.currentIndex = index
                    }
                }
            }
        }

        // Performance Tab (placeholder - could add charts)
        Rectangle {
            color: "transparent"
            ColumnLayout {
                anchors.centerIn: parent
                Label {
                    text: "Performance Graphs\n(Coming in next update)"
                    color: "#8a93a0"
                    font.pointSize: 16
                    horizontalAlignment: Text.AlignHCenter
                }
            }
        }
    }

    // Footer
    footer: ToolBar {
        background: Rectangle { color: "#11111a"; border.color: "#222a38"; border.width: 1 }
        contentHeight: 48

        RowLayout {
            anchors.fill: parent
            anchors.margins: 16

            Label {
                text: "Processes: " + processes.length
                color: "#8a93a0"
                font.pointSize: 11
            }

            Item { Layout.fillWidth: true }

            Label {
                id: netLabel
                text: "Network: Up " + (stats.netUp/1024).toFixed(1) + " KB/s  Down " + (stats.netDown/1024).toFixed(1) + " KB/s"
                color: "#8a93a0"
                font.pointSize: 11
                Layout.alignment: Qt.AlignRight
            }
        }
    }
}