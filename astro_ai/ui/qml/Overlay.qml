import QtQuick
import QtQuick.Layouts
import "components"

// Activation-shortcut capsule: top-center (placed by app.py), always on top, never takes focus.
Window {
    id: ov
    width: Math.ceil(capsule.width) + 8      // no bigger than what is seen: the window catches clicks
    height: Math.ceil(capsule.height) + 8
    color: "transparent"
    flags: Qt.Tool | Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.WindowDoesNotAcceptFocus
    visible: false
    title: "ASTRO overlay"

    readonly property string st: backend.state
    readonly property var t: backend.t
    readonly property bool working: ["transcribing", "thinking", "executing", "loading"].indexOf(st) >= 0
    readonly property var runningStep: {
        for (var i = backend.steps.length - 1; i >= 0; i--)
            if (backend.steps[i].status === "running") return backend.steps[i]
        return null
    }

    Connections {
        target: backend
        function onChanged() { ov.sync() }
    }
    Component.onCompleted: sync()
    function sync() {
        if (backend.overlayVisible) { hideTimer.stop(); ov.visible = true; capsule.opacity = 1 }   // also when it was fading out
        else if (ov.visible && !hideTimer.running) { capsule.opacity = 0; hideTimer.start() }
    }
    Timer { id: hideTimer; interval: 220; onTriggered: if (!backend.overlayVisible) ov.visible = false }

    Rectangle {
        id: capsule
        opacity: 0
        anchors.centerIn: parent
        width: line.implicitWidth + 24
        height: Math.max(40, line.implicitHeight + 12)
        radius: Math.min(20, height / 2)
        color: Qt.rgba(20 / 255, 18 / 255, 33 / 255, 0.94)
        border.width: 1
        border.color: ov.st === "done" || ov.st === "speaking" ? "#1E4D33"
                      : ov.st === "error" ? "#5B2130" : ov.st === "confirm" ? "#5C4313" : Theme.border2
        Behavior on opacity { NumberAnimation { duration: 180 } }

        LayoutMirroring.enabled: Theme.rtl
        LayoutMirroring.childrenInherit: true

        RowLayout {
            id: line
            anchors.centerIn: parent
            spacing: 10

            // leading visual per state
            Item {
                Layout.preferredWidth: 24; Layout.preferredHeight: 24
                Orb { anchors.centerIn: parent; size: 22; requireActive: false; visible: ov.st === "listening" }
                Spinner {
                    anchors.centerIn: parent
                    scale: 0.7
                    visible: ov.working
                }
                Badge { visible: ov.st === "done" || ov.st === "speaking"; glyph: "✓"; fg: Theme.green; bg: "#12261C" }
                Badge { visible: ov.st === "error"; glyph: "!"; fg: Theme.red; bg: "#2A1418" }
                Badge { visible: ov.st === "confirm"; glyph: "!"; fg: Theme.amber; bg: "#2B2010" }
            }

            Waveform {
                visible: ov.st === "listening"
                bars: 12; barWidth: 3; gap: 3; maxHeight: 20
            }

            Text {     // as wide as the words need; long ones are cut (all of it is in the conversation)
                readonly property bool important: ov.st === "confirm" || ov.st === "error"
                visible: text.length > 0
                Layout.preferredWidth: Math.min(Math.ceil(implicitWidth), important ? 380 : 280)
                text: {
                    if (ov.st === "listening" || (ov.working && backend.gaming)) return ""
                    if (ov.st === "executing" && ov.runningStep) return ov.runningStep.label
                    if (ov.st === "confirm") return backend.confirmText
                    if (ov.st === "done" || ov.st === "speaking" || ov.st === "error") return backend.reply
                    if (ov.st === "thinking" && backend.transcript) return backend.transcript
                    return ov.t["state." + ov.st] || ""
                }
                color: ov.st === "error" ? Theme.red : Theme.text
                font.family: Theme.fontFor(text)
                font.pixelSize: 14
                font.weight: Font.Medium
                elide: Text.ElideRight
                maximumLineCount: important ? 3 : 1
                wrapMode: important ? Text.WordWrap : Text.NoWrap
            }

            Pill_ {
                visible: ov.st === "confirm"
                label: ov.t["act.confirm"]
                fill: Theme.purple; fg: "#12061F"
                onClicked: backend.answerConfirm(true)
            }
            Pill_ {
                visible: ov.st === "confirm"
                label: ov.t["act.cancel"]
                onClicked: backend.answerConfirm(false)
            }
            Item {     // small cancel cross; a game has no use for it (the shortcut cancels too)
                visible: !backend.gaming && (ov.working || ov.st === "listening" || ov.st === "speaking")
                Layout.preferredWidth: 20; Layout.preferredHeight: 24
                Icon { anchors.centerIn: parent; size: 16; path: "M7 7 L17 17 M17 7 L7 17"; color: xma.containsMouse ? Theme.text : Theme.muted }
                MouseArea { id: xma; anchors.fill: parent; hoverEnabled: true; onClicked: backend.cancel() }
            }
        }
    }

    component Badge: Rectangle {
        property string glyph
        property color fg
        property color bg
        anchors.centerIn: parent
        width: 24; height: 24; radius: 12
        color: bg
        Text { anchors.centerIn: parent; text: parent.glyph; color: parent.fg; font.bold: true; font.pixelSize: 13 }
    }
    component Pill_: Rectangle {
        id: p
        property string label
        property color fill: Theme.border2
        property color fg: Theme.text
        signal clicked()
        implicitWidth: lbl.implicitWidth + 24
        implicitHeight: 28
        radius: 14
        color: pma.containsMouse ? Qt.lighter(fill, 1.25) : fill
        Text { id: lbl; anchors.centerIn: parent; text: p.label; color: p.fg; font.pixelSize: 13; font.weight: Font.DemiBold; font.family: Theme.fontFor(p.label) }
        MouseArea { id: pma; anchors.fill: parent; hoverEnabled: true; onClicked: p.clicked() }
    }
}
