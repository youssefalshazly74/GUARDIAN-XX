import QtQuick
import "."

// Canvas `.lnk`: a text button, underlined (offset 3 px), 2 px vertical padding. States: hover (no change on the canvas),
// keyboard focus (2 px ring in the text colour, 2 px outside), disabled. Self-activating (Space / Enter).
Item {
    id: link
    property string label: ""
    property real size: 13
    property real lh: 22
    property color color: Theme.ink
    property real underlineY: 22
    readonly property bool selfActivating: true
    property int tabGroup: 1                       // Tab order: 1 page content, 2 footer actions, 3 header links (as the Tk UI)
    signal clicked()

    width: label_.implicitWidth
    height: lh + 4
    activeFocusOnTab: enabled
    opacity: enabled ? 1 : 0.6

    Accessible.role: Accessible.Link
    Accessible.name: label
    Accessible.focusable: true
    Accessible.onPressAction: if (enabled) link.clicked()

    GxText { id: label_; y: 2; size: link.size; lh: link.lh; text: link.label; color: Theme.highContrast ? Theme.hcHighlight : link.color; width: implicitWidth }
    Rectangle { x: 0; y: link.underlineY; width: parent.width; height: 1; color: label_.color }
    Rectangle {
        visible: link.activeFocus && Theme.keyboardNav
        x: -4; y: -2; width: parent.width + 8; height: parent.height + 4
        radius: 2; color: "transparent"; border.width: 2; border.color: label_.color
    }
    MouseArea {
        anchors.fill: parent
        hoverEnabled: true
        cursorShape: link.enabled ? Qt.PointingHandCursor : Qt.ArrowCursor
        onClicked: if (link.enabled) link.clicked()
    }
    Keys.onSpacePressed: (e) => { if (enabled) link.clicked(); e.accepted = true }
    Keys.onReturnPressed: (e) => { if (enabled) link.clicked(); e.accepted = true }
    Keys.onEnterPressed: (e) => { if (enabled) link.clicked(); e.accepted = true }
}
