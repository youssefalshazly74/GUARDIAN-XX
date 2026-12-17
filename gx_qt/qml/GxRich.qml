import QtQuick
import "."

// A paragraph with a semibold lead-in (the canvas's <span style="font-weight: 600">): rich text built and escaped in Python
// (gx_qt.vm.rich_bold); QML adds no text of its own.
Text {
    id: rt
    property real size: 14.667
    property real lh: 22
    font: gx.richFont(size)
    // rich text applies a fixed line height in device pixels; a proportional one (the line height over the font's own line
    // spacing) gives the canvas's 22 px lines at every scale
    FontMetrics { id: fm; font: rt.font }
    lineHeight: lh / fm.lineSpacing
    lineHeightMode: Text.ProportionalHeight
    color: Theme.ink
    textFormat: Text.RichText
    wrapMode: Text.WordWrap
    height: Math.max(lh, Math.round(implicitHeight / lh) * lh)        // whole lines of lh, like CSS
    verticalAlignment: Text.AlignVCenter
}
