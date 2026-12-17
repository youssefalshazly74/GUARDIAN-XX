import QtQuick
import "."

// GXFlow "bSessions" (OB-9): the three numbered steps (flex 1 1 360) beside Pip's card, the drawn notification-area icon and
// two notes (flex 1 1 260), 40 px apart, wrapping under each other when narrow.
Item {
    id: ss
    property var m: ({})
    readonly property real avail: parent ? parent.width : 782
    readonly property bool one: avail >= 360 + 40 + 260
    readonly property real wA: one ? 360 + (avail - 660) / 2 : avail      // both flex items grow by half the room left
    readonly property real wB: one ? 260 + (avail - 660) / 2 : avail
    width: avail
    height: one ? Math.max(steps.height, side.height) : steps.height + 40 + side.height

    Column {
        id: steps
        width: ss.wA; spacing: 12
        Repeater {
            model: ss.m.steps || []
            Item {
                // CSS flex: the number's 16 px basis shrinks (down to its own width) in proportion when the step's one-line
                // width does not fit, exactly as the canvas lays these rows out
                readonly property real room: steps.width - 14
                readonly property real over: 16 + probe.implicitWidth - room
                readonly property real numW: over > 0 ? Math.max(num.implicitWidth, 16 - over * 16 / (16 + probe.implicitWidth)) : 16
                width: steps.width; height: Math.max(22, line.height)
                GxText { id: num; width: parent.numW; size: 20; wght: 600; lh: 22; color: Theme.faint; text: modelData.n }
                GxRich { id: probe; visible: false; wrapMode: Text.NoWrap; text: modelData.rich }
                GxRich { id: line; x: parent.numW + 14; width: parent.width - x; text: modelData.rich }
            }
        }
    }
    Column {
        id: side
        x: ss.one ? ss.wA + 40 : 0; y: ss.one ? 0 : steps.height + 40
        width: ss.wB; spacing: 10
        Rectangle {                                       // Pip's card
            width: parent.width; height: Math.max(48, pipText.height) + 20
            radius: 6; color: "#F3F3F3"
            PipSprite { x: 14; y: Math.round((parent.height - 48) / 2); px: 3; cells: ss.m.pipCells || [] }
            GxRich { id: pipText; x: 14 + 48 + 14; y: 10; width: parent.width - x - 14; text: ss.m.pipRich || "" }
        }
        Rectangle {                                       // the notification area, drawn (an illustration)
            width: trayRow.width + 24; height: 40; radius: 6; color: "#202020"
            Row {
                id: trayRow
                x: 12; anchors.verticalCenter: parent.verticalCenter; spacing: 6
                Item { width: caret.width + 12; height: 40; GxText { id: caret; x: 6; anchors.verticalCenter: parent.verticalCenter; size: 12; lh: 16; color: "#FFFFFF"; text: ss.m.trayCaret || ""; width: implicitWidth } }
                Rectangle {
                    width: 18; height: 18; radius: 4; color: "#0E6B0E"; anchors.verticalCenter: parent.verticalCenter
                    Rectangle { x: 3.75; y: 8; width: 3; height: 7; radius: 1; color: "#FFFFFF" }
                    Rectangle { x: 7.5; y: 4; width: 3; height: 11; radius: 1; color: "#FFFFFF" }
                    Rectangle { x: 11.25; y: 10; width: 3; height: 5; radius: 1; color: "#FFFFFF" }
                }
                Item { width: lang.width + 16; height: 40; GxText { id: lang; x: 10; anchors.verticalCenter: parent.verticalCenter; size: 12; lh: 16; color: "#FFFFFF"; text: ss.m.trayLang || ""; width: implicitWidth } }
                GxText { anchors.verticalCenter: parent.verticalCenter; size: 12; lh: 16; color: "#FFFFFF"; text: ss.m.trayClock || ""; width: implicitWidth }
            }
        }
        GxText { width: parent.width; wrapMode: Text.WordWrap; size: 14.667; lh: 22; color: Theme.muted; text: ss.m.icon || "" }
        GxText { width: parent.width; wrapMode: Text.WordWrap; size: 14.667; lh: 22; color: Theme.muted; text: ss.m.reminder || "" }
    }
}
