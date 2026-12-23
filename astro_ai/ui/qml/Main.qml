import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts
import "components"
import "pages"

Window {
    id: win
    width: 1280; height: 800
    minimumWidth: 1024; minimumHeight: 680
    visible: false
    title: "ASTRO AI"
    color: Theme.bg
    flags: Qt.Window | Qt.FramelessWindowHint
    onActiveChanged: backend.setDashboardActive(active)
    onClosing: (close) => { close.accepted = false; win.hide() }   // X hides to tray

    property int page: 0
    readonly property var t: backend.t

    readonly property var icons: ({
        home: "M3 11 L12 4 L21 11 V20 A1 1 0 0 1 20 21 H15 V15 H9 V21 H4 A1 1 0 0 1 3 20 Z",
        chat: "M21 12 A8 8 0 0 1 9.4 19.1 L4 20 L5 15.4 A8 8 0 1 1 21 12 Z",
        devices: "M5 4 H19 A2 2 0 0 1 21 6 V14 A2 2 0 0 1 19 16 H5 A2 2 0 0 1 3 14 V6 A2 2 0 0 1 5 4 Z M8 20 H16 M12 16 V20",
        profiles: "M4 6 H20 M4 12 H20 M4 18 H14",
        settings: "M12 9 A3 3 0 1 0 12 15 A3 3 0 1 0 12 9 Z M12 2 V5 M12 19 V22 M2 12 H5 M19 12 H22 M4.9 4.9 L7 7 M17 17 L19.1 19.1 M4.9 19.1 L7 17 M17 7 L19.1 4.9",
        mic: "M12 3 A3 3 0 0 1 15 6 V11 A3 3 0 0 1 9 11 V6 A3 3 0 0 1 12 3 Z M5 11 A7 7 0 0 0 19 11 M12 18 V21"
    })

    Shortcut { sequence: "Esc"; onActivated: backend.cancel() }

    Item {
        anchors.fill: parent
        LayoutMirroring.enabled: Theme.rtl
        LayoutMirroring.childrenInherit: true

        RowLayout {
            anchors.fill: parent
            spacing: 0

            // ---------------------------------------------------- sidebar --
            Rectangle {
                Layout.fillHeight: true
                Layout.preferredWidth: 80
                color: Theme.sidebar
                Rectangle { width: 1; height: parent.height; color: Theme.border; anchors.right: parent.right }

                ColumnLayout {
                    anchors.fill: parent
                    anchors.topMargin: 22; anchors.bottomMargin: 22
                    spacing: 10

                    Image {
                        Layout.alignment: Qt.AlignHCenter
                        Layout.bottomMargin: 18
                        source: assetsUrl + "logo.svg"
                        sourceSize.width: 40; sourceSize.height: 40
                    }
                    Repeater {
                        model: [
                            { icon: "home", label: "nav.home" },
                            { icon: "chat", label: "nav.conversation" },
                            { icon: "devices", label: "nav.devices" },
                            { icon: "profiles", label: "nav.profiles" }
                        ]
                        delegate: NavButton {
                            required property var modelData
                            required property int index
                            Layout.alignment: Qt.AlignHCenter
                            iconPath: win.icons[modelData.icon]
                            tip: win.t[modelData.label]
                            selected: win.page === index
                            onClicked: win.page = index
                        }
                    }
                    Item { Layout.fillHeight: true }
                    NavButton {
                        Layout.alignment: Qt.AlignHCenter
                        iconPath: win.icons.settings
                        tip: win.t["nav.settings"]
                        selected: win.page === 4
                        onClicked: win.page = 4
                    }
                }
            }

            // ------------------------------------------------------ main ---
            ColumnLayout {
                Layout.fillWidth: true
                Layout.fillHeight: true
                spacing: 0

                // custom title bar (drag to move, double-click to maximize)
                Item {
                    Layout.fillWidth: true
                    Layout.preferredHeight: 40
                    DragHandler {
                        target: null
                        onActiveChanged: if (active) win.startSystemMove()
                    }
                    TapHandler {
                        onDoubleTapped: win.visibility === Window.Maximized ? win.showNormal() : win.showMaximized()
                    }
                    Row {
                        anchors.right: parent.right
                        anchors.top: parent.top
                        WinButton { iconPath: "M7 12 H17"; onClicked: win.showMinimized() }
                        WinButton {
                            iconPath: "M7 7 H17 V17 H7 Z"
                            onClicked: win.visibility === Window.Maximized ? win.showNormal() : win.showMaximized()
                        }
                        WinButton { iconPath: "M7 7 L17 17 M17 7 L7 17"; danger: true; onClicked: win.hide() }
                    }
                }

                // header: name, state, status chips
                RowLayout {
                    Layout.fillWidth: true
                    Layout.leftMargin: 32; Layout.rightMargin: 32
                    spacing: 14

                    Row {
                        LayoutMirroring.enabled: false   // the Latin wordmark never mirrors
                        LayoutMirroring.childrenInherit: true
                        spacing: 6
                        Repeater {
                            model: ["ASTRO", "AI"]
                            Text {
                                required property var modelData
                                text: modelData
                                color: modelData === "AI" ? Theme.purple : Theme.text
                                font.family: Theme.latinHead
                                font.pixelSize: 26; font.weight: Font.Bold; font.letterSpacing: 4
                            }
                        }
                    }
                    Item { Layout.preferredWidth: 30 }
                    Pill {
                        dotColor: Theme.stateColor(backend.state)
                        pulsing: backend.busy
                        label: win.t["state." + backend.state] || ""
                        accent: true
                    }
                    Item { Layout.fillWidth: true }
                    Pill {
                        visible: backend.updateState === "available"
                        accent: true
                        label: win.t["upd.available"] + " " + backend.updateVersion
                        TapHandler { onTapped: win.page = 4 }
                        HoverHandler { cursorShape: Qt.PointingHandCursor }
                    }
                    Pill { label: backend.sttChip }
                    Pill { label: backend.aiChip; dotColor: backend.settings.hasApiKey ? Theme.green : Theme.amber }
                }

                StackLayout {
                    Layout.fillWidth: true
                    Layout.fillHeight: true
                    Layout.margins: 32
                    Layout.topMargin: 22
                    currentIndex: win.page
                    HomePage {}
                    ConversationPage {}
                    DevicesPage {}
                    ProfilesPage {}
                    SettingsPage {}
                }
            }
        }

        // ------------------------------------------------------- toast -----
        Rectangle {
            id: toast
            property string msg: ""
            anchors.horizontalCenter: parent.horizontalCenter
            anchors.bottom: parent.bottom
            anchors.bottomMargin: 28
            width: toastText.implicitWidth + 36
            height: 42
            radius: 21
            color: "#1A1A2A"
            border.color: Theme.purple
            opacity: 0
            visible: opacity > 0
            Behavior on opacity { NumberAnimation { duration: 200 } }
            Text {
                id: toastText
                anchors.centerIn: parent
                text: toast.msg
                color: Theme.text
                font.family: Theme.fontFor(toast.msg)
                font.pixelSize: 14
            }
            Timer { id: toastTimer; interval: 2600; onTriggered: toast.opacity = 0 }
            Connections {
                target: backend
                function onToastRequested(text) { toast.msg = text; toast.opacity = 1; toastTimer.restart() }
            }
        }
    }

    // ------------------------------------------- frameless resize handles --
    component Edge: MouseArea {
        property int edges
        hoverEnabled: true
        onPressed: win.startSystemResize(edges)
    }
    Edge { edges: Qt.LeftEdge; width: 5; anchors { left: parent.left; top: parent.top; bottom: parent.bottom } cursorShape: Qt.SizeHorCursor }
    Edge { edges: Qt.RightEdge; width: 5; anchors { right: parent.right; top: parent.top; bottom: parent.bottom } cursorShape: Qt.SizeHorCursor }
    Edge { edges: Qt.BottomEdge; height: 5; anchors { left: parent.left; right: parent.right; bottom: parent.bottom } cursorShape: Qt.SizeVerCursor }
    Edge { edges: Qt.TopEdge; height: 4; anchors { left: parent.left; right: parent.right; top: parent.top } cursorShape: Qt.SizeVerCursor }
    Edge { edges: Qt.RightEdge | Qt.BottomEdge; width: 12; height: 12; anchors { right: parent.right; bottom: parent.bottom } cursorShape: Qt.SizeFDiagCursor }

    // ------------------------------------------------ small local parts ---
    component NavButton: Rectangle {
        id: nb
        property string iconPath
        property string tip
        property bool selected: false
        signal clicked()
        width: 48; height: 48; radius: 14
        color: selected ? "#1A1A2A" : (ma.containsMouse ? "#151522" : "transparent")
        Rectangle {
            visible: nb.selected
            width: 3; height: 22; radius: 2
            color: Theme.purple
            anchors.verticalCenter: parent.verticalCenter
            anchors.right: parent.left; anchors.rightMargin: 13
        }
        Icon { anchors.centerIn: parent; path: nb.iconPath; color: nb.selected || ma.containsMouse ? Theme.text : Theme.dim }
        MouseArea { id: ma; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor; onClicked: nb.clicked() }
        ToolTip.visible: ma.containsMouse
        ToolTip.text: tip
        ToolTip.delay: 500
        Accessible.role: Accessible.Button
        Accessible.name: tip
    }
    component WinButton: Rectangle {
        id: wb
        property string iconPath
        property bool danger: false
        signal clicked()
        width: 46; height: 40
        color: wma.containsMouse ? (danger ? "#C42B1C" : "#1A1A2A") : "transparent"
        Icon { anchors.centerIn: parent; path: wb.iconPath; size: 16; stroke: 1.4; color: Theme.text }
        MouseArea { id: wma; anchors.fill: parent; hoverEnabled: true; onClicked: wb.clicked() }
    }
    component Pill: Rectangle {
        id: pill
        property string label
        property color dotColor: "transparent"
        property bool pulsing: false
        property bool accent: false
        height: 32
        width: prow.implicitWidth + 28
        radius: 16
        color: accent ? "#1A1228" : "transparent"
        border.color: accent ? "#3B2A5C" : Theme.border2
        Row {
            id: prow
            anchors.centerIn: parent
            spacing: 8
            Rectangle {
                visible: pill.dotColor.a > 0
                width: 8; height: 8; radius: 4
                color: pill.dotColor
                anchors.verticalCenter: parent.verticalCenter
                SequentialAnimation on opacity {
                    running: pill.pulsing && !Theme.reduced
                    loops: Animation.Infinite
                    onRunningChanged: if (!running) parent.opacity = 1
                    NumberAnimation { to: 0.3; duration: 600 }
                    NumberAnimation { to: 1; duration: 600 }
                }
            }
            Text {
                text: pill.label
                color: pill.accent ? Theme.purpleSoft : Theme.muted
                font.family: Theme.fontFor(pill.label)
                font.pixelSize: 13
                anchors.verticalCenter: parent.verticalCenter
            }
        }
    }
}
