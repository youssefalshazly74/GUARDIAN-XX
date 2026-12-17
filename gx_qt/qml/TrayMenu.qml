import QtQuick
import "."

// Canvas t47-t50: the tray menu. A band in the state's colour (symbol, word, the session line), then the real tray icon's menu
// items in their order (the default item in bold), with separators. Hover or Up/Down highlights an item; a click, Enter or Space
// chooses it (the tray icon then runs that item's own action); Esc closes the menu. All text comes from the view model.
FocusScope {
    id: root
    property var m: (gx.vm && gx.vm.tray) ? gx.vm.tray : ({})
    property bool popup: false                   // true in the real popup window; false in the preview fixtures
    property int current: m.hover !== undefined ? m.hover : -1
    objectName: "trayMenuRoot"
    width: 292
    implicitHeight: 1 + band.height + 4 + list.height + 4 + 1   // follows the content (the band's line may wrap, as on the canvas)
    focus: true
    Accessible.role: Accessible.PopupMenu
    Accessible.name: m.name || ""

    onMChanged: current = (m.hover !== undefined ? m.hover : -1)

    function choose(i) {
        var it = (m.items || [])[i]
        if (it && !it.sep && it.enabled && popup) gx.trayChoose(it.index)
    }
    function step(d) {
        var items = m.items || []
        if (!items.length) return
        var i = current
        for (var n = 0; n < items.length; n++) {
            i = (i + d + items.length) % items.length
            if (!items[i].sep && items[i].enabled) { current = i; return }
        }
    }
    Keys.onUpPressed: (e) => { Theme.keyboardNav = true; step(-1); e.accepted = true }
    Keys.onDownPressed: (e) => { Theme.keyboardNav = true; step(1); e.accepted = true }
    Keys.onReturnPressed: (e) => { choose(current); e.accepted = true }
    Keys.onEnterPressed: (e) => { choose(current); e.accepted = true }
    Keys.onSpacePressed: (e) => { choose(current); e.accepted = true }
    Keys.onEscapePressed: (e) => { if (popup) gx.trayDismiss(); e.accepted = true }

    Rectangle {
        anchors.fill: parent
        radius: 8
        color: Theme.highContrast ? Theme.hcWindow : "#F9F9F9"
        border.width: 1
        border.color: Theme.highContrast ? Theme.hcText : "#D6D6D6"
    }
    Rectangle {                                  // the state band: 14 px padding, word (20) over the session line (16 per line)
        id: band
        x: 1; y: 1; width: parent.width - 2; height: 14 + 20 + sinceText.height + 14
        topLeftRadius: 7; topRightRadius: 7
        color: root.m.band || "#EBEBEB"
        Item {
            x: 16; y: Math.round((band.height - 24) / 2); width: 26; height: 24
            Item {
                // SVG 26 x 24, viewBox 66 x 64, aspect kept: scale min(26/66, 24/64) = 24/64, centred horizontally
                x: (26 - 66 * 24 / 64) / 2; scale: 24 / 64; transformOrigin: Item.TopLeft; width: 66; height: 64
                readonly property color ink: root.m.bandInk || Theme.ink
                Rectangle { visible: root.m.view === "measuring"; x: 2; y: 14; width: 14; height: 50; radius: 4; color: parent.ink }
                Rectangle { visible: root.m.view === "measuring"; x: 26; y: 0; width: 14; height: 64; radius: 4; color: parent.ink }
                Rectangle { visible: root.m.view === "measuring"; x: 50; y: 24; width: 14; height: 40; radius: 4; color: parent.ink }
                Rectangle { visible: root.m.view === "paused"; x: 12; y: 4; width: 14; height: 60; radius: 4; color: parent.ink }
                Rectangle { visible: root.m.view === "paused"; x: 40; y: 4; width: 14; height: 60; radius: 4; color: parent.ink }
                Rectangle { visible: root.m.view === "idle"; x: 2; y: 52; width: 14; height: 12; radius: 3; color: parent.ink }
                Rectangle { visible: root.m.view === "idle"; x: 26; y: 52; width: 14; height: 12; radius: 3; color: parent.ink }
                Rectangle { visible: root.m.view === "idle"; x: 50; y: 52; width: 14; height: 12; radius: 3; color: parent.ink }
                Rectangle { visible: root.m.view === "idle"; x: 0; y: 60; width: 66; height: 4; radius: 2; color: parent.ink }
                Rectangle { visible: root.m.view === "agreement"; x: 26; y: 0; width: 14; height: 42; radius: 4; color: parent.ink }
                Rectangle { visible: root.m.view === "agreement"; x: 26; y: 50; width: 14; height: 14; radius: 4; color: parent.ink }
            }
        }
        GxText { x: 16 + 26 + 12; y: 13; size: 16; lh: 20; wght: 600; text: root.m.word || ""; color: root.m.bandInk || Theme.ink; width: implicitWidth }
        GxText { id: sinceText; x: 16 + 26 + 12; y: 33; size: 12; lh: 16; opacity: 0.92; text: root.m.since || ""; color: root.m.bandInk || Theme.ink
                 width: parent.width - x - 16 - 4; wrapMode: Text.WordWrap }   // 4 px: Chromium measures this 12 px line wider and wraps it
    }
    Column {
        id: list
        x: 5; y: 1 + band.height + 4; width: parent.width - 10
        Repeater {
            model: root.m.items || []
            Item {
                id: row
                width: parent.width
                height: modelData.sep ? 9 : 34
                Rectangle { visible: modelData.sep; x: 8; y: 4; width: parent.width - 16; height: 1; color: "#E0E0E0" }
                Rectangle {
                    visible: !modelData.sep
                    anchors.fill: parent; radius: 4
                    color: index === root.current && modelData.enabled ? (Theme.highContrast ? Theme.hcHighlight : "#EAEAEA") : "transparent"
                    Accessible.role: Accessible.MenuItem
                    Accessible.name: modelData.label || ""
                    Accessible.onPressAction: root.choose(index)
                    GxText { x: 12; anchors.verticalCenter: parent.verticalCenter; size: 14; lh: 20; wght: modelData.bold ? 600 : 400
                             text: modelData.label || ""; width: implicitWidth
                             color: Theme.highContrast ? Theme.hcText : (modelData.enabled ? Theme.ink : "#A0A0A0") }
                    Rectangle {                  // keyboard focus ring (canvas: 2 px #1C1C1C, 1 px offset)
                        visible: index === root.current && Theme.keyboardNav
                        x: -3; y: -3; width: parent.width + 6; height: parent.height + 6; radius: 6
                        color: "transparent"; border.width: 2; border.color: Theme.highContrast ? Theme.hcHighlight : Theme.ink
                    }
                    MouseArea {
                        anchors.fill: parent; hoverEnabled: true
                        onEntered: if (modelData.enabled) root.current = index
                        onClicked: root.choose(index)
                    }
                }
            }
        }
    }
}
