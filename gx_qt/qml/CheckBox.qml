import QtQuick
import "."

// The canvas's `input.ck` (a 20 x 20 Chromium checkbox, accent #005FB8). Unchecked: white, grey border, 2 px radius; checked:
// accent fill and a white tick. Space toggles it; it is self-activating (Enter does not reach the page). Accessible as a check box.
Item {
    id: ck
    property bool checked: false
    property string accessibleName: ""
    property int tabGroup: 1
    readonly property bool selfActivating: true
    signal toggled()
    width: 20; height: 20
    activeFocusOnTab: enabled
    Accessible.role: Accessible.CheckBox
    Accessible.name: accessibleName
    Accessible.checkable: true
    Accessible.checked: checked
    Accessible.onToggleAction: ck.toggled()
    Accessible.onPressAction: ck.toggled()

    Rectangle {
        anchors.fill: parent; radius: 2
        color: Theme.highContrast ? Theme.hcWindow : (ck.checked ? Theme.brand : "#FFFFFF")
        border.width: ck.checked && !Theme.highContrast ? 0 : 1
        border.color: Theme.highContrast ? Theme.hcText : "#767676"
    }
    Glyph {                                         // the tick (an image, so it is clipped when the page scrolls)
        visible: ck.checked
        anchors.fill: parent; viewW: 20; viewH: 20
        d: "M5 10.5 8.5 14 15 6.5"; stroke: Theme.highContrast ? Theme.hcText : "#FFFFFF"; strokeWidth: 2
    }
    Rectangle {
        visible: ck.activeFocus && Theme.keyboardNav
        x: -4; y: -4; width: parent.width + 8; height: parent.height + 8; radius: 4
        color: "transparent"; border.width: 2; border.color: Theme.highContrast ? Theme.hcHighlight : Theme.ink
    }
    Keys.onSpacePressed: (e) => { ck.toggled(); e.accepted = true }
}
