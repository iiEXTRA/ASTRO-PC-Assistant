import QtQuick
import QtQuick.Layouts

// Hue / saturation disc with a hex field. The disc is painted once; dragging only moves the
// marker and sends at most 25 colours a second, so the lights follow live without lag.
ColumnLayout {
    id: wheel
    property color value: "#ffffff"          // what it starts from; follows the outside when not dragging
    property real hue: 0                     // 0..1
    property real sat: 0                     // 0..1
    property real val: 1
    readonly property string hex: toHex(Qt.hsva(hue, sat, val, 1))
    signal picked(string hex)
    spacing: 10

    function toHex(c) { return "#" + [c.r, c.g, c.b].map(v => ("0" + Math.round(v * 255).toString(16)).slice(-2)).join("") }
    function load(c) {
        if (c.hsvHue >= 0) hue = c.hsvHue
        sat = c.hsvSaturation
        val = c.hsvValue > 0 ? c.hsvValue : 1
    }
    onValueChanged: if (!area.pressed && !send.running) load(value)
    Component.onCompleted: load(value)

    Timer {
        id: send
        interval: 40
        property string last: ""
        onTriggered: if (wheel.hex !== last) { last = wheel.hex; wheel.picked(last) }
    }

    Item {
        Layout.alignment: Qt.AlignHCenter
        implicitWidth: 200; implicitHeight: 200
        Canvas {
            id: disc
            anchors.fill: parent
            onPaint: {
                var ctx = getContext("2d"), r = width / 2
                ctx.clearRect(0, 0, width, height)
                ctx.beginPath(); ctx.arc(r, r, r - 1, 0, 2 * Math.PI); ctx.closePath(); ctx.clip()
                for (var a = 0; a < 360; a++) {     // one thin slice per degree
                    ctx.beginPath(); ctx.moveTo(r, r)
                    ctx.arc(r, r, r, (a - 0.8) * Math.PI / 180, (a + 0.8) * Math.PI / 180)
                    ctx.closePath()
                    ctx.fillStyle = Qt.hsva(a / 360, 1, 1, 1); ctx.fill()
                }
                var g = ctx.createRadialGradient(r, r, 0, r, r, r)
                g.addColorStop(0, "rgba(255,255,255,1)"); g.addColorStop(1, "rgba(255,255,255,0)")
                ctx.fillStyle = g; ctx.fillRect(0, 0, width, height)
            }
        }
        Rectangle {
            readonly property real rad: wheel.sat * (disc.width / 2 - 2)
            x: disc.width / 2 + Math.cos(wheel.hue * 2 * Math.PI) * rad - width / 2
            y: disc.height / 2 + Math.sin(wheel.hue * 2 * Math.PI) * rad - height / 2
            width: 20; height: 20; radius: 10
            color: wheel.hex
            border.width: 3; border.color: "#ffffff"
            Rectangle { anchors.fill: parent; anchors.margins: -1; radius: 11; color: "transparent"; border.color: "#66000000" }
        }
        MouseArea {
            id: area
            anchors.fill: parent
            cursorShape: Qt.CrossCursor
            preventStealing: true
            function pick(mx, my) {
                var dx = mx - width / 2, dy = my - height / 2
                wheel.hue = (Math.atan2(dy, dx) / (2 * Math.PI) + 1) % 1
                wheel.sat = Math.min(1, Math.sqrt(dx * dx + dy * dy) / (width / 2 - 2))
                wheel.val = 1
                if (!send.running) send.start()
            }
            onPressed: (m) => pick(m.x, m.y)
            onPositionChanged: (m) => { if (pressed) pick(m.x, m.y) }
            onReleased: (m) => pick(m.x, m.y)
        }
    }
    RowLayout {
        Layout.fillWidth: true
        spacing: 8
        Rectangle { width: 38; height: 38; radius: 10; color: wheel.hex; border.color: Theme.border2 }
        NField {
            id: hexField
            Layout.fillWidth: true
            implicitHeight: 38
            maximumLength: 7
            font.family: Theme.latinHead
            Binding on text { when: !hexField.activeFocus; value: wheel.hex.toUpperCase() }
            function commit() {
                var m = /^#?([0-9a-fA-F]{6})$/.exec(text.trim())
                if (m) { wheel.load(Qt.color("#" + m[1])); wheel.picked("#" + m[1].toLowerCase()) }
            }
            onAccepted: { commit(); focus = false }
        }
    }
}
