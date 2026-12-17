import QtQuick
import QtQuick.Shapes
import "."

// Canvas B1-00: first-launch welcome. Every text comes from gx.vm.
// UI refinement 2026-11-17: Pip, the mark and the speech bubble are ONE group: the bubble sits a fixed gap above Pip, its tail
// points at Pip, and the group is centred vertically beside the welcome text (before, the bubble was pinned to the window's top
// and the mark to its bottom, so the gap between them grew with the window). The text and the art form one composition with a
// maximum width, centred in the window. Size tiers follow the canvas (compact < 760, default, wide >= 1100, on the canvas frame
// width = client width + 2) and step down when the window is too short for the larger tier. The bubble always stays inside the
// window. Pip keeps whole-pixel positions and integer cell sizes (crisp pixel art).
FocusScope {
    id: root
    readonly property var vm: gx.vm
    readonly property real cw: width + 2
    readonly property var tiers: ({
        c: { padT: 24, padX: 24, padB: 48, px: 4, markW: 150, artW: 190, h1: 40, h1lh: 44, bubW: 230, compMax: 100000, colGap: 32,
             gapBrand: 20, gapTitle: 12, gapCta: 24 },
        d: { padT: 40, padX: 48, padB: 56, px: 5, markW: 200, artW: 300, h1: 56, h1lh: 60, bubW: 280, compMax: 1000, colGap: 48,
             gapBrand: 28, gapTitle: 16, gapCta: 32 },
        w: { padT: 48, padX: 72, padB: 64, px: 7, markW: 260, artW: 420, h1: 72, h1lh: 76, bubW: 340, compMax: 1040, colGap: 64,
             gapBrand: 36, gapTitle: 20, gapCta: 40 }
    })
    readonly property string widthTier: cw < 760 ? "c" : (cw >= 1100 ? "w" : "d")
    readonly property string tier: widthTier === "w" ? (fits("w") ? "w" : (fits("d") ? "d" : "c"))
                                 : (widthTier === "d" ? (fits("d") ? "d" : "c") : "c")
    readonly property var tp: tiers[tier]
    readonly property color ink: "#15191D"
    readonly property real bubbleGap: 10                    // between the tail's tip and the top of Pip's sprite
    readonly property real tailH: 15                        // the two tail blocks and their bottom bar

    // the group's height for a tier: bubble (3 px bars) + tail + gap + Pip above the mark + the mark
    function bubbleTextH(t) { return t === "c" ? measureC.height : (t === "d" ? measureD.height : measureW.height) }
    function pipAbove(t) { var p = tiers[t]; return 16 * p.px - p.px - Math.round(p.markW * 0.09) }
    function groupH(t) {
        var p = tiers[t]
        return 3 + 14 + 20 + bubbleTextH(t) + 14 + 3 + tailH + bubbleGap + pipAbove(t) + Math.round(p.markW * 1.16)
    }
    function fits(t) { var p = tiers[t]; return groupH(t) <= height - p.padT - p.padB }

    // the composition: centred, at most compMax wide
    readonly property real compW: Math.min(width - 2 * tp.padX, tp.compMax)
    readonly property real compX: Math.round((width - compW) / 2)
    readonly property real areaH: height - tp.padT - tp.padB
    readonly property real leftW: compW - tp.colGap - tp.artW
    readonly property real artX: compX + compW - tp.artW
    readonly property real gTop: tp.padT + Math.max(0, Math.round((areaH - groupH(tier)) / 2))

    property bool flip: false                       // Pip's two frames alternate every 500 ms (unless reduced motion)

    Rectangle { anchors.fill: parent; color: "#FAFAFA" }

    // hidden measures of the bubble's text at each tier's width (decide which tier fits the window's height)
    GxText { id: measureC; visible: false; width: root.tiers.c.bubW; size: 17; wght: 600; lh: 24; wrapMode: Text.WordWrap; text: root.vm.pipSays || "" }
    GxText { id: measureD; visible: false; width: root.tiers.d.bubW; size: 17; wght: 600; lh: 24; wrapMode: Text.WordWrap; text: root.vm.pipSays || "" }
    GxText { id: measureW; visible: false; width: root.tiers.w.bubW; size: 17; wght: 600; lh: 24; wrapMode: Text.WordWrap; text: root.vm.pipSays || "" }

    // ---------------- left column, vertically centred in the same area as the art group
    Item {
        x: root.compX; y: tp.padT; width: root.leftW; height: root.areaH
        Column {
            id: col
            width: parent.width
            spacing: 0
            y: Math.max(0, Math.round((parent.height - height) / 2))

            Row {                                       // brand
                spacing: 12
                height: 35
                Mark { size: 30; ink: root.ink }
                Item {
                    width: wordmark.implicitWidth + 1 + 16
                    height: 35
                    GxText { id: wordmark; y: 6.5; height: 22; size: 22; wght: 600; lh: 22; ls: -0.3; text: root.vm.wordmark; color: root.ink; width: implicitWidth }
                    Shape {                              // the X of the wordmark: four round strokes in a 50-unit box shown at 16 px
                        x: wordmark.implicitWidth + 1; y: 10.5; width: 50; height: 50
                        scale: 0.32; transformOrigin: Item.TopLeft
                        preferredRendererType: Shape.CurveRenderer
                        ShapePath {
                            strokeColor: root.ink; strokeWidth: 9; fillColor: "transparent"; capStyle: ShapePath.RoundCap
                            PathSvg { path: "M7 7 19 19 M31 31 43 43 M43 7 31 19 M19 31 7 43" }
                        }
                    }
                }
            }
            Item { width: 1; height: tp.gapBrand }
            GxText {
                width: parent.width
                size: tp.h1; wght: 600; lh: tp.h1lh; ls: -2
                wrapMode: Text.WordWrap
                text: root.vm.title
                color: root.ink
                Accessible.role: Accessible.Heading
            }
            Item { width: 1; height: tp.gapTitle }
            GxText {
                width: Math.min(460, parent.width)
                size: 18; lh: 28
                wrapMode: Text.WordWrap
                text: root.vm.lead
                color: "#3A3A3A"
            }
            Item { width: 1; height: tp.gapCta }
            Btn {
                id: start
                sizeKind: "welcome"
                label: root.vm.primary.label
                ringColor: root.ink
                focus: true
                onClicked: gx.act("welcome:start")
            }
        }
    }

    // ---------------- the art group: speech bubble, tail, Pip on the mark
    Item {
        id: markBox
        x: Math.round(root.artX + (tp.artW - tp.markW) / 2)
        y: root.gTop + bubble.height + 6 + root.tailH + root.bubbleGap + root.pipAbove(root.tier)
        width: tp.markW; height: Math.round(tp.markW * 1.16)
        Mark { size: tp.markW; ink: root.ink }
        Item {
            id: pip
            x: Math.round((tp.markW - 16 * tp.px) / 2)
            y: Math.round(tp.markW * 0.09) - 16 * tp.px + tp.px
            width: 16 * tp.px; height: 16 * tp.px
            PipSprite { px: tp.px; cells: root.vm.pipA; visible: !root.flip }
            PipSprite { px: tp.px; cells: root.vm.pipB; visible: root.flip }
        }
    }

    Item {                                                   // speech bubble in pixel-art frame (3 px bars, no corners)
        id: bubble
        readonly property real pipCX: markBox.x + pip.x + pip.width / 2
        readonly property real minX: 3 + 16
        readonly property real maxX: root.width - 3 - 16 - width
        width: tp.bubW + 32
        height: 14 + 20 + bubbleText.height + 14
        x: Math.round(Math.max(minX, Math.min(maxX, pipCX - width / 2)))
        y: root.gTop + 3
        Accessible.role: Accessible.StaticText
        Accessible.name: (root.vm.pipLabel || "") + ": " + (root.vm.pipSays || "")
        Rectangle { anchors.fill: parent; color: "#FFFFFF" }
        Rectangle { x: 0; y: -3; width: parent.width; height: 3; color: root.ink }
        Rectangle { x: 0; y: parent.height; width: parent.width; height: 3; color: root.ink }
        Rectangle { x: -3; y: 0; width: 3; height: parent.height; color: root.ink }
        Rectangle { x: parent.width; y: 0; width: 3; height: parent.height; color: root.ink }
        GxText { x: 16; y: 14; width: tp.bubW; height: 16; size: 12; lh: 16; text: root.vm.pipLabel; color: "#5D5D5D" }
        GxText { id: bubbleText; x: 16; y: 14 + 20; width: tp.bubW; size: 17; wght: 600; lh: 24; wrapMode: Text.WordWrap; text: root.vm.pipSays; color: root.ink }
        // tail: two stacked white blocks with 3 px dark sides, hanging below the frame and pointing at Pip
        readonly property real tailC: Math.round(Math.max(24, Math.min(width - 24, pipCX - x)))
        Item {
            x: bubble.tailC - 6; y: bubble.height + 3; width: 12; height: 6
            Rectangle { anchors.fill: parent; color: "#FFFFFF" }
            Rectangle { x: -3; width: 3; height: parent.height; color: root.ink }
            Rectangle { x: parent.width; width: 3; height: parent.height; color: root.ink }
        }
        Item {
            x: bubble.tailC - 3; y: bubble.height + 9; width: 6; height: 6
            Rectangle { anchors.fill: parent; color: "#FFFFFF" }
            Rectangle { x: -3; width: 3; height: parent.height; color: root.ink }
            Rectangle { x: parent.width; width: 3; height: parent.height; color: root.ink }
            Rectangle { y: parent.height; width: parent.width; height: 3; color: root.ink }
        }
    }

    // ---------------- footer
    Rectangle { x: 0; y: root.height - 37; width: root.width; height: 1; color: root.ink; opacity: 0.25 }
    GxText { x: root.compX; y: root.height - 26; height: 16; size: 12; lh: 16; text: root.vm.devLine; color: "#6B6B6B"; width: implicitWidth }

    Timer {                                                  // stepped (owner decision 2): Pip's two frames, 0.5 s each
        interval: 500; repeat: true; running: !Theme.reducedMotion
        onTriggered: root.flip = !root.flip
    }
}
