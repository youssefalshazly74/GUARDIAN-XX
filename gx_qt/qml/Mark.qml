import QtQuick
import "Art.js" as Art

// The GuardianX rhythm mark: a shield made of rounded bars (artwork from the canvas; the bars are geometry, not text).
Item {
    id: mark
    property real size: 100          // width in px; height = round(width * 1.16)
    property bool small: false       // the 14-bar variant used at tiny sizes
    property color ink: "#15191D"
    property color accent: "#1FA34A"
    width: size
    height: Math.round(size * 1.16)

    Repeater {
        model: mark.small ? Art.SMALL : Art.FULL
        Rectangle {
            readonly property real k: mark.size / 100
            // Chromium places these absolutely positioned bars on whole CSS pixels (left/right and top/bottom edges rounded)
            readonly property real x0: Math.round(modelData[0] * k)
            readonly property real y0: Math.round(modelData[1] * k)
            x: x0
            y: y0
            width: Math.round(modelData[0] * k + modelData[2] * k) - x0
            height: Math.round(modelData[1] * k + modelData[3] * k) - y0
            radius: (mark.small ? 2.5 : 2) * k
            color: modelData[4] ? mark.accent : mark.ink
        }
    }
}
