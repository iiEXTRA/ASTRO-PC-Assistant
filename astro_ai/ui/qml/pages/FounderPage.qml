import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts
import "../components"

// Whose program this is.
Item {
    id: page
    readonly property var t: backend.t

    ColumnLayout {
        anchors.centerIn: parent
        width: Math.min(parent.width, 940)
        spacing: 0

        LedName { Layout.fillWidth: true }

        Text {
            Layout.fillWidth: true; Layout.topMargin: 44
            text: page.t["own.line"]
            color: Theme.text; horizontalAlignment: Text.AlignLeft; wrapMode: Text.WordWrap
            font.family: Theme.headFont; font.pixelSize: 30; font.weight: Font.Bold
        }
        Text {
            Layout.fillWidth: true; Layout.topMargin: 8
            text: page.t["own.follow"]
            color: Theme.muted; horizontalAlignment: Text.AlignLeft; wrapMode: Text.WordWrap
            font.family: Theme.bodyFont; font.pixelSize: 16
        }

        RowLayout {
            Layout.fillWidth: true; Layout.topMargin: 28
            spacing: 16
            Social {
                objectName: "tiktok"
                name: page.t["own.tiktok"]; handle: "u.exz"; url: "https://www.tiktok.com/@u.exz"
                iconPath: "M13.5 3.5 V15.5 A4 4 0 1 1 9.5 11.5 M13.5 3.5 A5.5 5.5 0 0 0 19 9"
                tone: Theme.lights[0]
            }
            Social {
                objectName: "instagram"
                name: page.t["own.instagram"]; handle: "u_exz"; url: "https://www.instagram.com/u_exz"
                iconPath: "M8 3 H16 A5 5 0 0 1 21 8 V16 A5 5 0 0 1 16 21 H8 A5 5 0 0 1 3 16 V8 A5 5 0 0 1 8 3 Z M12 8 A4 4 0 1 0 12 16 A4 4 0 1 0 12 8 Z M17 7 L17.01 7"
                tone: Theme.lights[Theme.lights.length - 1]
            }
        }
    }

    component Social: AbstractButton {
        id: s
        property string name
        property string handle
        property string url
        property string iconPath
        property color tone
        Layout.fillWidth: true
        Layout.preferredWidth: 1             // both the same width
        implicitHeight: 92
        hoverEnabled: true
        HoverHandler { cursorShape: Qt.PointingHandCursor }
        onClicked: Qt.openUrlExternally(url)
        Accessible.name: name + " " + handle
        background: Rectangle {
            radius: 18
            color: s.down ? Theme.hover : s.hovered ? Theme.surface2 : Theme.surface
            border.width: s.visualFocus ? 2 : 1
            border.color: s.visualFocus ? Theme.text : s.hovered ? s.tone : Theme.border2
        }
        contentItem: RowLayout {
            spacing: 18
            Icon { Layout.leftMargin: 24; path: s.iconPath; size: 32; stroke: 1.8; color: Theme.text }
            ColumnLayout {
                Layout.fillWidth: true
                spacing: 0
                Text { Layout.fillWidth: true; text: s.handle; color: Theme.text; horizontalAlignment: Text.AlignLeft
                       font.family: Theme.latinHead; font.pixelSize: 24; font.weight: Font.Bold }
                Text { Layout.fillWidth: true; text: s.name; color: Theme.muted; horizontalAlignment: Text.AlignLeft
                       font.family: Theme.bodyFont; font.pixelSize: 14 }
            }
            Text { Layout.rightMargin: 24; text: page.t["own.open"]; color: s.hovered ? Theme.text : Theme.muted
                   font.family: Theme.bodyFont; font.pixelSize: 14; font.weight: Font.Medium }
        }
    }
}
