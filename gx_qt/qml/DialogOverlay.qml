import QtQuick
import QtQuick.Shapes
import "."

// Canvas dialogs 38-46: the 42 % backdrop over the whole window, the box (460 px; 480 for 42, 620 for 41) with a light "GuardianX"
// strip, an optional band (38/39: the session's state; 42: the warning), the title, the body, the Tech Support gap (40) or the
// agreement document (41), and a #F3F3F3 footer with the buttons on the right. The safe choice has the focus (and its ring); Esc
// picks it (Main.qml); the buttons call the real Dialog.finish(value) through the port. Modal: nothing behind the backdrop takes
// clicks or Tab. The canvas centres the box in the window including its 32 px title bar, so the box sits 16 px above the
// client area's centre.
FocusScope {
    id: root
    readonly property var d: gx.vm.dialog
    readonly property bool appDialog: !!(d && d.kind && d.kind !== "flow" && d.kind !== "d40")    // 40 is drawn by GXFlow (24 px)
    anchors.fill: parent
    focus: true

    Rectangle { anchors.fill: parent; color: "#000000"; opacity: 0.42 }
    MouseArea { anchors.fill: parent; hoverEnabled: true; acceptedButtons: Qt.AllButtons; onWheel: (w) => w.accepted = true }

    Rectangle {
        id: box
        // CSS: width (content box) min(the dialog's width, max-width 92 % of the window) plus the 1 px border on each side
        width: Math.min(root.width * 0.92, root.d && root.d.boxWidth ? root.d.boxWidth : 460) + 2
        height: footer.y + footer.height + 1
        // flex centring in the window including its 32 px title bar, rounded to whole pixels (measured best against the canvas)
        x: Math.round((root.width - width) / 2)
        y: Math.round(root.height / 2 - 16 - height / 2)
        radius: 8
        color: "#FFFFFF"
        border.width: 1
        border.color: "#8A8A8A"
        clip: true
        Accessible.role: Accessible.Dialog
        Accessible.name: root.d ? root.d.title : ""

        Rectangle {
            id: strip
            x: 1; y: 1; width: parent.width - 2; height: 32
            topLeftRadius: 7; topRightRadius: 7
            color: "#F3F3F3"
            GxText { x: 11; anchors.verticalCenter: parent.verticalCenter; size: 12; lh: 16; text: root.d ? root.d.winTitle : ""; width: implicitWidth }
            Item {                                        // the strip's close glyph (decorative, like the canvas: Esc / the safe button close it)
                x: parent.width - 46; width: 46; height: 32
                Rectangle { x: 18; y: 15.5; width: 10; height: 1; color: Theme.ink; rotation: 45; antialiasing: true }
                Rectangle { x: 18; y: 15.5; width: 10; height: 1; color: Theme.ink; rotation: -45; antialiasing: true }
            }
        }
        Rectangle {                                       // the band: three bars and a line (13 px, semibold)
            id: band
            readonly property bool shown: !!(root.d && root.d.band)
            x: 1; y: strip.y + strip.height; width: parent.width - 2
            height: shown ? 42 : 0
            visible: shown
            color: root.d && root.d.bandBg ? root.d.bandBg : "transparent"
            Item {
                x: 23; y: 14; width: 16; height: 14
                Rectangle { x: 0; y: 5; width: 4; height: 9; radius: 1; color: root.d ? root.d.bandInk || Theme.ink : Theme.ink }
                Rectangle { x: 6; y: 0; width: 4; height: 14; radius: 1; color: root.d ? root.d.bandInk || Theme.ink : Theme.ink }
                Rectangle { x: 12; y: 8; width: 4; height: 6; radius: 1; color: root.d ? root.d.bandInk || Theme.ink : Theme.ink }
            }
            GxText { x: 23 + 16 + 10; y: 10; size: 13; lh: 22; wght: 600; text: root.d ? root.d.band || "" : ""; width: implicitWidth
                     color: root.d ? root.d.bandInk || Theme.ink : Theme.ink }
        }
        Column {
            id: body
            x: 25; y: band.y + band.height + 20
            width: box.width - 50
            spacing: 10
            bottomPadding: root.appDialog ? 22 : 24
            GxText { width: parent.width; size: 22; wght: 600; lh: 30; wrapMode: Text.WordWrap; text: root.d ? root.d.title : ""
                     Accessible.role: Accessible.Heading }
            GxText { visible: !!(root.d && root.d.body); width: parent.width; size: 14.667; lh: 22; wrapMode: Text.WordWrap; text: root.d ? root.d.body : "" }
            GapBox { visible: !!(root.d && root.d.gap); label: root.d ? root.d.gap || "" : "" }
            Rectangle {                                   // 41: the draft notice
                visible: !!(root.d && root.d.doc)
                width: parent.width; height: draftText.height + 20 + 2
                radius: 6; color: "#FFF4CE"; border.width: 1; border.color: "#E8D69A"
                Accessible.role: Accessible.StaticText
                Accessible.name: draftText.text
                Item {
                    x: 15; y: 11; width: 20; height: 22
                    Shape {
                        anchors.fill: parent
                        preferredRendererType: Shape.CurveRenderer
                        ShapePath { strokeColor: "transparent"; fillColor: "#8A5100"; PathSvg { path: "M10 2.5 19 19H1z" } }
                        ShapePath { strokeColor: "#FFFFFF"; strokeWidth: 1.8; capStyle: ShapePath.RoundCap; fillColor: "transparent"; PathSvg { path: "M10 8v5.5" } }
                    }
                    Rectangle { x: 8.9; y: 15.1; width: 2.2; height: 2.2; radius: 1.1; color: "#FFFFFF" }
                }
                GxRich { id: draftText; x: 15 + 20 + 10; y: 11; width: parent.width - x - 15; text: root.d && root.d.doc ? root.d.doc.draft : "" }
            }
            AgreementDoc {
                visible: !!(root.d && root.d.doc)
                width: parent.width
                blocks: root.d && root.d.doc ? root.d.doc.blocks : []
                docName: root.d && root.d.doc ? root.d.doc.docName : ""
                innerH: 200; padX: 17; padY: 13; secSpacing: 12; lineSpacing: 2
            }
            GxText { visible: !!(root.d && root.d.doc); width: parent.width; size: 12; lh: 16; color: Theme.faint; wrapMode: Text.WordWrap
                     text: root.d && root.d.doc ? root.d.doc.version : "" }
        }
        Rectangle {
            id: footer
            x: 1; y: body.y + body.height; width: box.width - 2; height: 69          // 1 px top border + 16 + 36 + 16
            bottomLeftRadius: 7; bottomRightRadius: 7
            color: "#F3F3F3"
            Rectangle { x: 0; y: 0; width: parent.width; height: 1; color: "#E5E5E5" }
            Row {
                anchors.right: parent.right; anchors.rightMargin: 23
                y: 17; spacing: 8
                Repeater {
                    model: root.d ? root.d.buttons : []
                    Btn {
                        label: modelData.label
                        primary: modelData.primary
                        variant: modelData.danger ? "dz" : ""
                        ring: modelData.safe
                        focus: modelData.safe
                        onClicked: gx.act("dialog:" + modelData.value)
                    }
                }
            }
        }
    }
}
