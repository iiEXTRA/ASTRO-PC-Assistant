import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts
import "../components"

// One group at a time; every row says what it does and has its control at the end.
Item {
    id: page
    readonly property var t: backend.t
    readonly property var s: backend.settings
    property string group: "general"

    function opts(list) { return list.map(v => ({ value: v, label: v === "auto" ? t["set.auto"] : v })) }
    function voices(list) {   // "ar-SA-HamedNeural" -> "Hamed (SA)"
        return list.map(v => { var p = v.split("-"); return { value: v, label: p.length === 3 ? p[2].replace(/(Multilingual)?Neural/, "") + " (" + p[1] + ")" : v } })
    }

    ColumnLayout {
        anchors.fill: parent
        spacing: 20
        Segmented {
            options: ["general", "talk", "voice", "ai", "about"].map(k => ({ value: k, label: page.t["set.sec_" + k] }))
            current: page.group
            onPicked: (v) => page.group = v
        }
        ScrollView {
            Layout.fillWidth: true
            Layout.fillHeight: true
            contentWidth: availableWidth
            clip: true
            ColumnLayout {
                width: Math.min(page.width, 860)
                x: Theme.rtl ? page.width - width : 0
                spacing: 0

                // ------------------------------------------------ general
                Setting {
                    group: "general"; first: true; title: page.t["set.language"]
                    NCombo { implicitWidth: 260; options: [{ value: "ar", label: "العربية" }, { value: "en", label: "English" }]
                             current: backend.language; onPicked: (v) => backend.setLanguage(v) }
                }
                Setting {
                    group: "general"; title: page.t["set.animations"]
                    NCombo { implicitWidth: 260
                             options: [{ value: "auto", label: page.t["set.anim_auto"] }, { value: "full", label: page.t["set.anim_full"] },
                                       { value: "reduced", label: page.t["set.anim_reduced"] }]
                             current: page.s.animations; onPicked: (v) => backend.setSetting("ui.animations", v) }
                }
                Setting {
                    group: "general"; title: page.t["set.autostart"]
                    NSwitch { enabled: !page.s.autostartManaged; checked: page.s.autostart; onToggled: backend.setAutostart(checked) }
                }

                // ------------------------------------------------ talking
                Setting {
                    group: "talk"; first: true; title: page.t["set.hotkey"]; hint: backend.hotkeyError || page.t["set.hotkey_hint"]
                    bad: backend.hotkeyError.length > 0
                    KeyPicker { onVisibleChanged: if (!visible) backend.cancelHotkeyCapture() }
                }
                Setting {
                    group: "talk"; title: page.t["set.mode"]
                    NCombo { implicitWidth: 320
                             options: [{ value: "toggle", label: page.t["set.mode_toggle"] }, { value: "push_to_talk", label: page.t["set.mode_ptt"] }]
                             current: page.s.hotkeyMode; onPicked: (v) => backend.setSetting("hotkey.mode", v) }
                }
                Setting {
                    group: "talk"; title: page.t["set.mic"]
                    NCombo { implicitWidth: 320
                             options: [{ value: "", label: page.t["set.mic_default"] }].concat(backend.mics.map(m => ({ value: m.name, label: m.name })))
                             current: page.s.mic; onPicked: (v) => backend.setSetting("audio.input_device", v) }
                    NButton { text: page.t["upd.check_short"]; onClicked: backend.refreshMics() }
                }
                Setting {
                    group: "talk"; title: page.t["set.stt_lang"]
                    NCombo { implicitWidth: 260
                             options: [{ value: "auto", label: page.t["set.auto"] }, { value: "ar", label: "العربية" }, { value: "en", label: "English" }]
                             current: page.s.sttLanguage; onPicked: (v) => backend.setSetting("stt.language", v) }
                }
                Setting {
                    group: "talk"; title: page.t["set.quality"]; hint: page.t["set.stt_auto_hint"]
                    NCombo { implicitWidth: 260; options: page.opts(page.s.sttModels); current: page.s.sttModel
                             onPicked: (v) => backend.setSetting("stt.model", v) }
                }

                // -------------------------------------------------- voice
                Setting {
                    group: "voice"; first: true; title: page.t["set.tts_enabled"]
                    NSwitch { checked: page.s.ttsEnabled; onToggled: backend.setSetting("tts.enabled", checked) }
                }
                Setting {
                    group: "voice"; title: page.t["set.speak_actions"]; hint: page.t["set.speak_actions_hint"]
                    enabled: page.s.ttsEnabled
                    NSwitch { checked: page.s.speakActions; onToggled: backend.setSetting("tts.speak_actions", checked) }
                }
                Setting {
                    group: "voice"; title: page.t["set.voice_ar"]; enabled: page.s.ttsEnabled
                    NCombo { implicitWidth: 260; options: page.voices(page.s.voicesAr); current: page.s.voiceAr
                             onPicked: (v) => backend.setSetting("tts.voice_ar", v) }
                }
                Setting {
                    group: "voice"; title: page.t["set.voice_en"]; enabled: page.s.ttsEnabled
                    NCombo { implicitWidth: 260; options: page.voices(page.s.voicesEn); current: page.s.voiceEn
                             onPicked: (v) => backend.setSetting("tts.voice_en", v) }
                }

                // ----------------------------------------------------- AI
                Setting {
                    group: "ai"; first: true
                    title: page.t["set.api_key"] + (page.s.hasApiKey ? "  " + page.s.apiKeyHint : ""); hint: page.t["set.key_hint"]
                    NField { id: keyField; implicitWidth: 260; echoMode: TextInput.Password; placeholderText: page.t["set.api_key_ph"] }
                    NButton { text: page.t["set.save"]; primary: true; enabled: keyField.text.length > 0
                              onClicked: { backend.saveApiKey(keyField.text); keyField.text = "" } }
                }
                Setting {
                    group: "ai"; title: backend.aiChip
                    NButton { text: page.t["guide.get"]; visible: !page.s.hasApiKey
                              onClicked: Qt.openUrlExternally("https://aistudio.google.com/apikey") }
                    NButton { text: page.t["set.test"]; visible: page.s.hasApiKey; onClicked: backend.testAi() }
                    NButton { text: page.t["set.remove"]; danger: true; visible: page.s.hasApiKey; onClicked: backend.removeApiKey() }
                }
                Setting {
                    group: "ai"; title: page.t["set.model"]; hint: page.t["set.model_hint"]
                    NField { id: modelField; implicitWidth: 260; text: page.s.model }
                    NButton { text: page.t["set.apply"]; enabled: modelField.text.trim() !== page.s.model
                              onClicked: backend.setSetting("ai.model", modelField.text.trim()) }
                }

                // ------------------------------------- updates and safety
                Setting {
                    group: "about"; first: true
                    readonly property bool canInstall: backend.updateState === "available"
                    title: page.t["set.version"] + "  " + page.s.version
                    hint: backend.updateState === "" ? "" : page.t["upd." + backend.updateState]
                          + (canInstall ? " " + backend.updateVersion : "")
                          + (backend.updateState === "downloading" ? " " + backend.updatePct + "%" : "")
                    NButton { readonly property bool can: backend.updateState === "available"
                              text: can ? page.t["upd.install"] : page.t["upd.check"]; primary: can
                              enabled: backend.updateState !== "checking" && backend.updateState !== "downloading"
                              onClicked: can ? backend.installUpdate() : backend.checkUpdate() }
                }
                Setting {
                    group: "about"; hidden: backend.updateState === "dev"; title: page.t["set.update_check"]
                    NSwitch { checked: page.s.updateCheck; onToggled: backend.setSetting("update.check", checked) }
                }
                Setting { group: "about"; title: page.t["set.permissions"]; hint: page.t["set.perm_text"] }
            }
        }
    }

    // Shows the shortcut as keys; a click waits for new ones from the keyboard.
    component KeyPicker: AbstractButton {
        id: kp
        implicitWidth: 340; implicitHeight: 48
        hoverEnabled: true
        onClicked: backend.capturing ? backend.cancelHotkeyCapture() : backend.startHotkeyCapture()
        HoverHandler { cursorShape: Qt.PointingHandCursor }
        Accessible.name: page.t["set.hotkey"] + " " + page.s.hotkey
        background: Rectangle {
            radius: 13
            color: kp.hovered && !backend.capturing ? Theme.hover : Theme.surface2
            border.width: backend.capturing || kp.visualFocus ? 2 : 1
            border.color: backend.capturing ? Theme.purple : kp.visualFocus ? Theme.text : Theme.border2
        }
        contentItem: Item {
            Row {
                LayoutMirroring.enabled: false
                LayoutMirroring.childrenInherit: true
                anchors.centerIn: parent
                spacing: 6
                visible: !backend.capturing
                Repeater {
                    model: page.s.hotkey.split("+")
                    Rectangle {
                        required property string modelData
                        width: keyText.implicitWidth + 20; height: 30; radius: 8
                        color: Theme.border2
                        Text { id: keyText; anchors.centerIn: parent; text: parent.modelData; color: Theme.text
                               font.family: Theme.latinHead; font.pixelSize: 13; font.weight: Font.Medium }
                    }
                }
            }
            Text {
                anchors.centerIn: parent
                visible: backend.capturing
                text: backend.captureText || page.t["set.press_keys"]
                color: Theme.purpleSoft; font.family: Theme.fontFor(text); font.pixelSize: 14
            }
        }
    }

    component Setting: Item {
        id: row
        property string group
        property string title
        property string hint: ""
        property bool first: false
        property bool bad: false
        property bool hidden: false
        default property alias controls: ctl.data
        visible: page.group === group && !hidden
        opacity: enabled ? 1 : 0.45
        Layout.fillWidth: true
        implicitHeight: Math.max(76, texts.implicitHeight + 32)
        Rectangle { visible: !row.first; width: parent.width; height: 1; color: Theme.border }
        RowLayout {
            anchors.fill: parent
            spacing: 24
            ColumnLayout {
                id: texts
                Layout.fillWidth: true
                spacing: 4
                Text { Layout.fillWidth: true; text: row.title; color: Theme.text; wrapMode: Text.WordWrap
                       horizontalAlignment: Text.AlignLeft
                       font.family: Theme.fontFor(text); font.pixelSize: 16; font.weight: Font.Medium }
                Text { Layout.fillWidth: true; visible: text.length > 0; text: row.hint; color: row.bad ? Theme.red : Theme.muted
                       horizontalAlignment: Text.AlignLeft
                       wrapMode: Text.WordWrap; font.family: Theme.fontFor(text); font.pixelSize: 13; lineHeight: 1.3 }
            }
            RowLayout { id: ctl; spacing: 8; Layout.alignment: Qt.AlignVCenter }
        }
    }
}
