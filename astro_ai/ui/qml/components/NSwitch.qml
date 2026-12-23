import QtQuick
import QtQuick.Controls.Basic

// On = purple, off = grey: clear at a glance on the dark theme.
Switch {
    id: sw
    implicitWidth: 46; implicitHeight: 28
    padding: 0
    opacity: enabled ? 1 : 0.5
    indicator: Rectangle {
        width: 46; height: 26; radius: 13
        y: (sw.height - height) / 2
        color: sw.checked ? Theme.purple : Theme.surface2
        border.color: sw.checked ? Theme.purple : Theme.border2
        Behavior on color { ColorAnimation { duration: 120 } }
        Rectangle {
            readonly property bool atEnd: sw.checked !== sw.mirrored
            x: atEnd ? parent.width - width - 3 : 3
            anchors.verticalCenter: parent.verticalCenter
            width: 20; height: 20; radius: 10
            color: sw.checked ? "#ffffff" : Theme.dim
            Behavior on x { NumberAnimation { duration: 120 } }
        }
    }
    contentItem: Item {}
    HoverHandler { cursorShape: Qt.PointingHandCursor }
}
