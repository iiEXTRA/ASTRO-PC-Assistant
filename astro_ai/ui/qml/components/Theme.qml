pragma Singleton
import QtQuick

QtObject {
    // Nebula palette (approved design)
    readonly property color bg: "#0B0A14"
    readonly property color sidebar: "#100E1B"
    readonly property color surface: "#141221"
    readonly property color surface2: "#1C192C"
    readonly property color hover: "#262139"
    readonly property color border: "#231F35"
    readonly property color border2: "#3A3454"
    readonly property color text: "#F1EEFB"
    readonly property color muted: "#B9B3CE"
    readonly property color dim: "#8F88AA"
    readonly property color purple: "#A855F7"
    readonly property color purpleSoft: "#D8C4FF"
    readonly property color blue: "#3B82F6"
    readonly property color green: "#4ADE80"
    readonly property color amber: "#F59E0B"
    readonly property color red: "#F87171"

    // The colours the PC's own lights show right now: the home page wears them.
    readonly property var lights: {
        var r = backend.rgb || {}, s = r.state || {}
        if ((r.devices || []).length === 0) return [purple.toString(), blue.toString()]
        if (["rainbow", "rainbow_morph", "stack_multi", "neon", "spectrum"].indexOf(s.effect) >= 0)
            return ["#ff3b5c", "#ffb020", "#2fe58a", "#22b8ff", "#a04bff"]
        var out = []
        var add = c => { if (c && out.indexOf(c) < 0) out.push(c) }
        if (s.effect === "custom") (r.fans || []).forEach(f => { add(f.inner); add(f.outer) })
        else { ((r.rings || {}).inner || []).forEach(add); if (r.fanKind === "dual") ((r.rings || {}).outer || []).forEach(add) }
        return out.length ? out.slice(0, 5) : [purple.toString(), blue.toString()]
    }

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
