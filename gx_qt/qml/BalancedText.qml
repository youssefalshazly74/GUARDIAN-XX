import QtQuick
import "."

// CSS `text-wrap: balance` for headings: the narrowest width (up to maxWidth) that keeps the line count the text needs at
// maxWidth, so the lines come out about equally long (Chromium balances the canvas headings; Qt has no such mode).
// Computed imperatively with a hidden probe (a binding would loop on the probe's line count).
GxText {
    id: bt
    property real maxWidth: 760
    property real balancedWidth: maxWidth
    wrapMode: Text.WordWrap
    width: balancedWidth

    GxText { id: probe; visible: false; wrapMode: Text.WordWrap; size: bt.size; wght: bt.wght; ls: bt.ls; lh: bt.lh; text: bt.text }

    function rebalance() {
        var maxW = bt.maxWidth
        if (!bt.text || maxW <= 0) { bt.balancedWidth = Math.max(0, maxW); return }
        probe.width = maxW
        var lines = probe.lineCount
        if (lines <= 1) { bt.balancedWidth = maxW; return }
        var lo = maxW / lines, hi = maxW
        for (var i = 0; i < 14; i++) {
            var mid = (lo + hi) / 2
            probe.width = mid
            if (probe.lineCount > lines) lo = mid; else hi = mid
        }
        bt.balancedWidth = Math.min(maxW, Math.ceil(hi))
    }
    onTextChanged: Qt.callLater(rebalance)
    onMaxWidthChanged: Qt.callLater(rebalance)
    onSizeChanged: Qt.callLater(rebalance)
    Component.onCompleted: rebalance()
}
