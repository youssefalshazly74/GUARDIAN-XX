import QtQuick
import QtQuick.Shapes
import "."

// Canvas GXApp, screen "home" (23-30, with Pip's card open: 23-pip ... 26-pip). Tiers on the canvas width (client + 2):
// c < 760 <= d < 1100 <= w < 1400 <= x. Owner decision Q7: no live Pip data - the activity ribbon, the minute ticks, the countdown
// and the app category are not drawn. Owner decision 2: nothing moves continuously; one stepped clock (vm.animFps, 0 = still)
// drives the equaliser, Pip's frames and the marks above Pip. Every text and every action comes from gx.vm.
FocusScope {
    id: root
    readonly property var vm: gx.vm
    readonly property real cw: width + 2
    readonly property string tier: cw < 760 ? "c" : (cw < 1100 ? "d" : (cw >= 1400 ? "x" : "w"))
    readonly property var tp: ({
        c: { pad: 24, stageH: 250, base: 52, sub: 15, subL: 22, px: 3, cardW: 280, sheetT: 18, leadGap: 0 },
        d: { pad: 48, stageH: 352, base: 88, sub: 17, subL: 26, px: 4, cardW: 300, sheetT: 24, leadGap: 12 },
        w: { pad: 64, stageH: 400, base: 104, sub: 19, subL: 28, px: 5, cardW: 330, sheetT: 28, leadGap: 20 },
        x: { pad: 72, stageH: 480, base: 124, sub: 20, subL: 30, px: 6, cardW: 360, sheetT: 32, leadGap: 24 }
    })[tier]
    readonly property bool hasBanners: !!(vm.banners && vm.banners.length)
    readonly property real stageH: tp.stageH - (hasBanners ? Math.round(tp.stageH * 0.22) : 0)
    readonly property real iconH: Math.round(tp.base * 0.7)
    readonly property real iconW: Math.round(iconH * 66 / 64)
    readonly property real iconGap: Math.round(tp.base * 0.24)
    // UI refinement 2026-11-17: on a large window the page keeps a centred column (Theme.appMax) instead of spreading the
    // navigation, the state word, Pip and the actions to the far edges; below appMax + 2 x pad nothing changes.
    readonly property real padL: Math.max(tp.pad, Math.round((width - Theme.appMax) / 2))
    readonly property real contentW: width - 2 * padL
    readonly property real fs: Math.min(tp.base, Math.floor((contentW - iconW - iconGap) / (vm.word.length * 0.55)))
    readonly property bool agree: vm.view === "agreement"
    readonly property real px: tp.px
    readonly property real pipW: 16 * px + (agree ? 8 * px : 0)

    // the one stepped clock (owner decision 2)
    readonly property int animFps: (Theme.reducedMotion || !vm.animFps) ? 0 : vm.animFps
    property real clockS: 0
    readonly property bool flipMeasuring: animFps > 0 && Math.floor(clockS / 0.9) % 2 === 1
    readonly property bool blink: animFps > 0 && (clockS % 4.5) >= 4.32
    readonly property int riseStep: animFps > 0 ? Math.floor(clockS / 0.3) % 6 : 0
    Timer {
        interval: root.animFps > 0 ? Math.round(1000 / root.animFps) : 1000
        repeat: true; running: root.animFps > 0
        property real started: Date.now()
        onTriggered: root.clockS = (Date.now() - started) / 1000
    }

    component EqBar: Rectangle {
        property real phaseS: 0
        readonly property real u: root.animFps > 0 ? ((((root.clockS + phaseS) % 1.1) + 1.1) % 1.1) / 1.1 : 0.5
        // @keyframes eq: 0 %, 100 % scaleY(.45), 50 % scaleY(1), ease-in-out; the canvas's still frame (reduced motion) is scale 1
        readonly property real k: u < 0.5 ? u * 2 : (1 - u) * 2
        readonly property real eased: k < 0.5 ? 2 * k * k : 1 - Math.pow(-2 * k + 2, 2) / 2
        transformOrigin: Item.Bottom
        radius: 4
        color: root.vm.ink
        scale: root.animFps > 0 ? 0.45 + 0.55 * eased : 1
    }

    Rectangle { anchors.fill: parent; color: "#FFFFFF" }

    // ------------------------------------------------------------------------------------------------ stage
    Rectangle {
        id: stage
        width: root.width; height: root.stageH
        color: root.vm.stage
        clip: true
        Accessible.role: Accessible.StaticText
        Accessible.name: root.vm.word + ". " + root.vm.since

        Row {                                                   // navigation
            x: root.padL; y: 0; height: 44; spacing: 28
            Repeater {
                model: root.vm.tabs
                Item {
                    id: tab
                    width: label.implicitWidth + 4; height: 44
                    activeFocusOnTab: true
                    property int tabGroup: 0
                    readonly property bool selfActivating: true
                    Accessible.role: Accessible.PageTab
                    Accessible.name: modelData.label
                    Accessible.selected: modelData.current
                    GxText { id: label; x: 2; y: 11; size: 14.667; lh: 22; wght: modelData.current ? 600 : 400; text: modelData.label; color: root.vm.ink
                             opacity: modelData.current || tabMouse.containsMouse ? 1 : 0.88; width: implicitWidth }
                    Rectangle { visible: modelData.current; x: 0; y: 35; width: parent.width; height: 3; radius: 2; color: root.vm.ink }
                    Rectangle { visible: tab.activeFocus && Theme.keyboardNav; x: -2; y: 2; width: parent.width + 4; height: 40; color: "transparent"; border.width: 2; border.color: root.vm.ink; radius: 2 }
                    MouseArea { id: tabMouse; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor; onClicked: gx.act(modelData.action) }
                    Keys.onSpacePressed: (e) => { gx.act(modelData.action); e.accepted = true }
                    Keys.onReturnPressed: (e) => { gx.act(modelData.action); e.accepted = true }
                }
            }
        }
        Item {                                                  // Quit GuardianX (power icon), right end of the navigation
            id: quit
            x: root.width - root.padL - 20; y: 0; width: 20; height: 44
            activeFocusOnTab: true
            property int tabGroup: 0
            readonly property bool selfActivating: true
            opacity: quitMouse.containsMouse ? 1 : 0.88
            Accessible.role: Accessible.Button
            Accessible.name: root.vm.quitName
            Shape {
                x: 2; y: 14; width: 16; height: 16
                preferredRendererType: Shape.CurveRenderer
                ShapePath { strokeColor: root.vm.ink; strokeWidth: 1.4; fillColor: "transparent"; capStyle: ShapePath.RoundCap; PathSvg { path: "M8 1.5v6" } }
                ShapePath { strokeColor: root.vm.ink; strokeWidth: 1.4; fillColor: "transparent"; capStyle: ShapePath.RoundCap; PathSvg { path: "M4.6 3.6a5.5 5.5 0 1 0 6.8 0" } }
            }
            Rectangle { visible: quit.activeFocus && Theme.keyboardNav; x: -2; y: 10; width: 24; height: 24; color: "transparent"; border.width: 2; border.color: root.vm.ink; radius: 2 }
            MouseArea { id: quitMouse; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor; onClicked: gx.act("nav:quit") }
            Keys.onSpacePressed: (e) => { gx.act("nav:quit"); e.accepted = true }
            Keys.onReturnPressed: (e) => { gx.act("nav:quit"); e.accepted = true }
        }

        Item {                                                  // the word with its icon, and the line under it
            x: root.padL; y: 44; width: root.contentW; height: root.stageH - 44 - 44
            Column {
                y: Math.round((parent.height - height) / 2)
                spacing: Math.round(tp.base / 10)
                Row {
                    spacing: root.iconGap
                    Item {
                        width: root.iconW; height: root.iconH
                        anchors.verticalCenter: parent.verticalCenter
                        Item {
                            scale: root.iconW / 66; transformOrigin: Item.TopLeft; width: 66; height: 64
                            EqBar { visible: root.vm.view === "measuring"; x: 2; y: 14; width: 14; height: 50; phaseS: 0 }
                            EqBar { visible: root.vm.view === "measuring"; x: 26; y: 0; width: 14; height: 64; phaseS: 0.35 }
                            EqBar { visible: root.vm.view === "measuring"; x: 50; y: 24; width: 14; height: 40; phaseS: 0.7 }
                            Rectangle { visible: root.vm.view === "paused"; x: 12; y: 4; width: 14; height: 60; radius: 4; color: root.vm.ink }
                            Rectangle { visible: root.vm.view === "paused"; x: 40; y: 4; width: 14; height: 60; radius: 4; color: root.vm.ink }
                            Rectangle { visible: root.vm.view === "idle"; x: 2; y: 56; width: 14; height: 8; radius: 3; color: root.vm.ink }
                            Rectangle { visible: root.vm.view === "idle"; x: 26; y: 56; width: 14; height: 8; radius: 3; color: root.vm.ink }
                            Rectangle { visible: root.vm.view === "idle"; x: 50; y: 56; width: 14; height: 8; radius: 3; color: root.vm.ink }
                            Rectangle { visible: root.vm.view === "idle"; x: 0; y: 60; width: 66; height: 4; radius: 2; color: root.vm.ink }
                            Rectangle { visible: root.agree; x: 26; y: 0; width: 14; height: 42; radius: 4; color: root.vm.ink }
                            Rectangle { visible: root.agree; x: 26; y: 50; width: 14; height: 14; radius: 4; color: root.vm.ink }
                        }
                    }
                    GxText { size: root.fs; wght: 600; lh: Math.round(root.fs * 1.06); ls: -Math.round(root.fs / 40); text: root.vm.word; color: root.vm.ink; width: implicitWidth
                             Accessible.role: Accessible.Heading }
                }
                GxText { x: root.iconW + root.iconGap; size: tp.sub; lh: tp.subL; text: root.vm.since; color: root.vm.ink
                         width: Math.min(implicitWidth, root.contentW - x); wrapMode: Text.WordWrap }
            }
        }

        Item {                                                  // Pip: the button that opens the card
            id: pip
            x: root.width - root.padL - root.pipW; y: root.stageH - 9 - 26 * root.px
            width: root.pipW; height: 26 * root.px
            activeFocusOnTab: true
            property int tabGroup: 1
            readonly property bool selfActivating: true
            Accessible.role: Accessible.Button
            Accessible.name: root.vm.pipName
            Accessible.description: root.vm.pipTip
            Accessible.onPressAction: gx.act("pip:toggle")
            readonly property bool showB: root.vm.pipB.length > 0 && (root.vm.pipKind === "measuring" ? root.flipMeasuring : (root.vm.pipKind === "idle" && root.blink))
            Item {
                x: 0; y: parent.height - 16 * root.px; width: 16 * root.px; height: 16 * root.px
                PipSprite { px: root.px; cells: root.vm.pipA; visible: !pip.showB }
                PipSprite { px: root.px; cells: root.vm.pipB; visible: pip.showB }
            }
            Repeater {                                          // measuring: three marks rising above Pip (stepped)
                model: root.vm.pipKind === "measuring" ? [[5, 4], [8, 6], [11, 4]] : []
                Rectangle { x: modelData[0] * root.px; y: pip.height - 15 * root.px - modelData[1] * root.px - 5 * root.riseStep
                            width: root.px; height: modelData[1] * root.px; color: "#FFFFFF"; opacity: 1 - root.riseStep / 6; antialiasing: false }
            }
            Item {                                              // paused: "z" rising (stepped; 2.6 s, 6 steps)
                visible: root.vm.pipKind === "paused"
                readonly property int step: root.animFps > 0 ? Math.floor(root.clockS / (2.6 / 6)) % 6 : 0
                x: 12 * root.px; y: pip.height - 13 * root.px - 5 * step; width: 4 * root.px; height: 4 * root.px
                opacity: 1 - step / 6
                Repeater {
                    model: root.vm.zedCells || []
                    Rectangle { x: modelData[0] * root.px; y: modelData[1] * root.px; width: root.px; height: root.px; color: modelData[2]; antialiasing: false }
                }
            }
            Item {                                              // agreement: the paper Pip holds (7 x 7 cells)
                visible: root.agree
                // box-shadow cells hang from a 1-cell element placed 3 cells above the bottom: the paper's top is 4 cells up
                x: 13 * root.px; y: pip.height - 4 * root.px; width: 7 * root.px; height: 7 * root.px
                Repeater {
                    model: root.vm.paperCells || []
                    Rectangle { x: modelData[0] * root.px; y: modelData[1] * root.px; width: root.px; height: root.px; color: modelData[2]; antialiasing: false }
                }
            }
            Rectangle { visible: pip.activeFocus && Theme.keyboardNav; x: -4; y: -4; width: parent.width + 8; height: parent.height + 8; color: "transparent"; border.width: 2; border.color: root.vm.ink }
            MouseArea { anchors.fill: parent; cursorShape: Qt.PointingHandCursor; onClicked: gx.act("pip:toggle") }
            Keys.onSpacePressed: (e) => { gx.act("pip:toggle"); e.accepted = true }
            Keys.onReturnPressed: (e) => { gx.act("pip:toggle"); e.accepted = true }
        }
    }

    // ------------------------------------------------------------------------------------------------ the sheet
    Column {
        id: sheet
        x: root.padL; y: root.stageH + tp.sheetT; width: root.contentW
        spacing: 0
        Repeater {
            model: root.vm.banners || []
            Item {
                width: sheet.width; height: hb.height + 14
                HomeBanner { id: hb; width: parent.width; m: modelData }
            }
        }
        Item {                                                  // the actions and the lead (flex, wrapping)
            id: actions
            width: sheet.width
            readonly property real leadAvail: width - btnRow.width - 12 - tp.leadGap
            readonly property bool leadBeside: leadAvail >= 260
            height: leadBeside ? Math.max(btnRow.height, leadBox.height) : btnRow.height + 12 + leadBox.height
            Row {
                id: btnRow
                spacing: 12
                y: actions.leadBeside ? Math.round((actions.height - height) / 2) : 0
                Repeater {
                    model: root.vm.buttons
                    Btn {
                        sizeKind: "lg"; primary: modelData.primary; label: modelData.label; enabled: modelData.enabled; busy: modelData.busy
                        pauseIcon: modelData.icon === "pause"; playIcon: modelData.icon === "play"
                        onClicked: gx.act(modelData.action)
                    }
                }
            }
            Item {
                id: leadBox
                x: actions.leadBeside ? btnRow.width + 12 + tp.leadGap : 0
                y: actions.leadBeside ? Math.round((actions.height - height) / 2) : btnRow.height + 12
                width: actions.leadBeside ? actions.leadAvail : actions.width
                readonly property real spaceW: 4
                property real lastLineW: 0
                readonly property bool linkInline: !!root.vm.recordedLink && lastLineW + spaceW + recLink.width <= width
                height: lead.height + (root.vm.recordedLink && !linkInline ? 22 : 0)
                GxText {
                    id: lead
                    width: parent.width; wrapMode: Text.WordWrap; size: 14.667; lh: 22; color: Theme.muted; text: root.vm.lead
                    onLineLaidOut: (line) => { if (line.isLast) leadBox.lastLineW = line.implicitWidth }
                }
                LinkBtn {
                    id: recLink
                    visible: !!root.vm.recordedLink
                    x: leadBox.linkInline ? leadBox.lastLineW + leadBox.spaceW : 0
                    y: leadBox.linkInline ? lead.height - 22 - 2 : lead.height - 2
                    label: root.vm.recordedLink || ""; size: 14.667; lh: 22; color: Theme.ink
                    onClicked: gx.act("home:recorded")
                }
            }
        }
    }

    Item {                                                      // footer: development build | where it is kept · sign-in · Change
        id: foot
        x: root.padL; width: root.contentW
        readonly property bool oneLine: devText.implicitWidth + 24 + keptRow.width <= width
        height: oneLine ? 43 : 43 + 18
        y: root.height - height
        Rectangle { x: 0; y: 0; width: parent.width; height: 1; color: Theme.rule }
        GxText { id: devText; x: 0; y: 11; size: 12; lh: 16; text: root.vm.devLine; color: Theme.faint; width: implicitWidth }
        Row {
            id: keptRow
            x: foot.oneLine ? foot.width - width : 0; y: foot.oneLine ? 11 : 11 + 18; spacing: 4
            GxText { size: 12; lh: 16; text: root.vm.keptLine; color: Theme.faint; width: implicitWidth }
            LinkBtn { y: -2; size: 12; lh: 16; underlineY: 17; label: root.vm.changeLink; color: Theme.faint; onClicked: gx.act("home:change") }
        }
    }

    // ------------------------------------------------------------------------------------------------ Pip's card
    Item {
        id: card
        visible: root.vm.pipOpen
        readonly property real cardRight: Math.max(16, root.padL - 24)
        readonly property real cardH: cardCol.height + 28
        width: tp.cardW + 32
        height: cardH
        x: root.width - cardRight - width
        // the canvas places the card from a fixed height (330 measuring, 230 otherwise), not from its content
        y: Math.max(36, 32 + root.stageH - 9 - 16 * root.px - 16 - (root.vm.pipKind === "measuring" ? 330 : 230)) - 32
        z: 5
        Rectangle { x: 0; y: 9; width: parent.width; height: parent.height; color: "#000000"; opacity: 0.18 }      // the drop strip (hard offset)
        Rectangle { anchors.fill: parent; color: "#FFFFFF" }
        Rectangle { x: 0; y: -3; width: parent.width; height: 3; color: Theme.ink }
        Rectangle { x: 0; y: parent.height; width: parent.width; height: 3; color: Theme.ink }
        Rectangle { x: -3; y: 0; width: 3; height: parent.height; color: Theme.ink }
        Rectangle { x: parent.width; y: 0; width: 3; height: parent.height; color: Theme.ink }
        Column {
            id: cardCol
            x: 16; y: 14; width: tp.cardW; spacing: 8
            Item {
                width: parent.width; height: 26
                Rectangle {                                     // state pill: word + tiny icon on the stage colour
                    height: 26; width: pillRow.width + 16; color: root.vm.stage
                    Row {
                        id: pillRow; x: 8; anchors.verticalCenter: parent.verticalCenter
                        GxText { size: 12; lh: 22; wght: 600; text: root.vm.pillText; color: root.vm.ink; width: implicitWidth }
                    }
                }
                Item {                                          // close (×)
                    x: parent.width - 20; y: 3; width: 20; height: 20
                    activeFocusOnTab: root.vm.pipOpen
                    property int tabGroup: 1
                    readonly property bool selfActivating: true
                    Accessible.role: Accessible.Button
                    Accessible.name: root.vm.pipClose
                    Shape {
                        x: 5; y: 5; width: 10; height: 10
                        preferredRendererType: Shape.CurveRenderer
                        ShapePath { strokeColor: Theme.ink; strokeWidth: 1.5; fillColor: "transparent"; capStyle: ShapePath.RoundCap; PathSvg { path: "M1 1 9 9 M9 1 1 9" } }
                    }
                    MouseArea { anchors.fill: parent; cursorShape: Qt.PointingHandCursor; onClicked: gx.act("pip:toggle") }
                    Keys.onSpacePressed: (e) => { gx.act("pip:toggle"); e.accepted = true }
                }
            }
            GxText { width: parent.width; size: 18; wght: 600; lh: 24; wrapMode: Text.WordWrap; text: root.vm.card.title }
            GxText { width: parent.width; size: 13.5; lh: 20; wrapMode: Text.WordWrap; text: root.vm.card.body }
            GxText { visible: !!root.vm.card.cant; width: parent.width; size: 12.5; lh: 18; wrapMode: Text.WordWrap; text: root.vm.card.cant; color: Theme.muted }
            Row {
                spacing: 8; topPadding: 6
                Repeater {
                    model: root.vm.card.buttons
                    Btn { sizeKind: "sm"; primary: modelData.primary; label: modelData.label; onClicked: gx.act(modelData.action) }
                }
            }
        }
        Item {                                                  // the tail, pointing at Pip
            x: parent.width - (root.padL - card.cardRight + 8 * root.px - 6) - 12; y: parent.height + 3; width: 12; height: 6
            Rectangle { anchors.fill: parent; color: "#FFFFFF" }
            Rectangle { x: -3; width: 3; height: parent.height; color: Theme.ink }
            Rectangle { x: parent.width; width: 3; height: parent.height; color: Theme.ink }
        }
        Item {
            x: parent.width - (root.padL - card.cardRight + 8 * root.px - 3) - 6; y: parent.height + 9; width: 6; height: 6
            Rectangle { anchors.fill: parent; color: "#FFFFFF" }
            Rectangle { x: -3; width: 3; height: parent.height; color: Theme.ink }
            Rectangle { x: parent.width; width: 3; height: parent.height; color: Theme.ink }
            Rectangle { y: parent.height; width: parent.width; height: 3; color: Theme.ink }
        }
    }
}
