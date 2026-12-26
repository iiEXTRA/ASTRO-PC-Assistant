import QtQuick
import QtQuick.Window

// ASTRO itself: a planet ringed by the colours the PC's lights show right now. While it works, the
// ring takes the colour of the state and its moon goes round. Grows with the live mic level.
Item {
    id: root
    property real size: 210
    property real level: backend.level
    property string state_: backend.state
    readonly property bool resting: state_ === "idle"
    readonly property bool working: ["transcribing", "thinking", "executing", "loading"].indexOf(state_) >= 0
    readonly property var tones: resting ? Theme.lights : [Theme.stateColor(state_).toString()]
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
        NumberAnimation { to: 1.03; duration: 1800; easing.type: Easing.InOutSine }
        NumberAnimation { to: 1.0; duration: 1800; easing.type: Easing.InOutSine }
    }
    property real boost: 1.0 + Math.min(0.12, level * 0.18)
    Behavior on boost { NumberAnimation { duration: 90 } }
    onTonesChanged: pic.requestPaint()

    // Painted once per colour change; breathing only scales the finished picture.
    Canvas {
        id: pic
        anchors.centerIn: parent
        width: root.size * 1.9; height: width
        scale: root.breathe * root.boost
        renderStrategy: Canvas.Cooperative
        function mix(c, a) { var q = Qt.color(c); return Qt.rgba(q.r, q.g, q.b, a) }
        onPaint: {
            var ctx = getContext("2d"), m = width / 2, r = root.size / 2 - root.size * 0.04, n = root.tones.length
            ctx.reset()
            for (var i = 0; i < n; i++) {        // glow, one lobe per colour
                var a = (i / n) * 2 * Math.PI - Math.PI / 2, off = n > 1 ? r * 0.28 : 0
                var gx = m + Math.cos(a) * off, gy = m + Math.sin(a) * off, reach = m - off
                var g = ctx.createRadialGradient(gx, gy, r * 0.5, gx, gy, reach)
                g.addColorStop(0, mix(root.tones[i], 0.42 / Math.sqrt(n))); g.addColorStop(0.45, mix(root.tones[i], 0.13 / Math.sqrt(n)))
                g.addColorStop(1, mix(root.tones[i], 0))
                ctx.fillStyle = g; ctx.fillRect(0, 0, width, height)
            }
            ctx.beginPath(); ctx.arc(m, m, r, 0, 2 * Math.PI); ctx.fillStyle = "#0B0A14"; ctx.fill()
            ctx.lineWidth = root.size * 0.06
            for (var k = 0; k < 120; k++) {      // the ring, blending from colour to colour
                var x = k / 120 * n, c1 = Qt.color(root.tones[Math.floor(x) % n]), c2 = Qt.color(root.tones[(Math.floor(x) + 1) % n]), f = x % 1
                ctx.strokeStyle = Qt.rgba(c1.r + (c2.r - c1.r) * f, c1.g + (c2.g - c1.g) * f, c1.b + (c2.b - c1.b) * f, 1)
                ctx.beginPath(); ctx.arc(m, m, r, k / 120 * 2 * Math.PI - Math.PI / 2, (k + 1.4) / 120 * 2 * Math.PI - Math.PI / 2); ctx.stroke()
            }
            var c = ctx.createRadialGradient(m - r * 0.12, m - r * 0.14, 0, m, m, r * 0.42)   // the planet
            c.addColorStop(0, "#FFFFFF"); c.addColorStop(0.55, "#E4DAFF"); c.addColorStop(1, mix(root.tones[0], 1))
            ctx.beginPath(); ctx.arc(m, m, r * 0.36, 0, 2 * Math.PI); ctx.fillStyle = c; ctx.fill()
        }
    }
    Item {     // the moon
        id: orbit
        anchors.centerIn: parent
        width: root.size * 0.62; height: width
        rotation: 45
        RotationAnimation on rotation { from: 45; to: 405; duration: 1400; loops: Animation.Infinite
                                        running: root.working && root.live && !Theme.reduced }
        Rectangle { width: root.size * 0.07; height: width; radius: width / 2; color: Theme.text
                    anchors.horizontalCenter: parent.horizontalCenter; y: -height / 2 }
    }
}
