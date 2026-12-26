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
    readonly property var pages: ["home", "conversation", "devices", "modes", "profiles", "settings", "founder"]
    readonly property bool compact: width < 1180     // small window: icons only on the side
    readonly property var t: backend.t

    readonly property var icons: ({
        home: "M3 11 L12 4 L21 11 V20 A1 1 0 0 1 20 21 H15 V15 H9 V21 H4 A1 1 0 0 1 3 20 Z",
        chat: "M21 12 A8 8 0 0 1 9.4 19.1 L4 20 L5 15.4 A8 8 0 1 1 21 12 Z",
        devices: "M4 4 H10 V10 H4 Z M14 4 H20 V10 H14 Z M4 14 H10 V20 H4 Z M14 14 H20 V20 H14 Z",
        modes: "M3 5 H14 V13 H3 Z M17 5 H21 V13 H17 Z M6.5 17 H10.5 M8.5 13 V17 M3 20.5 H21",
        profiles: "M9 18 H15 M10 21 H14 M12 3 A6 6 0 0 1 15.6 13.8 C15 14.4 14.8 15 14.8 15.6 H9.2 C9.2 15 9 14.4 8.4 13.8 A6 6 0 0 1 12 3 Z",
        settings: "M12 9 A3 3 0 1 0 12 15 A3 3 0 1 0 12 9 Z M12 2 V5 M12 19 V22 M2 12 H5 M19 12 H22 M4.9 4.9 L7 7 M17 17 L19.1 19.1 M4.9 19.1 L7 17 M17 7 L19.1 4.9",
        founder: "M4.5 19.5 H19.5 M5 16 L3.5 7.5 L8.5 11 L12 5 L15.5 11 L20.5 7.5 L19 16 Z",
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
                Layout.preferredWidth: win.compact ? 76 : 212
                color: Theme.sidebar

                ColumnLayout {
                    anchors.fill: parent
                    anchors.margins: 14
                    anchors.topMargin: 22
                    spacing: 4

                    Row {
                        LayoutMirroring.enabled: false   // the Latin wordmark never mirrors
                        LayoutMirroring.childrenInherit: true
                        Layout.alignment: Qt.AlignHCenter
                        Layout.bottomMargin: 26
                        spacing: 10
                        Image { source: assetsUrl + "logo.svg"; sourceSize.width: 32; sourceSize.height: 32 }
                        Text { visible: !win.compact; text: "ASTRO AI"; color: Theme.text; anchors.verticalCenter: parent.verticalCenter
                               font.family: Theme.latinHead; font.pixelSize: 21; font.weight: Font.Bold; font.letterSpacing: 2 }
                    }
                    Repeater {
                        model: win.pages
                        delegate: NavButton {
                            required property string modelData
                            required property int index
                            Layout.fillWidth: true
                            iconPath: win.icons[{ conversation: "chat" }[modelData] || modelData]
                            label: win.t["nav." + modelData]
                            selected: win.page === index
                            onClicked: win.page = index
                        }
                    }
                    Item { Layout.fillHeight: true }
                    NButton {
                        Layout.fillWidth: true
                        Layout.bottomMargin: 10
                        visible: backend.updateState === "available" && !win.compact
                        primary: true
                        text: win.t["upd.available"] + " " + backend.updateVersion
                        onClicked: win.page = win.pages.indexOf("settings")
                    }
                    Status { dotColor: Theme.stateColor(backend.state === "idle" ? "done" : backend.state); pulsing: backend.busy
                             label: win.t["state." + backend.state] || "" }
                    Status { label: backend.sttChip }
                    Status { label: backend.aiChip; dotColor: backend.settings.hasApiKey ? Theme.green : Theme.amber }
                }
            }

            // ------------------------------------------------------ main ---
            ColumnLayout {
                Layout.fillWidth: true
                Layout.fillHeight: true
                spacing: 0

                // page name and window buttons (drag to move, double-click to maximize)
                Item {
                    Layout.fillWidth: true
                    Layout.preferredHeight: 64
                    DragHandler {
                        target: null
                        onActiveChanged: if (active) win.startSystemMove()
                    }
                    TapHandler {
                        onDoubleTapped: win.visibility === Window.Maximized ? win.showNormal() : win.showMaximized()
                    }
                    Text {
                        anchors.left: parent.left; anchors.leftMargin: 32
                        anchors.bottom: parent.bottom; anchors.bottomMargin: 6
                        text: win.t["nav." + win.pages[win.page]]
                        color: Theme.text; font.family: Theme.headFont; font.pixelSize: 24; font.weight: Font.Bold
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

                StackLayout {
                    Layout.fillWidth: true
                    Layout.fillHeight: true
                    Layout.margins: 32
                    Layout.topMargin: 18
                    currentIndex: win.page
                    HomePage { onShowConversation: win.page = 1 }
                    ConversationPage {}
                    DevicesPage {}
                    ModesPage {}
                    ProfilesPage {}
                    SettingsPage {}
                    FounderPage {}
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
            color: Theme.surface2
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

    // asked once: on a new install, or the first time the window opens after the update
    FanTypeDialog { id: fanAsk }
    onVisibleChanged: if (visible && !backend.rgb.fanType) fanAsk.open()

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
    component NavButton: AbstractButton {
        id: nb
        property string iconPath
        property string label
        property bool selected: false
        implicitHeight: 46
        hoverEnabled: true
        HoverHandler { cursorShape: Qt.PointingHandCursor }
        background: Rectangle {
            radius: 13
            color: nb.selected ? "#34215C" : nb.hovered ? Theme.surface2 : "transparent"
            border.width: nb.visualFocus ? 2 : 0; border.color: Theme.text
        }
        contentItem: RowLayout {
            spacing: 12
            Icon { Layout.leftMargin: win.compact ? 14 : 8; path: nb.iconPath; size: 20; color: nb.selected ? Theme.purpleSoft : Theme.muted }
            Text { visible: !win.compact; Layout.fillWidth: true; text: nb.label; color: nb.selected ? Theme.text : Theme.muted
                   horizontalAlignment: Text.AlignLeft
                   font.family: Theme.bodyFont; font.pixelSize: 15; font.weight: nb.selected ? Font.DemiBold : Font.Medium }
        }
        Accessible.name: label
        ToolTip.visible: win.compact && hovered; ToolTip.text: label; ToolTip.delay: 300
    }
    component WinButton: Rectangle {
        id: wb
        property string iconPath
        property bool danger: false
        signal clicked()
        width: 46; height: 40
        color: wma.containsMouse ? (danger ? "#C42B1C" : Theme.surface2) : "transparent"
        Icon { anchors.centerIn: parent; path: wb.iconPath; size: 16; stroke: 1.4; color: Theme.text }
        MouseArea { id: wma; anchors.fill: parent; hoverEnabled: true; onClicked: wb.clicked() }
    }
    component Status: RowLayout {
        id: st
        property string label
        property color dotColor: Theme.border2
        property bool pulsing: false
        Layout.leftMargin: 10
        visible: !win.compact
        Layout.preferredHeight: 24
        spacing: 10
        Rectangle {
            width: 8; height: 8; radius: 4
            color: st.dotColor
            SequentialAnimation on opacity {
                running: st.pulsing && !Theme.reduced
                loops: Animation.Infinite
                onRunningChanged: if (!running) parent.opacity = 1
                NumberAnimation { to: 0.3; duration: 600 }
                NumberAnimation { to: 1; duration: 600 }
            }
        }
        Text { Layout.fillWidth: true; text: st.label; color: Theme.muted; elide: Text.ElideRight
               font.family: Theme.fontFor(st.label); font.pixelSize: 13; horizontalAlignment: Text.AlignLeft }
    }
}
