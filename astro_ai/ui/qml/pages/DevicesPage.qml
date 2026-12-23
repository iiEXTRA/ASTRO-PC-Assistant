import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts
import "../components"

Item {
    id: page
    readonly property var t: backend.t
    property string filter: ""
    readonly property var filtered: {
        var q = filter.toLowerCase()
        return q ? backend.apps.filter(a => a.name.toLowerCase().indexOf(q) >= 0) : backend.apps
    }
    readonly property var kindLabel: ({ lnk: "Desktop", uwp: "Store", steam: "Steam", epic: "Epic" })

    RowLayout {
        anchors.fill: parent
        spacing: 22

        Card {
            Layout.fillWidth: true
            Layout.fillHeight: true
            ColumnLayout {
                anchors.fill: parent
                spacing: 12
                RowLayout {
                    Layout.fillWidth: true
                    SectionTitle { text: page.t["dev.apps"] }
                    Item { Layout.fillWidth: true }
                    Text {
                        text: page.t["dev.count"].replace("{n}", page.filtered.length)
                        color: Theme.dim; font.pixelSize: 12; font.family: Theme.bodyFont
                    }
                    NButton { text: page.t["qa.rescan"]; onClicked: backend.rescanApps() }
                }
                NField {
                    Layout.fillWidth: true
                    placeholderText: page.t["dev.search"]
                    onTextChanged: page.filter = text
                }
                ListView {
                    Layout.fillWidth: true
                    Layout.fillHeight: true
                    clip: true
                    spacing: 4
                    model: page.filtered
                    ScrollBar.vertical: ScrollBar {}
                    delegate: Rectangle {
                        required property var modelData
                        width: ListView.view.width - 12
                        height: 40
                        radius: 10
                        color: Theme.surface2
                        RowLayout {
                            anchors.fill: parent
                            anchors.leftMargin: 14; anchors.rightMargin: 14
                            Text {
                                Layout.fillWidth: true
                                text: modelData.name
                                color: Theme.text
                                font.family: Theme.fontFor(modelData.name)
                                font.pixelSize: 14
                                elide: Text.ElideRight
                            }
                            Rectangle {
                                width: kind.implicitWidth + 16; height: 22; radius: 11
                                color: modelData.kind === "steam" || modelData.kind === "epic" ? "#1A1430" : "#111a2e"
                                Text {
                                    id: kind
                                    anchors.centerIn: parent
                                    text: page.kindLabel[modelData.kind] || modelData.kind
                                    color: modelData.kind === "steam" || modelData.kind === "epic" ? Theme.purpleSoft : "#9DBEFF"
                                    font.pixelSize: 11; font.family: Theme.latinHead
                                }
                            }
                        }
                    }
                }
            }
        }

        ColumnLayout {
            Layout.preferredWidth: 380
            Layout.maximumWidth: 380
            Layout.fillHeight: true
            spacing: 22
            Card {
                Layout.fillWidth: true
                Layout.preferredHeight: 300
                ColumnLayout {
                    anchors.fill: parent
                    spacing: 10
                    RowLayout {
                        Layout.fillWidth: true
                        SectionTitle { text: page.t["dev.audio"] }
                        Item { Layout.fillWidth: true }
                        NButton { text: "↻"; onClicked: backend.refreshMics() }
                    }
                    ListView {
                        Layout.fillWidth: true
                        Layout.fillHeight: true
                        clip: true
                        spacing: 4
                        model: backend.mics
                        delegate: Rectangle {
                            required property var modelData
                            width: ListView.view.width
                            height: 40
                            radius: 10
                            color: Theme.surface2
                            border.color: (backend.settings.mic === modelData.name) ? Theme.purple : "transparent"
                            RowLayout {
                                anchors.fill: parent
                                anchors.leftMargin: 14; anchors.rightMargin: 14
                                Text {
                                    Layout.fillWidth: true
                                    text: modelData.name
                                    color: Theme.text
                                    font.family: Theme.fontFor(modelData.name)
                                    font.pixelSize: 13
                                    elide: Text.ElideRight
                                }
                                Text {
                                    visible: modelData["default"]
                                    text: "Default"
                                    color: Theme.dim; font.pixelSize: 11
                                }
                            }
                        }
                    }
                }
            }
            Card {
                Layout.fillWidth: true
                Layout.fillHeight: true
                Text {
                    anchors.fill: parent
                    text: page.t["dev.rgb_soon"]
                    color: Theme.muted
                    wrapMode: Text.WordWrap
                    font.family: Theme.bodyFont
                    font.pixelSize: 14
                    lineHeight: 1.4
                }
            }
        }
    }
}
