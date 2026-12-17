import QtQuick

// Pip: pixel art drawn as one square Rectangle per solid cell, exact at any scale. `cells` is a list of [column, row, colour].
Item {
    id: sprite
    property var cells: []
    property real px: 5
    property int columns: 16
    property int rows: 16
    width: columns * px
    height: rows * px

    Repeater {
        model: sprite.cells
        Rectangle {
            x: modelData[0] * sprite.px
            y: modelData[1] * sprite.px
            width: sprite.px
            height: sprite.px
            color: modelData[2]
            antialiasing: false
        }
    }
}
