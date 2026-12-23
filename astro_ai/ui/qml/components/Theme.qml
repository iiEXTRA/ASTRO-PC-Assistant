pragma Singleton
import QtQuick

QtObject {
    // Nebula palette (approved design)
    readonly property color bg: "#0A0A10"
    readonly property color sidebar: "#0B0B12"
    readonly property color surface: "#0F0F18"
    readonly property color surface2: "#141420"
    readonly property color border: "#1F1F2E"
    readonly property color border2: "#2A2A40"
    readonly property color text: "#E8E8F0"
    readonly property color muted: "#A1A1B5"
    readonly property color dim: "#8A8AA3"
    readonly property color purple: "#A855F7"
    readonly property color purpleSoft: "#D8C4FF"
    readonly property color blue: "#3B82F6"
    readonly property color green: "#4ADE80"
    readonly property color amber: "#F59E0B"
    readonly property color red: "#F87171"

    readonly property bool rtl: backend.language === "ar"
    readonly property string headFont: rtl ? fonts.arabic : fonts.head
    readonly property string bodyFont: rtl ? fonts.arabic : fonts.body
    readonly property string latinHead: fonts.head
    readonly property string arabicFont: fonts.arabic
    readonly property bool reduced: backend.reducedMotion

    function stateColor(s) {
        if (s === "listening") return purple
        if (s === "executing" || s === "thinking" || s === "transcribing" || s === "loading") return blue
        if (s === "done" || s === "speaking") return green
        if (s === "error") return red
        if (s === "confirm") return amber
        return dim
    }
    function statusColor(s) {
        if (s === "ok") return green
        if (s === "running") return purple
        if (s === "unverified" || s === "partial") return amber
        if (s === "failed" || s === "denied" || s === "error") return red
        return dim
    }
    // Arabic text anywhere -> Arabic font, else the body font.
    function fontFor(str) {
        return /[؀-ۿ]/.test(str || "") ? arabicFont : bodyFont
    }
}
