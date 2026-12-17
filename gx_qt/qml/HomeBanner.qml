import QtQuick
import QtQuick.Shapes
import "."

// GXApp banner (Home, Settings): 10 x 14 padding, 6 px radius, tint and border per kind, the icon, "Title — body" in one paragraph
// (the title semibold), the app's actions as small secondary buttons, and the dismiss cross when the app's banner can be closed.
Rectangle {
    id: b
    property var m: ({})
    readonly property string kind: m.kind || "info"
    height: col.height + 20 + 2
    radius: 6
    color: ({ info: "#F3F3F3", ok: "#DFF6DD", warn: "#FFF4CE", err: "#FDE7E9" })[kind]
    border.width: 1
    border.color: ({ info: "#D1D1D1", ok: "#B9DDB6", warn: "#E8D69A", err: "#F1B8B4" })[kind]
    Accessible.role: kind === "err" ? Accessible.AlertMessage : Accessible.StaticText
    Accessible.name: (m.title || "") + (m.body ? ". " + m.body : "")

    Item {
        x: 15; y: 11; width: 20; height: 22
        Shape {
            anchors.fill: parent
            preferredRendererType: Shape.CurveRenderer
            ShapePath { strokeColor: b.kind === "info" ? Theme.ink : "transparent"; strokeWidth: 1.5; fillColor: "transparent"
                        PathAngleArc { centerX: 10; centerY: 11; radiusX: 8.25; radiusY: 8.25; startAngle: 0; sweepAngle: 360 } }
            ShapePath { strokeColor: "transparent"; fillColor: b.kind === "ok" ? "#0E6B0E" : (b.kind === "err" ? "#B3261E" : "transparent")
                        PathAngleArc { centerX: 10; centerY: 11; radiusX: 8.5; radiusY: 8.5; startAngle: 0; sweepAngle: 360 } }
            ShapePath { strokeColor: "transparent"; fillColor: b.kind === "warn" ? "#8A5100" : "transparent"; PathSvg { path: "M10 2.5 19 19H1z" } }
            ShapePath { strokeColor: b.kind === "info" ? Theme.ink : "transparent"; strokeWidth: 1.8; capStyle: ShapePath.RoundCap; fillColor: "transparent"; PathSvg { path: "M10 10v5" } }
            ShapePath { strokeColor: b.kind === "ok" ? "#FFFFFF" : "transparent"; strokeWidth: 1.8; capStyle: ShapePath.RoundCap; fillColor: "transparent"; PathSvg { path: "M6 11.2 8.7 14 14 8.3" } }
            ShapePath { strokeColor: b.kind === "err" ? "#FFFFFF" : "transparent"; strokeWidth: 1.8; capStyle: ShapePath.RoundCap; fillColor: "transparent"; PathSvg { path: "M7 8l6 6M13 8l-6 6" } }
            ShapePath { strokeColor: b.kind === "warn" ? "#FFFFFF" : "transparent"; strokeWidth: 1.8; capStyle: ShapePath.RoundCap; fillColor: "transparent"; PathSvg { path: "M10 8v5.5" } }
        }
        Rectangle { visible: b.kind === "info"; x: 8.9; y: 5.9; width: 2.2; height: 2.2; radius: 1.1; color: Theme.ink }
        Rectangle { visible: b.kind === "warn"; x: 8.9; y: 15.1; width: 2.2; height: 2.2; radius: 1.1; color: "#FFFFFF" }
    }
    Column {
        id: col
        x: 15 + 20 + 12; y: 11
        width: b.width - x - 12 - (dismiss.visible ? dismiss.width + 12 : 0) - 15
        spacing: 2
        GxRich { width: parent.width; text: b.m.rich || "" }
        Item {
            visible: !!(b.m.actions && b.m.actions.length)
            width: parent.width; height: visible ? acts.height + 6 : 0
            Flow {
                id: acts
                y: 6; width: parent.width; spacing: 8
                Repeater {
                    model: b.m.actions || []
                    Btn { sizeKind: "sm"; primary: false; label: modelData.label; onClicked: gx.act(modelData.action) }
                }
            }
        }
    }
    Item {                                                     // dismiss (×): the app's own Banner.dismiss
        id: dismiss
        visible: !!b.m.dismiss
        x: b.width - 15 - width; y: 11
        width: 20; height: 20
        activeFocusOnTab: visible
        property int tabGroup: 1
        readonly property bool selfActivating: true
        Accessible.role: Accessible.Button
        Accessible.name: b.m.dismissName || ""
        Rectangle { x: 2.93; y: 9.3; width: 14.14; height: 1.4; rotation: 45; color: Theme.muted; transformOrigin: Item.Center }
        Rectangle { x: 2.93; y: 9.3; width: 14.14; height: 1.4; rotation: -45; color: Theme.muted; transformOrigin: Item.Center }
        Rectangle { visible: dismiss.activeFocus && Theme.keyboardNav; anchors.fill: parent; anchors.margins: -2; color: "transparent"; border.width: 2; border.color: Theme.ink; radius: 2 }
        MouseArea { anchors.fill: parent; cursorShape: Qt.PointingHandCursor; onClicked: gx.act(b.m.dismiss) }
        Keys.onSpacePressed: (e) => { gx.act(b.m.dismiss); e.accepted = true }
        Keys.onReturnPressed: (e) => { gx.act(b.m.dismiss); e.accepted = true }
    }
}
