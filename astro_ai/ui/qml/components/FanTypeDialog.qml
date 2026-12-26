import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts

// "Which kind of fans do you have?": asked once, changed later on the Lighting page.
Popup {
    id: dlg
    readonly property var t: backend.t
    readonly property string chosen: backend.rgb.fanType || ""
    parent: Overlay.overlay
    x: Math.round((parent.width - width) / 2); y: Math.round((parent.height - height) / 2)
    width: Math.min(820, parent.width - 48)
    padding: 28
    modal: true
    focus: true
    closePolicy: chosen ? Popup.CloseOnEscape | Popup.CloseOnPressOutside : Popup.NoAutoClose
    Overlay.modal: Rectangle { color: "#B3050509" }
    background: Rectangle { radius: 24; color: Theme.surface; border.color: Theme.border2 }
    function pick(kind) { backend.setFanType(kind); close() }

    contentItem: ColumnLayout {
        LayoutMirroring.enabled: Theme.rtl
        LayoutMirroring.childrenInherit: true
        spacing: 18
        Text {
            Layout.alignment: Qt.AlignHCenter
            text: dlg.t["fan.title"]; color: Theme.text
            font.family: Theme.bodyFont; font.pixelSize: 22; font.weight: Font.Medium
        }
        Text {
            Layout.fillWidth: true
            text: dlg.t["fan.text"]; color: Theme.muted; wrapMode: Text.WordWrap
            horizontalAlignment: Text.AlignHCenter
            font.family: Theme.bodyFont; font.pixelSize: 14; lineHeight: 1.3
        }
        RowLayout {
            Layout.fillWidth: true
            spacing: 14
            Repeater {
                model: ["dual", "inner", "outer"]
                Rectangle {
                    id: card
                    required property string modelData
                    readonly property bool current: dlg.chosen === modelData
                    Layout.fillWidth: true
                    Layout.preferredWidth: 1
                    Layout.fillHeight: true
                    implicitHeight: col.implicitHeight + 40
                    radius: 18
                    color: hov.hovered || activeFocus ? Theme.hover : Theme.surface2
                    border.width: current || activeFocus ? 2 : 1
                    border.color: current || hov.hovered || activeFocus ? Theme.purple : Theme.border
                    activeFocusOnTab: true
                    Keys.onReturnPressed: dlg.pick(modelData)
                    Keys.onSpacePressed: dlg.pick(modelData)
                    Accessible.role: Accessible.Button
                    Accessible.name: dlg.t["fan." + modelData]
                    HoverHandler { id: hov; cursorShape: Qt.PointingHandCursor }
                    TapHandler { onTapped: dlg.pick(card.modelData) }
                    ColumnLayout {
                        id: col
                        x: 16; y: 20; width: parent.width - 32
                        spacing: 10
                        FanPicture { Layout.alignment: Qt.AlignHCenter; width: 110; kind: card.modelData }
                        Text {
                            Layout.fillWidth: true; Layout.topMargin: 6
                            text: dlg.t["fan." + card.modelData]; color: Theme.text; wrapMode: Text.WordWrap
                            horizontalAlignment: Text.AlignHCenter
                            font.family: Theme.bodyFont; font.pixelSize: 16; font.weight: Font.Medium
                        }
                        Text {
                            Layout.fillWidth: true
                            text: dlg.t["fan." + card.modelData + "_hint"]; color: Theme.muted; wrapMode: Text.WordWrap
                            horizontalAlignment: Text.AlignHCenter
                            font.family: Theme.bodyFont; font.pixelSize: 13; lineHeight: 1.3
                        }
                    }
                }
            }
        }
        NButton { Layout.alignment: Qt.AlignHCenter; text: dlg.t["fan.none"]; onClicked: dlg.pick("none") }
    }
}
