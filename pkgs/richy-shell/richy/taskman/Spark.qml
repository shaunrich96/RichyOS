import QtQuick

Item {
    id: spark
    property var values: []
    property real maxValue: 100
    property color color: "#00e5ff"

    Rectangle { anchors.fill: parent; color: "#08111e"; radius: 6; border.color: "#16304d"; border.width: 1 }
    Row {
        x: 2; y: 2
        width: spark.width - 4; height: spark.height - 4
        spacing: 1
        Repeater {
            model: spark.values.length
            Rectangle {
                width: Math.max(1, (spark.width - 4) / 60 - 1)
                height: Math.max(1, (spark.height - 4) * Math.min(spark.values[index] / Math.max(spark.maxValue, 1), 1))
                y: (spark.height - 4) - height
                color: spark.color
                opacity: 0.85
            }
        }
    }
}
