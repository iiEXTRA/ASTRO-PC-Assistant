import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts
import "../components"

Item {
    id: page
    readonly property var t: backend.t
    readonly property var s: backend.settings

    function opts(list) { return list.map(v => ({ value: v, label: v })) }

    ScrollView {
        anchors.fill: parent
        contentWidth: availableWidth
        clip: true

        GridLayout {
            width: parent.width - 14
            columns: width > 980 ? 2 : 1
            columnSpacing: 22
            rowSpacing: 22

            // ------------------------------------------------------ AI ---
            Section {
                title: page.t["set.ai"] + " · Gemini"
                Label_ { text: page.t["set.api_key"] + (page.s.hasApiKey ? "  ·  " + page.s.apiKeyHint : "") }
                RowLayout {
                    Layout.fillWidth: true
                    spacing: 8
                    NField {
                        id: keyField
                        Layout.fillWidth: true
                        echoMode: TextInput.Password
                        placeholderText: page.t["set.api_key_ph"]
                    }
                    NButton { text: page.t["set.save"]; primary: true; enabled: keyField.text.length > 0
                              onClicked: { backend.saveApiKey(keyField.text); keyField.text = "" } }
                }
                RowLayout {
                    spacing: 8
                    NButton { text: page.t["guide.get"]; visible: !page.s.hasApiKey
                              onClicked: Qt.openUrlExternally("https://aistudio.google.com/apikey") }
                    NButton { text: page.t["set.test"]; enabled: page.s.hasApiKey; onClicked: backend.testAi() }
                    NButton { text: page.t["set.remove"]; danger: true; enabled: page.s.hasApiKey; onClicked: backend.removeApiKey() }
                }
                Label_ { text: page.t["set.model"] }
                RowLayout {
                    Layout.fillWidth: true
                    spacing: 8
                    NField { id: modelField; Layout.fillWidth: true; text: page.s.model }
                    NButton { text: page.t["set.apply"]; onClicked: backend.setSetting("ai.model", modelField.text.trim()) }
                }
            }

            // --------------------------------------------- activation ---
            Section {
                title: page.t["set.hotkey"]
                RowLayout {
                    Layout.fillWidth: true
                    spacing: 8
                    NField { id: hk; Layout.fillWidth: true; text: page.s.hotkey; placeholderText: "Ctrl+Shift+Backspace" }
                    NButton { text: page.t["set.apply"]; onClicked: backend.setHotkey(hk.text) }
                }
                Text {
                    visible: backend.hotkeyError.length > 0
                    text: backend.hotkeyError
                    color: Theme.red; font.pixelSize: 13; font.family: Theme.fontFor(text)
                    Layout.fillWidth: true; wrapMode: Text.WordWrap
                }
                Label_ { text: page.t["set.mode"] }
                NCombo {
                    Layout.fillWidth: true
                    options: [{ value: "toggle", label: page.t["set.mode_toggle"] },
                              { value: "push_to_talk", label: page.t["set.mode_ptt"] }]
                    current: page.s.hotkeyMode
                    onPicked: (v) => backend.setSetting("hotkey.mode", v)
                }
                Label_ { text: page.t["set.mic"] }
                NCombo {
                    Layout.fillWidth: true
                    options: [{ value: "", label: page.t["set.mic_default"] }]
                             .concat(backend.mics.map(m => ({ value: m.name, label: m.name })))
                    current: page.s.mic
                    onPicked: (v) => backend.setSetting("audio.input_device", v)
                }
            }

            // -------------------------------------------------------- STT ---
            Section {
                title: page.t["set.stt"]
                Label_ { text: page.t["set.model"] + "  ·  " + backend.sttChip }
                NCombo {
                    Layout.fillWidth: true
                    options: page.opts(page.s.sttModels)
                    current: page.s.sttModel
                    onPicked: (v) => backend.setSetting("stt.model", v)
                }
                Text { Layout.fillWidth: true; text: page.t["set.stt_auto_hint"]; color: Theme.dim
                       font.family: Theme.fontFor(text); font.pixelSize: 12; wrapMode: Text.WordWrap }
                Label_ { text: page.t["set.stt_lang"] }
                NCombo {
                    Layout.fillWidth: true
                    options: [{ value: "auto", label: page.t["set.auto"] }, { value: "ar", label: "العربية" },
                              { value: "en", label: "English" }]
                    current: page.s.sttLanguage
                    onPicked: (v) => backend.setSetting("stt.language", v)
                }
            }

            // -------------------------------------------------------- TTS ---
            Section {
                title: page.t["set.tts"]
                RowLayout {
                    Label_ { text: page.t["set.tts_enabled"]; Layout.fillWidth: true }
                    NSwitch {
                        checked: page.s.ttsEnabled
                        onToggled: backend.setSetting("tts.enabled", checked)
                    }
                }
                RowLayout {
                    enabled: page.s.ttsEnabled
                    opacity: enabled ? 1 : 0.45
                    Label_ { text: page.t["set.speak_actions"]; Layout.fillWidth: true }
                    NSwitch {
                        checked: page.s.speakActions
                        onToggled: backend.setSetting("tts.speak_actions", checked)
                    }
                }
                Text {
                    Layout.fillWidth: true
                    text: page.t["set.speak_actions_hint"]
                    color: Theme.dim
                    font.family: Theme.fontFor(text)
                    font.pixelSize: 12
                    wrapMode: Text.WordWrap
                }
                Label_ { text: page.t["set.voice_ar"] }
                NCombo { Layout.fillWidth: true; options: page.opts(page.s.voicesAr); current: page.s.voiceAr
                         onPicked: (v) => backend.setSetting("tts.voice_ar", v) }
                Label_ { text: page.t["set.voice_en"] }
                NCombo { Layout.fillWidth: true; options: page.opts(page.s.voicesEn); current: page.s.voiceEn
                         onPicked: (v) => backend.setSetting("tts.voice_en", v) }
            }

            // -------------------------------------------------- interface ---
            Section {
                title: page.t["set.ui"]
                Label_ { text: page.t["set.language"] }
                NCombo {
                    Layout.fillWidth: true
                    options: [{ value: "ar", label: "العربية" }, { value: "en", label: "English" }]
                    current: backend.language
                    onPicked: (v) => backend.setLanguage(v)
                }
                Label_ { text: page.t["set.animations"] }
                NCombo {
                    Layout.fillWidth: true
                    options: [{ value: "auto", label: page.t["set.anim_auto"] },
                              { value: "full", label: page.t["set.anim_full"] },
                              { value: "reduced", label: page.t["set.anim_reduced"] }]
                    current: page.s.animations
                    onPicked: (v) => backend.setSetting("ui.animations", v)
                }
            }

            // -------------------------------------------- app and updates ---
            Section {
                title: page.t["set.app"]
                RowLayout {
                    Label_ { text: page.t["set.autostart"]; Layout.fillWidth: true }
                    NSwitch {
                        enabled: !page.s.autostartManaged
                        checked: page.s.autostart
                        onToggled: backend.setAutostart(checked)
                    }
                }
                RowLayout {
                    visible: backend.updateState !== "dev"
                    Label_ { text: page.t["set.update_check"]; Layout.fillWidth: true }
                    NSwitch { checked: page.s.updateCheck; onToggled: backend.setSetting("update.check", checked) }
                }
                Label_ { text: page.t["set.version"] + "  " + page.s.version }
                RowLayout {
                    Layout.fillWidth: true
                    spacing: 10
                    readonly property bool canInstall: backend.updateState === "available"
                    NButton {
                        text: parent.canInstall ? page.t["upd.install"] : page.t["upd.check"]
                        primary: parent.canInstall
                        enabled: backend.updateState !== "checking" && backend.updateState !== "downloading"
                        onClicked: parent.canInstall ? backend.installUpdate() : backend.checkUpdate()
                    }
                    Label_ {
                        Layout.fillWidth: true
                        wrapMode: Text.WordWrap
                        text: backend.updateState === "" ? "" : page.t["upd." + backend.updateState]
                              + (backend.updateState === "available" ? " " + backend.updateVersion : "")
                              + (backend.updateState === "downloading" ? " " + backend.updatePct + "%" : "")
                    }
                }
            }

            // ------------------------------------------------ permissions ---
            Section {
                title: page.t["set.permissions"]
                Text {
                    Layout.fillWidth: true
                    text: page.t["set.perm_text"]
                    color: Theme.muted
                    wrapMode: Text.WordWrap
                    font.family: Theme.bodyFont
                    font.pixelSize: 14
                    lineHeight: 1.4
                }
            }
        }
    }

    component Section: Rectangle {
        id: sec
        property string title
        default property alias items: body.data
        Layout.fillWidth: true
        Layout.alignment: Qt.AlignTop
        implicitHeight: body.implicitHeight + 40
        color: Theme.surface
        border.color: Theme.border
        radius: 22
        ColumnLayout {
            id: body
            x: 20; y: 20
            width: parent.width - 40
            spacing: 10
            SectionTitle { text: sec.title; color: Theme.text; font.pixelSize: 16; Layout.bottomMargin: 4 }
        }
    }
    component Label_: Text {
        color: Theme.muted
        font.family: Theme.fontFor(text)
        font.pixelSize: 13
    }
}
