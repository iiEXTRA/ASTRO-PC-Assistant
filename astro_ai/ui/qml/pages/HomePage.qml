import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts
import "../components"

// ASTRO in the middle, one bar to talk or type, and what was asked lately.
Item {
    id: page
    signal showConversation()
    readonly property var t: backend.t
    readonly property bool resting: backend.state === "idle"
    readonly property string mainText: {
        var s = backend.state
        if ((s === "done" || s === "speaking" || s === "error") && backend.reply) return backend.reply
        if (s === "confirm") return backend.confirmText
        if (s !== "idle" && backend.transcript) return backend.transcript
        return s === "idle" ? t["home.ask"] : t["state." + s] || ""
    }

    RowLayout {
        anchors.fill: parent
        spacing: 32

        // ------------------------------------------------------- stage ---
        Item {
            Layout.fillWidth: true
            Layout.fillHeight: true

            ColumnLayout {
                anchors.horizontalCenter: parent.horizontalCenter
                anchors.top: parent.top; anchors.bottom: bottom.top
                anchors.bottomMargin: 16
                width: Math.min(parent.width, 720)
                spacing: 14
                Item { Layout.fillHeight: true }
                Orb {
                    Layout.alignment: Qt.AlignHCenter
                    Layout.bottomMargin: 22
                    Layout.preferredWidth: size; Layout.preferredHeight: size
                    size: Math.max(140, Math.min(230, page.height * 0.32))
                }
                Text {
                    Layout.fillWidth: true
                    text: page.mainText
                    color: backend.state === "error" ? Theme.red : Theme.text
                    font.family: Theme.fontFor(text)
                    font.pixelSize: 28; font.weight: Font.DemiBold
                    horizontalAlignment: Text.AlignHCenter
                    wrapMode: Text.WordWrap; maximumLineCount: 3; elide: Text.ElideRight
                }
                Text {
                    Layout.fillWidth: true
                    visible: page.resting && !backend.hotkeyError
                    text: (backend.settings.hotkeyMode === "push_to_talk" ? page.t["home.hint_ptt"] : page.t["home.hint"])
                          .replace("{hotkey}", "\u2066" + backend.hotkeyText + "\u2069")
                    color: Theme.muted; horizontalAlignment: Text.AlignHCenter
                    font.family: Theme.bodyFont; font.pixelSize: 15
                }
                Text {
                    Layout.fillWidth: true
                    visible: backend.hotkeyError.length > 0
                    text: backend.hotkeyError
                    color: Theme.red; horizontalAlignment: Text.AlignHCenter; wrapMode: Text.WordWrap
                    font.family: Theme.fontFor(text); font.pixelSize: 14
                }
                Waveform {
                    Layout.alignment: Qt.AlignHCenter
                    visible: backend.state === "listening" || backend.state === "speaking"
                    bars: 36; maxHeight: 44
                }
                Flow {
                    // as wide as everything on one line, so it stays centred and wraps only when it must
                    readonly property real oneLine: children.reduce((w, c) => w + (c.visible && c.width > 0 ? c.width + spacing : 0), 0)
                    Layout.alignment: Qt.AlignHCenter
                    Layout.maximumWidth: parent.width
                    Layout.preferredWidth: Math.min(parent.width, oneLine)
                    spacing: 10
                    visible: backend.steps.length > 0 && !page.resting
                    Repeater {
                        model: backend.steps
                        StepChip {
                            required property var modelData
                            label: modelData.label; status: modelData.status; message: modelData.message
                        }
                    }
                }
                RowLayout {
                    Layout.alignment: Qt.AlignHCenter
                    spacing: 10
                    visible: backend.state === "confirm"
                    NButton { text: page.t["act.confirm"]; primary: true; onClicked: backend.answerConfirm(true) }
                    NButton { text: page.t["act.cancel"]; onClicked: backend.answerConfirm(false) }
                }
                Item { Layout.fillHeight: true }
            }

            ColumnLayout {
                id: bottom
                anchors.horizontalCenter: parent.horizontalCenter
                anchors.bottom: parent.bottom
                width: Math.min(parent.width, 720)
                spacing: 16
                Flow {     // real commands: a click runs them
                    readonly property real oneLine: children.reduce((w, c) => w + (c.visible && c.width > 0 ? c.width + spacing : 0), 0)
                    Layout.alignment: Qt.AlignHCenter
                    Layout.preferredWidth: Math.min(parent.width, oneLine)
                    visible: page.resting && backend.settings.hasApiKey
                    spacing: 8
                    Text { text: page.t["home.try"]; color: Theme.dim; height: 36; verticalAlignment: Text.AlignVCenter
                           font.family: Theme.bodyFont; font.pixelSize: 14 }
                    Repeater {
                        model: ["home.ex1", "home.ex2", "home.ex3", "home.ex4"]
                        NButton { required property string modelData
                                  implicitHeight: 36; font.pixelSize: 13; text: page.t[modelData]
                                  onClicked: backend.submitText(text) }
                    }
                }
                Card {     // first start: the only thing a new user has to do
                    Layout.fillWidth: true
                    Layout.preferredHeight: guideCol.implicitHeight + 40
                    visible: !backend.settings.hasApiKey
                    border.color: Theme.purple
                    ColumnLayout {
                        id: guideCol
                        width: parent.width
                        spacing: 12
                        SectionTitle { text: page.t["guide.title"]; font.pixelSize: 18 }
                        Text { Layout.fillWidth: true; text: page.t["guide.text"]; color: Theme.muted; wrapMode: Text.WordWrap
                               font.family: Theme.bodyFont; font.pixelSize: 14; lineHeight: 1.3 }
                        RowLayout {
                            Layout.fillWidth: true
                            spacing: 8
                            NButton { text: page.t["guide.get"]; onClicked: Qt.openUrlExternally("https://aistudio.google.com/apikey") }
                            NField { id: firstKey; Layout.fillWidth: true; echoMode: TextInput.Password; placeholderText: page.t["set.api_key_ph"] }
                            NButton { text: page.t["set.save"]; primary: true; enabled: firstKey.text.trim().length > 20
                                      onClicked: { backend.saveApiKey(firstKey.text); firstKey.text = ""; backend.testAi() } }
                        }
                    }
                }
                CommandBar { Layout.fillWidth: true }
            }
        }

        // ------------------------------------------------------ lately ---
        Card {
            Layout.preferredWidth: page.width < 900 ? 250 : 300
            Layout.maximumWidth: 300
            Layout.fillHeight: true
            ColumnLayout {
                anchors.fill: parent
                spacing: 8
                SectionTitle { text: page.t["home.recent"] }
                ListView {
                    Layout.fillWidth: true
                    Layout.fillHeight: true
                    clip: true
                    boundsBehavior: Flickable.StopAtBounds
                    model: backend.recent
                    delegate: Item {
                        required property var modelData
                        required property int index
                        width: ListView.view.width; height: 60
                        Rectangle { visible: index > 0; width: parent.width; height: 1; color: Theme.border }
                        Rectangle { id: dot; width: 8; height: 8; radius: 4; color: Theme.statusColor(modelData.status)
                                    anchors.left: parent.left; y: 19 }
                        Text {
                            anchors.left: dot.right; anchors.leftMargin: 12; anchors.right: parent.right
                            y: 10
                            text: modelData.text; color: Theme.text; elide: Text.ElideRight
                            horizontalAlignment: Text.AlignLeft
                            font.family: Theme.fontFor(modelData.text); font.pixelSize: 14
                        }
                        Text { anchors.left: dot.right; anchors.leftMargin: 12; y: 34
                               text: modelData.time; color: Theme.dim; font.pixelSize: 12; font.family: Theme.bodyFont }
                    }
                    Text {
                        anchors.centerIn: parent
                        visible: backend.recent.length === 0
                        text: page.t["home.no_recent"]; color: Theme.dim
                        font.family: Theme.bodyFont; font.pixelSize: 14
                    }
                }
                NButton { Layout.fillWidth: true; visible: backend.recent.length > 0; text: page.t["home.all"]
                          onClicked: page.showConversation() }
            }
        }
    }
}
