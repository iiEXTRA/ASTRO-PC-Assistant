import QtQuick

// An app's own icon; its first letter when it has none.
Item {
    id: root
    property var app: ({})
    property real size: 32
    implicitWidth: size; implicitHeight: size
    readonly property bool found: pic.status === Image.Ready
    Image {
        id: pic
        anchors.fill: parent
        asynchronous: true; smooth: true; mipmap: true
        fillMode: Image.PreserveAspectFit
        source: (root.app && backend.modeIcons[root.app.kind + "|" + root.app.target]) || ""
    }
    Rectangle {
        anchors.fill: parent
        visible: !root.found && pic.status !== Image.Loading
        radius: width * 0.28
        color: Theme.border2
        Text { anchors.centerIn: parent; text: ((root.app && root.app.app) || " ").charAt(0).toUpperCase(); color: Theme.text
               font.family: Theme.fontFor(text); font.pixelSize: root.size * 0.45; font.weight: Font.DemiBold }
    }
}
