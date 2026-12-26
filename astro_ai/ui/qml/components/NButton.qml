import QtQuick
import QtQuick.Controls.Basic

Button {
    id: b
    property color accent: Theme.purple
    property bool primary: false
    property bool danger: false
    implicitHeight: 40
    leftPadding: 16; rightPadding: 16
    font.family: Theme.fontFor(text)
    font.pixelSize: 14
    font.weight: Font.Medium
    hoverEnabled: true
    HoverHandler { cursorShape: b.enabled ? Qt.PointingHandCursor : Qt.ArrowCursor }
    contentItem: Text {
        text: b.text
        font: b.font
        color: !b.enabled ? Theme.dim : (b.primary ? "#12061F" : (b.danger ? Theme.red : Theme.text))
        horizontalAlignment: Text.AlignHCenter
        verticalAlignment: Text.AlignVCenter
        elide: Text.ElideRight
    }
    background: Rectangle {
        radius: 12
        color: b.primary ? (b.down ? Qt.darker(b.accent, 1.2) : b.accent)
                         : (b.hovered && b.enabled ? Theme.hover : Theme.surface2)
        border.color: b.visualFocus ? Theme.text : b.primary ? "transparent" : Theme.border2
        border.width: b.visualFocus ? 2 : b.primary ? 0 : 1
        opacity: b.enabled ? 1 : 0.5
    }
}
