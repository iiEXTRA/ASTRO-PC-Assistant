import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts
import "../components"

// Every app and game ASTRO can open: a click opens it.
Item {
    id: page
    readonly property var t: backend.t
    property string filter: ""
    property string kind: "all"
    readonly property var filtered: {
        var q = filter.toLowerCase().trim()
        return backend.apps.filter(a => (!q || a.name.toLowerCase().indexOf(q) >= 0)
                                        && (kind === "all" || (a.kind === "steam" || a.kind === "epic") === (kind === "games")))
    }
    readonly property var kindLabel: ({ uwp: "Microsoft Store", steam: "Steam", epic: "Epic Games" })
    readonly property var tones: ["#A855F7", "#3B82F6", "#22B8A6", "#E0669E", "#E09B3D", "#6E7BF2"]

    ColumnLayout {
        anchors.fill: parent
        spacing: 18
        RowLayout {
            Layout.fillWidth: true
            spacing: 12
            NField { Layout.fillWidth: true; Layout.maximumWidth: 460; placeholderText: page.t["dev.search"]; onTextChanged: page.filter = text }
            Segmented {
                options: [{ value: "all", label: page.t["dev.all"] }, { value: "apps", label: page.t["dev.only_apps"] },
                          { value: "games", label: page.t["dev.games"] }]
                current: page.kind
                onPicked: (v) => page.kind = v
            }
            Item { Layout.fillWidth: true }
            Text { text: page.t["dev.count"].replace("{n}", page.filtered.length); color: Theme.muted
                   font.pixelSize: 14; font.family: Theme.bodyFont }
            NButton { text: page.t["qa.rescan"]; onClicked: backend.rescanApps() }
        }
        GridView {
            id: grid
            Layout.fillWidth: true
            Layout.fillHeight: true
            clip: true
            boundsBehavior: Flickable.StopAtBounds
            cellWidth: Math.floor(width / Math.max(1, Math.floor(width / 270)))
            cellHeight: 76
            model: page.filtered
            ScrollBar.vertical: ScrollBar {}
            delegate: Item {
                id: cell
                required property var modelData
                width: grid.cellWidth; height: grid.cellHeight
                AbstractButton {
                    id: tile
                    anchors.fill: parent; anchors.margins: 5
                    hoverEnabled: true
                    onClicked: backend.submitText((Theme.rtl ? "افتح " : "open ") + cell.modelData.name)
                    HoverHandler { cursorShape: Qt.PointingHandCursor }
                    Accessible.name: page.t["dev.open"] + " " + cell.modelData.name
                    background: Rectangle { radius: 14; color: tile.hovered ? Theme.hover : Theme.surface
                                            border.color: tile.visualFocus ? Theme.text : Theme.border }
                    contentItem: RowLayout {
                        spacing: 12
                        Rectangle {
                            readonly property color tone: page.tones[cell.modelData.name.length % page.tones.length]
                            Layout.leftMargin: 6
                            width: 38; height: 38; radius: 11
                            color: Qt.rgba(tone.r, tone.g, tone.b, 0.2)
                            Text { anchors.centerIn: parent; text: cell.modelData.name.charAt(0).toUpperCase()
                                   color: Qt.lighter(parent.tone, 1.35); font.pixelSize: 17; font.weight: Font.DemiBold
                                   font.family: /[؀-ۿ]/.test(text) ? Theme.arabicFont : Theme.latinHead }
                        }
                        ColumnLayout {
                            Layout.fillWidth: true
                            spacing: 1
                            Text { Layout.fillWidth: true; text: cell.modelData.name; color: Theme.text; elide: Text.ElideRight
                                   horizontalAlignment: Theme.rtl ? Text.AlignRight : Text.AlignLeft
                                   font.family: Theme.fontFor(text); font.pixelSize: 14; LayoutMirroring.enabled: false }
                            Text { visible: text.length > 0; text: page.kindLabel[cell.modelData.kind] || ""; color: Theme.dim
                                   font.family: Theme.latinHead; font.pixelSize: 12 }
                        }
                        Text { Layout.rightMargin: 8; visible: tile.hovered; text: page.t["dev.open"]; color: Theme.purpleSoft
                               font.family: Theme.bodyFont; font.pixelSize: 13 }
                    }
                }
            }
            Text { anchors.centerIn: parent; visible: page.filtered.length === 0
                   text: backend.apps.length ? page.t["dev.none"] : page.t["dev.scanning"]
                   color: Theme.muted; font.family: Theme.bodyFont; font.pixelSize: 15 }
        }
    }
}
