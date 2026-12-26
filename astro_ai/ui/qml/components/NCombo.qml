import QtQuick
import QtQuick.Controls.Basic

// ComboBox over a list of {value, label}. Emits picked(value).
ComboBox {
    id: c
    property var options: []          // [{value, label}]
    property var current               // currently selected value
    signal picked(var value)

    model: options
    textRole: "label"
    implicitHeight: 42
    font.family: Theme.bodyFont
    font.pixelSize: 14
    currentIndex: {
        for (var i = 0; i < options.length; i++) if (options[i].value === current) return i
        return -1
    }
    onActivated: (i) => picked(options[i].value)

    contentItem: Text {
        leftPadding: c.mirrored ? 34 : 14; rightPadding: c.mirrored ? 14 : 34
        text: c.displayText
        font.family: Theme.fontFor(c.displayText)
        font.pixelSize: 14
        color: Theme.text
        verticalAlignment: Text.AlignVCenter
        elide: Text.ElideRight
    }
    indicator: Icon {
        x: c.mirrored ? 12 : c.width - width - 12
        anchors.verticalCenter: parent.verticalCenter
        path: "M6 9 L12 15 L18 9"; size: 16; color: Theme.muted
    }
    background: Rectangle {
        radius: 12
        color: Theme.surface2
        border.color: c.activeFocus || c.popup.visible ? Theme.purple : Theme.border2
    }
    delegate: ItemDelegate {
        required property var modelData
        required property int index
        width: c.width
        highlighted: c.highlightedIndex === index
        contentItem: Text {
            text: modelData.label
            font.family: Theme.fontFor(modelData.label)
            font.pixelSize: 14
            color: Theme.text
            elide: Text.ElideRight
        }
        background: Rectangle { color: highlighted ? Theme.hover : Theme.surface2 }
    }
    popup.background: Rectangle { color: Theme.surface2; border.color: Theme.border2; radius: 10 }
}
