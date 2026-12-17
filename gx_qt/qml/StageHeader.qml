import QtQuick
import "."

// The top row of a dark setup stage: the mark and "GuardianX" on the left, the "Tech Support Team" link on the right
// (row height 26 px: the link's 22 px line plus its 2 px padding; the brand is centred in it).
Item {
    id: head
    property string brand: ""
    property string support: ""
    property color paper: "#FAFAFA"
    height: 26

    Row {
        y: 2; spacing: 8
        Mark { size: 18; small: true; ink: head.paper; accent: head.paper; y: 0.5 }
        GxText { size: 15; wght: 600; lh: 22; text: head.brand; color: head.paper; width: implicitWidth }
    }
    LinkBtn {
        x: head.width - width; y: 0
        label: head.support; size: 13; lh: 22; color: "#C8C8C8"
        tabGroup: 3
        onClicked: gx.act("support")
    }
}
