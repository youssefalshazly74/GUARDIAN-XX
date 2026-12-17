import QtQuick
import "."

// GXFlow / GXApp banner: 12 x 16 padding, 6 px radius, tinted background and border per kind (info / ok / warn / err), a 20 x 22
// icon, a bold title, an optional body and optional small secondary buttons (the app's own actions). Max width 760.
Rectangle {
    id: b
    property var m: ({})
    property real maxWidth: 760
    readonly property string kind: m.kind || "info"
    width: Math.min(maxWidth + 34, parent ? parent.width : maxWidth + 34)      // CSS max-width is the content box: + padding 32 + border 2
    height: col.height + 24 + 2
    radius: 6
    color: ({ info: "#F3F3F3", ok: "#DFF6DD", warn: "#FFF4CE", err: "#FDE7E9" })[kind]
    border.width: 1
    border.color: ({ info: "#D1D1D1", ok: "#B9DDB6", warn: "#E8D69A", err: "#F1B8B4" })[kind]
    Accessible.role: kind === "err" ? Accessible.AlertMessage : Accessible.StaticText
    Accessible.name: (m.title || "") + (m.body ? ". " + m.body : "")

    Item {                                                    // the icon (drawn as images and rectangles: clipped when it scrolls)
        x: 17; y: 13; width: 20; height: 22
        Rectangle { visible: b.kind === "info"; x: 1.75; y: 2.75; width: 16.5; height: 16.5; radius: 8.25
                    color: "transparent"; border.width: 1.5; border.color: Theme.ink }                         // info: ring
        Rectangle { visible: b.kind === "ok" || b.kind === "err"; x: 1.5; y: 2.5; width: 17; height: 17; radius: 8.5
                    color: b.kind === "ok" ? Theme.okInk : Theme.errorInk }                                     // ok / err: disc
        Glyph { visible: b.kind === "warn"; anchors.fill: parent; viewW: 20; viewH: 22; d: "M10 2.5 19 19H1z"; fill: "#8A5100" }   // warn: triangle
        Glyph { visible: b.kind !== "warn"; anchors.fill: parent; viewW: 20; viewH: 22; strokeWidth: 1.8
                d: b.kind === "info" ? "M10 10v5" : (b.kind === "ok" ? "M6 11.2 8.7 14 14 8.3" : "M7 8l6 6M13 8l-6 6")
                stroke: b.kind === "info" ? Theme.ink : "#FFFFFF" }                                             // stem / tick / cross
        Glyph { visible: b.kind === "warn"; anchors.fill: parent; viewW: 20; viewH: 22; strokeWidth: 1.8; d: "M10 8v5.5"; stroke: "#FFFFFF" }
        Rectangle { visible: b.kind === "info"; x: 8.9; y: 5.9; width: 2.2; height: 2.2; radius: 1.1; color: Theme.ink }
        Rectangle { visible: b.kind === "warn"; x: 8.9; y: 15.1; width: 2.2; height: 2.2; radius: 1.1; color: "#FFFFFF" }
    }
    Column {
        id: col
        x: 17 + 20 + 12; y: 13
        width: b.width - x - 17
        spacing: 2
        GxText { width: parent.width; wght: 600; size: 14.667; lh: 22; wrapMode: Text.WordWrap; text: b.m.title || "" }
        GxText { visible: !!b.m.body; width: parent.width; size: 14.667; lh: 22; wrapMode: Text.WordWrap; text: b.m.body || "" }
        Item {
            visible: !!(b.m.actions && b.m.actions.length)
            width: parent.width; height: visible ? acts.height + 8 : 0
            Flow {
                id: acts
                y: 8; width: parent.width; spacing: 8
                Repeater {
                    model: b.m.actions || []
                    Btn { sizeKind: "sm"; primary: false; label: modelData.label; onClicked: gx.act(modelData.action) }
                }
            }
        }
    }
}
