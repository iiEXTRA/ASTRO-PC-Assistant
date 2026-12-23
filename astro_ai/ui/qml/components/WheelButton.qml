import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts

// The round rainbow button at the end of a palette: opens the colour wheel.
Rectangle {
    id: btn
    property color value: "#ffffff"
    property bool active: true
    signal picked(string hex)
    width: 30; height: 30; radius: width / 2
    color: "transparent"
    opacity: active ? 1 : 0.4
    border.width: hov.hovered || pop.opened ? 2 : 0
    border.color: "#ffffff"

    Canvas {
        anchors.fill: parent; anchors.margins: 2
        onPaint: {
            var ctx = getContext("2d"), r = width / 2
            ctx.clearRect(0, 0, width, height)
            for (var a = 0; a < 360; a += 6) {
                ctx.beginPath(); ctx.moveTo(r, r)
                ctx.arc(r, r, r - 0.5, (a - 3.5) * Math.PI / 180, (a + 3.5) * Math.PI / 180)
                ctx.closePath(); ctx.fillStyle = Qt.hsva(a / 360, 0.95, 1, 1); ctx.fill()
            }
        }
        onWidthChanged: requestPaint()
    }
    Rectangle { anchors.centerIn: parent; width: parent.width * 0.36; height: width; radius: width / 2; color: "#0F0F18" }
    HoverHandler { id: hov; cursorShape: Qt.PointingHandCursor }
    TapHandler { enabled: btn.active; onTapped: pop.opened ? pop.close() : pop.open() }
    ToolTip.visible: hov.hovered && !pop.opened
    ToolTip.text: backend.t["wheel.open"]
    Accessible.role: Accessible.Button
    Accessible.name: backend.t["wheel.open"]

    onVisibleChanged: if (!visible) pop.close()
    Popup {
        id: pop
        parent: Overlay.overlay
        // next to the button, kept inside the window
        onAboutToShow: {
            var p = btn.mapToItem(Overlay.overlay, btn.width / 2, 0)
            x = Math.max(12, Math.min(Overlay.overlay.width - width - 12, p.x - width / 2))
            y = p.y - height - 10 > 12 ? p.y - height - 10 : Math.min(Overlay.overlay.height - height - 12, p.y + btn.height + 10)
        }
        padding: 16
        closePolicy: Popup.CloseOnEscape | Popup.CloseOnPressOutside
        background: Rectangle { radius: 18; color: Theme.surface; border.color: Theme.border2 }
        contentItem: ColumnLayout {
            spacing: 10
            Text { text: backend.t["wheel.open"]; color: Theme.text; font.family: Theme.bodyFont; font.pixelSize: 14
                   font.weight: Font.Medium; Layout.alignment: Qt.AlignHCenter }
            Loader {      // built the first time it is opened
                id: ld
                active: pop.opened || item !== null
                Layout.preferredWidth: 220
                sourceComponent: ColorWheel {
                    width: 220
                    value: btn.value
                    onPicked: (hex) => btn.picked(hex)
                }
            }
            NButton { Layout.fillWidth: true; text: backend.t["wheel.done"]; primary: true; onClicked: pop.close() }
        }
    }
}
