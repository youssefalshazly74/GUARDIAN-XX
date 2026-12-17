import QtQuick

// A small vector icon (an SVG path string), painted once into an image. Used instead of a Shape inside scrolling areas: the
// window's software renderer clips an image like any other item when it scrolls under the footer, but it does not clip a Shape
// node (a select's chevron used to show through the footer). Static: it repaints only when a property changes.
Canvas {
    id: g
    property string d: ""
    property color fill: "transparent"
    property color stroke: "transparent"
    property real strokeWidth: 1.4
    property real viewW: width                         // the path's coordinate box (scaled to the item)
    property real viewH: height
    renderTarget: Canvas.Image
    onDChanged: requestPaint()
    onFillChanged: requestPaint()
    onStrokeChanged: requestPaint()
    onWidthChanged: requestPaint()
    onHeightChanged: requestPaint()
    onPaint: {
        var c = getContext("2d")
        c.reset()
        c.clearRect(0, 0, width, height)
        if (!g.d || width <= 0 || height <= 0) return
        c.scale(width / g.viewW, height / g.viewH)
        c.path = g.d
        if (g.fill.a > 0) { c.fillStyle = g.fill; c.fill() }
        if (g.stroke.a > 0) {
            c.lineWidth = g.strokeWidth; c.lineCap = "round"; c.lineJoin = "round"
            c.strokeStyle = g.stroke; c.stroke()
        }
    }
}
