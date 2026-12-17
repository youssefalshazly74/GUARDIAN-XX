import QtQuick
import QtQuick.Window
import "."

// Canvas component GXFlow (setup, recovery and re-consent screens 01, 04-22, 53-59): a dark stage (header, optional
// illustration, the heading and its lead), a light sheet (banners and the screen's block), and the pinned footer.
// UI refinement 2026-11-17: one centred content column (Theme.wizardMax, at least Theme.wizardPad from each side) carries the
// header, the heading, the sheet and the footer's buttons, so a large window keeps the page balanced instead of leaving the
// right side empty; at the default 878 px window it is the canvas's 48 px column. The keyboard focus is always scrolled into
// view (the footer never hides the focused control), and when Continue reports problems the first one gets the focus.
// Every text and every option comes from gx.vm; sections a screen does not use are absent from its view model.
FocusScope {
    id: root
    readonly property var vm: gx.vm
    readonly property real padX: Theme.wizardPad
    readonly property real colW: Math.max(0, Math.min(Theme.wizardMax, width - 2 * padX))
    readonly property real colX: Math.round((width - colW) / 2)
    readonly property color paper: "#FAFAFA"

    // ---------------------------------------------------------------- focus: keep it visible, and lead to the first problem
    function fieldOf(item) {                                // the Field (or other block) that owns a focused control
        for (var it = item; it && it !== flick.contentItem; it = it.parent)
            if (it.isField === true) return it
        return item
    }
    function inSheet(item) {
        for (var it = item; it; it = it.parent) if (it === flick.contentItem) return true
        return false
    }
    function ensureVisible(item, lastItem) {                // scrolls item (down to lastItem's bottom, if given) into view
        if (!item || !inSheet(item)) return
        var p = item.mapToItem(flick.contentItem, 0, 0)
        var end = lastItem && lastItem.visible ? lastItem.mapToItem(flick.contentItem, 0, lastItem.height).y : p.y + item.height
        var top = p.y - 16, bottom = end + 16
        var maxY = Math.max(0, flick.contentHeight - flick.height)
        if (top < flick.contentY || bottom - top > flick.height) flick.contentY = Math.max(0, Math.min(maxY, top))
        else if (bottom > flick.contentY + flick.height) flick.contentY = Math.max(0, Math.min(maxY, bottom - flick.height))
    }
    function findField(item, id) {
        if (!item) return null
        if (item.isField === true && item.f && item.f.id === id && item.visible) return item
        var kids = item.children
        for (var i = 0; i < kids.length; i++) { var r = findField(kids[i], id); if (r) return r }
        return null
    }
    function errorIds() {
        var out = [], f = root.vm.form || []
        if (root.vm.agree && root.vm.agree.error) out.push("agree")      // the agreement refused without the tick
        for (var i = 0; i < f.length; i++) if (!f[i].isHead && f[i].error) out.push(f[i].id)
        return out
    }
    function focusFirstProblem() {
        var ids = errorIds()
        if (!ids.length) return
        if (ids[0] === "agree") {                            // the tick box and its message, on screen together
            agree.focusTick()
            ensureVisible(agree.tickItem, agree.errItem)
            return
        }
        var fld = findField(flick.contentItem, ids[0])
        if (!fld) return
        fld.focusControl(Qt.OtherFocusReason)
        ensureVisible(fld)
    }
    property string errSig: ""
    onVmChanged: {
        var sig = errorIds().join("|")
        if (sig !== errSig) {
            errSig = sig
            if (sig) Qt.callLater(focusFirstProblem)          // new or different problems after Continue: lead to the first one
        }
    }
    Timer {                                                  // Continue pressed again with the same problems: lead there again
        id: afterPrimary
        interval: 450; repeat: false
        onTriggered: root.focusFirstProblem()
    }
    Connections {
        target: root.Window.window
        function onActiveFocusItemChanged() {
            var it = root.Window.window ? root.Window.window.activeFocusItem : null
            if (it && root.inSheet(it)) root.ensureVisible(root.fieldOf(it))
        }
    }

    Rectangle { anchors.fill: parent; color: "#FFFFFF" }

    Flickable {
        id: flick
        x: 0; y: 0; width: root.width; height: root.height - footer.height
        contentWidth: width
        contentHeight: stage.height + sheet.height
        clip: true
        boundsBehavior: Flickable.StopAtBounds

        // ------------------------------------------------------------ stage
        Rectangle {
            id: stage
            width: root.width
            readonly property real natural: 18 + stageCol.height + 30
            height: root.vm.stageFill ? Math.max(natural, flick.height - sheet.height) : natural
            color: root.vm.stageBg || "#15191D"

            Column {
                id: stageCol
                x: root.colX; y: 18; width: root.colW
                spacing: 16

                StageHeader { width: parent.width; brand: root.vm.brand || ""; support: root.vm.supportLink || ""; paper: root.paper }

                Rectangle {                                      // 22: the failure, in the stage (role alert, max width 720)
                    visible: !!root.vm.stageBanner
                    width: Math.min(720 + 32, parent.width); height: sbText.height + 24
                    radius: 6; color: "#FDE7E9"
                    Accessible.role: Accessible.AlertMessage
                    Item {
                        x: 16; y: 12; width: 20; height: 22
                        Rectangle { x: 1.5; y: 2.5; width: 17; height: 17; radius: 8.5; color: Theme.errorInk }
                        Rectangle { x: 5.75; y: 10.1; width: 8.5; height: 1.8; radius: 0.9; rotation: 45; color: "#FFFFFF" }
                        Rectangle { x: 5.75; y: 10.1; width: 8.5; height: 1.8; radius: 0.9; rotation: -45; color: "#FFFFFF" }
                    }
                    GxRich { id: sbText; x: 48; y: 12; width: parent.width - 48 - 16; text: root.vm.stageBanner ? root.vm.stageBanner.rich : "" }
                }

                Item {                                           // 01: what is typed, and what is recorded (timing only)
                    visible: !!root.vm.redact
                    width: parent.width; height: 108
                    readonly property var r: root.vm.redact || ({})
                    GxText { x: 0; y: 25; width: 132; size: 12; lh: 22; text: parent.r.typeLabel || ""; color: "#A0A0A0" }
                    GxText { x: 132; y: 18; width: parent.width - 132; size: 28; lh: 36; text: parent.r.typed || ""; color: root.paper; clip: true }
                    GxText { x: 0; y: 73; width: 132; size: 12; lh: 22; text: parent.r.recordedLabel || ""; color: "#A0A0A0" }
                    Item {
                        x: 132; y: 66; width: parent.width - 132; height: 36; clip: true
                        Repeater {
                            model: parent.parent.r.blocks || []
                            Rectangle { x: modelData[0]; y: 6; width: modelData[1]; height: 24; radius: 3; color: "#C8C8C8" }
                        }
                    }
                }

                Row {                                            // the heading, with an optional state icon before it
                    spacing: 18
                    width: parent.width
                    Item {
                        visible: root.vm.icon === "flat"
                        width: 74; height: 72; anchors.bottom: h1.bottom
                        Item {
                            scale: 74 / 66; transformOrigin: Item.TopLeft; width: 66; height: 64
                            Rectangle { x: 2; y: 56; width: 14; height: 8; radius: 3; color: root.paper }
                            Rectangle { x: 26; y: 56; width: 14; height: 8; radius: 3; color: root.paper }
                            Rectangle { x: 50; y: 56; width: 14; height: 8; radius: 3; color: root.paper }
                            Rectangle { x: 0; y: 60; width: 66; height: 4; radius: 2; color: root.paper }
                        }
                    }
                    Item {
                        visible: root.vm.icon === "alert"
                        width: 40; height: 48; anchors.bottom: h1.bottom
                        Item {
                            scale: 40 / 66; transformOrigin: Item.TopLeft; width: 66; height: 64
                            Rectangle { x: 26; y: 0; width: 14; height: 42; radius: 4; color: root.paper }
                            Rectangle { x: 26; y: 50; width: 14; height: 14; radius: 4; color: root.paper }
                        }
                    }
                    BalancedText {
                        id: h1
                        maxWidth: Math.min(760, root.colW - (root.vm.icon ? (root.vm.icon === "flat" ? 74 : 40) + 18 : 0))
                        size: root.vm.h1s || 46; wght: 600; lh: root.vm.h1l || 52; ls: -1
                        text: root.vm.h1 || ""; color: root.paper
                        Accessible.role: Accessible.Heading
                    }
                }

                GxText {                                         // the lead
                    visible: !!root.vm.lead
                    width: Math.min(680, parent.width); size: 17; lh: 26; wrapMode: Text.WordWrap
                    text: root.vm.lead || ""; color: "#C8C8C8"
                }

                Row {                                            // 14-17, 59: the window that opens at sign-in, drawn
                    visible: !!root.vm.window
                    spacing: 20; topPadding: 4
                    Rectangle {
                        width: 170; height: 106; radius: 6; color: "#EBEBEB"; border.width: 1; border.color: "#4A4F55"; clip: true   // 168 x 104 + border
                        Rectangle { x: 1; y: 75; width: 168; height: 30; color: "#FFFFFF"; bottomLeftRadius: 5; bottomRightRadius: 5
                            Rectangle { x: 12; y: 8; width: 64; height: 14; radius: 3; color: Theme.brand } }
                        Row {
                            x: 13; y: 51; spacing: 6
                            Item {
                                width: 20; height: 14
                                Item { scale: 20 / 66; transformOrigin: Item.TopLeft; width: 66; height: 64
                                    Rectangle { x: 2; y: 52; width: 14; height: 12; radius: 3; color: Theme.ink }
                                    Rectangle { x: 26; y: 52; width: 14; height: 12; radius: 3; color: Theme.ink }
                                    Rectangle { x: 50; y: 52; width: 14; height: 12; radius: 3; color: Theme.ink }
                                    Rectangle { x: 0; y: 60; width: 66; height: 4; radius: 2; color: Theme.ink } }
                            }
                            GxText { size: 12; wght: 600; lh: 14; text: root.vm.window ? root.vm.window.word : ""; width: implicitWidth }
                        }
                    }
                    GxText { anchors.verticalCenter: parent.verticalCenter; width: Math.min(360, root.colW - 190); size: 14; lh: 21; wrapMode: Text.WordWrap
                             color: "#C8C8C8"; text: root.vm.window ? root.vm.window.caption : "" }
                }

                Row {                                            // 20: the three states, as cards
                    id: symRow
                    visible: !!root.vm.symbols
                    spacing: 12; topPadding: 6
                    readonly property real cardW: (root.colW - 24) / 3
                    property real cardH: 0                                  // grid rows stretch: every card as tall as the tallest
                    function remeasure() {
                        var h = 0
                        for (var i = 0; i < children.length; i++) if (children[i].naturalH !== undefined) h = Math.max(h, children[i].naturalH)
                        cardH = h
                    }
                    Repeater {
                        model: root.vm.symbols || []
                        Rectangle {
                            id: card
                            readonly property real naturalH: symCol.height + 32
                            readonly property bool dark: modelData.kind !== "idle"
                            readonly property color ink: dark ? "#FFFFFF" : "#1C1C1C"
                            readonly property var bars: modelData.kind === "measuring" ? [[2, 14, 14, 50, 4], [26, 0, 14, 64, 4], [50, 24, 14, 40, 4]]
                                                     : (modelData.kind === "paused" ? [[12, 4, 14, 60, 4], [40, 4, 14, 60, 4]]
                                                     : [[2, 54, 14, 10, 3], [26, 54, 14, 10, 3], [50, 54, 14, 10, 3], [0, 60, 66, 4, 2]])
                            width: symRow.cardW; height: Math.max(symCol.height + 32, symRow.cardH); radius: 6
                            Component.onCompleted: symRow.cardH = Math.max(symRow.cardH, symCol.height + 32)
                            Connections { target: symCol; function onHeightChanged() { symRow.cardH = 0; Qt.callLater(symRow.remeasure) } }
                            color: modelData.kind === "measuring" ? "#0E6B0E" : (modelData.kind === "paused" ? "#8A5100" : "#EBEBEB")
                            Column {
                                id: symCol
                                x: 16; y: 16; width: card.width - 32; spacing: 10
                                Item {
                                    width: 34; height: 32
                                    Item { scale: 34 / 66; transformOrigin: Item.TopLeft; width: 66; height: 64
                                        Repeater {
                                            model: card.bars
                                            Rectangle { x: modelData[0]; y: modelData[1]; width: modelData[2]; height: modelData[3]; radius: modelData[4]; color: card.ink }
                                        }
                                    }
                                }
                                GxText { width: parent.width; size: 22; wght: 600; lh: 26; wrapMode: Text.WordWrap; text: modelData.word; color: card.ink }
                                GxText { width: parent.width; size: 13; lh: 19; wrapMode: Text.WordWrap; text: modelData.body; color: card.ink }
                            }
                        }
                    }
                }
            }
        }

        // ------------------------------------------------------------ sheet
        Item {
            id: sheet
            y: stage.height
            width: root.width
            height: 24 + sheetCol.height + 32

            Column {
                id: sheetCol
                x: root.colX; y: 24; width: root.colW
                spacing: 20

                Column {                                         // the page's banners (the app's own), as wide as the column
                    id: bannerCol
                    visible: (root.vm.banners || []).length > 0
                    width: parent.width; spacing: sheetCol.spacing
                    StableModel { id: bannerModel; source: root.vm.banners || [] }   // keeps a focused banner button while typing
                    Repeater {
                        model: bannerModel.value
                        FlowBanner { m: modelData; maxWidth: root.colW }
                    }
                }

                AgreeBlock {                                     // 04/05, 55/56: the agreement, its version and the tick box
                    id: agree
                    visible: !!root.vm.agree
                    m: root.vm.agree || ({})
                    // The reading box grows with the window so that, wherever it fits, the banner, the whole box, the version
                    // and the tick box are on screen together without scrolling the page (from the window's height, never from
                    // the sheet's, which depends on it).
                    docInnerH: Math.max(200, Math.min(640, flick.height - stage.height - 24 - 32
                                                      - (bannerCol.visible ? bannerCol.height + sheetCol.spacing : 0) - agree.fixedH))
                }

                FormSections {                                   // 06-09: the form, in titled groups
                    visible: !!root.vm.sections
                    width: parent.width
                    sections: root.vm.sections || []
                    note: root.vm.formNote || ""
                    token: root.vm.token
                    busy: !!root.vm.busy
                }

                Column {                                         // a form without groups (none at present; kept for safety)
                    visible: !!root.vm.form && !root.vm.sections
                    width: Math.min(520, parent.width)
                    spacing: 16
                    Repeater {
                        model: root.vm.sections ? [] : (root.vm.form || [])
                        Loader {
                            readonly property real avail: parent.width
                            sourceComponent: modelData.isHead ? headComp : fieldComp
                            property var fm: modelData
                        }
                    }
                }

                SigninBlock {                                    // 14-19, 57/58, 59: the sign-in choice
                    visible: !!root.vm.signin
                    m: root.vm.signin || ({})
                }

                Column {                                         // 54: the Tech Support Team (no role route yet: the marked gap)
                    visible: !!root.vm.contacts
                    width: parent.width; spacing: 8
                    readonly property var c: root.vm.contacts || ({})
                    GxText { width: parent.width; wrapMode: Text.WordWrap; size: 20; lh: 28; wght: 600; text: parent.c.heading || ""
                             Accessible.role: Accessible.Heading }
                    GxText { width: parent.width; wrapMode: Text.WordWrap; size: 14.667; lh: 22; text: parent.c.lead || "" }
                    GapBox { label: parent.c.gap || "" }
                }

                SessionsBlock {                                  // 20: how sessions work
                    visible: !!root.vm.sessions
                    m: root.vm.sessions || ({})
                }

                Row {                                            // 22: the tip
                    visible: !!root.vm.tip
                    width: parent.width; spacing: 12
                    Item {
                        width: 18; height: 22
                        Glyph { anchors.fill: parent; d: "M6 4h6M7 4v6l-3 3h10l-3-3V4M9 13v7"; stroke: Theme.muted; strokeWidth: 1.4 }
                    }
                    GxText { width: parent.width - 30; wrapMode: Text.WordWrap; size: 14.667; lh: 22; color: Theme.muted; text: root.vm.tip || "" }
                }

                ReviewBlock {                                    // 10, 11: the review
                    visible: !!root.vm.review
                    sections: root.vm.review || []
                }

                Item {                                           // 01: who runs the study, how long it is, and the promise
                    id: welcomeBlock
                    visible: !!root.vm.welcome
                    readonly property var w: root.vm.welcome || ({})
                    readonly property bool oneLine: root.colW >= 380 + 40 + 300
                    width: parent.width
                    height: oneLine ? Math.max(c1.height, c2.height) : c1.height + 40 + c2.height
                    Column {
                        id: c1
                        width: welcomeBlock.oneLine ? root.colW - 40 - 300 : root.colW
                        spacing: 10
                        GxText { width: parent.width; size: 16; lh: 24; wrapMode: Text.WordWrap; text: welcomeBlock.w.lead || "" }
                        Flow {
                            width: parent.width
                            GxText { size: 14.667; lh: 22; height: 24; text: (welcomeBlock.w.studyLength || ""); color: Theme.muted; width: implicitWidth }
                            Item { width: 4; height: 24 }
                            GapBox { label: welcomeBlock.w.gap || "" }
                            Item { width: 4; height: 24 }
                            GxText { size: 14.667; lh: 22; height: 24; text: welcomeBlock.w.steps || ""; color: Theme.muted; width: implicitWidth }
                        }
                    }
                    Row {
                        id: c2
                        x: welcomeBlock.oneLine ? c1.width + 40 : 0
                        y: welcomeBlock.oneLine ? 0 : c1.height + 40
                        width: 300; spacing: 10
                        Item {
                            width: 22; height: Math.max(16, promise.height)
                            Item {
                                y: (parent.height - 16) / 2; width: 22; height: 16
                                Rectangle { x: 1; y: 13; width: 4; height: 2.5; radius: 1; color: "#545454" }
                                Rectangle { x: 9; y: 13; width: 4; height: 2.5; radius: 1; color: "#545454" }
                                Rectangle { x: 17; y: 13; width: 4; height: 2.5; radius: 1; color: "#545454" }
                                Rectangle { x: 0; y: 14.6; width: 22; height: 1.4; radius: 0.7; color: "#545454" }
                            }
                        }
                        GxText { id: promise; width: 268; size: 14.667; wght: 600; lh: 22; wrapMode: Text.WordWrap; text: welcomeBlock.w.promise || "" }
                    }
                }
            }
        }
    }

    Component {
        id: headComp
        Item {
            readonly property var hm: parent ? parent.fm : ({})
            width: parent ? parent.avail : 0; height: (hm.pt || 0) + 28
            GxText { y: parent.hm.pt || 0; size: 20; wght: 600; lh: 28; text: parent.hm.label || ""; width: implicitWidth; Accessible.role: Accessible.Heading }
        }
    }
    Component {
        id: fieldComp
        Field { f: parent ? parent.fm : ({}); avail: parent ? parent.avail : 520; token: root.vm.token }
    }

    SetupFooter {
        id: footer
        x: 0; y: root.height - height; width: root.width
        f: root.vm.footer || ({})
        padX: root.padX
        colX: root.colX
        colW: root.colW
        gap: 12
        onActed: (action) => { if (action === "setup:primary") afterPrimary.restart() }
    }
}
