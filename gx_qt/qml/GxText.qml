import QtQuick
import "."

// One text style for the whole app: Segoe UI Variable with the weight and optical-size axes set like Edge does
// (font-optical-sizing: auto sets opsz to the font size in px). Text content always comes from the port.
Text {
    property real size: 14
    property int wght: 400
    property real lh: 0          // fixed line height in px; 0 = the font's own
    property real ls: 0          // letter spacing in px

    font: gx.font(size, wght, ls)                     // whole-pixel size + percentage spacing = Chromium's widths (port.font)
    lineHeight: lh > 0 ? lh : 1.0
    lineHeightMode: lh > 0 ? Text.FixedHeight : Text.ProportionalHeight
    color: Theme.ink
    textFormat: Text.PlainText
    height: lh > 0 ? lh * Math.max(1, lineCount) : implicitHeight   // wrapped text: lines x fixed line height, like CSS
    verticalAlignment: Text.AlignVCenter
    wrapMode: Text.NoWrap
}
