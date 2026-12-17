import QtQuick
import "."

// Canvas Settings switch (role=switch): the word (On / Off, 14 px, 24 px wide, right-aligned), 10 px gap, a 40 x 20 track with a
// 12 px knob. It draws the app's check box state; a click or Space calls the app's own toggle through the port. While the app is
// applying a change it is disabled (the app disables its control and says "Applying…" in the state line).
Item {
    id: sw
    property bool checked: false
    property string word: ""
    property string accessibleName: ""
    property int tabGroup: 1
    readonly property bool selfActivating: true
    signal toggled()

    width: 24 + 10 + 40
    height: 30
    activeFocusOnTab: enabled
    opacity: enabled ? 1 : 0.5

    Accessible.role: Accessible.CheckBox
    Accessible.name: accessibleName
    Accessible.checkable: true
    Accessible.checked: checked
    Accessible.onToggleAction: if (enabled) sw.toggled()
    Accessible.onPressAction: if (enabled) sw.toggled()

    GxText { x: 0; y: 4; width: 24; size: 14; lh: 22; horizontalAlignment: Text.AlignRight; text: sw.word
             color: Theme.highContrast ? Theme.hcText : Theme.ink }
    Rectangle {
        id: track
        x: 34; y: 5; width: 40; height: 20; radius: 10
        color: Theme.highContrast ? (sw.checked ? Theme.hcHighlight : Theme.hcWindow) : (sw.checked ? Theme.pri : "#FFFFFF")
        border.width: 1
        border.color: Theme.highContrast ? Theme.hcText : (sw.checked ? Theme.pri : Theme.muted)
        Rectangle {
            x: sw.checked ? 24 : 4; y: 4; width: 12; height: 12; radius: 6
            color: Theme.highContrast ? Theme.hcText : (sw.checked ? "#FFFFFF" : Theme.muted)
        }
    }
    Rectangle {                                   // keyboard focus ring (the canvas: 2 px currentColor outline, 2 px offset)
        visible: sw.activeFocus && Theme.keyboardNav
        x: -4; y: -2; width: parent.width + 8; height: parent.height + 4; radius: 4
        color: "transparent"; border.width: 2; border.color: Theme.highContrast ? Theme.hcHighlight : Theme.ink
    }
    MouseArea { anchors.fill: parent; enabled: sw.enabled; cursorShape: Qt.PointingHandCursor; onClicked: sw.toggled() }
    Keys.onSpacePressed: (e) => { if (sw.enabled) sw.toggled(); e.accepted = true }
    Keys.onReturnPressed: (e) => { if (sw.enabled) sw.toggled(); e.accepted = true }
}
