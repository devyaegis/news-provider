import QtQuick
import QtQuick.Controls as QQC2
import org.kde.kirigami as Kirigami
import org.kde.kcmutils as KCM

KCM.SimpleKCM {
    id: page

    property string cfg_section
    property string cfg_sectionDefault
    property string cfg_tileStyle
    property string cfg_tileStyleDefault
    property bool cfg_showWeather
    property bool cfg_showWeatherDefault

    readonly property var sectionKeys: ["top", "mobility", "national", "tech", "social"]
    readonly property var styleKeys: ["frosted", "card", "transparent"]

    Kirigami.FormLayout {
        QQC2.ComboBox {
            Kirigami.FormData.label: "Start on:"
            model: ["Top stories", "Mobility & transit", "National", "AI & tech", "Social science"]
            currentIndex: Math.max(0, page.sectionKeys.indexOf(page.cfg_section))
            onActivated: function (i) { page.cfg_section = page.sectionKeys[i] }
        }
        QQC2.ComboBox {
            Kirigami.FormData.label: "Background:"
            model: ["Plasma (frosted)", "Paper card", "Transparent"]
            currentIndex: Math.max(0, page.styleKeys.indexOf(page.cfg_tileStyle))
            onActivated: function (i) { page.cfg_tileStyle = page.styleKeys[i] }
        }
        QQC2.CheckBox {
            Kirigami.FormData.label: "Weather:"
            text: "Show today's weather"
            checked: page.cfg_showWeather
            onToggled: page.cfg_showWeather = checked
        }
    }
}
