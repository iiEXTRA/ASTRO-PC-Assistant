import QtQuick
import QtQuick.Shapes

// Thin stroke icon from SVG path data on a 24x24 grid.
Item {
    id: root
    property string path: ""
    property color color: Theme.text
    property real size: 22
    property real stroke: 1.8
    width: size; height: size

    Shape {
        anchors.fill: parent
        scale: root.size / 24
        transformOrigin: Item.TopLeft
        preferredRendererType: Shape.CurveRenderer
        ShapePath {
            strokeColor: root.color
            strokeWidth: root.stroke
            fillColor: "transparent"
            capStyle: ShapePath.RoundCap
            joinStyle: ShapePath.RoundJoin
            PathSvg { path: root.path }
        }
    }
}
