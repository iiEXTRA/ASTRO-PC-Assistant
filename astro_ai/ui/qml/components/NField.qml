import QtQuick
import QtQuick.Controls.Basic

TextField {
    id: f
    implicitHeight: 42
    color: Theme.text
    placeholderTextColor: Theme.dim
    selectionColor: Theme.purple
    font.family: Theme.fontFor(text || placeholderText)
    font.pixelSize: 14
    leftPadding: 14; rightPadding: 14
    background: Rectangle {
        radius: 12
        color: Theme.surface2
        border.color: f.activeFocus ? Theme.purple : Theme.border2
        border.width: f.activeFocus ? 2 : 1
    }
}
