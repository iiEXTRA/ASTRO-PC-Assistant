import QtQuick
import QtQuick.Window
import QtQuick.Controls.Basic
import QtQuick.Layouts
import "../components"

// Modes: drag apps onto a drawing of your screens, give it a name, and ASTRO sets it all up when asked.
Item {
    id: page
    readonly property var t: backend.t
    property var draft: ({ id: "", name: "", items: [] })
    property var unsaved: ({})          // changes of the modes not on the page now, by id
    property bool dirty: false
    property int chosen: 0              // the screen a click on an app adds to
    property string filter: ""
    property bool sure: false           // delete was pressed once

    // what is being dragged: the app, where the pointer is, and the place it would get
    property var held: null
    property point at: Qt.point(0, 0)
    property int overScreen: -1
    property int overSlot: 0

    Component.onCompleted: if (backend.modes.length) open(backend.modes[0])
    onVisibleChanged: if (visible) backend.refreshModes()
    Connections {
        target: page.Window.window
        function onActiveChanged() { if (page.visible && page.Window.window.active) backend.refreshModes() }
    }

    // ------------------------------------------------------------ the draft --
    function put(change) { draft = Object.assign({}, draft, change); dirty = true; sure = false }
    function open(mode) {
        var keep = Object.assign({}, unsaved)
        if (dirty) keep[draft.id] = draft
        var mine = keep[mode.id]
        delete keep[mode.id]
        unsaved = keep
        draft = mine || { id: mode.id, name: mode.name, items: mode.items.slice() }
        dirty = mine !== undefined
        sure = false
    }
    function save() {
        var id = backend.saveMode(draft)
        if (!id) return false
        dirty = false
        open(backend.modes.find(m => m.id === id))
        return true
    }
    function removeMode() {
        backend.deleteMode(draft.id)
        dirty = false
        open(backend.modes.length ? backend.modes[0] : { id: "", name: "", items: [] })
    }

    // ---------------------------------------------------------- the screens --
    // the connected ones, and those a saved mode still uses that are unplugged now
    readonly property var screens: {
        var out = backend.screens.slice()
        draft.items.forEach(it => {
            if (indexIn(out, it) < 0)
                out.push({ number: it.screen, rect: it.rect, primary: false, off: true })
        })
        return out
    }
    function indexIn(list, it) {
        var i = list.findIndex(s => s.rect.join() === it.rect.join())
        return i >= 0 ? i : list.findIndex(s => s.number === it.screen && !s.off)
    }
    readonly property var bounds: {
        var l = Infinity, tp = Infinity, r = -Infinity, b = -Infinity
        screens.forEach(s => { l = Math.min(l, s.rect[0]); tp = Math.min(tp, s.rect[1]); r = Math.max(r, s.rect[2]); b = Math.max(b, s.rect[3]) })
        return screens.length ? { x: l, y: tp, w: r - l, h: b - tp } : { x: 0, y: 0, w: 1, h: 1 }
    }
    readonly property real zoom: Math.min((map.width - 24) / bounds.w, (map.height - 24) / bounds.h)
    function screenRect(i) {
        var r = screens[i].rect, gap = 6
        return Qt.rect((map.width - bounds.w * zoom) / 2 + (r[0] - bounds.x) * zoom + gap, (map.height - bounds.h * zoom) / 2 + (r[1] - bounds.y) * zoom + gap,
                       (r[2] - r[0]) * zoom - 2 * gap, (r[3] - r[1]) * zoom - 2 * gap)
    }
    function same(a, b) { return a !== null && b !== null && a.kind === b.kind && a.target === b.target }
    function on(i) { return draft.items.filter(it => indexIn(screens, it) === i && !same(it, held)) }
    function slotRect(i, n, k) {
        var s = screenRect(i), p = backend.modeTiles(n, s.width, s.height)[k], pad = 5
        return Qt.rect(s.x + pad + p[0] * (s.width - 2 * pad), s.y + pad + p[1] * (s.height - 2 * pad), p[2] * (s.width - 2 * pad), p[3] * (s.height - 2 * pad))
    }
    function add(app, i, slot) {
        var rest = draft.items.filter(it => !same(it, app)), s = screens[i]
        var there = rest.filter(it => indexIn(screens, it) === i), others = rest.filter(it => indexIn(screens, it) !== i)
        if (there.length >= 4) { backend.toast(t["mode.full"]); return }
        there.splice(slot, 0, { app: app.app, kind: app.kind, target: app.target, screen: s.number, rect: s.rect })
        put({ items: others.concat(there) })
    }
    function drop(app) { put({ items: draft.items.filter(it => !same(it, app)) }) }

    // --------------------------------------------------------------- dragging --
    function drag(app, p) {
        held = app
        at = p
        var m = map.mapFromItem(page, p.x, p.y), hit = -1
        for (var i = 0; i < screens.length; i++) {
            var r = screenRect(i)
            if (!screens[i].off && m.x >= r.x && m.x <= r.x + r.width && m.y >= r.y && m.y <= r.y + r.height) hit = i
        }
        var n = hit < 0 ? 0 : on(hit).length + 1, best = 0, near = Infinity
        for (var k = 0; k < n; k++) {
            var q = slotRect(hit, n, k), d = Math.hypot(q.x + q.width / 2 - m.x, q.y + q.height / 2 - m.y)
            if (d < near) { near = d; best = k }
        }
        overSlot = best
        overScreen = hit
    }
    function release() {
        var app = held, i = overScreen, slot = overSlot, was = draft.items.some(it => same(it, app))
        held = null; overScreen = -1
        if (i >= 0) add(app, i, slot)
        else if (was) drop(app)
    }
    component Grab: MouseArea {
        id: grab
        property var app
        property point from
        property bool moving: false
        signal tapped()
        anchors.fill: parent
        preventStealing: true
        hoverEnabled: true
        cursorShape: moving ? Qt.ClosedHandCursor : Qt.OpenHandCursor
        onPressed: (e) => { from = Qt.point(e.x, e.y); moving = false }
        onPositionChanged: (e) => {
            if (!pressed) return
            if (!moving && Math.hypot(e.x - from.x, e.y - from.y) < 8) return
            moving = true
            var p = mapToItem(page, e.x, e.y)
            page.drag(app, Qt.point(p.x, p.y))
        }
        onReleased: { if (moving) Qt.callLater(page.release); else tapped(); moving = false }
        onCanceled: { moving = false; page.held = null; page.overScreen = -1 }
    }

    ColumnLayout {
        anchors.fill: parent
        spacing: 18

        // ------------------------------------------------------ saved modes --
        Flow {
            Layout.fillWidth: true
            spacing: 8
            Repeater {
                model: backend.modes.concat([{ id: "", name: page.t["mode.new"], items: [] }])
                AbstractButton {
                    id: chip
                    required property var modelData
                    readonly property bool on: page.draft.id === modelData.id
                    height: 40; leftPadding: 18; rightPadding: 18
                    hoverEnabled: true
                    text: modelData.name
                    onClicked: if (!on) page.open(modelData.id ? modelData : { id: "", name: "", items: [] })
                    HoverHandler { cursorShape: Qt.PointingHandCursor }
                    contentItem: Row {
                        spacing: 9
                        Icon { visible: !chip.modelData.id; anchors.verticalCenter: parent.verticalCenter; path: "M12 5 V19 M5 12 H19"; size: 15
                               color: chip.on ? Theme.text : Theme.muted }
                        Text { anchors.verticalCenter: parent.verticalCenter; text: chip.text; color: chip.on ? Theme.text : Theme.muted
                               font.family: Theme.fontFor(text); font.pixelSize: 15; font.weight: Font.DemiBold }
                        Rectangle { visible: chip.on ? page.dirty && page.draft.items.length > 0 : page.unsaved[chip.modelData.id] !== undefined
                                    anchors.verticalCenter: parent.verticalCenter; width: 7; height: 7; radius: 4; color: Theme.amber }
                    }
                    background: Rectangle {
                        radius: 12
                        color: chip.on ? "#34215C" : chip.hovered ? Theme.hover : Theme.surface
                        border.width: chip.visualFocus ? 2 : 1
                        border.color: chip.visualFocus ? Theme.text : chip.on ? "transparent" : Theme.border2
                    }
                }
            }
        }

        RowLayout {
            Layout.fillWidth: true; Layout.fillHeight: true
            spacing: 24

            // --------------------------------------------------------- apps --
            ColumnLayout {
                Layout.preferredWidth: 250; Layout.maximumWidth: 250; Layout.fillHeight: true
                spacing: 10
                NField { Layout.fillWidth: true; placeholderText: page.t["dev.search"]; onTextChanged: page.filter = text.toLowerCase().trim() }
                ListView {
                    id: list
                    objectName: "modeApps"
                    Layout.fillWidth: true; Layout.fillHeight: true
                    clip: true
                    boundsBehavior: Flickable.StopAtBounds
                    reuseItems: true
                    ScrollBar.vertical: ScrollBar {}
                    model: {
                        var out = [], hits = backend.modeApps.filter(a => a.app.toLowerCase().indexOf(page.filter) >= 0)
                        var some = (running, title) => {
                            var part = hits.filter(a => a.running === running)
                            if (part.length) out.push({ title: title }, ...part)
                        }
                        some(true, page.t["mode.running"]); some(false, page.t["mode.closed"])
                        return out
                    }
                    delegate: Item {
                        id: row
                        required property var modelData
                        readonly property bool used: !modelData.title && page.draft.items.some(it => page.same(it, modelData))
                        width: list.width; height: modelData.title ? 38 : 48
                        activeFocusOnTab: !modelData.title
                        function choose() {
                            var i = Math.min(page.chosen, page.screens.length - 1)
                            if (i >= 0 && !modelData.title) page.add(modelData, i, page.on(i).length)
                        }
                        Keys.onReturnPressed: choose()
                        Keys.onSpacePressed: choose()
                        Accessible.role: modelData.title ? Accessible.StaticText : Accessible.Button
                        Accessible.name: modelData.title || modelData.app
                        Text {
                            visible: !!row.modelData.title
                            anchors { left: parent.left; bottom: parent.bottom; leftMargin: 8; bottomMargin: 6 }
                            text: row.modelData.title || ""; color: Theme.dim
                            font.family: Theme.bodyFont; font.pixelSize: 13; font.weight: Font.Medium
                        }
                        Rectangle {
                            visible: !row.modelData.title
                            anchors.fill: parent; anchors.rightMargin: 10; anchors.leftMargin: 2
                            radius: 12
                            color: hand.containsMouse ? Theme.hover : "transparent"
                            border.width: row.activeFocus ? 2 : 0; border.color: Theme.text
                            RowLayout {
                                anchors.fill: parent; anchors.leftMargin: 8; anchors.rightMargin: 10
                                spacing: 12
                                Item {
                                    implicitWidth: 30; implicitHeight: 30
                                    AppIcon { anchors.fill: parent; size: 30; app: row.modelData.title ? null : row.modelData }
                                    Rectangle { visible: row.modelData.running === true; width: 11; height: 11; radius: 6; color: Theme.green
                                                border.width: 2; border.color: Theme.bg
                                                anchors { right: parent.right; bottom: parent.bottom; margins: -3 } }
                                }
                                Text { Layout.fillWidth: true; text: row.modelData.app || ""; color: row.used ? Theme.dim : Theme.text; elide: Text.ElideRight
                                       horizontalAlignment: Theme.rtl ? Text.AlignRight : Text.AlignLeft; LayoutMirroring.enabled: false
                                       font.family: Theme.fontFor(text); font.pixelSize: 14 }
                                Icon { visible: row.used; path: "M5 12.5 L10 17 L19 7"; size: 16; color: Theme.purpleSoft }
                            }
                            Grab { id: hand; app: row.modelData; enabled: !row.modelData.title; onTapped: row.choose() }
                        }
                    }
                    Text { anchors.centerIn: parent; visible: list.count === 0; color: Theme.muted; font.family: Theme.bodyFont; font.pixelSize: 14
                           text: backend.modeApps.length ? page.t["dev.none"] : page.t["dev.scanning"] }
                }
            }

            // ------------------------------------------------------ screens --
            ColumnLayout {
                Layout.fillWidth: true; Layout.fillHeight: true
                spacing: 14
                Item {
                    id: map
                    objectName: "modeMap"
                    Layout.fillWidth: true; Layout.fillHeight: true

                    Repeater {
                        model: page.screens.length
                        Item {
                            id: mon
                            required property int index
                            readonly property var info: page.screens[index] || ({ rect: [0, 0, 1, 1] })
                            readonly property rect r: index < page.screens.length ? page.screenRect(index) : Qt.rect(0, 0, 1, 1)
                            readonly property bool target: page.overScreen === index
                            readonly property bool used: page.on(index).length > 0
                            readonly property color glow: Theme.lights[index % Theme.lights.length]
                            x: r.x; y: r.y; width: r.width; height: r.height
                            activeFocusOnTab: !info.off
                            Keys.onReturnPressed: page.chosen = index
                            Keys.onSpacePressed: page.chosen = index
                            Accessible.role: Accessible.Button
                            Accessible.name: page.t["mode.screen"] + " " + info.number
                            // a screen in use is lit from behind, in the colours of the PC's lights
                            Repeater {
                                model: mon.used || mon.target ? 3 : 0
                                Rectangle { required property int index
                                            anchors.fill: parent; anchors.margins: -2 - 3 * index; radius: 11 + 3 * index
                                            color: mon.glow; opacity: (mon.target ? 0.3 : 0.17) - 0.045 * index }
                            }
                            Rectangle {
                                anchors.fill: parent; radius: 10
                                color: Theme.surface
                                opacity: mon.info.off ? 0.5 : 1
                                border.width: mon.activeFocus || mon.target ? 2 : 1
                                border.color: mon.activeFocus ? Theme.text : mon.target || (page.chosen === mon.index && !page.held) ? mon.glow : Theme.border2
                            }
                            Column {
                                anchors.centerIn: parent
                                visible: !mon.used && !mon.target
                                Text { anchors.horizontalCenter: parent.horizontalCenter; text: mon.info.number || ""; color: Theme.border2
                                       font.family: Theme.latinHead; font.weight: Font.Bold
                                       font.pixelSize: Math.max(18, Math.min(mon.width, mon.height) * 0.42) }
                                Text { anchors.horizontalCenter: parent.horizontalCenter; visible: text !== "" && mon.height > 90
                                       text: mon.info.primary ? page.t["mode.main"] : mon.info.off ? page.t["mode.off"] : ""
                                       color: Theme.dim; font.family: Theme.bodyFont; font.pixelSize: 13 }
                            }
                            MouseArea { anchors.fill: parent; enabled: !mon.info.off; onClicked: page.chosen = mon.index }
                        }
                    }

                    // where the held app would land
                    Rectangle {
                        readonly property rect r: page.overScreen >= 0 ? page.slotRect(page.overScreen, page.on(page.overScreen).length + 1, page.overSlot) : Qt.rect(0, 0, 0, 0)
                        visible: page.overScreen >= 0
                        x: r.x + 3; y: r.y + 3; width: r.width - 6; height: r.height - 6
                        radius: 7; color: Theme.hover; border.color: Theme.purpleSoft; border.width: 1
                    }

                    Repeater {
                        model: page.draft.items
                        Rectangle {
                            id: tile
                            required property var modelData
                            readonly property bool lifted: page.same(modelData, page.held)
                            readonly property rect r: {
                                var i = page.indexIn(page.screens, modelData)
                                if (i < 0 || lifted) return Qt.rect(0, 0, 0, 0)
                                var list = page.on(i), k = list.findIndex(it => page.same(it, modelData)), n = list.length
                                if (page.overScreen === i) { n++; if (page.overSlot <= k) k++ }
                                return page.slotRect(i, n, k)
                            }
                            readonly property real icon: Math.max(18, Math.min(52, Math.min(width, height) * 0.42))
                            opacity: lifted ? 0 : 1
                            radius: 7
                            color: tileHand.containsMouse ? Theme.hover : Theme.surface2
                            border.color: Theme.border2
                            x: r.x + 3
                            y: r.y + 3
                            width: Math.max(0, r.width - 6)
                            height: Math.max(0, r.height - 6)
                            Column {
                                anchors.centerIn: parent
                                spacing: 6
                                AppIcon { anchors.horizontalCenter: parent.horizontalCenter; size: tile.icon; app: tile.modelData }
                                Text { visible: tile.height > tile.icon + 34 && tile.width > 54; width: Math.max(0, tile.width - 10); text: tile.modelData.app; elide: Text.ElideRight
                                       horizontalAlignment: Text.AlignHCenter; color: Theme.text
                                       font.family: Theme.fontFor(text); font.pixelSize: 13 }
                            }
                            Grab { id: tileHand; app: tile.modelData }
                            AbstractButton {
                                visible: tileHand.containsMouse || hovered || activeFocus
                                hoverEnabled: true
                                x: tile.width - width - 2; y: 2; width: 26; height: 26
                                onClicked: page.drop(tile.modelData)
                                Accessible.name: page.t["mode.remove"] + " " + tile.modelData.app
                                background: Rectangle { radius: 8; color: parent.hovered ? Theme.border2 : "transparent" }
                                contentItem: Item { Icon { anchors.centerIn: parent; path: "M6 6 L18 18 M18 6 L6 18"; size: 14; color: Theme.text } }
                            }
                        }
                    }
                }
                Text {
                    Layout.fillWidth: true
                    text: page.t["mode.hint"]; color: Theme.muted; wrapMode: Text.WordWrap; horizontalAlignment: Text.AlignLeft
                    font.family: Theme.bodyFont; font.pixelSize: 14
                }
                RowLayout {
                    Layout.fillWidth: true
                    spacing: 10
                    NField {
                        id: nameField
                        objectName: "modeName"
                        Layout.fillWidth: true; Layout.maximumWidth: 320
                        maximumLength: 30
                        placeholderText: page.t["mode.name"]
                        text: page.draft.name
                        onTextEdited: page.put({ name: text })
                        onAccepted: page.save()
                        Connections { target: page; function onDraftChanged() { if (nameField.text !== page.draft.name) nameField.text = page.draft.name } }
                    }
                    NButton { objectName: "modeSave"; primary: true; text: page.t["mode.save"]; enabled: page.dirty && page.draft.items.length > 0; onClicked: page.save() }
                    NButton {
                        text: page.dirty ? page.t["mode.save_run"] : page.t["mode.run"]
                        enabled: page.draft.items.length > 0 && !backend.busy
                        onClicked: if (!page.dirty || page.save()) backend.runMode(page.draft.id)
                    }
                    Item { Layout.fillWidth: true }
                    NButton {
                        visible: page.draft.id !== ""
                        danger: true
                        text: page.sure ? page.t["mode.delete_sure"] : page.t["mode.delete"]
                        onClicked: if (page.sure) page.removeMode(); else page.sure = true
                    }
                }
            }
        }
    }

    // the app in the hand
    Rectangle {
        visible: page.held !== null
        x: page.at.x - width / 2; y: page.at.y - height / 2; z: 100
        width: 64; height: 64; radius: 16
        color: Theme.surface2; border.color: Theme.purpleSoft; opacity: 0.92
        AppIcon { anchors.centerIn: parent; size: 40; app: page.held }
    }
}
