pragma Singleton
import QtQuick

// Design tokens (colours, font). Values are design constants taken from the canvas CSS, not participant-visible text.
// highContrast / reducedMotion are set by Main.qml from the view model (Windows settings read in Python).
QtObject {
    readonly property string family: "Segoe UI Variable"
    readonly property real opszScale: 1.0        // optical size = font size x this (px -> opsz axis units)
    readonly property color ink: "#1C1C1C"
    readonly property color inkSoft: "#4A4A4A"
    readonly property color white: "#FFFFFF"
    readonly property color brand: "#005FB8"
    readonly property color pri: "#005FB8"
    readonly property color priHover: "#196EBF"
    readonly property color priPressed: "#2A78C2"
    readonly property color priDisabled: "#C8C8C8"
    readonly property color secHover: "#F0F0F0"
    readonly property color secPressed: "#E6E6E6"
    readonly property color muted: "#5D5D5D"
    readonly property color faint: "#6B6B6B"
    readonly property color rule: "#E5E5E5"
    readonly property color errorInk: "#B3261E"
    readonly property color okInk: "#0E6B0E"

    // ---- setup wizard layout and form tokens (UI refinement 2026-11-17). One column rule for every setup step: the content
    // column is at most wizardMax wide and centred, with at least wizardPad on each side (so at the default 878 px window it is
    // the canvas's 48 px column, and on a larger window it stays centred instead of leaving the right side empty).
    readonly property real wizardMax: 800
    readonly property real wizardPad: 48
    // Home, Settings and About: the same idea with their own, wider column (the canvas's 1040 px page column)
    readonly property real appMax: 1040
    // spacing scale (px)
    readonly property real s1: 4
    readonly property real s2: 8
    readonly property real s3: 12
    readonly property real s4: 16
    readonly property real s5: 20
    readonly property real s6: 24
    readonly property real s8: 32
    readonly property real s10: 40
    // type scale (size / line height, px): caption 12/16, small 13/18, body 14.667/22 (11 pt), lead 16/24, section 18/26
    readonly property real tCaption: 12
    readonly property real tSmall: 13
    readonly property real tBody: 14.667
    readonly property real tSection: 18
    // form controls (Windows text box: 1 px border, darker bottom edge, accent bottom edge while focused)
    readonly property real fieldH: 36
    readonly property real fieldRadius: 4
    readonly property color fieldBg: "#FFFFFF"
    readonly property color fieldBgHover: "#FBFBFB"
    readonly property color fieldBgDisabled: "#F5F5F5"
    readonly property color fieldBorder: "#C8C8C8"
    readonly property color fieldBorderHover: "#A8A8A8"
    readonly property color fieldBorderDisabled: "#E5E5E5"
    readonly property color fieldEdge: "#8A8A8A"           // the bottom edge at rest
    readonly property color fieldTextDisabled: "#A0A0A0"
    readonly property color surface: "#FAFAFA"             // reading surfaces (the agreement) and quiet panels
    readonly property color surfaceBorder: "#D1D1D1"

    // Windows high-contrast mode: the system's own colours replace the design's (set from Python, never guessed)
    property bool highContrast: false
    property color hcWindow: "#000000"
    property color hcText: "#FFFFFF"
    property color hcButton: "#000000"
    property color hcHighlight: "#1AEBFF"
    property bool reducedMotion: false
    property bool keyboardNav: false            // set on the first Tab / arrow key (focus rings from then on)
}
