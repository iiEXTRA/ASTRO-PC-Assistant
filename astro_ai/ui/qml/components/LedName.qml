import QtQuick
import QtQuick.Window

// EXTRA as a sign of LED strips. It lights up along the strokes when the page opens, then wears the
// colours the PC's own lights show, moving slowly. Still when animations are off or nobody looks.
Item {
    id: root
    readonly property real unit: width / 678          // the drawing below is 678 x 166
    implicitHeight: 166 * unit
    readonly property var tones: Theme.lights
    readonly property bool live: visible && Window.window !== null && Window.window.visible
                                 && Window.window.visibility !== Window.Minimized
                                 && Qt.application.state === Qt.ApplicationActive
    property real lit: Theme.reduced ? 1 : 0          // how much of the sign is on, 0..1
    property real flow: 0

    readonly property var letters: [
        [[[100, 0], [0, 0]], [[0, 0], [0, 140]], [[0, 140], [100, 140]], [[0, 70], [78, 70]]],
        [[[0, 0], [100, 140]], [[100, 0], [0, 140]]],
        [[[0, 0], [100, 0]], [[50, 0], [50, 140]]],
        [[[0, 140], [0, 0], [62, 0], [72, 1], [81, 5], [89, 11], [95, 19], [99, 28], [100, 38], [99, 48], [95, 57], [89, 65], [81, 71], [72, 75], [62, 76], [0, 76]], [[52, 76], [100, 140]]],
        [[[0, 140], [50, 0]], [[50, 0], [100, 140]], [[19, 94], [81, 94]]]
    ]
    // every LED: x, y, and its place in the order they light up
    readonly property var leds: {
        var out = []
        var add = (x, y) => {          // where strokes meet, one LED is enough
            if (!out.some(p => Math.hypot(p[0] - x, p[1] - y) < 8.5)) out.push([x, y])
        }
        letters.forEach((strokes, n) => strokes.forEach((line, s) => {
            var total = 0, i
            for (i = 1; i < line.length; i++) total += Math.hypot(line[i][0] - line[i - 1][0], line[i][1] - line[i - 1][1])
            var step = total / Math.round(total / 11.6), next = 0, gone = 0
            for (i = 1; i < line.length; i++) {
                var a = line[i - 1], b = line[i], len = Math.hypot(b[0] - a[0], b[1] - a[1])
                for (; next <= gone + len + 0.01; next += step) {
                    var f = (next - gone) / len
                    add(13 + n * 138 + a[0] + (b[0] - a[0]) * f, 13 + a[1] + (b[1] - a[1]) * f)
                }
                gone += len
            }
        }))
        return out
    }

    function play() { if (!Theme.reduced) { lit = 0; intro.restart() } }
    onLiveChanged: if (live && lit === 0) play()
    onVisibleChanged: if (visible) play()
    onTonesChanged: sign.requestPaint()
    onLitChanged: sign.requestPaint()
    onWidthChanged: { base.requestPaint(); sign.requestPaint() }
    NumberAnimation { id: intro; target: root; property: "lit"; from: 0; to: 1; duration: 1500; easing.type: Easing.InOutQuad }
    Timer { interval: 50; repeat: true; running: root.live && !Theme.reduced && !intro.running
            onTriggered: { root.flow = (root.flow + 0.0022) % 1; sign.requestPaint() } }

    // the strips themselves, dark: painted once
    Canvas {
        id: base
        anchors.fill: parent
        onPaint: {
            var ctx = getContext("2d"), u = root.unit
            ctx.reset(); ctx.scale(u, u); ctx.lineCap = "round"; ctx.lineJoin = "round"
            var pass = (w, c) => {
                ctx.lineWidth = w; ctx.strokeStyle = c
                root.letters.forEach((strokes, n) => strokes.forEach(line => {
                    ctx.beginPath()
                    line.forEach((p, i) => i ? ctx.lineTo(13 + n * 138 + p[0], 13 + p[1]) : ctx.moveTo(13 + n * 138 + p[0], 13 + p[1]))
                    ctx.stroke()
                }))
            }
            pass(25, Theme.border2); pass(22, Theme.surface)
        }
    }
    Canvas {
        id: sign
        anchors.fill: parent
        anchors.margins: -10 * root.unit          // room for the glow
        renderStrategy: Canvas.Cooperative
        function tone(at) {
            var n = root.tones.length, x = (at % 1) * n, a = Qt.color(root.tones[Math.floor(x) % n]), b = Qt.color(root.tones[(Math.floor(x) + 1) % n]), f = x % 1
            return [a.r + (b.r - a.r) * f, a.g + (b.g - a.g) * f, a.b + (b.b - a.b) * f]
        }
        onPaint: {
            var ctx = getContext("2d"), u = root.unit, on = Math.round(root.lit * root.leds.length)
            ctx.reset(); ctx.scale(u, u); ctx.translate(10, 10)
            for (var layer = 0; layer < 4; layer++)
                for (var i = 0; i < on; i++) {
                    var p = root.leds[i], c = tone(p[0] / 678 * 0.8 + 1 - root.flow)
                    var fresh = root.lit < 1 && on - i < 7 ? 1 : 0        // the front of the wave is white
                    var w = layer === 3 ? 0.62 : fresh
                    ctx.fillStyle = Qt.rgba(c[0] + (1 - c[0]) * w, c[1] + (1 - c[1]) * w, c[2] + (1 - c[2]) * w, [0.035, 0.17, 1, 1][layer])
                    ctx.beginPath(); ctx.arc(p[0], p[1], [19, 10, 4.6, 2][layer], 0, 2 * Math.PI); ctx.fill()
                }
        }
    }
    Accessible.role: Accessible.Heading
    Accessible.name: "EXTRA"
}
