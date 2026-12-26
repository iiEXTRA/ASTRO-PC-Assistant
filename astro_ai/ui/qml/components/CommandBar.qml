import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts

// The one place to talk or type: text field, send, and the microphone.
Rectangle {
    id: bar
    readonly property bool listening: backend.state === "listening"
    function send() { if (field.text.trim()) { backend.submitText(field.text); field.text = "" } }
    implicitHeight: 60
    radius: 30
    color: Theme.surface2
    border.width: field.activeFocus ? 2 : 1
    border.color: field.activeFocus ? Theme.purple : Theme.border2

    RowLayout {
        anchors.fill: parent
        anchors.leftMargin: 8; anchors.rightMargin: 8
        spacing: 8
        RoundButton_ {
            fill: bar.listening ? Theme.text : Theme.purple
            glyph: "#12061F"
            path: "M12 3 A3 3 0 0 1 15 6 V11 A3 3 0 0 1 9 11 V6 A3 3 0 0 1 12 3 Z M5 11 A7 7 0 0 0 19 11 M12 18 V21"
            tip: backend.t["qa.talk"]
            onClicked: backend.talk()
        }
        TextField {
            id: field
            Layout.fillWidth: true
            Layout.fillHeight: true
            background: null
            color: Theme.text
            placeholderText: backend.t["home.type_here"]
            placeholderTextColor: Theme.dim
            selectionColor: Theme.purple
            font.family: Theme.fontFor(text || placeholderText)
            font.pixelSize: 16
            verticalAlignment: TextInput.AlignVCenter
            onAccepted: bar.send()
        }
        RoundButton_ {
            visible: backend.busy
            fill: "transparent"; glyph: Theme.red
            path: "M7 7 H17 V17 H7 Z"
            tip: backend.t["conv.cancel"]
            onClicked: backend.cancel()
        }
        RoundButton_ {
            visible: !backend.busy && field.text.trim().length > 0
            fill: Theme.border2; glyph: Theme.text
            path: Theme.rtl ? "M19 12 H5 M11 6 L5 12 L11 18" : "M5 12 H19 M13 6 L19 12 L13 18"
            tip: backend.t["conv.send"]
            onClicked: bar.send()
        }
    }

    component RoundButton_: AbstractButton {
        id: rb
        property color fill
        property color glyph
        property string path
        property string tip
        implicitWidth: 44; implicitHeight: 44
        hoverEnabled: true
        HoverHandler { cursorShape: Qt.PointingHandCursor }
        background: Rectangle {
            radius: 22
            color: rb.fill.a === 0 ? (rb.hovered ? Theme.hover : "transparent") : rb.hovered ? Qt.lighter(rb.fill, 1.12) : rb.fill
            border.width: rb.visualFocus ? 2 : 0; border.color: Theme.text
        }
        contentItem: Item { Icon { anchors.centerIn: parent; path: rb.path; color: rb.glyph; size: 21 } }
        ToolTip.visible: hovered; ToolTip.text: tip; ToolTip.delay: 500
        Accessible.name: tip
    }
}
