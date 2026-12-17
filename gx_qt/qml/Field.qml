import QtQuick
import "."

// Setup form field (UI refinement 2026-11-17, from the GXFlow field): the label above a Windows-style box (1 px border, darker
// bottom edge; the accent bottom edge while focused; a slightly darker border on hover; grey while the page is busy), then the
// helper or the error (the app's own message, with the error icon), and for the password the live checklist (the app's
// V.password_checks, called through the port on every change; owner decision Q16). Kinds: text, password (with Show/Hide),
// select (the app's options). What the participant types goes to the app's field on the Tk thread (gx.setField); the box takes
// the view model's value only when a new page object is shown (token), so typing is never overwritten. Errors appear only when
// the app reports them (on Continue), exactly as before.
Column {
    id: fld
    property var f: ({})
    property var token: 0
    property bool revealed: false
    property var checks: [false, false, false]
    property int tabGroup: 1
    property real avail: 520
    property real fixedW: 0                          // set by a form row that places two fields side by side
    property bool busy: false
    readonly property bool isField: true
    readonly property bool isPw: f.kind === "password"
    readonly property bool isSelect: f.kind === "select"
    readonly property bool hasErr: !!f.error
    readonly property bool focused: input.activeFocus || selectArea.activeFocus
    objectName: "field-" + (f.id || "")
    width: fixedW > 0 ? fixedW : Math.min(f.maxW || 520, avail)
    spacing: 6

    function load() {
        if (fld.isSelect) return
        input.text = fld.f.value || ""
        if (fld.isPw && fld.f.rules) fld.checks = gx.passwordChecks(input.text)
    }
    function focusControl(reason) {
        if (fld.isSelect) selectArea.forceActiveFocus(reason)
        else input.forceActiveFocus(reason)
    }
    onTokenChanged: load()
    Component.onCompleted: load()

    GxText { width: parent.width; wght: 600; size: Theme.tBody; lh: 22; text: fld.f.label || ""; wrapMode: Text.WordWrap }

    Rectangle {
        id: box
        width: parent.width; height: Theme.fieldH; radius: Theme.fieldRadius
        color: fld.busy ? Theme.fieldBgDisabled : (hover.containsMouse && !fld.focused ? Theme.fieldBgHover : Theme.fieldBg)
        border.width: 1
        border.color: fld.hasErr ? Theme.errorInk
                    : fld.busy ? Theme.fieldBorderDisabled
                    : (hover.containsMouse || fld.focused) ? Theme.fieldBorderHover : Theme.fieldBorder
        Rectangle {                                       // the bottom edge: 1 px at rest, 2 px accent while focused, 2 px red on error
            readonly property bool strong: fld.focused || fld.hasErr
            x: 0; y: parent.height - height; width: parent.width; height: strong ? 2 : 1
            bottomLeftRadius: Theme.fieldRadius; bottomRightRadius: Theme.fieldRadius
            visible: !fld.busy
            color: fld.hasErr ? Theme.errorInk : (fld.focused ? Theme.brand : Theme.fieldEdge)
        }
        TextInput {
            id: input
            visible: !fld.isSelect
            x: 11; width: parent.width - 22 - (fld.isPw ? showLink.width + 8 : 0)
            anchors.verticalCenter: parent.verticalCenter
            font: gx.font(Theme.tBody, 400, 0)
            color: fld.busy ? Theme.fieldTextDisabled : Theme.ink
            selectionColor: Theme.brand; selectedTextColor: "#FFFFFF"
            clip: true
            readOnly: fld.busy
            echoMode: fld.isPw && !fld.revealed ? TextInput.Password : TextInput.Normal
            passwordCharacter: "•"
            activeFocusOnTab: !fld.isSelect
            property int tabGroup: fld.tabGroup
            Accessible.role: Accessible.EditableText
            Accessible.name: fld.f.label || ""
            Accessible.passwordEdit: fld.isPw && !fld.revealed
            Accessible.description: fld.f.error || fld.f.helper || ""
            onTextEdited: {
                gx.setField(fld.f.id, text)
                if (fld.isPw && fld.f.rules) fld.checks = gx.passwordChecks(text)
            }
        }
        MouseArea {                                        // hover only (presses go through to the box's control)
            id: hover
            anchors.fill: parent
            hoverEnabled: true
            acceptedButtons: Qt.NoButton
            cursorShape: fld.isSelect ? Qt.PointingHandCursor : Qt.IBeamCursor
        }
        LinkBtn {                                          // the eye toggle: "Show" / "Hide"; UI only (masking), never submits
            id: showLink
            visible: fld.isPw
            x: parent.width - width - 11; anchors.verticalCenter: parent.verticalCenter
            label: fld.revealed ? (fld.f.hideLabel || "") : (fld.f.showLabel || "")
            size: Theme.tSmall; lh: 22; color: Theme.muted
            Accessible.name: fld.revealed ? (fld.f.hideName || "") : (fld.f.showName || "")
            onClicked: fld.revealed = !fld.revealed
        }
        Item {                                             // select: the chosen option (or the placeholder) and the chevron
            id: selectArea
            visible: fld.isSelect
            anchors.fill: parent
            activeFocusOnTab: fld.isSelect
            property int tabGroup: fld.tabGroup
            readonly property var opts: fld.f.options || []
            readonly property int current: { for (var i = 0; i < opts.length; i++) if (opts[i].id === fld.f.value) return i; return -1 }
            Accessible.role: Accessible.ComboBox
            Accessible.name: fld.f.label || ""
            Accessible.description: current >= 0 ? opts[current].label : (fld.f.placeholder || "")
            GxText { x: 11; anchors.verticalCenter: parent.verticalCenter; width: parent.width - 40; elide: Text.ElideRight; size: Theme.tBody; lh: 22
                     color: selectArea.current >= 0 ? Theme.ink : Theme.muted
                     text: selectArea.current >= 0 ? selectArea.opts[selectArea.current].label : (fld.f.placeholder || "") }
            Glyph {
                x: parent.width - 11 - 12; y: 12; width: 12; height: 12
                d: list.visible ? "M2 7.5 6 3.5 10 7.5" : "M2 4.5 6 8.5 10 4.5"; stroke: Theme.muted; strokeWidth: 1.4
            }
            function choose(i) { if (i >= 0 && i < opts.length) { gx.setField(fld.f.id, opts[i].id); list.visible = false } }
            MouseArea { anchors.fill: parent; cursorShape: Qt.PointingHandCursor; onClicked: { selectArea.forceActiveFocus(Qt.MouseFocusReason); list.visible = !list.visible } }
            Keys.onPressed: (e) => {
                if (e.key === Qt.Key_Down || e.key === Qt.Key_Up) {
                    var n = selectArea.current + (e.key === Qt.Key_Down ? 1 : -1)
                    if (n >= 0 && n < selectArea.opts.length) gx.setField(fld.f.id, selectArea.opts[n].id)
                    e.accepted = true
                } else if ((e.key === Qt.Key_F4) || (e.key === Qt.Key_Down && (e.modifiers & Qt.AltModifier))) {
                    list.visible = !list.visible; e.accepted = true
                } else if (e.text && /[a-z]/i.test(e.text)) {           // a letter jumps to the next option starting with it
                    var ch = e.text.toLowerCase(), o = selectArea.opts
                    for (var s = 1; s <= o.length; s++) {
                        var j = (selectArea.current + s) % o.length
                        if (o[j].label.toLowerCase().indexOf(ch) === 0) { gx.setField(fld.f.id, o[j].id); break }
                    }
                    e.accepted = true
                } else if (e.key === Qt.Key_Escape && list.visible) { list.visible = false; e.accepted = true }
            }
        }
        Rectangle {                                        // the select's keyboard focus ring (a text box shows its accent edge instead)
            visible: fld.isSelect && fld.focused && Theme.keyboardNav
            x: -4; y: -4; width: parent.width + 8; height: parent.height + 8; radius: Theme.fieldRadius + 2
            color: "transparent"; border.width: 2; border.color: Theme.highContrast ? Theme.hcHighlight : Theme.ink
        }
    }
    Rectangle {                                            // the select's option list (inline, under the box)
        id: list
        visible: false
        z: 10
        width: parent.width; height: Math.min(300, optCol.height + 8)
        color: "#FFFFFF"; border.width: 1; border.color: Theme.fieldBorder; radius: Theme.fieldRadius
        Flickable {
            x: 1; y: 4; width: parent.width - 2; height: parent.height - 8
            contentHeight: optCol.height; clip: true
            Column {
                id: optCol
                width: parent.width
                Repeater {
                    model: fld.isSelect ? selectArea.opts : []
                    Rectangle {
                        width: optCol.width; height: 32
                        color: index === selectArea.current ? "#F0F0F0" : (ma.containsMouse ? "#F5F5F5" : "#FFFFFF")
                        Rectangle { visible: index === selectArea.current; x: 0; y: 8; width: 3; height: 16; radius: 1.5; color: Theme.brand }
                        GxText { x: 11; anchors.verticalCenter: parent.verticalCenter; size: Theme.tBody; lh: 22; text: modelData.label }
                        MouseArea { id: ma; anchors.fill: parent; hoverEnabled: true; onClicked: selectArea.choose(index) }
                    }
                }
            }
        }
    }
    GxText { visible: !!fld.f.helper && !fld.hasErr; width: parent.width; wrapMode: Text.WordWrap; size: Theme.tSmall; lh: 18; color: Theme.muted; text: fld.f.helper || "" }
    Row {                                                  // the error: the app's own message, next to the error icon
        visible: fld.hasErr
        width: parent.width; spacing: 6
        Item {
            width: 14; height: 18
            Rectangle { x: 1; y: 3; width: 12; height: 12; radius: 6; color: Theme.errorInk }
            Rectangle { x: 4; y: 8.35; width: 6; height: 1.3; rotation: 45; color: "#FFFFFF"; antialiasing: true }
            Rectangle { x: 4; y: 8.35; width: 6; height: 1.3; rotation: -45; color: "#FFFFFF"; antialiasing: true }
        }
        GxText { width: parent.width - 20; wrapMode: Text.WordWrap; size: Theme.tSmall; lh: 18; color: Theme.errorInk; text: fld.f.error || ""
                 Accessible.role: Accessible.AlertMessage; Accessible.name: text }
    }
    Column {                                               // the password's live checklist: the app's three rules, each met or not
        visible: fld.isPw && !!fld.f.rules
        width: parent.width; spacing: 4; topPadding: 2
        Repeater {
            model: fld.f.rules || []
            Row {
                spacing: 8
                readonly property bool ok: !!fld.checks[index]
                Accessible.role: Accessible.StaticText
                Accessible.name: modelData
                Item {
                    width: 14; height: 18
                    Rectangle { x: 0; y: 2; width: 14; height: 14; radius: 7; color: parent.parent.ok ? Theme.okInk : "transparent"
                                border.width: parent.parent.ok ? 0 : 1.5; border.color: Theme.fieldEdge }
                    Glyph { visible: parent.parent.ok; x: 0; y: 2; width: 14; height: 14; viewW: 14; viewH: 14
                            d: "M4 7.4 6.1 9.5 10.2 5.2"; stroke: "#FFFFFF"; strokeWidth: 1.6 }
                }
                GxText { size: Theme.tSmall; lh: 18; color: parent.ok ? Theme.okInk : Theme.muted; text: modelData; width: implicitWidth }
            }
        }
    }
}
