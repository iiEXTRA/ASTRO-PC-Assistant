import QtQuick
import QtQuick.Effects
import QtQuick.Window

// The breathing, glowing ASTRO orb. Grows with the live mic level.
Item {
    id: root
    property real size: 210
    property real level: backend.level
    property string state_: backend.state
    property color ring: Theme.stateColor(state_ === "idle" ? "listening" : state_)
    width: size; height: size
    // Animate only when someone can see it: not while the window is hidden/minimised and, for the
    // main window, not while another program (a game) is in front. Saves CPU/GPU while gaming.
    property bool requireActive: true
    readonly property bool live: visible && Window.window !== null && Window.window.visible
                                 && Window.window.visibility !== Window.Minimized
                                 && (!requireActive || Qt.application.state === Qt.ApplicationActive)

    property real breathe: 1.0
    SequentialAnimation on breathe {
        running: !Theme.reduced && root.live
        loops: Animation.Infinite
        NumberAnimation { to: 1.04; duration: 1500; easing.type: Easing.InOutSine }
        NumberAnimation { to: 1.0; duration: 1500; easing.type: Easing.InOutSine }
    }
    property real boost: 1.0 + Math.min(0.12, level * 0.18)
    Behavior on boost { NumberAnimation { duration: 90 } }

    // The glow is drawn once from this still picture; breathing only scales the result
    // (a spinning ring inside used to force a full re-blur every frame: ~15% of a CPU core).
    Item {
        id: body
        anchors.centerIn: parent
        width: root.size; height: root.size
        visible: false

        Rectangle {
            anchors.fill: parent
            radius: width / 2
            color: "transparent"
            border.color: root.ring
            border.width: 2
            Behavior on border.color { ColorAnimation { duration: 300 } }
        }
        Rectangle {
            anchors.centerIn: parent
            width: parent.width * 0.62; height: width
            radius: width / 2
            color: "transparent"
            border.color: Theme.blue
            border.width: 1.5
        }
        Rectangle {
            anchors.centerIn: parent
            width: parent.width * 0.21; height: width
            radius: width / 2
            color: Theme.text
        }
    }
    MultiEffect {
        anchors.fill: body
        source: body
        scale: root.breathe * root.boost
        shadowEnabled: true
        shadowColor: root.ring
        shadowBlur: Theme.reduced ? 0.4 : 1.0
        shadowOpacity: 0.9
        shadowHorizontalOffset: 0
        shadowVerticalOffset: 0
        blurMax: 48
    }
}
