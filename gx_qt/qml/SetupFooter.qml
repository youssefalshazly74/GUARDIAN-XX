import QtQuick
import "."

// The pinned setup footer (GXFlow / GXSetup): 1 px rule, the progress segments (3 px apart), then a bar with the left buttons,
// "Step n of N · stage" over the development-build line, and the right buttons. `f` is the view model's footer map:
//   progress {step,total} | stepText | stageText | devLine | deferredText | left [buttons] | right [buttons]
// A button is {label, enabled, busy, primary, action}. Tiers: compact (< 760) left-aligns the middle text and uses 24 px sides.
// UI refinement 2026-11-17: the buttons line up with the page's content column (colX / colW, the screen's own column); the
// progress segments still span the window. `acted(action)` reports a button press after the action was sent.
FocusScope {
    id: foot
    property var f: ({})
    property real padX: 48
    property real colX: padX
    property real colW: width - 2 * padX
    signal acted(string action)
    property real barH: 64
    property bool compact: false
    property real gap: 12                                   // GXFlow 12 px, GXSetup 16 px between the bar's items
    readonly property bool hasProgress: !!(f.progress && f.progress.total > 0)
    height: 1 + (hasProgress ? 4 : 0) + barH

    StableModel { id: leftModel; source: foot.f.left || [] }      // rebuilt only when the buttons change (keeps their focus)
    StableModel { id: rightModel; source: foot.f.right || [] }
    Rectangle { anchors.fill: parent; color: "#FFFFFF" }
    Rectangle { x: 0; y: 0; width: parent.width; height: 1; color: Theme.rule }
    Item {                                                   // progress: N segments, 3 px apart, edges on whole px (as Chromium lays out grid tracks)
        visible: foot.hasProgress
        x: 0; y: 1; width: foot.width; height: 4
        readonly property int n: foot.hasProgress ? foot.f.progress.total : 0
        readonly property real sw: n > 0 ? (foot.width - 3 * (n - 1)) / n : 0
        Repeater {
            model: parent.n
            Rectangle {
                readonly property real x0: Math.round(index * (parent.sw + 3))
                x: x0; width: Math.round(index * (parent.sw + 3) + parent.sw) - x0; height: 4; antialiasing: false
                color: index < foot.f.progress.step ? Theme.brand : Theme.rule
            }
        }
    }
    Item {
        id: bar
        x: 0; y: 1 + (foot.hasProgress ? 4 : 0); width: foot.width; height: foot.barH
        Row {
            id: left
            x: foot.colX; anchors.verticalCenter: parent.verticalCenter; spacing: foot.gap
            Repeater {
                model: leftModel.value
                Btn {
                    label: modelData.label; primary: !!modelData.primary; enabled: modelData.enabled !== false; busy: !!modelData.busy
                    tabGroup: 2
                    onClicked: { gx.act(modelData.action); foot.acted(modelData.action) }
                }
            }
        }
        Row {
            id: right
            x: foot.colX + foot.colW - width; anchors.verticalCenter: parent.verticalCenter; spacing: foot.gap
            Repeater {
                model: rightModel.value
                Btn {
                    label: modelData.label; primary: !!modelData.primary; enabled: modelData.enabled !== false; busy: !!modelData.busy
                    tabGroup: 2
                    onClicked: { gx.act(modelData.action); foot.acted(modelData.action) }
                }
            }
        }
        Column {
            id: mid
            readonly property real lo: left.width > 0 ? left.x + left.width + foot.gap : foot.colX
            readonly property real hi: right.width > 0 ? right.x - foot.gap : foot.colX + foot.colW
            x: lo
            width: Math.max(0, hi - lo)                          // the canvas's flex: 1 middle column; its text wraps inside it
            y: Math.round((parent.height - height) / 2)
            Row {
                id: stepRow
                visible: !!foot.f.stepText && !foot.f.deferredText
                x: foot.compact ? 0 : Math.round((mid.width - width) / 2)
                GxText { size: 13; wght: 600; lh: 18; text: foot.f.stepText || ""; width: implicitWidth }
                GxText { size: 13; lh: 18; text: foot.f.stageText || ""; color: Theme.muted; width: implicitWidth }
            }
            GxText {
                visible: !!foot.f.deferredText
                width: mid.width; wrapMode: Text.WordWrap
                horizontalAlignment: foot.compact ? Text.AlignLeft : Text.AlignHCenter
                size: 13; wght: 600; lh: 18; text: foot.f.deferredText || ""
            }
            GxText {
                id: dev
                width: mid.width; wrapMode: Text.WordWrap
                horizontalAlignment: foot.compact ? Text.AlignLeft : Text.AlignHCenter
                size: 12; lh: 16; text: foot.f.devLine || ""; color: Theme.faint
            }
        }
    }
}
