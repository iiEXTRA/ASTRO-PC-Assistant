import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts
import "../components"

Item {
    id: page
    readonly property var t: backend.t
    readonly property string mainText: {
        var s = backend.state
        if ((s === "done" || s === "speaking" || s === "error") && backend.reply) return backend.reply
        if (s === "confirm") return backend.confirmText
        if (backend.transcript) return backend.transcript
        return ""
    }

    RowLayout {
        anchors.fill: parent
        spacing: 22

        // ------------------------------------------------ center stage ---
        Card {
            Layout.fillWidth: true
            Layout.fillHeight: true
            radius: 26
            pad: 28

            ColumnLayout {
                anchors.centerIn: parent
                width: parent.width
                spacing: 24

                Orb {
                    Layout.alignment: Qt.AlignHCenter
                    size: Math.max(140, Math.min(210, page.height * 0.3))
                }
                Waveform {
                    Layout.alignment: Qt.AlignHCenter
                    bars: 36
                }
                Text {
                    Layout.fillWidth: true
                    Layout.preferredHeight: Math.max(implicitHeight, 34)
                    text: page.mainText
                    color: backend.state === "error" ? Theme.red : "#F3F0FF"
                    font.family: Theme.fontFor(text)
                    font.pixelSize: 22
                    font.weight: Font.Medium
                    horizontalAlignment: Text.AlignHCenter
                    wrapMode: Text.WordWrap
                    maximumLineCount: 3
                    elide: Text.ElideRight
                }
                Flow {
                    Layout.alignment: Qt.AlignHCenter
                    Layout.maximumWidth: parent.width
                    Layout.preferredWidth: Math.min(parent.width, childrenRect.width)
                    spacing: 10
                    visible: backend.steps.length > 0
                    Repeater {
                        model: backend.steps
                        StepChip {
                            required property var modelData
                            label: modelData.label
                            status: modelData.status
                            message: modelData.message
                        }
                    }
                }
                RowLayout {
                    Layout.alignment: Qt.AlignHCenter
                    spacing: 10
                    visible: backend.state === "confirm"
                    NButton { text: Theme.rtl ? "تأكيد" : "Confirm"; primary: true; onClicked: backend.answerConfirm(true) }
                    NButton { text: Theme.rtl ? "إلغاء" : "Cancel"; onClicked: backend.answerConfirm(false) }
                }
                Text {
                    Layout.alignment: Qt.AlignHCenter
                    text: (backend.settings.hotkeyMode === "push_to_talk" ? page.t["home.hint_ptt"] : page.t["home.hint"])
                          .replace("{hotkey}", backend.hotkeyText)
                    color: Theme.dim
                    font.family: Theme.bodyFont
                    font.pixelSize: 13
                }
                Text {
                    Layout.alignment: Qt.AlignHCenter
                    visible: backend.hotkeyError.length > 0
                    text: backend.hotkeyError
                    color: Theme.red
                    font.family: Theme.fontFor(text)
                    font.pixelSize: 13
                }
            }
        }

        // -------------------------------------------------- right column --
        ColumnLayout {
            Layout.preferredWidth: 340
            Layout.maximumWidth: 340
            Layout.fillHeight: true
            spacing: 22

            Card {   // first start: the only thing a new user has to do
                Layout.fillWidth: true
                Layout.preferredHeight: guideCol.implicitHeight + 48
                visible: !backend.settings.hasApiKey
                ColumnLayout {
                    id: guideCol
                    width: parent.width
                    spacing: 10
                    SectionTitle { text: page.t["guide.title"] }
                    Text { Layout.fillWidth: true; text: page.t["guide.text"]; color: Theme.muted; wrapMode: Text.WordWrap
                           font.family: Theme.bodyFont; font.pixelSize: 13; lineHeight: 1.3 }
                    NButton { Layout.fillWidth: true; text: page.t["guide.get"]
                              onClicked: Qt.openUrlExternally("https://aistudio.google.com/apikey") }
                    NField { id: firstKey; Layout.fillWidth: true; echoMode: TextInput.Password; placeholderText: page.t["set.api_key_ph"] }
                    NButton { Layout.fillWidth: true; text: page.t["set.save"]; primary: true; enabled: firstKey.text.trim().length > 20
                              onClicked: { backend.saveApiKey(firstKey.text); firstKey.text = ""; backend.testAi() } }
                }
            }

            Card {
                Layout.fillWidth: true
                Layout.fillHeight: true
                ColumnLayout {
                    anchors.fill: parent
                    spacing: 12
                    SectionTitle { text: page.t["home.recent"] }
                    ListView {
                        Layout.fillWidth: true
                        Layout.fillHeight: true
                        clip: true
                        spacing: 6
                        model: backend.recent
                        delegate: Rectangle {
                            required property var modelData
                            width: ListView.view.width
                            height: 42
                            radius: 12
                            color: Theme.surface2
                            RowLayout {
                                anchors.fill: parent
                                anchors.leftMargin: 12; anchors.rightMargin: 12
                                spacing: 12
                                Rectangle { width: 8; height: 8; radius: 4; color: Theme.statusColor(modelData.status) }
                                Text {
                                    Layout.fillWidth: true
                                    text: modelData.text
                                    color: Theme.text
                                    font.family: Theme.fontFor(modelData.text)
                                    font.pixelSize: 14
                                    elide: Text.ElideRight
                                }
                                Text { text: modelData.time; color: Theme.dim; font.pixelSize: 12; font.family: Theme.bodyFont }
                            }
                        }
                        Text {
                            anchors.centerIn: parent
                            visible: backend.recent.length === 0
                            text: page.t["home.no_recent"]
                            color: Theme.dim
                            font.family: Theme.bodyFont
                            font.pixelSize: 13
                        }
                    }
                }
            }

            Card {
                Layout.fillWidth: true
                Layout.preferredHeight: 170
                ColumnLayout {
                    anchors.fill: parent
                    spacing: 12
                    SectionTitle { text: page.t["home.quick"] }
                    GridLayout {
                        Layout.fillWidth: true
                        columns: 2
                        rowSpacing: 10; columnSpacing: 10
                        NButton { Layout.fillWidth: true; text: page.t["qa.talk"]; primary: true; onClicked: backend.talk() }
                        NButton { Layout.fillWidth: true; text: page.t["qa.rescan"]; onClicked: backend.rescanApps() }
                    }
                    RowLayout {
                        Layout.fillWidth: true
                        spacing: 8
                        NField {
                            id: cmd
                            Layout.fillWidth: true
                            placeholderText: page.t["home.type_here"]
                            onAccepted: { backend.submitText(text); text = "" }
                        }
                    }
                }
            }
        }
    }
}
