import QtQuick

Item {
    id: s
    property real size: 22
    property color color: Theme.blue
    width: size; height: size
    Rectangle {
        anchors.fill: parent
        radius: width / 2
        color: "transparent"
        border.color: Theme.border2
        border.width: 2
    }
    Canvas {
        id: arc
        anchors.fill: parent
        onPaint: {
            var ctx = getContext("2d")
            ctx.reset()
            ctx.strokeStyle = s.color
            ctx.lineWidth = 2
            ctx.lineCap = "round"
            ctx.beginPath()
            ctx.arc(width / 2, height / 2, width / 2 - 1, -Math.PI / 2, 0)
            ctx.stroke()
        }
        RotationAnimation on rotation {
            from: 0; to: 360; duration: 900; loops: Animation.Infinite; running: s.visible
        }
    }
}
