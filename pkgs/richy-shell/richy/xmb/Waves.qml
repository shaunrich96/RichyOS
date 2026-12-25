import QtQuick

// The silky XMB background waves, drawn with a Canvas at ~25 fps.
Canvas {
    id: c
    property real t: 0
    property color tint: "#ffffff"
    antialiasing: true

    Timer {
        interval: 40
        running: c.visible
        repeat: true
        onTriggered: { c.t += 0.035; c.requestPaint() }
    }

    onPaint: {
        var ctx = getContext("2d")
        ctx.clearRect(0, 0, width, height)
        for (var k = 0; k < 4; k++) {
            var base = height * (0.52 + 0.075 * k)
            var amp = height * (0.05 + 0.012 * k)
            var f = 2 * Math.PI / (width * (0.95 - 0.12 * k))
            var sp = t * (0.7 + 0.25 * k) + k * 1.9
            var top = [], bot = []
            for (var x = 0; x <= width + 24; x += 24) {
                var y = base + amp * Math.sin(x * f + sp) + amp * 0.45 * Math.sin(x * f * 2.3 - sp * 1.3)
                var th = height * 0.06 * (1.1 + Math.sin(x * f * 0.7 + sp * 0.5 + k))
                top.push([x, y]); bot.push([x, y + th])
            }
            ctx.beginPath()
            ctx.moveTo(top[0][0], top[0][1])
            for (var i = 1; i < top.length; i++) ctx.lineTo(top[i][0], top[i][1])
            for (var j = bot.length - 1; j >= 0; j--) ctx.lineTo(bot[j][0], bot[j][1])
            ctx.closePath()
            var g = ctx.createLinearGradient(0, 0, width, 0)
            g.addColorStop(0.0, Qt.rgba(tint.r, tint.g, tint.b, 0.0))
            g.addColorStop(0.35, Qt.rgba(tint.r, tint.g, tint.b, 0.16 - k * 0.025))
            g.addColorStop(0.75, Qt.rgba(tint.r, tint.g, tint.b, 0.07))
            g.addColorStop(1.0, Qt.rgba(tint.r, tint.g, tint.b, 0.0))
            ctx.fillStyle = g
            ctx.fill()
        }
    }
}
