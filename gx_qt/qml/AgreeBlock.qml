import QtQuick
import "."

// GXFlow "bAgree": the agreement in a scrolling reading box, the version line, the tick box in its own bordered label, and the
// error under it. The text is the app's agreement, parsed by its numbered headings (gx_qt/agreement.py) and shown unchanged;
// bracketed gaps are drawn as gap boxes. UI refinement 2026-11-17: the block is as wide as the page's column (so the draft
// banner, the box, the version and the tick box share both edges) and the box's height comes from the screen (docInnerH,
// at least 200 px), so a taller window shows more of the agreement at once.
Column {
    id: blk
    property var m: ({})
    property real docInnerH: 230
    // the block's height without the reading box's inner height (the screen subtracts it to size the box)
    readonly property real fixedH: doc.chromeH + 10 + version.height + 16 + tick.height + (err.visible ? 8 + err.height : 0)
    width: parent ? parent.width : 760
    spacing: 0
    readonly property Item tickItem: tick                // the screen scrolls these into view when the agreement is refused
    readonly property Item errItem: err
    function focusTick() { cb.forceActiveFocus(Qt.OtherFocusReason) }

    AgreementDoc {
        id: doc
        width: parent.width; blocks: blk.m.blocks || []; docName: blk.m.docName || ""
        reading: true
        innerH: blk.docInnerH
    }
    Item { width: 1; height: 10 }
    GxText { id: version; width: parent.width; wrapMode: Text.WordWrap; size: Theme.tCaption; lh: 16; color: Theme.faint; text: blk.m.version || "" }
    Item { width: 1; height: 16 }
    Rectangle {
        id: tick
        width: parent.width; height: Math.max(22, label.height) + 28 + 2
        radius: 6; color: "#FFFFFF"; border.width: 1
        border.color: blk.m.error ? Theme.errorInk : (tickHover.containsMouse ? Theme.fieldBorderHover : Theme.surfaceBorder)
        CheckBox {
            id: cb
            x: 16; y: Math.round((parent.height - height) / 2)
            checked: !!blk.m.checked
            accessibleName: blk.m.label || ""
            onToggled: gx.act("agree:toggle")
        }
        GxText { id: label; x: 16 + 20 + 12; y: 15; width: parent.width - x - 16; wrapMode: Text.WordWrap; wght: 600; size: Theme.tBody; lh: 22; text: blk.m.label || "" }
        MouseArea { id: tickHover; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor
                    onClicked: { cb.forceActiveFocus(Qt.MouseFocusReason); gx.act("agree:toggle") } }
    }
    Item { visible: err.visible; width: 1; height: 8 }
    Row {
        id: err
        visible: !!blk.m.error
        width: parent.width; spacing: 8
        Item {
            width: 16; height: 22
            Rectangle { x: 1; y: 4; width: 14; height: 14; radius: 7; color: Theme.errorInk }
            Rectangle { x: 4.5; y: 10.25; width: 7; height: 1.5; rotation: 45; color: "#FFFFFF"; antialiasing: true }
            Rectangle { x: 4.5; y: 10.25; width: 7; height: 1.5; rotation: -45; color: "#FFFFFF"; antialiasing: true }
        }
        GxText { width: parent.width - 24; wrapMode: Text.WordWrap; size: Theme.tBody; lh: 22; color: Theme.errorInk; text: blk.m.error || ""
                 Accessible.role: Accessible.AlertMessage; Accessible.name: text }
    }
}
