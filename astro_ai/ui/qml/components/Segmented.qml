import QtQuick
import QtQuick.Controls.Basic

// A few choices side by side, one of them on.
Rectangle {
    id: seg
    property var options: []      // [{value, label}]
    property var current
    signal picked(var value)
    implicitWidth: row.implicitWidth + 8
    implicitHeight: 42
    radius: 13
    color: Theme.bg
    border.color: Theme.border
    Row {
        id: row
        anchors.centerIn: parent
        spacing: 2
        Repeater {
            model: seg.options
            AbstractButton {
                id: opt
                required property var modelData
                readonly property bool on: seg.current === modelData.value
                height: 34
                leftPadding: 16; rightPadding: 16
                hoverEnabled: true
                text: modelData.label
                onClicked: seg.picked(modelData.value)
                HoverHandler { cursorShape: Qt.PointingHandCursor }
                contentItem: Text {
                    text: opt.text; color: opt.on ? Theme.text : Theme.muted
                    font.family: Theme.fontFor(text); font.pixelSize: 14; font.weight: Font.Medium
                    verticalAlignment: Text.AlignVCenter
                }
                background: Rectangle {
                    radius: 10
                    color: opt.on ? Theme.border2 : opt.hovered ? Theme.surface2 : "transparent"
                    border.width: opt.visualFocus ? 2 : 0; border.color: Theme.text
                }
            }
        }
    }
}
