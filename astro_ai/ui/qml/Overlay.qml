import QtQuick
import QtQuick.Layouts
import "components"

// Activation-shortcut capsule: top-center, always on top, never takes focus.
Window {
    id: ov
    width: 640
    height: 96
    x: Screen.virtualX + (Screen.width - width) / 2
    y: Screen.virtualY + 24
    color: "transparent"
    flags: Qt.Tool | Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.WindowDoesNotAcceptFocus
    visible: false
    title: "ASTRO overlay"

    readonly property string st: backend.state
    readonly property var t: backend.t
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
        if (backend.overlayVisible && !ov.visible) { capsule.opacity = 0; ov.visible = true; capsule.opacity = 1 }
        else if (!backend.overlayVisible && ov.visible) { capsule.opacity = 0; hideTimer.restart() }
    }
    Timer { id: hideTimer; interval: 220; onTriggered: if (!backend.overlayVisible) ov.visible = false }

    Rectangle {
        id: capsule
        anchors.centerIn: parent
        width: 600
        height: 72
        radius: 36
        color: Qt.rgba(15 / 255, 15 / 255, 24 / 255, 0.94)
        border.width: 1
        border.color: ov.st === "done" || ov.st === "speaking" ? "#1E4D33"
                      : ov.st === "error" ? "#5B2130" : ov.st === "confirm" ? "#5C4313" : Theme.border2
        Behavior on opacity { NumberAnimation { duration: 180 } }

        LayoutMirroring.enabled: Theme.rtl
        LayoutMirroring.childrenInherit: true

        RowLayout {
            anchors.fill: parent
            anchors.leftMargin: 18; anchors.rightMargin: 18
            spacing: 14

            // leading visual per state
            Item {
                Layout.preferredWidth: 40; Layout.preferredHeight: 40
                Orb { anchors.centerIn: parent; size: 34; requireActive: false; visible: ov.st === "listening" }
                Spinner {
                    anchors.centerIn: parent
                    visible: ov.st === "transcribing" || ov.st === "thinking" || ov.st === "executing" || ov.st === "loading"
                }
                Badge { visible: ov.st === "done" || ov.st === "speaking"; glyph: "✓"; fg: Theme.green; bg: "#12261C" }
                Badge { visible: ov.st === "error"; glyph: "!"; fg: Theme.red; bg: "#2A1418" }
                Badge { visible: ov.st === "confirm"; glyph: "!"; fg: Theme.amber; bg: "#2B2010" }
            }

            Waveform {
                visible: ov.st === "listening" || ov.st === "speaking"
                bars: 18; barWidth: 3; gap: 3; maxHeight: 30
            }

            Text {
                Layout.fillWidth: true
                text: {
                    if (ov.st === "listening") return backend.transcript || ov.t["state.listening"]
                    if (ov.st === "executing" && ov.runningStep) return ov.runningStep.label
                    if (ov.st === "confirm") return backend.confirmText
                    if (ov.st === "done" || ov.st === "speaking" || ov.st === "error") return backend.reply
                    if (ov.st === "thinking" && backend.transcript) return backend.transcript
                    return ov.t["state." + ov.st] || ""
                }
                color: ov.st === "error" ? Theme.red : Theme.text
                font.family: Theme.fontFor(text)
                font.pixelSize: 16
                font.weight: Font.Medium
                elide: Text.ElideRight
                maximumLineCount: 2
                wrapMode: Text.WordWrap
            }

            Text {
                visible: ov.st === "executing" && backend.steps.length > 0
                text: backend.steps.length > 0 ? (backend.steps.filter(s => s.status !== "running").length + 1) + " / " + backend.steps.length : ""
                color: Theme.muted
                font.pixelSize: 12
            }

            Pill_ {
                visible: ov.st === "confirm"
                label: Theme.rtl ? "تأكيد" : "Confirm"
                fill: Theme.purple; fg: "#0A0A10"
                onClicked: backend.answerConfirm(true)
            }
            Pill_ {
                visible: ["executing", "thinking", "transcribing", "loading", "confirm", "speaking", "listening"].indexOf(ov.st) >= 0
                label: Theme.rtl ? "إلغاء" : "Cancel"
                onClicked: ov.st === "confirm" ? backend.answerConfirm(false) : backend.cancel()
            }
        }
    }

    component Badge: Rectangle {
        property string glyph
        property color fg
        property color bg
        anchors.centerIn: parent
        width: 30; height: 30; radius: 15
        color: bg
        Text { anchors.centerIn: parent; text: parent.glyph; color: parent.fg; font.bold: true; font.pixelSize: 15 }
    }
    component Pill_: Rectangle {
        id: p
        property string label
        property color fill: "#1F1F2E"
        property color fg: Theme.text
        signal clicked()
        implicitWidth: lbl.implicitWidth + 30
        implicitHeight: 36
        radius: 18
        color: pma.containsMouse ? Qt.lighter(fill, 1.25) : fill
        Text { id: lbl; anchors.centerIn: parent; text: p.label; color: p.fg; font.pixelSize: 13; font.weight: Font.DemiBold; font.family: Theme.fontFor(p.label) }
        MouseArea { id: pma; anchors.fill: parent; hoverEnabled: true; onClicked: p.clicked() }
    }
}
