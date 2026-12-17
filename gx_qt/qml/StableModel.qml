import QtQuick

// A Repeater model that changes only when its content changes. gx.vm is a new object at every update (each typed character is
// one), and a Repeater given a new array rebuilds all its delegates: a focused field or button lost the keyboard focus (and the
// long agreement text was laid out again). Bind `source` to the view model's array and give the Repeater `value`.
QtObject {
    property var source: []
    readonly property string sig: JSON.stringify(source === undefined ? null : source)
    readonly property var value: JSON.parse(sig) || []
}
