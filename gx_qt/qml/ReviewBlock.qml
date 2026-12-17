import QtQuick
import "."

// GXFlow "bReview": sections separated by a 1 px #E5E5E5 rule, each with a 20/28 heading, a small secondary button (Edit / Read:
// the app's own handler) and its rows in a 180 px | 1fr grid with 16 px between. Max width 760.
Column {
    id: rv
    property var sections: []
    width: Math.min(760, parent ? parent.width : 760)
    Repeater {
        model: rv.sections
        Item {
            width: rv.width; height: sec.height + 33          // 1 px rule + 16 px padding above and below
            Rectangle { x: 0; y: 0; width: parent.width; height: 1; color: Theme.rule }
            Column {
                id: sec
                y: 17; width: parent.width; spacing: 8
                Item {
                    width: parent.width; height: Math.max(28, edit.height)
                    GxText { anchors.verticalCenter: parent.verticalCenter; size: 20; wght: 600; lh: 28; text: modelData.t; width: implicitWidth
                             Accessible.role: Accessible.Heading }
                    Btn { id: edit; anchors.right: parent.right; anchors.verticalCenter: parent.verticalCenter; sizeKind: "sm"; primary: false
                          label: modelData.btn; enabled: modelData.enabled !== false; onClicked: gx.act(modelData.action) }
                }
                Repeater {
                    model: modelData.rows
                    Item {
                        width: sec.width; height: Math.max(k.height, v.height)
                        GxText { id: k; width: 180; wrapMode: Text.WordWrap; size: 14.667; lh: 22; color: Theme.muted; text: modelData.k }
                        GxText { id: v; x: 196; width: parent.width - 196; wrapMode: Text.WordWrap; size: 14.667; lh: 22; text: modelData.v }
                    }
                }
            }
        }
    }
}
