import QtQuick
import QtQuick.Window
import "."

// Canvas component GXSetup: OB2 (02 "Why you're here"), OB3 (03 "What GuardianX measures"), OB10 (21 "You're all set").
// Tiers on the canvas frame width (client width + 2): c < 760 <= d < 1100 <= w < 1400 <= x. Flex rows that wrap are
// reproduced with the canvas's own flex bases and gaps. Every text comes from gx.vm.
// UI refinement 2026-11-17: the same centred column as every other setup step (Theme.wizardMax): the layout is the one for a
// window of at most wizardMax + 2 x wizardPad (896 px), centred, so the header, the heading and the footer's buttons do not
// jump between steps on a large window. At the default 878 px window nothing changes.
FocusScope {
    id: root
    readonly property var vm: gx.vm
    readonly property real vw: Math.min(width, Theme.wizardMax + 2 * Theme.wizardPad)     // the layout's width (centred)
    readonly property real cw: vw + 2
    readonly property string tier: cw < 760 ? "c" : (cw < 1100 ? "d" : (cw >= 1400 ? "x" : "w"))
    readonly property var tp: ({
        c: { pad: 24, sT: 16, sB: 24, gap: 22, h1: 34, h1l: 40, lead: 15, leadl: 22, shT: 20, shB: 24, foot: 60, big: 44, bigl: 48 },
        d: { pad: 48, sT: 20, sB: 32, gap: 26, h1: 48, h1l: 54, lead: 17, leadl: 26, shT: 28, shB: 32, foot: 64, big: 72, bigl: 76 },
        w: { pad: 64, sT: 24, sB: 40, gap: 32, h1: 56, h1l: 62, lead: 18, leadl: 28, shT: 32, shB: 40, foot: 68, big: 88, bigl: 92 },
        x: { pad: 72, sT: 28, sB: 48, gap: 40, h1: 64, h1l: 70, lead: 19, leadl: 30, shT: 36, shB: 44, foot: 72, big: 104, bigl: 108 }
    })[tier]
    readonly property real colW: vw - 2 * tp.pad
    readonly property real colX: Math.round((width - colW) / 2)
    readonly property color paper: "#FAFAFA"
    readonly property bool isOB2: vm.variant === "OB2"
    readonly property bool isOB3: vm.variant === "OB3"
    readonly property bool isOB10: vm.variant === "OB10"
    readonly property real dpr: Screen.devicePixelRatio
    function snap(v) { return Math.round(v * dpr) / dpr }     // Chromium snaps box edges to device pixels
    // a two-item flex row that wraps: [basisA, basisB, gap, growA, growB] -> {one, a, b}
    function flex2(avail, ba, bb, gap, ga, gb) {
        if (ba + gap + bb <= avail) {
            var extra = avail - ba - gap - bb
            return { one: true, a: ba + extra * ga / (ga + gb), b: bb + extra * gb / (ga + gb) }
        }
        return { one: false, a: avail, b: avail }
    }
    // CSS grid repeat(auto-fit, minmax(min, 1fr)) with a column gap: the column count and width
    function grid(avail, min, gap, count) {
        var n = Math.max(1, Math.floor((avail + gap) / (min + gap)))
        n = Math.min(n, Math.max(1, count))      // auto-fit collapses empty tracks
        return { n: n, w: (avail - gap * (n - 1)) / n }
    }

    Rectangle { anchors.fill: parent; color: "#FFFFFF" }

    Flickable {
        id: flick
        x: 0; y: 0; width: root.width; height: root.height - footer.height
        contentWidth: width; contentHeight: stage.height + sheet.height
        clip: true; boundsBehavior: Flickable.StopAtBounds

        Rectangle {                                                  // ---------------- stage
            id: stage
            width: root.width
            readonly property real natural: root.isOB10 ? tp.sT + 26 + tp.gap + readyCol.height + 28 + tp.sB : tp.sT + stageCol.height + tp.sB
            height: root.isOB10 ? Math.max(natural, flick.height - sheet.height) : natural
            color: "#15191D"
            Rectangle { visible: root.isOB10; x: 0; y: stage.height - 15; width: stage.width; height: 1; color: root.paper; opacity: 0.35 }

            Column {
                id: stageCol
                x: root.colX; y: tp.sT; width: root.colW
                spacing: tp.gap
                StageHeader { width: parent.width; brand: root.vm.brand || ""; support: root.vm.supportLink || ""; paper: root.paper }

                Item {                                               // OB10 (21): the big heading, centred in the stage that fills the window
                    id: ready
                    visible: root.isOB10
                    width: root.colW
                    readonly property real room: stage.height - tp.sT - tp.sB - 26 - tp.gap
                    height: visible ? Math.max(readyCol.height + 28, room) : 0
                    Column {
                        id: readyCol
                        width: parent.width; spacing: 18
                        y: Math.round((parent.height - 28 - height) / 2)
                        Row {
                            spacing: Math.round(tp.big * 0.22)
                            Item {
                                readonly property real ih: Math.round(tp.big * 0.62)
                                width: Math.round(ih * 66 / 64); height: ih; anchors.bottom: bigTitle.bottom
                                Item { scale: parent.height / 64; transformOrigin: Item.TopLeft; width: 66; height: 64
                                    Rectangle { x: 2; y: 56; width: 14; height: 8; radius: 3; color: root.paper }
                                    Rectangle { x: 26; y: 56; width: 14; height: 8; radius: 3; color: root.paper }
                                    Rectangle { x: 50; y: 56; width: 14; height: 8; radius: 3; color: root.paper }
                                    Rectangle { x: 0; y: 60; width: 66; height: 4; radius: 2; color: root.paper } }
                            }
                            GxText { id: bigTitle; size: tp.big; wght: 600; lh: tp.bigl; ls: -2; text: root.vm.title || ""; color: root.paper; width: implicitWidth
                                     Accessible.role: Accessible.Heading }
                        }
                        GxText { width: Math.min(620, parent.width); size: tp.lead; lh: tp.leadl; wrapMode: Text.WordWrap; text: root.vm.lead || ""; color: "#C8C8C8" }
                    }
                }

                Item {                                               // OB2 / OB3: heading + lead, and the figure (wraps under it when narrow)
                    id: intro
                    visible: root.isOB2 || root.isOB3
                    readonly property var fx: root.flex2(root.colW, 420, 340, 56, 1, 1)
                    width: root.colW
                    height: fx.one ? Math.max(head.height, fig.height) : head.height + 28 + fig.height
                    Column {
                        id: head
                        width: intro.fx.a
                        y: intro.fx.one ? intro.height - height : 0         // align-items: flex-end
                        spacing: 14
                        GxText { width: parent.width; size: tp.h1; wght: 600; lh: tp.h1l; ls: -1; wrapMode: Text.WordWrap; text: root.vm.title || ""; color: root.paper
                                 Accessible.role: Accessible.Heading }
                        GxText { width: Math.min(root.isOB2 ? 600 : 560, parent.width); size: tp.lead; lh: tp.leadl; wrapMode: Text.WordWrap; text: root.vm.lead || ""; color: "#C8C8C8" }
                    }
                    Item {
                        id: fig
                        x: intro.fx.one ? intro.fx.a + 56 : 0
                        y: intro.fx.one ? intro.height - height : head.height + 28
                        width: intro.fx.b
                        height: root.isOB2 ? ob2fig.height : ob3fig.height

                        Column {                                     // OB2: two example rhythms and the caption
                            id: ob2fig
                            visible: root.isOB2
                            width: parent.width; spacing: 14
                            Repeater {
                                model: root.isOB2 ? root.vm.examples : []
                                Column {
                                    id: ex
                                    readonly property color barColor: modelData.color
                                    width: ob2fig.width; spacing: 6
                                    GxText { size: 12; lh: 16; text: modelData.label; color: "#A0A0A0"; width: implicitWidth }
                                    Item {
                                        width: parent.width; height: 31
                                        Repeater {
                                            model: modelData.bars
                                            Rectangle { x: Math.round(modelData[0] / 100 * ob2fig.width); y: 30 - modelData[2]; width: modelData[1]; height: modelData[2]; radius: 1.5; color: ex.barColor }
                                        }
                                        Rectangle { x: 0; y: 30; width: parent.width; height: 1; color: "#4A4F55"; antialiasing: false }
                                    }
                                }
                            }
                            GxText { width: parent.width; size: 13; lh: 20; wrapMode: Text.WordWrap; text: root.vm.caption || ""; color: "#C8C8C8" }
                        }

                        Column {                                     // OB3: one example minute, the bracket and its caption
                            id: ob3fig
                            visible: root.isOB3
                            width: parent.width; spacing: 6
                            GxText { size: 12; lh: 16; text: root.vm.exampleLabel || ""; color: "#A0A0A0"; width: implicitWidth }
                            Item {
                                width: parent.width; height: 35
                                Repeater {
                                    model: root.isOB3 ? root.vm.ribbon : []
                                    Rectangle { x: Math.round(modelData[0] / 100 * ob3fig.width); y: 34 - modelData[2]; width: modelData[1]; height: modelData[2]; radius: 1.5; color: root.paper }
                                }
                                Rectangle { x: 0; y: 34; width: parent.width; height: 1; color: "#4A4F55"; antialiasing: false }
                            }
                            Glyph {
                                width: ob3fig.width; height: 9; stroke: "#A0A0A0"; strokeWidth: 1
                                d: "M0.5 0 V5.5 Q0.5 8.5 3.5 8.5 H" + (ob3fig.width - 3.5) + " Q" + (ob3fig.width - 0.5) + " 8.5 " + (ob3fig.width - 0.5) + " 5.5 V0"
                            }
                            Item {
                                width: ob3fig.width; height: Math.max(20, sumLabel.height)
                                GxText { id: minLabel; size: 13; wght: 600; lh: 20; text: root.vm.minuteLabel || ""; color: root.paper; width: implicitWidth }
                                GxText { id: sumLabel; anchors.right: parent.right; width: Math.min(implicitWidth, ob3fig.width - minLabel.width - 16)
                                         size: 13; lh: 20; wrapMode: Text.WordWrap; horizontalAlignment: Text.AlignRight; text: root.vm.summaryLabel || ""; color: "#C8C8C8" }
                            }
                        }
                    }
                }
            }
        }

        Item {                                                       // ---------------- sheet
            id: sheet
            y: stage.height; width: root.width
            height: tp.shT + sheetBody.height + tp.shB

            Item {
                id: sheetBody
                x: root.colX; y: tp.shT; width: root.colW
                height: root.isOB2 ? part.height : (root.isOB3 ? lists.height : tipRow.height)

                Row {                                                // OB10: the tip
                    id: tipRow
                    visible: root.isOB10
                    width: Math.min(760, parent.width); spacing: 12
                    Item {
                        width: 18; height: 22
                        Glyph { anchors.fill: parent; d: "M6 4h6M7 4v6l-3 3h10l-3-3V4M9 13v7"; stroke: Theme.muted; strokeWidth: 1.4 }
                    }
                    GxText { width: parent.width - 30; wrapMode: Text.WordWrap; size: 14.667; lh: 22; color: Theme.muted; text: root.vm.tip || "" }
                }

                Column {                                             // OB2: your part, and the three steps
                    id: part
                    visible: root.isOB2
                    width: Math.min(1100, parent.width); spacing: 20
                    Column {
                        width: parent.width; spacing: 4
                        GxText { size: 24; wght: 600; lh: 32; text: root.vm.partTitle || ""; width: implicitWidth; Accessible.role: Accessible.Heading }
                        GxText { width: parent.width; size: 16; lh: 24; wrapMode: Text.WordWrap; text: root.vm.part || ""; color: Theme.muted }
                    }
                    Grid {
                        readonly property var g: root.grid(part.width, 200, 40, root.isOB2 ? root.vm.steps.length : 1)
                        width: part.width; columns: g.n; columnSpacing: 40; rowSpacing: 20
                        Repeater {
                            model: root.isOB2 ? root.vm.steps : []
                            Column {
                                width: parent.g.w; spacing: 2
                                GxText { width: parent.width; size: 14.667; wght: 600; lh: 22; wrapMode: Text.WordWrap; text: modelData.h }
                                GxText { width: parent.width; size: 14.667; lh: 22; wrapMode: Text.WordWrap; text: modelData.b; color: Theme.muted }
                            }
                        }
                    }
                }

                Item {                                               // OB3: Recorded (2) | Never recorded (1)
                    id: lists
                    visible: root.isOB3
                    readonly property real avail: Math.min(1200, parent.width)
                    readonly property var fx: root.flex2(avail, 300, 220, 48, 2, 1)
                    width: avail
                    height: fx.one ? Math.max(rec.height, nev.height) : rec.height + 28 + nev.height
                    Column {
                        id: rec
                        width: lists.fx.a; spacing: 14
                        GxText { size: 24; wght: 600; lh: 32; text: root.vm.recordedHeading || ""; width: implicitWidth; Accessible.role: Accessible.Heading }
                        Grid {
                            readonly property var g: root.grid(rec.width, 190, 32, root.isOB3 ? root.vm.groups.length : 1)
                            width: rec.width; columns: g.n; columnSpacing: 32; rowSpacing: 18
                            Repeater {
                                model: root.isOB3 ? root.vm.groups : []
                                Column {
                                    width: parent.g.w; spacing: 6
                                    GxText { width: parent.width; size: 17.1604; wght: 600; lh: 22; wrapMode: Text.WordWrap; text: modelData.h }
                                    Column {
                                        width: parent.width; spacing: 4
                                        Repeater {
                                            model: modelData.items
                                            Row {
                                                spacing: 10; width: parent.width
                                                Glyph { width: 12; height: 22; d: "M2 11.5 4.8 14.3 10 8.3"; stroke: "#5D5D5D"; strokeWidth: 1.5 }
                                                GxText { width: parent.width - 22; size: 14.667; lh: 22; wrapMode: Text.WordWrap; text: modelData }
                                            }
                                        }
                                    }
                                }
                            }
                        }
                    }
                    Column {
                        id: nev
                        x: lists.fx.one ? lists.fx.a + 48 : 0
                        y: lists.fx.one ? 0 : rec.height + 28
                        width: lists.fx.b; spacing: 14
                        GxText { size: 24; wght: 600; lh: 32; text: root.vm.neverHeading || ""; width: implicitWidth; Accessible.role: Accessible.Heading }
                        Column {
                            width: parent.width; spacing: 6
                            Repeater {
                                model: root.isOB3 ? root.vm.never : []
                                Row {
                                    spacing: 10; width: parent.width
                                    Item {                  // a ring with a slash (clipped when the page scrolls)
                                        width: 14; height: 22
                                        Rectangle { x: 1.25; y: 5.25; width: 11.5; height: 11.5; radius: 5.75; color: "transparent"; border.width: 1.5; border.color: "#5D5D5D" }
                                        Glyph { anchors.fill: parent; d: "M3 15 11 7"; stroke: "#5D5D5D"; strokeWidth: 1.5 }
                                    }
                                    GxText { width: parent.width - 24; size: 14.667; lh: 22; wrapMode: Text.WordWrap; text: modelData }
                                }
                            }
                        }
                        Column {
                            width: parent.width; spacing: 2; topPadding: 6
                            GxText { width: parent.width; size: 17.1604; wght: 600; lh: 22; wrapMode: Text.WordWrap; text: root.vm.keptHeading || "" }
                            GxText { width: parent.width; size: 14.667; lh: 22; wrapMode: Text.WordWrap; text: root.vm.kept || ""; color: Theme.muted }
                        }
                    }
                }
            }
        }
    }

    SetupFooter {
        id: footer
        x: 0; y: root.height - height; width: root.width
        f: root.vm.footer || ({})
        padX: tp.pad; barH: tp.foot; gap: 16; compact: root.tier === "c"
        colX: root.colX; colW: root.colW
    }
}
