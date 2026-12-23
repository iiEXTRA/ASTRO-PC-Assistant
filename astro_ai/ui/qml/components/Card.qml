import QtQuick

Rectangle {
    property real pad: 20
    default property alias content: inner.data
    color: Theme.surface
    border.color: Theme.border
    border.width: 1
    radius: 22
    Item {
        id: inner
        anchors.fill: parent
        anchors.margins: parent.pad
    }
}
