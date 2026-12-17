import QtQuick
import "."

// A screen this build does not draw yet (only while the batches are being built): the page's real Back and primary buttons,
// so the flow can still be walked. Removed from the routing once every screen exists.
FocusScope {
    readonly property var vm: gx.vm
    Rectangle { anchors.fill: parent; color: "#F3F3F3" }
    Row {
        anchors.centerIn: parent; spacing: 12
        Btn { visible: !!vm.back; label: vm.back ? vm.back.label : ""; primary: false; enabled: !!(vm.back && vm.back.enabled); onClicked: gx.act("setup:back") }
        Btn { visible: !!vm.primary; label: vm.primary ? vm.primary.label : ""; primary: true; enabled: !!(vm.primary && vm.primary.enabled); busy: !!(vm.primary && vm.primary.busy); onClicked: gx.act("setup:primary") }
    }
}
