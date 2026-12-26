import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts
import "../components"

Item {
    id: page
    readonly property var t: backend.t

    ColumnLayout {
        anchors.top: parent.top; anchors.bottom: parent.bottom
        anchors.horizontalCenter: parent.horizontalCenter
        width: Math.min(parent.width, 860)
        spacing: 16

        NButton { Layout.alignment: Qt.AlignRight; visible: backend.conversation.length > 0
                  text: page.t["conv.clear"]; onClicked: backend.newConversation() }

        Item {
            Layout.fillWidth: true
            Layout.fillHeight: true
            ListView {
                id: list
                anchors.fill: parent
                clip: true
                spacing: 14
                model: backend.conversation
                onCountChanged: Qt.callLater(() => list.positionViewAtEnd())
                Component.onCompleted: positionViewAtEnd()
                Text { anchors.centerIn: parent; visible: list.count === 0; text: page.t["conv.empty"]; color: Theme.muted
                       font.family: Theme.bodyFont; font.pixelSize: 15 }
                delegate: Item {
                    id: msg
                    required property var modelData
                    readonly property bool mine: modelData.role === "user"
                    width: ListView.view.width
                    height: bubble.height
                    Rectangle {
                        id: bubble
                        anchors.right: msg.mine ? parent.right : undefined
                        anchors.left: msg.mine ? undefined : parent.left
                        width: Math.min(msg.width * 0.75, col.implicitWidth + 32)
                        height: col.implicitHeight + 24
                        radius: 18
                        color: msg.mine ? "#34215C" : Theme.surface2
                        border.color: msg.mine ? "transparent" : (modelData.status === "error" || modelData.status === "failed" ? "#5B2130" : Theme.border)
                        ColumnLayout {
                            id: col
                            x: 16; y: 12
                            width: Math.min(msg.width * 0.75 - 32, implicitWidth)
                            spacing: 10
                            Text {
                                Layout.maximumWidth: msg.width * 0.75 - 32
                                text: modelData.text
                                color: Theme.text
                                wrapMode: Text.WordWrap
                                font.family: Theme.fontFor(modelData.text)
                                font.pixelSize: 15
                                horizontalAlignment: /[؀-ۿ]/.test(modelData.text) ? Text.AlignRight : Text.AlignLeft
                            }
                            Flow {
                                Layout.maximumWidth: msg.width * 0.75 - 32
                                Layout.preferredWidth: childrenRect.width
                                visible: !!modelData.steps && modelData.steps.length > 0
                                spacing: 8
                                Repeater {
                                    model: modelData.steps || []
                                    StepChip {
                                        required property var modelData
                                        label: modelData.label
                                        status: modelData.status
                                        message: modelData.message
                                    }
                                }
                            }
                        }
                    }
                }
            }
        }

        // live steps of the running command
        Flow {
            Layout.fillWidth: true
            spacing: 8
            visible: backend.busy && backend.steps.length > 0
            Repeater {
                model: backend.steps
                StepChip {
                    required property var modelData
                    label: modelData.label
                    status: modelData.status
                }
            }
        }

        CommandBar { Layout.fillWidth: true }
    }
}
