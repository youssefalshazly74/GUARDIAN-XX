import QtQuick
import QtQuick.Shapes
import "."

// Canvas button (.btn .pri / .sec / .btn-sm, Home's large variant). States: rest, hover, pressed, keyboard focus (visible ring),
// disabled, busy (the page's own busy words, disabled). Space and Enter activate it while it has focus (it is "self-activating",
// so the window does not also run the page's primary action). The label always comes from the caller (the port).
Rectangle {
    id: btn
    property string label: ""
    property bool primary: true
    property string sizeKind: "normal"            // "normal" | "sm" | "lg" (Home) | "welcome" (00) | "tall" (44 px, SI-F choices)
    property bool pauseIcon: false
    property bool playIcon: false
    property bool ring: false                      // the ring drawn on a dialog's safe choice in the canvas frames
    property bool busy: false
    property color ringColor: Theme.ink
    property string variant: ""                    // "" | "ghost" (status band: transparent, ink border) | "danger" (secondary, red
                                                   // text) | "dz" (red fill: the dialog's destructive choice)
    property color inkColor: Theme.ink             // the ghost button's ink (the stage's ink)
    readonly property bool selfActivating: true
    property int tabGroup: 1                       // Tab order: 1 page content, 2 footer actions, 3 header links (as the Tk UI)
    // like the Tk UI (design system section 6): focus rings appear once the keyboard has been used for navigation
    readonly property bool keyboardFocus: activeFocus && Theme.keyboardNav
    signal clicked()

    readonly property real fontSize: (sizeKind === "lg" || sizeKind === "welcome") ? 16 : (sizeKind === "sm" ? 13 : 14.667)
    readonly property real padX: sizeKind === "welcome" ? 30 : sizeKind === "lg" ? 26 : (sizeKind === "sm" ? 14 : 18)
    readonly property real iconW: (pauseIcon || playIcon) ? 14 + 8 : 0
    readonly property bool hovered: mouse.containsMouse && enabled && !busy
    readonly property bool down: mouse.pressed && enabled && !busy

    activeFocusOnTab: enabled && !busy
    height: (sizeKind === "lg" || sizeKind === "welcome") ? 48 : (sizeKind === "sm" ? 32 : (sizeKind === "tall" ? 44 : 36))
    // CSS .btn is border-box with a 1 px border: the width is the text + the padding + 2 px of border (min-width 104 except .btn-sm)
    width: Math.max(sizeKind === "sm" ? 0 : 104, padX * 2 + 2 + iconW + text.implicitWidth)
    radius: 4
    readonly property bool filled: primary || variant === "dz"
    color: Theme.highContrast ? Theme.hcButton
         : variant === "ghost" ? (down ? Qt.rgba(0.5, 0.5, 0.5, 0.28) : hovered ? Qt.rgba(0.5, 0.5, 0.5, 0.18) : "transparent")
         : variant === "dz" ? ((!enabled || busy) ? Theme.priDisabled : (down || hovered) ? "#C42B1C" : Theme.errorInk)
         : primary ? ((!enabled || busy) ? Theme.priDisabled : down ? Theme.priPressed : hovered ? Theme.priHover : Theme.pri)
                   : ((!enabled || busy) ? "#FFFFFF" : down ? Theme.secPressed : hovered ? Theme.secHover : "#FFFFFF")
    border.width: Theme.highContrast ? 2 : 1
    border.color: Theme.highContrast ? Theme.hcText
                : variant === "ghost" ? ((!enabled || busy) ? Qt.rgba(inkColor.r, inkColor.g, inkColor.b, 0.5) : inkColor)
                : (filled ? "transparent" : ((!enabled || busy) ? "#E5E5E5" : "#D1D1D1"))

    Accessible.role: Accessible.Button
    Accessible.name: label
    Accessible.focusable: true
    Accessible.onPressAction: if (enabled && !busy) btn.clicked()

    Row {
        anchors.centerIn: parent
        spacing: 8
        Item {                                      // pause icon: two bars
            visible: btn.pauseIcon && !btn.busy
            width: 14; height: 14
            anchors.verticalCenter: parent.verticalCenter
            Rectangle { x: 2.5; y: 1.5; width: 3; height: 11; radius: 1; color: text.color }
            Rectangle { x: 8.5; y: 1.5; width: 3; height: 11; radius: 1; color: text.color }
        }
        Shape {                                     // play icon: a triangle
            visible: btn.playIcon && !btn.busy
            width: 14; height: 14
            anchors.verticalCenter: parent.verticalCenter
            preferredRendererType: Shape.CurveRenderer
            ShapePath { strokeColor: "transparent"; fillColor: text.color; PathSvg { path: "M3.5 1.8v10.4L12 7z" } }
        }
        GxText {
            id: text; size: btn.fontSize; lh: 22; text: btn.label; width: implicitWidth
            color: Theme.highContrast ? Theme.hcText
                 : btn.variant === "ghost" ? ((!btn.enabled || btn.busy) ? Qt.rgba(btn.inkColor.r, btn.inkColor.g, btn.inkColor.b, 0.6) : btn.inkColor)
                 : btn.filled ? "#FFFFFF"
                 : ((!btn.enabled || btn.busy) ? "#A0A0A0" : (btn.variant === "danger" ? Theme.errorInk : Theme.ink))
        }
    }
    Rectangle {                                     // focus ring: 2 px, 2 px outside the border (canvas :focus-visible / .ring)
        visible: btn.ring || btn.keyboardFocus
        x: -4; y: -4; width: parent.width + 8; height: parent.height + 8
        radius: 6; color: "transparent"; border.width: 2; border.color: Theme.highContrast ? Theme.hcHighlight : btn.ringColor
    }
    MouseArea {
        id: mouse
        anchors.fill: parent
        hoverEnabled: true
        cursorShape: (btn.enabled && !btn.busy) ? Qt.PointingHandCursor : Qt.ArrowCursor
        onClicked: if (btn.enabled && !btn.busy) btn.clicked()
    }
    Keys.onSpacePressed: (event) => { if (enabled && !busy) btn.clicked(); event.accepted = true }
    Keys.onReturnPressed: (event) => { if (enabled && !busy) btn.clicked(); event.accepted = true }
    Keys.onEnterPressed: (event) => { if (enabled && !busy) btn.clicked(); event.accepted = true }
}
