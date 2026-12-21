import QtQuick
import QtQuick.Layouts
import org.kde.plasma.plasmoid
import org.kde.plasma.core as PlasmaCore
import org.kde.plasma.components as PlasmaComponents
import org.kde.plasma.plasma5support as P5Support
import org.kde.kirigami as Kirigami

// News Provider widget: today's headlines and weather from the digest.
// Data comes from `news-provider-data` (installed by install-app.sh): the running digest server if there is
// one, else the last edition on disk. Its layout follows its size:
//   small  → the lead story and the weather
//   larger → section tabs and a list of headlines
// In a panel it is an icon that opens the same view as a popup.
PlasmoidItem {
    id: root

    readonly property string dataCmd: '"$HOME/.local/bin/news-provider-data"'
    readonly property string appCmd: '"$HOME/.local/bin/news-provider"'
    readonly property string tileStyle: Plasmoid.configuration.tileStyle
    readonly property bool showWeather: Plasmoid.configuration.showWeather !== false

    property var edition: null
    property string errorText: ""
    property string section: Plasmoid.configuration.section || "top"
    property int seq: 0
    property bool loading: false

    // ---------- look: the digest's own palette ----------
    readonly property bool paper: tileStyle === "card"
    readonly property bool darkTheme: paper
        ? Kirigami.ColorUtils.brightnessForColor(Kirigami.Theme.backgroundColor) === Kirigami.ColorUtils.Dark
        : Kirigami.ColorUtils.brightnessForColor(Kirigami.Theme.textColor) === Kirigami.ColorUtils.Light
    readonly property color ink: paper ? (darkTheme ? "#ece8df" : "#16181d") : Kirigami.Theme.textColor
    readonly property color muted: Qt.rgba(ink.r, ink.g, ink.b, 0.68)
    readonly property color rule: Qt.rgba(ink.r, ink.g, ink.b, 0.12)
    readonly property color paperColor: darkTheme ? "#121318" : "#f4f1ea"
    readonly property var sectionColors: darkTheme
        ? ({ mobility: "#3cc0c2", national: "#ff5a6e", weather: "#f0a947", tech: "#c58cf0", social: "#8b96ff" })
        : ({ mobility: "#0a6d6f", national: "#c4122f", weather: "#94560a", tech: "#7a3e9d", social: "#3b49b0" })
    readonly property var sections: [
        { key: "top", name: "Top" }, { key: "mobility", name: "Mobility" }, { key: "national", name: "National" },
        { key: "tech", name: "AI & tech" }, { key: "social", name: "Social science" }
    ]
    readonly property string serif: "Newsreader, Georgia, Noto Serif, serif"
    readonly property real gu: Kirigami.Units.gridUnit

    Plasmoid.icon: "news-provider"
    Plasmoid.backgroundHints: tileStyle === "frosted" ? PlasmaCore.Types.DefaultBackground
                            : tileStyle === "transparent" ? PlasmaCore.Types.ShadowBackground
                            : PlasmaCore.Types.NoBackground
    preferredRepresentation: Plasmoid.formFactor === PlasmaCore.Types.Planar ? fullRepresentation : compactRepresentation
    toolTipMainText: "News Provider"
    toolTipSubText: edition ? "Updated " + clock(edition.built) : "No edition yet"

    // ---------- data ----------
    function refresh() {
        seq += 1
        loading = true
        executable.connectSource(dataCmd + " #data-" + seq)
    }
    function openApp() { executable.connectSource(appCmd + " >/dev/null 2>&1 & #app-" + (++seq)) }
    function openLink(url) { if (url) Qt.openUrlExternally(url) }

    function tagged(list, key) { return (list || []).map(s => Object.assign({ section: key }, s)) }
    function storiesFor(key) {
        const d = edition
        if (!d) return []
        const tech = d.tech || {}
        const techAll = [].concat(d.tech_lead || [], tech.ai || [], tech.tech || [], tech.ph || [])
        const national = [].concat(d.national_lead || [], (d.national || {}).politics || [], (d.national || {}).local || [])
        const social = [].concat(d.research || [], d.debates || [], d.papers || [])
        if (key === "mobility") return tagged(d.mobility, "mobility")
        if (key === "national") return tagged(national, "national")
        if (key === "tech") return tagged(techAll, "tech")
        if (key === "social") return tagged(social, "social")
        // Top: each section's lead in turn, then their next stories
        const lists = [tagged(national, "national"), tagged(d.mobility, "mobility"),
                       tagged(techAll, "tech"), tagged(social, "social")]
        const out = []
        for (let i = 0; i < 3; i++)
            lists.forEach(l => { if (l[i]) out.push(l[i]) })
        return out
    }
    function clock(iso) { return iso ? Qt.formatTime(new Date(iso), "h:mm AP") : "" }
    function ago(iso) {
        if (!iso) return ""
        const t = new Date(iso)
        if (t.getHours() === 0 && t.getMinutes() === 0)          // feeds that give a date but no time
            return Qt.formatDate(t, "d MMM")
        const mins = Math.max(0, Math.round((Date.now() - t.getTime()) / 60000))
        if (mins < 60) return mins + " min ago"
        if (mins < 24 * 60) return Math.round(mins / 60) + " h ago"
        return Qt.formatDate(t, "d MMM")
    }
    function weatherLine() {
        const f = edition && edition.forecast
        if (!f || f.temp === undefined) return ""
        const today = (f.days || [])[0]
        return f.temp + "° " + (f.sky || "") + (today ? " · " + today.rain + "% rain" : "")
    }

    P5Support.DataSource {
        id: executable
        engine: "executable"
        connectedSources: []
        onNewData: function (source, data) {
            disconnectSource(source)
            if (source.indexOf("#data-") === -1) return
            root.loading = false
            const code = data["exit code"]
            if (code === 127) {
                root.errorText = "News Provider isn't installed yet. Run install-app.sh in the news-provider folder."
                return
            }
            if (code !== 0 || !data["stdout"]) {
                root.errorText = "No edition yet. Open News Provider once to build today's."
                return
            }
            try {
                root.edition = JSON.parse(data["stdout"])
                root.errorText = ""
            } catch (e) {
                root.errorText = "Couldn't read today's edition."
            }
        }
    }

    Timer {                       // the digest rebuilds twice a day; check every 15 minutes
        interval: 15 * 60 * 1000
        running: true
        repeat: true
        triggeredOnStart: true
        onTriggered: root.refresh()
    }

    // ---------- panel icon ----------
    compactRepresentation: MouseArea {
        hoverEnabled: true
        onClicked: root.expanded = !root.expanded
        Kirigami.Icon {
            anchors.fill: parent
            source: "news-provider"
            active: parent.containsMouse
        }
    }

    // ---------- the widget ----------
    fullRepresentation: Item {
        id: full
        Layout.minimumWidth: gu * 10
        Layout.minimumHeight: gu * 6
        Layout.preferredWidth: gu * 22
        Layout.preferredHeight: gu * 24

        readonly property bool small: width < gu * 15 || height < gu * 13
        readonly property var stories: root.storiesFor(root.section)

        Rectangle {               // "Paper card" style: the digest's own paper
            anchors.fill: parent
            visible: root.paper
            radius: 12
            color: root.paperColor
            border.color: root.rule
        }

        ColumnLayout {
            anchors.fill: parent
            anchors.margins: root.paper ? gu * 0.9 : gu * 0.4
            spacing: gu * 0.5

            // masthead
            RowLayout {
                Layout.fillWidth: true
                spacing: gu * 0.5
                PlasmaComponents.Label {
                    text: "News"
                    color: root.ink
                    font.family: root.serif
                    font.pixelSize: Math.round(gu * 1.15)
                    font.weight: Font.DemiBold
                }
                PlasmaComponents.Label {
                    Layout.fillWidth: true
                    opacity: full.small ? 0 : 1     // keeps the weather on the right; too tight to show both
                    text: root.edition ? "Updated " + root.clock(root.edition.built) : ""
                    color: root.muted
                    font.pixelSize: Math.round(gu * 0.62)
                    elide: Text.ElideRight
                }
                PlasmaComponents.Label {
                    visible: root.showWeather && text !== ""
                    text: root.weatherLine()
                    color: root.muted
                    font.pixelSize: Math.round(gu * 0.66)
                    elide: Text.ElideRight
                    Layout.maximumWidth: full.width * 0.5
                }
            }
            Rectangle { Layout.fillWidth: true; height: 2; color: root.ink; opacity: 0.85 }

            // section tabs (not in the small layout)
            Flow {
                Layout.fillWidth: true
                visible: !full.small && root.edition !== null
                spacing: gu * 0.25
                Repeater {
                    model: root.sections
                    delegate: Rectangle {
                        required property var modelData
                        readonly property bool current: root.section === modelData.key
                        width: tabLabel.implicitWidth + gu * 0.9
                        height: Math.round(gu * 1.35)
                        radius: height / 2
                        color: current ? root.ink : (tabMouse.containsMouse ? root.rule : "transparent")
                        border.color: current ? "transparent" : root.rule
                        PlasmaComponents.Label {
                            id: tabLabel
                            anchors.centerIn: parent
                            text: modelData.name
                            color: current ? (root.paper ? root.paperColor : Kirigami.Theme.backgroundColor) : root.ink
                            font.pixelSize: Math.round(gu * 0.62)
                            font.weight: Font.Medium
                        }
                        MouseArea {
                            id: tabMouse
                            anchors.fill: parent
                            hoverEnabled: true
                            cursorShape: Qt.PointingHandCursor
                            onClicked: {
                                root.section = modelData.key
                                Plasmoid.configuration.section = modelData.key
                            }
                        }
                        Accessible.role: Accessible.PageTab
                        Accessible.name: modelData.name
                    }
                }
            }

            // headlines
            ListView {
                id: list
                Layout.fillWidth: true
                Layout.fillHeight: true
                visible: root.errorText === "" && root.edition !== null
                clip: true
                model: full.small ? full.stories.slice(0, 1) : full.stories
                spacing: 0
                boundsBehavior: Flickable.StopAtBounds
                delegate: Item {
                    id: row
                    required property var modelData
                    required property int index
                    width: ListView.view.width
                    height: rowCol.implicitHeight + gu * 0.7

                    Rectangle {
                        anchors.fill: parent
                        anchors.leftMargin: -gu * 0.3
                        anchors.rightMargin: -gu * 0.3
                        radius: 6
                        color: root.rule
                        opacity: rowMouse.containsMouse ? 0.6 : 0
                    }
                    Rectangle {
                        width: parent.width; height: 1
                        anchors.bottom: parent.bottom
                        color: root.rule
                        visible: row.index < list.count - 1
                    }
                    RowLayout {
                        anchors.fill: parent
                        anchors.topMargin: gu * 0.35
                        anchors.bottomMargin: gu * 0.35
                        spacing: gu * 0.45
                        Rectangle {
                            Layout.alignment: Qt.AlignTop
                            Layout.topMargin: Math.round(gu * 0.42)
                            width: Math.round(gu * 0.42); height: width; radius: width / 2
                            color: root.sectionColors[row.modelData.section] || root.muted
                        }
                        ColumnLayout {
                            id: rowCol
                            Layout.fillWidth: true
                            spacing: 2
                            PlasmaComponents.Label {
                                Layout.fillWidth: true
                                text: row.modelData.title
                                color: root.ink
                                font.family: root.serif
                                font.pixelSize: full.small ? Math.round(gu * 0.95) : Math.round(gu * 0.82)
                                font.weight: row.index === 0 ? Font.DemiBold : Font.Medium
                                font.underline: rowMouse.containsMouse
                                wrapMode: Text.Wrap
                                maximumLineCount: full.small ? 4 : 2
                                elide: Text.ElideRight
                                lineHeight: 1.1
                            }
                            PlasmaComponents.Label {
                                Layout.fillWidth: true
                                text: row.modelData.source
                                      + ((row.modelData.also || []).length ? " · also " + row.modelData.also.join(", ") : "")
                                      + " · " + root.ago(row.modelData.when)
                                color: root.muted
                                font.pixelSize: Math.round(gu * 0.6)
                                elide: Text.ElideRight
                            }
                        }
                    }
                    MouseArea {
                        id: rowMouse
                        anchors.fill: parent
                        hoverEnabled: true
                        cursorShape: Qt.PointingHandCursor
                        onClicked: root.openLink(row.modelData.link)
                    }
                    Accessible.role: Accessible.Link
                    Accessible.name: row.modelData.title + ", " + row.modelData.source
                }
            }

            // empty / error state
            ColumnLayout {
                Layout.fillWidth: true
                Layout.fillHeight: true
                visible: !list.visible
                spacing: gu * 0.4
                Item { Layout.fillHeight: true }
                PlasmaComponents.Label {
                    Layout.fillWidth: true
                    horizontalAlignment: Text.AlignHCenter
                    text: root.loading && !root.errorText ? "Loading today's edition…" : root.errorText
                    color: root.muted
                    wrapMode: Text.Wrap
                    font.pixelSize: Math.round(gu * 0.7)
                }
                Item { Layout.fillHeight: true }
            }

            // footer
            RowLayout {
                Layout.fillWidth: true
                visible: !full.small
                spacing: gu * 0.4
                Rectangle {
                    implicitWidth: openLabel.implicitWidth + gu * 1.0
                    implicitHeight: Math.round(gu * 1.45)
                    radius: 6
                    color: openMouse.containsMouse ? root.rule : "transparent"
                    border.color: root.rule
                    PlasmaComponents.Label {
                        id: openLabel
                        anchors.centerIn: parent
                        text: "Open News Provider"
                        color: root.ink
                        font.pixelSize: Math.round(gu * 0.64)
                        font.weight: Font.Medium
                    }
                    MouseArea {
                        id: openMouse
                        anchors.fill: parent
                        hoverEnabled: true
                        cursorShape: Qt.PointingHandCursor
                        onClicked: root.openApp()
                    }
                    Accessible.role: Accessible.Button
                    Accessible.name: "Open News Provider"
                }
                Item { Layout.fillWidth: true }
                PlasmaComponents.Label {
                    text: full.stories.length ? full.stories.length + " stories" : ""
                    color: root.muted
                    font.pixelSize: Math.round(gu * 0.6)
                }
                Rectangle {
                    implicitWidth: Math.round(gu * 1.45); implicitHeight: implicitWidth
                    radius: 6
                    color: refreshMouse.containsMouse ? root.rule : "transparent"
                    PlasmaComponents.Label {
                        anchors.centerIn: parent
                        text: "↻"
                        color: root.ink
                        font.pixelSize: Math.round(gu * 0.8)
                    }
                    MouseArea {
                        id: refreshMouse
                        anchors.fill: parent
                        hoverEnabled: true
                        cursorShape: Qt.PointingHandCursor
                        onClicked: root.refresh()
                    }
                    Accessible.role: Accessible.Button
                    Accessible.name: "Refresh"
                }
            }
        }
    }
}
