import QtQuick
import "."

// The agreement's full text in a scrolling box (#FAFAFA, 1 px #D1D1D1, 6 px radius): the app's CONSENT_TEXT parsed by its numbered
// headings (gx_qt/agreement.py) and shown unchanged; bracketed gaps are drawn as gap boxes. Used by the agreement step (04/55) and
// the read-only agreement dialog (41). Keyboard: focusable; arrows and Page Up/Down scroll.
// `reading` (the agreement step, UI refinement 2026-11-17): a reading surface: wider margins, 15/24 px text, the numbered
// headings and the preamble's capitalised title lines in semibold with more space before each section, and bullets with a
// hanging indent. Every line's words are the agreement's own; only their presentation differs. The dialog keeps the compact form.
Rectangle {
    id: docBox
    property var blocks: []
    property string docName: ""
    property bool reading: false
    property real innerH: 230
    property real padX: reading ? 27 : 21          // the text's offset inside the 1 px border (canvas padding - 1)
    property real padY: reading ? 21 : 17
    property real secSpacing: reading ? 22 : 14
    property real lineSpacing: reading ? 6 : 4
    readonly property real textSize: reading ? 15 : 14.667
    readonly property real textLh: reading ? 24 : 22
    readonly property real chromeH: 2 * (padY + 1) + 2   // everything but innerH
    height: innerH + chromeH                         // CSS content-box: height + padding (padY + the 1 px border offset) + border
    radius: 6; color: Theme.surface; border.width: 1; border.color: Theme.surfaceBorder
    activeFocusOnTab: true
    property int tabGroup: 1
    Accessible.role: Accessible.Document
    Accessible.name: docBox.docName || ""
    Keys.onDownPressed: (e) => { doc.flick(0, -900); e.accepted = true }
    Keys.onUpPressed: (e) => { doc.flick(0, 900); e.accepted = true }
    Keys.onPressed: (e) => {
        if (e.key === Qt.Key_PageDown) { doc.contentY = Math.min(doc.contentHeight - doc.height, doc.contentY + doc.height - 22); e.accepted = true }
        else if (e.key === Qt.Key_PageUp) { doc.contentY = Math.max(0, doc.contentY - doc.height + 22); e.accepted = true }
    }
    Rectangle {
        visible: docBox.activeFocus && Theme.keyboardNav
        x: -4; y: -4; width: parent.width + 8; height: parent.height + 8; radius: 8
        color: "transparent"; border.width: 2; border.color: Theme.ink
    }
    StableModel { id: shown; source: docBox.blocks }   // ticking the box updates the view model: the text is not laid out again
    Flickable {
        id: doc
        x: 1; y: 1; width: parent.width - 2; height: parent.height - 2
        contentWidth: width; contentHeight: secs.height + 2 * docBox.padY + 2
        clip: true; boundsBehavior: Flickable.StopAtBounds
        Column {
            id: secs
            x: docBox.padX; y: docBox.padY; width: doc.width - 2 * docBox.padX
            spacing: docBox.secSpacing
            Repeater {
                model: shown.value
                Column {
                    width: secs.width; spacing: docBox.lineSpacing
                    Repeater {
                        model: modelData.items
                        Item {
                            id: lineItem
                            readonly property string raw: modelData.text || ""
                            readonly property bool isGap: modelData.kind === "gap"
                            readonly property bool isBlank: modelData.kind === "blank"
                            readonly property bool isHeading: modelData.kind === "heading"
                            readonly property bool isBullet: docBox.reading && modelData.kind === "bullet"
                            // a capitalised title line of the preamble ("RESEARCH PARTICIPANT AGREEMENT"): a heading in reading mode
                            readonly property bool isTitle: docBox.reading && modelData.kind === "para" && /[A-Z]/.test(raw)
                                                            && raw === raw.toUpperCase() && raw.length < 90
                            readonly property bool strong: isHeading || isTitle
                            readonly property string bulletText: isBullet ? raw.replace(/^\s*•\s?/, "") : ""
                            width: secs.width
                            height: isBlank ? (docBox.reading ? 4 : 8) : (isGap ? gapBox.height : line.height)
                            GxText {                            // the line's own bullet character, hanging in front of its text
                                visible: lineItem.isBullet
                                x: 6; size: docBox.textSize; lh: docBox.textLh; color: "#3A3A3A"; width: implicitWidth
                                text: lineItem.isBullet ? lineItem.raw.trim().charAt(0) : ""
                                Accessible.ignored: true
                            }
                            GxText {
                                id: line
                                visible: !lineItem.isGap && !lineItem.isBlank
                                x: lineItem.isBullet ? 22 : 0
                                width: parent.width - x; wrapMode: Text.WordWrap; size: docBox.textSize; lh: docBox.textLh
                                wght: lineItem.strong ? 600 : 400
                                ls: docBox.reading && lineItem.strong ? 0.2 : 0
                                color: lineItem.strong ? Theme.ink : "#3A3A3A"
                                text: lineItem.isGap || lineItem.isBlank ? "" : (lineItem.isBullet ? lineItem.bulletText : lineItem.raw)
                                Accessible.role: lineItem.strong ? Accessible.Heading : Accessible.StaticText
                                Accessible.name: lineItem.raw
                            }
                            Rectangle {                         // a bracketed gap: the dashed gap box, wrapping long gaps
                                id: gapBox
                                visible: lineItem.isGap
                                width: Math.min(parent.width, gapText.implicitWidth + 18); height: gapText.height + 2
                                radius: 4; color: "transparent"; border.width: 1; border.color: "#8A8A8A"
                                GxText { id: gapText; x: 9; y: 1; width: Math.min(implicitWidth, secs.width - 18); wrapMode: Text.WordWrap
                                         size: 13; lh: 22; color: Theme.faint; text: lineItem.isGap ? modelData.text.trim() : "" }
                            }
                        }
                    }
                }
            }
        }
    }
}
