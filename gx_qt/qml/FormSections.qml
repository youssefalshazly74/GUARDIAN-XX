import QtQuick
import "."

// The setup form in titled groups (UI refinement 2026-11-17; screens 06-09). On a wide column (>= 680 px) each group's title sits
// in a left column beside its fields and the groups are divided by a rule; on a narrow one the title sits above its fields. Two
// fields in one row (age and work background) share a line when there is room. A short field (the age) keeps its short width;
// every other field takes the fields column. Tab order is the reading order: groups, rows, fields.
// The Repeaters follow only the form's STRUCTURE (titles, field ids, short widths), which changes only when the page changes;
// each Field reads its current map (value, error, helper) by id. So typing, which updates the view model, never rebuilds a
// field (a rebuilt field lost the keyboard focus and the characters typed after it).
Column {
    id: fs
    property var sections: []                  // [{heading, rows: [[fieldMap, ...], ...]}]
    property string note: ""                   // one line above the groups (e.g. that every field is required)
    property var token: 0
    property bool busy: false
    readonly property bool wide: width >= 680
    readonly property real gutter: 40
    readonly property real headW: wide ? Math.min(220, Math.round(width * 0.28)) : width
    readonly property real fieldsW: wide ? width - headW - gutter : Math.min(width, 560)
    readonly property string layoutSig: JSON.stringify((sections || []).map(function (s) {
        return { heading: s.heading || "", rows: (s.rows || []).map(function (row) {
            return row.map(function (c) { return { id: c.id, maxW: c.maxW || 0 } }) }) } }))
    readonly property var layout: JSON.parse(layoutSig)
    readonly property var byId: {
        var m = {}
        for (var i = 0; i < (sections || []).length; i++)
            for (var j = 0; j < (sections[i].rows || []).length; j++)
                for (var k = 0; k < sections[i].rows[j].length; k++) m[sections[i].rows[j][k].id] = sections[i].rows[j][k]
        return m
    }
    spacing: 0

    Item {
        visible: !!fs.note
        width: parent.width; height: noteText.height + 20
        GxText { id: noteText; width: parent.width; size: Theme.tSmall; lh: 18; color: Theme.muted; text: fs.note; wrapMode: Text.WordWrap }
    }

    Repeater {
        model: fs.layout
        Item {
            id: sec
            readonly property var s: modelData
            readonly property real topGap: index === 0 ? 0 : 56            // 28 px, the rule, 27 px
            width: fs.width
            height: topGap + (fs.wide ? Math.max(head.height, rows.height) : head.height + 14 + rows.height)
            Rectangle { visible: index > 0; x: 0; y: 28; width: parent.width; height: 1; color: Theme.rule }
            GxText {
                id: head
                x: 0; y: sec.topGap; width: fs.headW
                size: Theme.tSection; wght: 600; lh: 26; wrapMode: Text.WordWrap
                text: sec.s.heading || ""
                Accessible.role: Accessible.Heading; Accessible.name: text
            }
            Column {
                id: rows
                x: fs.wide ? fs.headW + fs.gutter : 0
                y: sec.topGap + (fs.wide ? 0 : head.height + 14)
                width: fs.fieldsW
                spacing: 20
                Repeater {
                    model: sec.s.rows || []
                    Flow {
                        id: row
                        readonly property var cells: modelData
                        readonly property bool pair: cells.length === 2 && fs.fieldsW >= 400
                        readonly property real halfW: Math.floor((fs.fieldsW - 16) / 2)       // a pair: two equal halves
                        width: rows.width
                        spacing: pair ? 16 : 20
                        Repeater {
                            model: row.cells
                            Field {
                                f: fs.byId[modelData.id] || ({})
                                token: fs.token
                                busy: fs.busy
                                avail: fs.fieldsW
                                fixedW: row.pair ? (index === 0 ? row.halfW : fs.fieldsW - 16 - row.halfW)
                                                 : ((modelData.maxW && modelData.maxW < 300) ? Math.min(modelData.maxW, fs.fieldsW) : fs.fieldsW)
                            }
                        }
                    }
                }
            }
        }
    }
}
