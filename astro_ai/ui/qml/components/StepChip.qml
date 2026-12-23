import QtQuick

// One execution step: label + status (running / ok / failed / unverified / denied / cancelled).
Rectangle {
    id: chip
    property string label: ""
    property string status: "running"
    property string message: ""
    readonly property color c: Theme.statusColor(status)
    height: 34
    width: row.implicitWidth + 28
    radius: 10
    color: status === "ok" ? "#12261C" : (status === "running" ? "#1A1430"
           : (status === "failed" || status === "denied") ? "#2A1418" : Theme.surface2)
    border.color: status === "running" ? Theme.purple : "transparent"
    border.width: 1

    Row {
        id: row
        anchors.centerIn: parent
        spacing: 8
        Text {
            anchors.verticalCenter: parent.verticalCenter
            text: chip.status === "ok" ? "✓" : chip.status === "running" ? "●"
                  : chip.status === "unverified" ? "?" : chip.status === "cancelled" ? "–" : "✕"
            color: chip.c
            font.pixelSize: 13
            font.bold: true
        }
        Text {
            anchors.verticalCenter: parent.verticalCenter
            text: chip.label
            color: chip.status === "ok" ? "#86EFAC" : chip.status === "running" ? Theme.purpleSoft : Theme.text
            font.family: Theme.fontFor(chip.label)
            font.pixelSize: 13
        }
    }
}
