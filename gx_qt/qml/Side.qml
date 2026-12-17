import QtQuick
import "."

// Canvas GXApp, screens "settings" (31-36) and "about" (37): the status band (navigation, the state word, the session's start time
// and the Home page's own actions as small ghost buttons), then the scrolling page. Tiers on the canvas width (client + 2):
// c < 760 <= d < 1100 <= w < 1400 <= x. Every text and every action comes from gx.vm; the actions call the real page's handlers.
FocusScope {
    id: root
    readonly property var vm: gx.vm
    readonly property var band: vm.band
    readonly property real cw: width + 2
    readonly property string tier: cw < 760 ? "c" : (cw < 1100 ? "d" : (cw >= 1400 ? "x" : "w"))
    readonly property var tp: ({
        c: { pad: 24, padT: 24, padB: 28, h1: 34, h1l: 40, twoCol: false, headW: 0 },
        d: { pad: 48, padT: 32, padB: 36, h1: 44, h1l: 50, twoCol: false, headW: 0 },
        w: { pad: 64, padT: 40, padB: 40, h1: 52, h1l: 58, twoCol: true, headW: 240 },
        x: { pad: 72, padT: 48, padB: 48, h1: 56, h1l: 62, twoCol: true, headW: 260 }
    })[tier]
    // UI refinement 2026-11-17: the band and the page share one centred column on a large window (Theme.appMax), as Home
    readonly property real padL: Math.max(tp.pad, Math.round((width - Theme.appMax) / 2))
    readonly property real sbW: 8                        // the overlay scroll thumb's width (it takes no layout space, like the canvas)

    Rectangle { anchors.fill: parent; color: "#FFFFFF" }

    // ------------------------------------------------------------------------------------------------ the status band
    Rectangle {
        id: bandBox
        width: root.width
        readonly property real innerW: root.width - 2 * root.padL
        readonly property bool oneLine: nav.width + 24 + status.width <= innerW
        height: oneLine ? 52 : 44 + 52
        color: root.band.stage
        Accessible.role: Accessible.StaticText
        Accessible.name: root.band.word + (root.band.sinceShort ? ". " + root.band.sinceShort : "")

        Row {
            id: nav
            x: root.padL; y: bandBox.oneLine ? 4 : 0; height: 44; spacing: 24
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
                    GxText { id: label; x: 2; y: 11; size: 14.667; lh: 22; wght: modelData.current ? 600 : 400; text: modelData.label; color: root.band.ink
                             opacity: modelData.current || tabMouse.containsMouse ? 1 : 0.88; width: implicitWidth }
                    Rectangle { visible: modelData.current; x: 0; y: 35; width: parent.width; height: 3; radius: 2; color: root.band.ink }
                    Rectangle { visible: tab.activeFocus && Theme.keyboardNav; x: -2; y: 2; width: parent.width + 4; height: 40; color: "transparent"; border.width: 2; border.color: root.band.ink; radius: 2 }
                    MouseArea { id: tabMouse; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor; onClicked: gx.act(modelData.action) }
                    Keys.onSpacePressed: (e) => { gx.act(modelData.action); e.accepted = true }
                    Keys.onReturnPressed: (e) => { gx.act(modelData.action); e.accepted = true }
                }
            }
        }
        Row {
            id: status
            x: bandBox.oneLine ? root.width - root.padL - width : root.padL
            y: bandBox.oneLine ? 0 : 44
            height: 52; spacing: 12
            Item {                                              // the state icon (20 x 18, the 66 x 64 drawing scaled to fit)
                width: 20; height: 18; anchors.verticalCenter: parent.verticalCenter
                Item {
                    x: (20 - 66 * 18 / 64) / 2; scale: 18 / 64; transformOrigin: Item.TopLeft; width: 66; height: 64
                    Rectangle { visible: root.band.view === "measuring"; x: 2; y: 14; width: 14; height: 50; radius: 4; color: root.band.ink }
                    Rectangle { visible: root.band.view === "measuring"; x: 26; y: 0; width: 14; height: 64; radius: 4; color: root.band.ink }
                    Rectangle { visible: root.band.view === "measuring"; x: 50; y: 24; width: 14; height: 40; radius: 4; color: root.band.ink }
                    Rectangle { visible: root.band.view === "paused"; x: 12; y: 4; width: 14; height: 60; radius: 4; color: root.band.ink }
                    Rectangle { visible: root.band.view === "paused"; x: 40; y: 4; width: 14; height: 60; radius: 4; color: root.band.ink }
                    Rectangle { visible: root.band.view === "idle"; x: 2; y: 54; width: 14; height: 10; radius: 3; color: root.band.ink }
                    Rectangle { visible: root.band.view === "idle"; x: 26; y: 54; width: 14; height: 10; radius: 3; color: root.band.ink }
                    Rectangle { visible: root.band.view === "idle"; x: 50; y: 54; width: 14; height: 10; radius: 3; color: root.band.ink }
                    Rectangle { visible: root.band.view === "idle"; x: 0; y: 60; width: 66; height: 4; radius: 2; color: root.band.ink }
                    Rectangle { visible: root.band.view === "agreement"; x: 26; y: 0; width: 14; height: 42; radius: 4; color: root.band.ink }
                    Rectangle { visible: root.band.view === "agreement"; x: 26; y: 50; width: 14; height: 14; radius: 4; color: root.band.ink }
                }
            }
            GxText { anchors.verticalCenter: parent.verticalCenter; size: 14.667; lh: 22; wght: 600; text: root.band.word; color: root.band.ink; width: implicitWidth }
            GxText { visible: root.tier !== "c" && !!root.band.sinceShort; anchors.verticalCenter: parent.verticalCenter
                     size: 13; lh: 22; opacity: 0.9; text: root.band.sinceShort; color: root.band.ink; width: implicitWidth }
            Repeater {
                model: root.band.buttons
                Btn {
                    anchors.verticalCenter: parent.verticalCenter
                    sizeKind: "sm"; primary: false; variant: "ghost"; inkColor: root.band.ink; ringColor: root.band.ink
                    label: modelData.label; enabled: modelData.enabled; busy: modelData.busy; tabGroup: 0
                    onClicked: gx.act(modelData.action)
                }
            }
        }
    }

    // ------------------------------------------------------------------------------------------------ the page
    Flickable {
        id: flick
        y: bandBox.height
        width: root.width; height: root.height - bandBox.height
        readonly property bool overflows: page.height + tp.padT + tp.padB > height
        readonly property real viewW: width
        contentWidth: viewW
        contentHeight: page.height + tp.padT + tp.padB
        clip: true
        boundsBehavior: Flickable.StopAtBounds
        readonly property real colW: Math.min(Theme.appMax, viewW - 2 * tp.pad)

        Column {
            id: page
            x: root.padL; y: tp.padT; width: flick.colW
            spacing: 32

            // ---------------------------------------------------------------------------------- Settings
            GxText { visible: root.vm.page === "settings"; size: tp.h1; lh: tp.h1l; wght: 600; ls: -1; text: root.vm.settings ? root.vm.settings.title : ""
                     width: implicitWidth; Accessible.role: Accessible.Heading }
            Section {
                visible: root.vm.page === "settings"
                width: page.width; twoCol: tp.twoCol; headW: tp.headW
                heading: root.vm.settings ? root.vm.settings.signin.heading : ""
                Column {
                    id: signin
                    readonly property var s: root.vm.settings ? root.vm.settings.signin : ({})
                    width: parent.width; spacing: 10
                    Repeater {
                        model: signin.s.banners || []
                        HomeBanner { width: signin.width; m: modelData }
                    }
                    GxText { visible: signin.s.mode === "explicit"; width: Math.min(620, parent.width); wrapMode: Text.WordWrap; size: 14.667; lh: 22; text: signin.s.explicitText || "" }
                    Flow {
                        visible: signin.s.mode === "explicit"
                        width: parent.width; spacing: 10
                        Repeater {
                            model: signin.s.explicit || []
                            Btn { primary: false; label: modelData.label; enabled: modelData.enabled; busy: modelData.busy; onClicked: gx.act(modelData.action) }
                        }
                    }
                    GxText { visible: signin.s.mode === "explicit" && !!signin.s.explicitLine; width: parent.width; wrapMode: Text.WordWrap; size: 12; lh: 16
                             color: Theme.faint; text: signin.s.explicitLine || "" }
                    Item {                                       // the switch row: label + state line, the switch on the right
                        visible: signin.s.mode === "switch"
                        width: parent.width; height: Math.max(swCol.height, toggle.height)
                        Column {
                            id: swCol
                            width: parent.width - toggle.width - 24; spacing: 2
                            GxText { width: parent.width; wrapMode: Text.WordWrap; size: 14.667; lh: 22; wght: 600; text: signin.s.switchLabel || "" }
                            GxText { width: parent.width; wrapMode: Text.WordWrap; size: 14.667; lh: 22; text: signin.s.switchLine || ""
                                     Accessible.role: Accessible.StaticText; Accessible.name: text }
                        }
                        Switch {
                            id: toggle
                            x: parent.width - width
                            checked: !!signin.s.checked; word: signin.s.switchWord || ""; enabled: !!signin.s.switchEnabled
                            accessibleName: signin.s.switchLabel || ""
                            onToggled: gx.act("settings:switch")
                        }
                    }
                    GxText { width: Math.min(620, parent.width); wrapMode: Text.WordWrap; size: 14.667; lh: 22; color: Theme.muted; text: signin.s.support || "" }
                }
            }
            Rectangle { visible: root.vm.page === "settings"; width: parent.width; height: 1; color: Theme.rule }
            Section {
                visible: root.vm.page === "settings"
                width: page.width; twoCol: tp.twoCol; headW: tp.headW
                heading: root.vm.settings ? root.vm.settings.setup.heading : ""
                Column {
                    id: setupCol
                    readonly property var s: root.vm.settings ? root.vm.settings.setup : ({})
                    width: parent.width; spacing: 14
                    Column {
                        width: parent.width
                        GxText { size: 13; lh: 22; color: Theme.muted; text: setupCol.s.setupLabel || ""; width: implicitWidth }
                        GxText { width: parent.width; wrapMode: Text.WordWrap; size: 14.667; lh: 22; text: setupCol.s.setupValue || "" }
                    }
                    Item {
                        width: parent.width; height: Math.max(agCol.height, readIt.height)
                        Column {
                            id: agCol
                            y: parent.height - height; width: parent.width - readIt.width - 16
                            GxText { size: 13; lh: 22; color: Theme.muted; text: setupCol.s.agreementLabel || ""; width: implicitWidth }
                            GxText { width: parent.width; wrapMode: Text.WordWrap; size: 14.667; lh: 22; text: setupCol.s.accepted || "" }
                        }
                        Btn { id: readIt; x: parent.width - width; y: parent.height - height; sizeKind: "sm"; primary: false; label: setupCol.s.readIt || ""
                              onClicked: gx.act("settings:read") }
                    }
                }
            }
            Rectangle { visible: root.vm.page === "settings"; width: parent.width; height: 1; color: Theme.rule }
            Section {
                visible: root.vm.page === "settings"
                width: page.width; twoCol: tp.twoCol; headW: tp.headW
                heading: root.vm.settings ? root.vm.settings.part.heading : ""
                Column {
                    id: partCol
                    readonly property var s: root.vm.settings ? root.vm.settings.part : ({})
                    width: parent.width; spacing: 14
                    GxText { width: Math.min(620, parent.width); wrapMode: Text.WordWrap; size: 14.667; lh: 22; text: partCol.s.text || "" }
                    Btn { primary: false; variant: "danger"; label: partCol.s.withdraw ? partCol.s.withdraw.label : ""
                          enabled: partCol.s.withdraw ? partCol.s.withdraw.enabled : false; busy: partCol.s.withdraw ? partCol.s.withdraw.busy : false
                          onClicked: gx.act("settings:withdraw") }
                    Repeater {
                        model: partCol.s.gaps || []
                        GapBox { label: modelData }
                    }
                }
            }
            Rectangle { visible: root.vm.page === "settings"; width: parent.width; height: 1; color: Theme.rule }
            Section {
                visible: root.vm.page === "settings"
                width: page.width; twoCol: tp.twoCol; headW: tp.headW
                heading: root.vm.settings ? root.vm.settings.support.heading : ""
                Column {
                    id: supCol
                    readonly property var s: root.vm.settings ? root.vm.settings.support : ({})
                    width: parent.width; spacing: 14
                    GxText { width: Math.min(620, parent.width); wrapMode: Text.WordWrap; size: 14.667; lh: 22; text: supCol.s.text || "" }
                    Btn { primary: false; label: supCol.s.button ? supCol.s.button.label : ""
                          enabled: supCol.s.button ? supCol.s.button.enabled : false; busy: supCol.s.button ? supCol.s.button.busy : false
                          onClicked: gx.act("settings:support") }
                }
            }

            // ---------------------------------------------------------------------------------- About the study
            Column {
                visible: root.vm.page === "about"
                width: parent.width; spacing: 12
                GxText { size: tp.h1; lh: tp.h1l; wght: 600; ls: -1; text: root.vm.about ? root.vm.about.title : ""; width: implicitWidth
                         Accessible.role: Accessible.Heading }
                GxText { width: Math.min(680, parent.width); wrapMode: Text.WordWrap; size: 17; lh: 26; color: Theme.muted; text: root.vm.about ? root.vm.about.intro : "" }
            }
            Item {                                               // Recorded (flex 2 1 300) | Never recorded (flex 1 1 220), wrapping
                id: lists
                visible: root.vm.page === "about"
                readonly property var a: root.vm.about || ({})
                readonly property bool oneLine: 300 + 48 + 220 <= width
                readonly property real extra: width - 300 - 48 - 220
                readonly property real recW: oneLine ? 300 + extra * 2 / 3 : width
                readonly property real nevW: oneLine ? 220 + extra / 3 : width
                width: parent.width
                height: oneLine ? Math.max(rec.height, nev.height) : rec.height + 28 + nev.height
                Column {
                    id: rec
                    width: lists.recW; spacing: 14
                    GxText { width: parent.width; wrapMode: Text.WordWrap; size: 22; lh: 30; wght: 600; text: lists.a.recordedHeading || ""
                             Accessible.role: Accessible.Heading }
                    Item {                                       // grid: repeat(auto-fit, minmax(190px, 1fr)), gap 18 32
                        id: groupsGrid
                        readonly property int cols: Math.max(1, Math.floor((width + 32) / (190 + 32)))
                        readonly property real colW: (width - 32 * (cols - 1)) / cols
                        width: parent.width
                        height: groupsCol.height
                        Grid {
                            id: groupsCol
                            columns: groupsGrid.cols; columnSpacing: 32; rowSpacing: 18
                            Repeater {
                                model: lists.a.groups || []
                                Column {
                                    width: groupsGrid.colW; spacing: 6
                                    GxText { width: parent.width; wrapMode: Text.WordWrap; size: 14.667; lh: 22; wght: 600; text: modelData.h }
                                    Column {
                                        width: parent.width; spacing: 4
                                        Repeater {
                                            model: modelData.items
                                            Item {
                                                width: parent.width; height: itemText.height
                                                Glyph { width: 12; height: 22; d: "M2 11.5 4.8 14.3 10 8.3"; stroke: Theme.muted; strokeWidth: 1.5 }
                                                GxText { id: itemText; x: 22; width: parent.width - 22; wrapMode: Text.WordWrap; size: 14.667; lh: 22; text: modelData }
                                            }
                                        }
                                    }
                                }
                            }
                        }
                    }
                }
                Column {
                    id: nev
                    x: lists.oneLine ? lists.recW + 48 : 0; y: lists.oneLine ? 0 : rec.height + 28
                    width: lists.nevW; spacing: 14
                    GxText { width: parent.width; wrapMode: Text.WordWrap; size: 22; lh: 30; wght: 600; text: lists.a.neverHeading || ""
                             Accessible.role: Accessible.Heading }
                    Column {
                        width: parent.width; spacing: 6
                        Repeater {
                            model: lists.a.never || []
                            Item {
                                width: parent.width; height: nevText.height
                                Item {                          // a ring with a slash (an image and a rectangle: clipped when the page scrolls)
                                    width: 14; height: 22
                                    Rectangle { x: 1.25; y: 5.25; width: 11.5; height: 11.5; radius: 5.75; color: "transparent"; border.width: 1.5; border.color: Theme.muted }
                                    Glyph { anchors.fill: parent; d: "M3 15 11 7"; stroke: Theme.muted; strokeWidth: 1.5 }
                                }
                                GxText { id: nevText; x: 24; width: parent.width - 24; wrapMode: Text.WordWrap; size: 14.667; lh: 22; text: modelData }
                            }
                        }
                    }
                }
            }
            Rectangle { visible: root.vm.page === "about"; width: parent.width; height: 1; color: Theme.rule }
            Item {                                               // grid: repeat(auto-fit, minmax(260px, 1fr)), gap 28 48
                id: facts
                visible: root.vm.page === "about"
                readonly property var a: root.vm.about || ({})
                readonly property int cols: Math.max(1, Math.floor((width + 48) / (260 + 48)))
                readonly property real colW: (width - 48 * (cols - 1)) / cols
                width: parent.width
                height: factsGrid.height
                Grid {
                    id: factsGrid
                    columns: facts.cols; columnSpacing: 48; rowSpacing: 28
                    Column {
                        width: facts.colW; spacing: 8
                        GxText { width: parent.width; wrapMode: Text.WordWrap; size: 20; lh: 28; wght: 600; text: facts.a.agreementHeading || ""; Accessible.role: Accessible.Heading }
                        GxText { width: parent.width; wrapMode: Text.WordWrap; size: 14.667; lh: 22; text: facts.a.accepted || "" }
                        Btn { sizeKind: "sm"; primary: false; label: facts.a.read || ""; onClicked: gx.act("about:read") }
                    }
                    Column {
                        width: facts.colW; spacing: 8
                        GxText { width: parent.width; wrapMode: Text.WordWrap; size: 20; lh: 28; wght: 600; text: facts.a.questionsHeading || ""; Accessible.role: Accessible.Heading }
                        GxText { width: parent.width; wrapMode: Text.WordWrap; size: 14.667; lh: 22; text: facts.a.questions || "" }
                        GapBox { label: facts.a.studyGap || "" }
                    }
                    Column {
                        width: facts.colW; spacing: 8
                        GxText { width: parent.width; wrapMode: Text.WordWrap; size: 20; lh: 28; wght: 600; text: facts.a.tsHeading || ""; Accessible.role: Accessible.Heading }
                        GxText { width: parent.width; wrapMode: Text.WordWrap; size: 14.667; lh: 22; text: facts.a.tsLead || "" }
                        GapBox { label: facts.a.tsGap || "" }
                    }
                }
            }

            GxText { topPadding: 8; size: 12; lh: 16; height: 24; verticalAlignment: Text.AlignBottom; text: root.vm.devLine; color: Theme.faint; width: implicitWidth }
        }
    }
    Rectangle {                                                 // the scroll thumb (#8A8A8A, no track), shown only while the page moves
        visible: flick.overflows && flick.moving
        x: root.width - root.sbW + 2; width: root.sbW - 4; radius: (root.sbW - 4) / 2
        y: flick.y + (flick.height * flick.contentY / flick.contentHeight)
        height: Math.max(20, flick.height * flick.height / flick.contentHeight)
        color: "#8A8A8A"
    }

    // A section of Settings: the heading over its content (one column), or beside it (240 / 260 px column) from tier "w" up
    component Section: Item {
        id: sec
        property string heading: ""
        property bool twoCol: false
        property real headW: 0
        default property alias content: holder.data
        height: twoCol ? Math.max(head.height, holder.childrenRect.height) : head.height + 12 + holder.childrenRect.height
        GxText { id: head; width: sec.twoCol ? sec.headW : parent.width; wrapMode: Text.WordWrap; size: 20; lh: 28; wght: 600; text: sec.heading
                 Accessible.role: Accessible.Heading }
        Item {
            id: holder
            x: sec.twoCol ? sec.headW + 40 : 0; y: sec.twoCol ? 0 : head.height + 12
            width: sec.width - x
            height: childrenRect.height
        }
    }
}
