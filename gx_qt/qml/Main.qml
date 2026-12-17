import QtQuick
import QtQuick.Window
import "."

// The window. Everything it shows comes from the port (`gx`): the screen file, every text, the title and its colours.
// Window rules (the old Tk shell's, shell.py:551-577): the X asks the app (it never just closes); Esc goes to the open dialog's
// safe choice, otherwise to the app; Enter that no focused control took goes to the app.
Window {
    id: win
    visible: false
    color: "#FFFFFF"
    title: gx.vm.windowTitle || ""
    flags: Qt.Window

    Component.onCompleted: {
        var d = gx.windowDefaults
        width = d.width; height = d.height
        minimumWidth = d.minWidth; minimumHeight = d.minHeight
    }

    Binding { target: Theme; property: "highContrast"; value: gx.vm.highContrast === true }
    Binding { target: Theme; property: "reducedMotion"; value: gx.vm.reducedMotion === true }

    onClosing: (close) => { close.accepted = false; gx.act("window:close") }

    // Dialogs are modal; when one closes, the keyboard focus goes back to the control that had it before (the opener).
    property Item lastFocus: null
    onActiveFocusItemChanged: if (!gx.vm.dialog && activeFocusItem && activeFocusItem !== content) lastFocus = activeFocusItem

    Item {
        id: content
        anchors.fill: parent
        focus: true
        Keys.onPressed: (event) => {
            if (event.key === Qt.Key_Tab || event.key === Qt.Key_Backtab || event.key === Qt.Key_Up || event.key === Qt.Key_Down
                    || event.key === Qt.Key_Left || event.key === Qt.Key_Right)
                Theme.keyboardNav = true
        }
        // Tab order = the Tk UI's (setup_pages.build_host): the page's content, then Back / the primary action, then the
        // header links. Each control says its group (tabGroup); within a group the order is the reading order of the tree.
        function focusables(item, out) {
            if (!item || !item.visible || !item.enabled) return out
            if (item.activeFocusOnTab && item.tabGroup !== undefined) out.push(item)
            var kids = item.children
            for (var i = 0; i < kids.length; i++) focusables(kids[i], out)
            return out
        }
        function moveFocus(back) {
            var root = gx.vm.dialog ? dialogLayer.item : screen.item
            var list = focusables(root, [])
            if (!list.length) return
            var order = list.map(function (it, i) { return { it: it, k: it.tabGroup * 100000 + i } })
            order.sort(function (a, b) { return a.k - b.k })
            var cur = -1
            for (var j = 0; j < order.length; j++) if (order[j].it.activeFocus) cur = j
            var next = back ? (cur <= 0 ? order.length - 1 : cur - 1) : (cur + 1) % order.length
            order[next].it.forceActiveFocus(back ? Qt.BacktabFocusReason : Qt.TabFocusReason)
        }
        Keys.onTabPressed: (event) => { Theme.keyboardNav = true; moveFocus(false); event.accepted = true }
        Keys.onBacktabPressed: (event) => { Theme.keyboardNav = true; moveFocus(true); event.accepted = true }
        Keys.onEscapePressed: (event) => {
            event.accepted = true
            if (gx.vm.dialog) gx.act("dialog:" + gx.vm.dialog.safe)
            else gx.act("window:escape")
        }
        Keys.onReturnPressed: (event) => { event.accepted = true; if (!gx.vm.dialog) gx.act("window:return") }
        Keys.onEnterPressed: (event) => { event.accepted = true; if (!gx.vm.dialog) gx.act("window:return") }

        Loader {
            id: screen
            anchors.fill: parent
            source: gx.screenUrl
            focus: !gx.vm.dialog
        }
        Loader {
            id: dialogLayer
            anchors.fill: parent
            active: !!gx.vm.dialog
            source: "DialogOverlay.qml"
            focus: !!gx.vm.dialog
            onActiveChanged: if (!active && win.lastFocus && win.lastFocus.visible) win.lastFocus.forceActiveFocus(Qt.OtherFocusReason)
        }
    }

    // The tray menu (canvas 47-50): its own top-level popup window next to the notification area (gx_qt.tray places it).
    // It closes when it loses activation (a click anywhere else), on Esc, or when an item is chosen.
    Window {
        id: trayPopup
        objectName: "trayPopup"
        transientParent: null
        flags: Qt.Tool | Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint
        visible: gx.trayOpen
        x: gx.trayGeom.x || 0
        y: gx.trayGeom.y || 0
        width: 292
        height: trayMenu.implicitHeight
        color: "#F9F9F9"
        title: gx.trayVm.name || ""
        onActiveChanged: if (!active && visible) gx.trayDismiss()
        TrayMenu { id: trayMenu; width: 292; m: gx.trayVm; popup: true; focus: true }
    }
}
