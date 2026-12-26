import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts
import "../components"

// Lighting: themes; the fans, the RAM and every other device, each with its own look.
Item {
    id: page
    readonly property var t: backend.t
    readonly property var rgb: backend.rgb
    readonly property var cat: backend.lightCatalog
    readonly property var st: rgb.state || {}
    readonly property bool ready: rgb.status === "ready"
    readonly property var fans: rgb.fans || []
    readonly property int perPort: rgb.fansPerPort || 3
    readonly property var ramSt: rgb.ram || {}
    readonly property var sticks: rgb.sticks || []
    readonly property var otherSt: rgb.other || {}
    readonly property var others: (rgb.devices || []).filter(d => d.kind === "other")
    readonly property var tabs: (rgb.fanType === "none" ? [] : ["fans"]).concat(rgb.restricted ? ["ram"] : ["ram", "other"])
    readonly property bool hub: rgb.hub === true            // Lian Li hub: ring effects, single fans
    readonly property string fanKind: rgb.fanKind || "dual"   // dual | inner | outer | none
    readonly property bool dual: fanKind === "dual"
    readonly property var fanDevices: (rgb.devices || []).filter(d => d.kind === "fans" && !d.hub)
    onFanKindChanged: { if (target === "fans") { slotIdx = 0; slotRing = fanKind === "outer" ? "outer" : "inner" }
                        if (fanKind === "none" && target === "fans") pickTarget("ram") }
    readonly property string firstRing: fanKind === "outer" ? "outer" : "inner"
    // which part the controls change: fans | ram | other. Starts on something this PC has.
    property string target: "fans"
    property bool chosen: false
    onRgbChanged: if (!chosen && ready) {
        var has = k => (rgb.devices || []).some(d => d.kind === k)
        pickTarget(has("fans") && rgb.fanType !== "none" ? "fans" : has("ram") ? "ram" : has("other") ? "other" : tabs[0])
    }
    function pickTarget(k) { if (target !== k) { target = k; slotIdx = 0; slotRing = k === "fans" ? firstRing : k } }
    readonly property bool needsSetup: !rgb.engine && !rgb.restricted
    readonly property var zst: target === "ram" ? ramSt : target === "other" ? otherSt : st
    readonly property var fxList: (target === "ram" ? cat.ramFx : target === "other" || !hub ? cat.otherFx : cat.fanFx) || []
    readonly property color slotColor: {
        var c = slotRing === "inner" || slotRing === "outer" ? (rgb.rings || {})[slotRing] : zst.colors
        return c && c.length ? c[slotIdx % c.length] : "#ffffff"
    }
    readonly property var fx: {
        for (var i = 0; i < fxList.length; i++) if (fxList[i].key === zst.effect) return fxList[i]
        return { key: zst.effect, n: -1, dir: false }
    }
    readonly property bool moving: zst.effect !== "static" && zst.effect !== "custom" && zst.effect !== "off"
    property string slotRing: "inner"  // which colour slot the palette fills: inner | outer | ram | other
    property int slotIdx: 0
    property var selected: []          // 0-based fan indexes
    property string ring: "both"       // inner | outer | both

    function toggle(i) {
        var s = selected.slice()
        var k = s.indexOf(i)
        if (k >= 0) s.splice(k, 1); else s.push(i)
        selected = s
    }

    onVisibleChanged: if (visible) backend.refreshRgb()
    FanTypeDialog { id: fanAsk }
    Timer { interval: 3000; repeat: true; running: page.visible && !page.ready; onTriggered: backend.refreshRgb() }

    RowLayout {
        anchors.fill: parent
        spacing: 22

        ColumnLayout {
            Layout.fillWidth: true
            Layout.fillHeight: true
            spacing: 22

            // ------------------------------------------------------------ themes
            Card {
                Layout.fillWidth: true
                Layout.preferredHeight: page.height < 640 ? 196 : 250
                ColumnLayout {
                    anchors.fill: parent
                    spacing: 10
                    SectionTitle { text: page.t["prof.title"] }
                    Text {
                        Layout.fillWidth: true
                        text: page.t["prof.hint"]
                        color: Theme.muted; wrapMode: Text.WordWrap
                        font.family: Theme.bodyFont; font.pixelSize: 13; lineHeight: 1.25
                    }
                    GridView {
                        id: grid
                        Layout.fillWidth: true
                        Layout.fillHeight: true
                        clip: true
                        cellWidth: Math.max(160, width / Math.max(1, Math.floor(width / 175)))
                        cellHeight: 70
                        model: page.cat.themes || []
                        ScrollBar.vertical: ScrollBar {}
                        delegate: Item {
                            required property var modelData
                            width: grid.cellWidth; height: grid.cellHeight
                            Rectangle {
                                anchors.fill: parent; anchors.margins: 5
                                radius: 12
                                readonly property bool current: page.rgb.current === modelData.key
                                color: hover.hovered ? Theme.hover : Theme.surface2
                                border.width: current ? 2 : 1
                                border.color: current ? Theme.purple : (hover.hovered ? Theme.border2 : Theme.border)
                                HoverHandler { id: hover; cursorShape: Qt.PointingHandCursor }
                                TapHandler { onTapped: backend.applyTheme(modelData.key) }
                                ColumnLayout {
                                    anchors.fill: parent; anchors.margins: 10
                                    spacing: 6
                                    Row {     // the theme's colours, as one lit strip
                                        id: strip
                                        Layout.fillWidth: true
                                        Layout.preferredHeight: 14
                                        spacing: 3
                                        Repeater {
                                            model: modelData.colors.slice(0, 6)
                                            Rectangle {
                                                required property var modelData
                                                width: (strip.width - 3 * (strip.children.length - 2)) / Math.max(1, strip.children.length - 1)
                                                height: 14; radius: 7
                                                color: modelData
                                            }
                                        }
                                    }
                                    RowLayout {
                                        Layout.fillWidth: true
                                        Text {
                                            Layout.fillWidth: true
                                            text: modelData.name
                                            color: Theme.text; elide: Text.ElideRight
                                            font.family: Theme.fontFor(modelData.name); font.pixelSize: 13
                                        }
                                        Text {
                                            visible: modelData.custom
                                            text: "✕"
                                            color: delHover.hovered ? Theme.red : Theme.dim
                                            font.pixelSize: 13
                                            HoverHandler { id: delHover; cursorShape: Qt.PointingHandCursor }
                                            TapHandler { onTapped: backend.deleteLightTheme(modelData.key) }
                                            ToolTip.visible: delHover.hovered
                                            ToolTip.text: page.t["prof.delete"]
                                        }
                                    }
                                }
                            }
                        }
                    }
                }
            }

            // ---------------------------------------------- fans / RAM picture
            Card {
                id: picture
                Layout.fillWidth: true
                Layout.fillHeight: true
                // fans shrink to fit the card, whatever the window size and however many there are
                readonly property int ports: Math.max(1, Math.ceil(page.fans.length / page.perPort))
                readonly property real fanSize: Math.max(26, Math.min(76,
                    ((width - 40 - (ports - 1) * 16) / ports - (page.perPort - 1) * 6) / page.perPort))
                Flickable {      // scrolls when the window is too short for everything
                    id: fanScroll
                    anchors.fill: parent
                    clip: true
                    boundsBehavior: Flickable.StopAtBounds
                    contentHeight: Math.max(height, fanCol.implicitHeight)
                    ScrollBar.vertical: ScrollBar { visible: fanScroll.contentHeight > fanScroll.height + 1 }
                ColumnLayout {
                    id: fanCol
                    width: fanScroll.width; height: fanScroll.contentHeight
                    spacing: 12
                    Flow {
                        Layout.fillWidth: true
                        spacing: 8
                        Segmented {
                            options: page.tabs.map(k => ({ value: k, label: page.t[{ fans: "prof.fans", ram: "prof.ram_tab", other: "prof.other_tab" }[k]] }))
                            current: page.target
                            onPicked: (v) => { page.chosen = true; page.pickTarget(v) }
                        }
                        NButton { visible: page.target === "fans" || page.rgb.fanType === "none"; text: page.t["fan.change"]; onClicked: fanAsk.open() }
                        NButton { visible: page.target === "fans" && page.hub; text: page.t["prof.all"]; enabled: page.fans.length > 0
                                  onClicked: page.selected = page.fans.map((f, i) => i) }
                        NButton { visible: page.target === "fans" && page.hub; text: page.t["prof.none"]; enabled: page.selected.length > 0
                                  onClicked: page.selected = [] }
                    }
                    Text {
                        Layout.fillWidth: true
                        text: page.target === "other" ? (page.others.length ? page.t["prof.other_hint"] : page.t["prof.no_other"])
                              : page.target === "ram" ? (page.sticks.length ? page.t["prof.ram_hint"] : page.t["prof.no_ram"])
                              : (page.fans.length ? page.t[!page.hub ? "fan.hint_other" : page.dual ? "prof.fans_hint" : "fan.hint_single"] : page.t["prof.no_fans"])
                        color: Theme.muted; wrapMode: Text.WordWrap
                        font.family: Theme.bodyFont; font.pixelSize: 13
                    }

                    // Lian Li hub: 4 ports x 3 fans; other makers: a picture of three
                    RowLayout {
                        Layout.fillWidth: true
                        Layout.alignment: Qt.AlignHCenter
                        spacing: 16
                        visible: page.target === "fans" && page.fans.length > 0
                        Repeater {
                            model: Math.ceil(page.fans.length / page.perPort)
                            ColumnLayout {
                                id: portCol
                                required property int index
                                spacing: 8
                                Text {
                                    Layout.alignment: Qt.AlignHCenter
                                    visible: page.hub
                                    text: page.t["prof.port"] + " " + (portCol.index + 1)
                                    color: Theme.dim; font.pixelSize: 12; font.family: Theme.bodyFont
                                }
                                Row {
                                    spacing: 6
                                    Repeater {
                                        model: page.perPort
                                        Item {
                                            id: fanItem
                                            required property int index
                                            readonly property int fanIdx: portCol.index * page.perPort + index
                                            readonly property var fan: page.fans[fanIdx] || { inner: "#000000", outer: "#000000" }
                                            readonly property bool picked: page.selected.indexOf(fanIdx) >= 0
                                            width: picture.fanSize; height: width + 20
                                            FanPicture {
                                                id: outerRing
                                                width: fanItem.width - 4
                                                anchors.horizontalCenter: parent.horizontalCenter
                                                kind: page.fanKind
                                                inner: fanItem.fan.inner; outer: fanItem.fan.outer
                                                Rectangle {   // selection halo
                                                    anchors.centerIn: parent
                                                    width: parent.width + 6; height: width; radius: width / 2
                                                    color: "transparent"
                                                    border.width: 2
                                                    border.color: fanItem.picked ? Theme.purple : "transparent"
                                                }
                                            }
                                            Text {
                                                anchors.top: outerRing.bottom; anchors.topMargin: 4
                                                anchors.horizontalCenter: parent.horizontalCenter
                                                visible: page.hub
                                                text: fanItem.fanIdx + 1
                                                color: fanItem.picked ? Theme.purpleSoft : Theme.dim
                                                font.pixelSize: 12; font.family: Theme.latinHead
                                            }
                                            HoverHandler { enabled: page.hub; cursorShape: Qt.PointingHandCursor }
                                            TapHandler { enabled: page.hub; onTapped: page.toggle(fanItem.fanIdx) }
                                        }
                                    }
                                }
                            }
                        }
                    }

                    // per-fan colours (they make the fans solid, like L-Connect's per-fan static)
                    RowLayout {
                        Layout.fillWidth: true
                        spacing: 8
                        visible: page.target === "fans" && page.hub && page.dual
                        Repeater {
                            model: ["inner", "outer", "both"]
                            NButton {
                                required property var modelData
                                text: page.t["prof." + modelData]
                                primary: page.ring === modelData
                                onClicked: page.ring = modelData
                            }
                        }
                    }
                    Flow {
                        Layout.fillWidth: true
                        spacing: 8
                        visible: page.target === "fans" && page.hub
                        Repeater {
                            model: page.cat.palette || []
                            Rectangle {
                                required property var modelData
                                width: 30; height: 30; radius: 15
                                color: modelData.hex
                                border.width: sw.hovered ? 2 : 1
                                border.color: sw.hovered ? "#ffffff" : "#33ffffff"
                                opacity: page.ready ? 1 : 0.4
                                HoverHandler { id: sw; cursorShape: Qt.PointingHandCursor }
                                TapHandler { onTapped: backend.setFanColor(page.selected, page.ring, modelData.hex) }
                                ToolTip.visible: sw.hovered
                                ToolTip.text: modelData.name
                            }
                        }
                        WheelButton {
                            width: 30; height: 30
                            active: page.ready
                            value: page.selected.length ? page.fans[page.selected[0]][page.ring === "outer" ? "outer" : "inner"] : "#ffffff"
                            onPicked: (hex) => backend.setFanColor(page.selected, page.ring, hex)
                        }
                    }

                    // other makers: which devices light the fans
                    Repeater {
                        model: page.target === "fans" ? page.fanDevices : []
                        RowLayout {
                            required property var modelData
                            Layout.fillWidth: true
                            spacing: 12
                            Text { text: page.t["kind." + modelData.what] || page.t["kind.light"]; color: Theme.text
                                   font.family: Theme.bodyFont; font.pixelSize: 14 }
                            Text { Layout.fillWidth: true; text: modelData.name; color: Theme.dim; elide: Text.ElideRight
                                   font.family: Theme.latinHead; font.pixelSize: 13 }
                            NButton { implicitHeight: 30; font.pixelSize: 13; text: page.t["fan.is_not"]
                                      onClicked: backend.setFanDevice(modelData.key, false) }
                            NSwitch { checked: modelData.enabled === true; onToggled: backend.setDeviceEnabled(modelData.key, checked) }
                        }
                    }

                    // the RAM sticks, LED by LED
                    RowLayout {
                        Layout.fillWidth: true
                        Layout.alignment: Qt.AlignHCenter
                        spacing: 26
                        visible: page.target === "ram" && page.sticks.length > 0
                        Repeater {
                            model: page.sticks.length
                            ColumnLayout {
                                id: stick
                                required property int index
                                readonly property var leds: page.sticks[index] || []
                                spacing: 6
                                Rectangle {
                                    Layout.alignment: Qt.AlignHCenter
                                    width: 34; height: 190; radius: 6
                                    color: "#0C0C14"; border.color: Theme.border2; border.width: 1
                                    opacity: page.ramSt.on === false || page.ramSt.effect === "off" ? 0.35 : 1
                                    Column {
                                        anchors.centerIn: parent
                                        spacing: 3
                                        Repeater {
                                            model: stick.leds.length
                                            Rectangle {
                                                required property int index
                                                width: 24; height: Math.max(8, 170 / Math.max(1, stick.leds.length) - 3); radius: 3
                                                color: stick.leds[index] || "#000000"
                                            }
                                        }
                                    }
                                }
                                Text {
                                    Layout.alignment: Qt.AlignHCenter
                                    text: page.t["prof.stick"] + " " + (stick.index + 1)
                                    color: Theme.dim; font.pixelSize: 12; font.family: Theme.bodyFont
                                }
                            }
                        }
                    }
                    // every other device, each with its own switch
                    ListView {
                        visible: page.target === "other" && page.others.length > 0
                        Layout.fillWidth: true
                        Layout.fillHeight: true
                        clip: true
                        spacing: 6
                        model: page.others.length
                        ScrollBar.vertical: ScrollBar {}
                        delegate: Rectangle {
                            id: dev
                            required property int index
                            readonly property var d: page.others[index] || {}
                            width: ListView.view.width; height: 52; radius: 12
                            color: Theme.surface2
                            RowLayout {
                                anchors.fill: parent; anchors.leftMargin: 14; anchors.rightMargin: 8
                                spacing: 12
                                Rectangle { width: 14; height: 14; radius: 7
                                            color: dev.d.enabled ? ((page.otherSt.colors || ["#000000"])[0]) : "transparent"
                                            border.color: Theme.border2 }
                                Text { text: page.t["kind." + dev.d.what] || page.t["kind.light"]; color: Theme.text
                                       font.family: Theme.bodyFont; font.pixelSize: 14 }
                                Text { Layout.fillWidth: true; text: dev.d.name || ""; color: Theme.dim; elide: Text.ElideRight
                                       font.family: Theme.latinHead; font.pixelSize: 13 }
                                NButton { implicitHeight: 30; font.pixelSize: 13; text: page.t["fan.is"]
                                          visible: !page.hub && page.rgb.fanType !== "none"
                                                   && ["motherboard", "cooler", "strip", "case", "light"].indexOf(dev.d.what) >= 0
                                          onClicked: backend.setFanDevice(dev.d.key, true) }
                                NSwitch { checked: dev.d.enabled === true; onToggled: backend.setDeviceEnabled(dev.d.key, checked) }
                            }
                        }
                    }
                    RowLayout {
                        visible: page.target === "fans" && page.hub && !page.rgb.restricted
                        spacing: 6
                        Text { text: page.t["prof.per_port"]; color: Theme.muted; font.family: Theme.bodyFont; font.pixelSize: 13 }
                        Repeater {
                            model: 4
                            NButton {
                                required property int index
                                implicitHeight: 28; leftPadding: 10; rightPadding: 10
                                text: index + 1
                                primary: page.perPort === index + 1
                                onClicked: backend.setFansPerPort(index + 1)
                            }
                        }
                    }
                    Item { Layout.fillHeight: true; visible: !(page.target === "other" && page.others.length > 0) }
                }
                }
            }
        }

        // ------------------------------------------------------------ controls
        Card {
            Layout.preferredWidth: 360
            Layout.fillHeight: true
            ScrollView {
                id: ctrlScroll
                anchors.fill: parent
                clip: true
                contentWidth: availableWidth
                ColumnLayout {
                    width: ctrlScroll.availableWidth
                    spacing: 12
                    // first use: install the lighting engine
                    Rectangle {
                        Layout.fillWidth: true
                        visible: page.needsSetup || backend.lightingSetup === "running"
                        implicitHeight: setupCol.implicitHeight + 28
                        radius: 14
                        color: "#1A1228"; border.color: "#3B2A5C"
                        ColumnLayout {
                            id: setupCol
                            x: 14; y: 14; width: parent.width - 28
                            spacing: 10
                            Text { text: page.t["prof.setup_title"]; color: Theme.text; font.family: Theme.bodyFont
                                   font.pixelSize: 15; font.weight: Font.Medium }
                            Text { Layout.fillWidth: true; text: page.t["prof.setup_text"]; color: Theme.muted; wrapMode: Text.WordWrap
                                   font.family: Theme.bodyFont; font.pixelSize: 13; lineHeight: 1.3 }
                            NButton { Layout.fillWidth: true; primary: true; text: page.t["prof.setup_go"]
                                      enabled: backend.lightingSetup !== "running"; onClicked: backend.setupLighting() }
                        }
                    }
                    Text {
                        Layout.fillWidth: true
                        visible: backend.lightingSetup.length > 0 && !(backend.lightingSetup === "ok" && page.ready)
                        text: page.t["prof.setup_" + backend.lightingSetup] || ""
                        color: Theme.amber; wrapMode: Text.WordWrap; font.family: Theme.bodyFont; font.pixelSize: 13
                    }
                    RowLayout {
                        Layout.fillWidth: true
                        SectionTitle { text: page.t[{ fans: "prof.fan_lights", ram: "prof.ram_lights", other: "prof.other_lights" }[page.target]] }
                        Item { Layout.fillWidth: true }
                        NSwitch {
                            enabled: page.ready
                            checked: page.zst.on !== false && page.zst.effect !== "off"
                            onToggled: backend.setZoneOn(page.target, checked)
                        }
                    }
                    Row {
                        spacing: 6
                        Rectangle { width: 8; height: 8; radius: 4; anchors.verticalCenter: parent.verticalCenter
                                    color: page.ready ? Theme.green : Theme.amber }
                        Text {
                            text: page.ready ? page.t["prof.status.ready"] : page.t["prof.status.other"]
                            color: Theme.muted; font.pixelSize: 13; font.family: Theme.bodyFont
                        }
                    }

                    Text { text: page.t["prof.effect"]; color: Theme.text; font.family: Theme.bodyFont; font.pixelSize: 13 }
                    Flow {
                        Layout.fillWidth: true
                        spacing: 6
                        Repeater {
                            model: page.fxList
                            NButton {
                                required property var modelData
                                implicitHeight: 32
                                leftPadding: 10; rightPadding: 10
                                font.pixelSize: 13
                                text: page.t["prof.fx." + modelData.key] || modelData.key
                                primary: page.zst.effect === modelData.key
                                enabled: page.ready && (modelData.key !== "custom" || page.fans.length > 0)
                                onClicked: backend.setZoneEffect(page.target, modelData.key)
                                ToolTip.visible: hovered && modelData.lc !== undefined
                                ToolTip.text: modelData.lc ? "L-Connect: " + modelData.lc : ""
                            }
                        }
                    }

                    // ---- colours of the effect
                    Text {
                        Layout.fillWidth: true
                        visible: page.fx.n === 0 || page.zst.effect === "custom"
                        text: page.zst.effect === "custom" ? page.t["prof.custom_hint"] : page.t["prof.own_colours"]
                        color: Theme.dim; wrapMode: Text.WordWrap
                        font.family: Theme.bodyFont; font.pixelSize: 13
                    }
                    Repeater {
                        model: page.fx.n === 0 || page.zst.effect === "custom" ? [] : (page.target !== "fans" ? [page.target] : page.dual ? ["inner", "outer"] : [page.firstRing])
                        ColumnLayout {
                            id: slotRow
                            required property var modelData
                            readonly property var cols: modelData === "ram" || modelData === "other" ? (page.zst.colors || [])
                                                        : ((page.rgb.rings || {})[modelData] || [])
                            readonly property int count: page.fx.n > 0 ? page.fx.n : Math.max(1, cols.length)
                            Layout.fillWidth: true
                            spacing: 6
                            Text {
                                text: page.t["prof.colours_" + (page.target === "fans" && !page.dual ? "fans" : slotRow.modelData)]
                                color: Theme.muted; font.family: Theme.bodyFont; font.pixelSize: 13
                            }
                            Row {
                                spacing: 8
                                Repeater {
                                    model: slotRow.count
                                    Rectangle {
                                        required property int index
                                        readonly property bool active: page.slotRing === slotRow.modelData && page.slotIdx === index
                                        width: 36; height: 36; radius: 18
                                        color: slotRow.cols.length ? slotRow.cols[index % slotRow.cols.length] : "#000000"
                                        border.width: active ? 3 : 1
                                        border.color: active ? Theme.purple : "#33ffffff"
                                        HoverHandler { cursorShape: Qt.PointingHandCursor }
                                        TapHandler { onTapped: { page.slotRing = slotRow.modelData; page.slotIdx = index } }
                                    }
                                }
                                NButton {   // more / fewer colours, for effects that take any number
                                    visible: page.fx.n < 0
                                    implicitHeight: 36; leftPadding: 12; rightPadding: 12
                                    text: "+"
                                    enabled: slotRow.count < 4
                                    onClicked: backend.setZoneColorCount(page.target, slotRow.modelData, slotRow.count + 1)
                                }
                                NButton {
                                    visible: page.fx.n < 0
                                    implicitHeight: 36; leftPadding: 12; rightPadding: 12
                                    text: "−"
                                    enabled: slotRow.count > 1
                                    onClicked: { backend.setZoneColorCount(page.target, slotRow.modelData, slotRow.count - 1)
                                                 page.slotIdx = 0 }
                                }
                            }
                        }
                    }
                    Flow {
                        Layout.fillWidth: true
                        spacing: 7
                        visible: page.fx.n !== 0 && page.zst.effect !== "custom"
                        Repeater {
                            model: page.cat.palette || []
                            Rectangle {
                                required property var modelData
                                width: 26; height: 26; radius: 13
                                color: modelData.hex
                                border.width: psw.hovered ? 2 : 1
                                border.color: psw.hovered ? "#ffffff" : "#33ffffff"
                                opacity: page.ready ? 1 : 0.4
                                HoverHandler { id: psw; cursorShape: Qt.PointingHandCursor }
                                TapHandler { onTapped: backend.setZoneColor(page.target, page.slotRing, page.slotIdx, modelData.hex) }
                                ToolTip.visible: psw.hovered
                                ToolTip.text: modelData.name
                            }
                        }
                        WheelButton {
                            width: 26; height: 26
                            active: page.ready
                            value: page.slotColor
                            onPicked: (hex) => backend.setZoneColor(page.target, page.slotRing, page.slotIdx, hex)
                        }
                    }

                    Text { text: page.t["prof.brightness"] + "  " + (page.zst.brightness || 0) + "%"
                           color: Theme.text; font.family: Theme.bodyFont; font.pixelSize: 13 }
                    Slider {
                        Layout.fillWidth: true
                        enabled: page.ready
                        from: 0; to: 100; stepSize: 5
                        value: page.zst.brightness || 0
                        onMoved: backend.setZoneBrightness(page.target, Math.round(value))
                    }
                    Text { visible: page.moving
                           text: page.t["prof.speed"] + "  " + (page.zst.speed || 0)
                           color: Theme.text; font.family: Theme.bodyFont; font.pixelSize: 13 }
                    Slider {
                        visible: page.moving
                        Layout.fillWidth: true
                        enabled: page.ready
                        from: 0; to: 100; stepSize: 25
                        value: page.zst.speed || 0
                        onMoved: backend.setZoneSpeed(page.target, Math.round(value))
                    }
                    RowLayout {
                        visible: page.fx.dir === true
                        spacing: 8
                        Text { text: page.t["prof.direction"]; color: Theme.text; font.family: Theme.bodyFont; font.pixelSize: 13 }
                        NButton { implicitHeight: 32; text: "←"; primary: (page.zst.direction || 0) === 1
                                  onClicked: backend.setZoneDirection(page.target, 1) }
                        NButton { implicitHeight: 32; text: "→"; primary: (page.zst.direction || 0) === 0
                                  onClicked: backend.setZoneDirection(page.target, 0) }
                    }

                    Rectangle { Layout.fillWidth: true; height: 1; color: Theme.border }
                    Text {
                        Layout.fillWidth: true
                        text: page.t["prof.save_hint"]
                        color: Theme.dim; wrapMode: Text.WordWrap
                        font.family: Theme.bodyFont; font.pixelSize: 13
                    }
                    RowLayout {
                        Layout.fillWidth: true
                        NField { id: themeName; Layout.fillWidth: true; placeholderText: page.t["prof.save_as"] }
                        NButton {
                            text: page.t["prof.save"]
                            enabled: page.ready && themeName.text.trim().length > 0
                            onClicked: { backend.saveLightTheme(themeName.text); themeName.text = "" }
                        }
                    }

                    RowLayout {
                        Layout.fillWidth: true
                        Text {
                            Layout.fillWidth: true
                            text: page.t["prof.pulse"]
                            color: Theme.text; wrapMode: Text.WordWrap
                            font.family: Theme.bodyFont; font.pixelSize: 13
                        }
                        NSwitch { checked: page.rgb.pulse; onToggled: backend.setListenPulse(checked) }
                    }
                    Rectangle { Layout.fillWidth: true; height: 1; color: Theme.border }
                    SectionTitle { text: page.t["prof.devices"] }
                    Repeater {
                        model: page.rgb.devices || []
                        RowLayout {
                            required property var modelData
                            Layout.fillWidth: true
                            Text {
                                Layout.fillWidth: true
                                text: (page.t["kind." + modelData.what] || page.t["kind.light"]) + (modelData.kind === "fans" ? " (" + modelData.fans + ")" : "")
                                color: Theme.text; font.family: Theme.bodyFont; font.pixelSize: 13
                            }
                            Text { text: modelData.name; color: Theme.dim; font.pixelSize: 12; font.family: Theme.latinHead
                                   elide: Text.ElideRight; Layout.maximumWidth: 170 }
                        }
                    }
                    NButton { visible: !page.rgb.restricted && !page.needsSetup; text: page.t["prof.rescan"]; onClicked: backend.rescanLights() }
                    Text {
                        Layout.fillWidth: true
                        visible: page.rgb.restricted === true
                        text: page.t["prof.lianli"]
                        color: Theme.dim; wrapMode: Text.WordWrap
                        font.family: Theme.bodyFont; font.pixelSize: 13; lineHeight: 1.3
                    }
                }
            }
        }
    }
}
