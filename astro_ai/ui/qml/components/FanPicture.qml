import QtQuick

// One case fan: a light in the middle, a light around the edge, or both.
Item {
    id: fan
    property string kind: "dual"        // dual | inner | outer | none
    property color inner: "#7C3CFF"
    property color outer: "#38BDF8"
    readonly property bool hasInner: kind === "dual" || kind === "inner"
    readonly property bool hasOuter: kind === "dual" || kind === "outer"
    width: 62; height: width
    Rectangle {
        anchors.fill: parent; radius: width / 2
        color: "#0C0C14"
        border.width: fan.hasOuter ? Math.max(4, width * 0.12) : 2
        border.color: fan.hasOuter ? fan.outer : Theme.border2
        Repeater {   // blades, so it still looks like a fan where there is no light
            model: 7
            Rectangle {
                required property int index
                visible: !fan.hasInner
                width: parent.width * 0.09; height: parent.height * 0.24; radius: width / 2
                color: Theme.border2
                x: parent.width / 2 - width / 2; y: parent.height * 0.17
                transform: Rotation { origin.x: fan.width * 0.045; origin.y: fan.height * 0.33; angle: index * 360 / 7 }
            }
        }
        Rectangle {
            anchors.centerIn: parent
            width: parent.width * (fan.hasInner ? 0.52 : 0.26); height: width; radius: width / 2
            color: fan.hasInner ? fan.inner : Theme.surface2
            border.color: "#33ffffff"; border.width: 1
        }
    }
}
