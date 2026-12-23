import QtQuick
import QtQuick.Window

// Purple/blue bar waveform.
//  listening -> driven by the REAL microphone level (scrolling history)
//  speaking  -> gentle synthetic wave while ASTRO talks
//  otherwise -> low idle ripple
Item {
    id: root
    property int bars: 36
    property real barWidth: 5
    property real gap: 4
    property real maxHeight: 64
    width: bars * barWidth + (bars - 1) * gap
    height: maxHeight

    // Animate only when someone can see it: not while the window is hidden/minimised and, for the
    // main window, not while another program (a game) is in front. Saves CPU/GPU while gaming.
    property bool requireActive: true
    readonly property bool live: visible && Window.window !== null && Window.window.visible
                                 && Window.window.visibility !== Window.Minimized
                                 && (!requireActive || Qt.application.state === Qt.ApplicationActive)
    property var history: []
    property real phase: 0

    Component.onCompleted: { var h = []; for (var i = 0; i < bars; i++) h.push(0); history = h }

    Connections {
        target: backend
        function onLevelChanged() {
            if (backend.state !== "listening") return
            var h = root.history.slice(1)
            h.push(backend.level)
            root.history = h
        }
    }
    Timer {
        interval: Theme.reduced ? 120 : 40
        running: root.live && backend.state !== "listening"
        repeat: true
        onTriggered: root.phase += Theme.reduced ? 0.25 : 0.12
    }

    Row {
        anchors.centerIn: parent
        spacing: root.gap
        Repeater {
            model: root.bars
            Rectangle {
                required property int index
                width: root.barWidth
                radius: width / 2
                anchors.verticalCenter: parent.verticalCenter
                color: index % 2 === 0 ? Theme.purple : Theme.blue
                property real centerWeight: 1 - Math.abs(index - root.bars / 2) / (root.bars / 2) * 0.55
                property real v: {
                    var s = backend.state
                    if (s === "listening") {
                        var raw = root.history[index] || 0
                        return Math.min(1, raw * 1.6) * centerWeight
                    }
                    if (s === "speaking")
                        return (0.35 + 0.55 * Math.abs(Math.sin(root.phase * 2.2 + index * 0.45))) * centerWeight
                    if (s === "thinking" || s === "executing" || s === "transcribing" || s === "loading")
                        return (0.18 + 0.22 * (0.5 + 0.5 * Math.sin(root.phase * 3 - index * 0.35))) * centerWeight
                    return 0.1 + 0.06 * (0.5 + 0.5 * Math.sin(root.phase + index * 0.5))
                }
                height: Math.max(4, v * root.maxHeight)
                Behavior on height { enabled: !Theme.reduced; NumberAnimation { duration: 80 } }
            }
        }
    }
}
