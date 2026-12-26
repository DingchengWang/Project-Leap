import QtQuick

Item {
    id: bar
    property bool active: false
    property real progress: -1
    property bool cancelled: false
    readonly property bool indeterminate: progress < 0
    readonly property bool animating: active && !cancelled && visible && indeterminate && !Theme.reducedMotion
    readonly property int requestedSegmentCount: Math.max(2, Math.floor(width / 12) + 1)
    property int cycleSegmentCount: requestedSegmentCount
    readonly property int segmentCount: animating ? cycleSegmentCount : requestedSegmentCount
    readonly property real segmentWidth: Math.min(5, height, width / 3)
    readonly property int requestedStaggerSpan: 55 * Math.max(1, Math.floor(width / 22))
    property int cycleStaggerSpan: requestedStaggerSpan
    readonly property real staggerDuration: cycleStaggerSpan / (segmentCount - 1)
    readonly property int enterDuration: 480
    readonly property int holdDuration: 600
    readonly property int exitDuration: 420
    readonly property int resetDuration: 140
    readonly property int cycleDuration: enterDuration + holdDuration + exitDuration + resetDuration + 2 * cycleStaggerSpan
    property real cycleTime: 0
    implicitWidth: 240
    implicitHeight: 5
    visible: active && !cancelled && (!indeterminate || !Theme.reducedMotion)
    clip: true

    function startCycle() {
        // Keep one count and timing snapshot for the whole batch. Resizing
        // moves the dots with the bar; re-spacing waits until all are outside.
        cycleTime = 0
        cycleSegmentCount = requestedSegmentCount
        cycleStaggerSpan = requestedStaggerSpan
        clock.start()
    }
    function segmentPosition(index, pointWidth) {
        if (!animating) return -pointWidth
        var elapsed = cycleTime - index * staggerDuration
        var rest = (segmentCount - 1 - index) * (width - pointWidth) / (segmentCount - 1)
        if (elapsed <= 0) return -pointWidth
        if (elapsed < enterDuration) {
            var remaining = 1 - elapsed / enterDuration
            return -pointWidth + (rest + pointWidth) * (1 - remaining * remaining * remaining)
        }
        var exitStart = enterDuration + cycleStaggerSpan + holdDuration
        if (elapsed <= exitStart) return rest
        if (elapsed < exitStart + exitDuration) {
            var fraction = (elapsed - exitStart) / exitDuration
            return rest + (width - rest) * fraction * fraction * fraction
        }
        return -pointWidth
    }
    onAnimatingChanged: {
        if (animating) startCycle()
        else {
            clock.stop()
            cycleTime = 0
        }
    }
    Component.onCompleted: if (animating && !clock.running) startCycle()
    NumberAnimation {
        id: clock
        objectName: "activityClock"
        target: bar
        property: "cycleTime"
        from: 0
        to: bar.cycleDuration
        duration: bar.cycleDuration
        easing.type: Easing.Linear
        // Every dot reads this clock. Fractional stagger offsets are never
        // rounded into separate repeating animation durations.
        onFinished: if (bar.animating) bar.startCycle()
    }

    Rectangle {
        anchors.fill: parent
        radius: height / 2
        color: Theme.surfacePressed
    }
    Rectangle {
        objectName: "activityDeterminateFill"
        visible: !bar.indeterminate
        width: bar.width * Math.max(0, Math.min(1, bar.progress))
        height: bar.height
        radius: height / 2
        color: Theme.accent
    }
    Repeater {
        id: segments
        model: bar.segmentCount
        delegate: Rectangle {
            id: segment
            required property int index
            readonly property real restX: (bar.segmentCount - 1 - index) * (bar.width - width) / (bar.segmentCount - 1)
            objectName: "activitySegment_" + index
            width: bar.segmentWidth
            height: width
            y: (bar.height - height) / 2
            radius: height / 2
            color: Theme.accent
            visible: bar.indeterminate
            x: bar.segmentPosition(index, width)
        }
    }
}
