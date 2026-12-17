import QtQuick
import "."

// GXFlow "bSignin" (OB-8 / RC-2 / SI-F): the checkbox with its support text and state line, or the explanation with two choice
// buttons, or the "Windows is set to / Your choice" rows, and the note. Max width 680, 14 px between parts. The app decides
// which of these exists (SigninControl modes and _SigninQuestion views); every text is the app's or the copy table's.
Column {
    id: sb
    property var m: ({})
    width: Math.min(680, parent ? parent.width : 680)
    spacing: 14

    Item {                                                    // checkbox mode
        visible: !!sb.m.check
        width: parent.width; height: visible ? checkCol.height : 0
        readonly property var c: sb.m.check || ({})
        CheckBox {
            x: 0; y: 2
            checked: !!parent.c.checked
            enabled: !!parent.c.enabled
            opacity: enabled ? 1 : 0.6
            accessibleName: parent.c.label || ""
            onToggled: if (parent.c.action) gx.act(parent.c.action)
        }
        Column {
            id: checkCol
            x: 20 + 12; width: parent.width - 32; spacing: 2
            GxText { width: parent.width; wrapMode: Text.WordWrap; wght: 600; size: 14.667; lh: 22; text: parent.parent.c.label || "" }
            GxText { width: parent.width; wrapMode: Text.WordWrap; size: 14.667; lh: 22; color: Theme.muted; text: parent.parent.c.support || "" }
            GxText { width: parent.width; wrapMode: Text.WordWrap; size: 13; lh: 22; text: parent.parent.c.state || "" }
        }
        MouseArea {
            anchors.fill: parent
            enabled: !!parent.c.enabled && !!parent.c.action
            cursorShape: enabled ? Qt.PointingHandCursor : Qt.ArrowCursor
            onClicked: gx.act(parent.c.action)
        }
    }
    GxText {                                                  // explicit mode: the app's explanation
        visible: !!sb.m.two
        width: parent.width; wrapMode: Text.WordWrap; size: 14.667; lh: 22; text: sb.m.two ? sb.m.two.text : ""
    }
    Flow {
        visible: !!sb.m.two
        width: parent.width; spacing: 12
        Repeater {
            model: sb.m.two ? sb.m.two.buttons : []
            Btn { primary: false; label: modelData.label; enabled: modelData.enabled !== false; onClicked: gx.act(modelData.action) }
        }
    }
    Column {                                                  // SI-F (59): the question and the two explicit choices (44 px)
        visible: !!sb.m.choice
        width: parent.width; spacing: 14
        GxText { width: parent.width; wrapMode: Text.WordWrap; size: 18; lh: 26; wght: 600; text: sb.m.choice ? sb.m.choice.question : "" }
        Flow {
            width: parent.width; spacing: 12
            Repeater {
                model: sb.m.choice ? sb.m.choice.buttons : []
                Btn { sizeKind: "tall"; primary: false; label: modelData.label; enabled: modelData.enabled !== false; onClicked: gx.act(modelData.action) }
            }
        }
        GxText { width: parent.width; wrapMode: Text.WordWrap; size: 13; lh: 22; color: Theme.muted; text: sb.m.choice ? sb.m.choice.note : "" }
    }
    Column {                                                  // result view rows
        visible: !!sb.m.rows
        width: parent.width; spacing: 8; topPadding: 4; bottomPadding: 4
        Repeater {
            model: sb.m.rows || []
            Item {
                width: sb.width; height: Math.max(k.height, v.height)
                GxText { id: k; width: 180; wrapMode: Text.WordWrap; size: 14.667; lh: 22; color: Theme.muted; text: modelData.k }
                GxText { id: v; x: 196; width: parent.width - 196; wrapMode: Text.WordWrap; wght: 600; size: 14.667; lh: 22; text: modelData.v }
            }
        }
    }
    GxText {
        visible: !!sb.m.note
        width: parent.width; wrapMode: Text.WordWrap; size: 13; lh: 22; color: Theme.muted; text: sb.m.note || ""
    }
}
