import QtQuick
import "."

// Canvas `.gapbox`: a marked gap in the text ([ not yet provided ]): 1 px dashed #8A8A8A border, 0 8 px padding, 13 px text in
// #6B6B6B on a 22 px line. The dashes (3 px on, 3 px off) are small rectangles, not a Shape: a Shape is not clipped by the
// software renderer, so a gap box scrolled under the Settings band or the setup footer used to show through it.
Item {
    id: g
    property string label: ""
    property color dash: "#8A8A8A"
    width: t.implicitWidth + 18
    height: 24
    readonly property int nx: Math.max(0, Math.floor((width - 8) / 6) + 1)       // dashes along the top and the bottom
    readonly property int ny: Math.max(0, Math.floor((height - 8) / 6) + 1)      // dashes down each side
    Repeater { model: g.nx; Rectangle { x: 4 + index * 6; y: 0; width: Math.min(3, g.width - 4 - x); height: 1; color: g.dash; antialiasing: false } }
    Repeater { model: g.nx; Rectangle { x: 4 + index * 6; y: g.height - 1; width: Math.min(3, g.width - 4 - x); height: 1; color: g.dash; antialiasing: false } }
    Repeater { model: g.ny; Rectangle { x: 0; y: 4 + index * 6; width: 1; height: Math.min(3, g.height - 4 - y); color: g.dash; antialiasing: false } }
    Repeater { model: g.ny; Rectangle { x: g.width - 1; y: 4 + index * 6; width: 1; height: Math.min(3, g.height - 4 - y); color: g.dash; antialiasing: false } }
    GxText { id: t; x: 9; y: 1; size: 13; lh: 22; text: g.label; color: Theme.faint; width: implicitWidth }
}
