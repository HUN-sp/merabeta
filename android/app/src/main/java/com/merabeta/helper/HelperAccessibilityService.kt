package com.merabeta.helper

import android.accessibilityservice.AccessibilityService
import android.graphics.Rect
import android.os.Handler
import android.os.Looper
import android.os.SystemClock
import android.view.accessibility.AccessibilityEvent

/**
 * Looks at the screen and shows where to tap. It READS the screen and DRAWS a ring; it never presses anything.
 * (There is no performAction / dispatchGesture anywhere in this app, and the service config does not request
 * gesture permission, so Android itself would refuse.)
 */
class HelperAccessibilityService : AccessibilityService(), UiSink {
    companion object {
        @Volatile var connected = false
    }

    private val handler = Handler(Looper.getMainLooper())
    private var overlay: Overlay? = null
    private var ringRect: Rect? = null
    private var refreshQueued = false
    private var lastClickAt = 0L
    private var doneForSeq = -1

    private val refreshTask = Runnable { refreshQueued = false; look() }

    override fun onServiceConnected() {
        super.onServiceConnected()
        Core.init(applicationContext)
        connected = true
        overlay = Overlay(this)
        Core.ui = this
        if (Core.running) active(true)
    }

    override fun onUnbind(intent: android.content.Intent?): Boolean {
        connected = false
        if (Core.ui === this) Core.ui = null
        overlay?.hide()
        overlay = null
        return super.onUnbind(intent)
    }

    override fun onInterrupt() {}

    // ---- events from the phone --------------------------------------------------------------------------
    override fun onAccessibilityEvent(event: AccessibilityEvent) {
        val pkg = event.packageName?.toString() ?: return
        if (pkg == packageName || isSystemNoise(pkg)) return
        when (event.eventType) {
            AccessibilityEvent.TYPE_VIEW_CLICKED -> onClick(event)
            AccessibilityEvent.TYPE_WINDOW_STATE_CHANGED,
            AccessibilityEvent.TYPE_WINDOW_CONTENT_CHANGED -> {
                if (!refreshQueued) { refreshQueued = true; handler.postDelayed(refreshTask, 250) }
            }
        }
    }

    private fun isSystemNoise(pkg: String) =
        pkg == "com.android.systemui" || pkg == "android" || pkg.contains("inputmethod") || pkg.contains("keyboard")

    /** The person really touched something. Report whether it was the target; never act on it. */
    private fun onClick(event: AccessibilityEvent) {
        val step = Core.step ?: return
        if (Core.frozen || !Core.connected) return
        val now = SystemClock.uptimeMillis()
        if (now - lastClickAt < 400) return
        val source = event.source ?: return
        lastClickAt = now
        Core.userActive()
        for ((id, needles) in step.allow) {
            if (Matcher.isTap(source, needles, null)) { Core.tap(id); return }
        }
        if (Matcher.isTap(source, step.find, ringRect)) Core.tap(step.targetId) else Core.tap(Core.OTHER)
    }

    /** Find the button for the current step and put the ring on it. */
    private fun look() {
        val step = Core.step
        val o = overlay ?: return
        if (step == null || Core.frozen || !Core.running) {
            ringRect = null
            o.setTarget(null, 0)
            return
        }
        val root = rootInActiveWindow ?: return
        val dm = resources.displayMetrics
        val found = Matcher.findTarget(root, step.find, dm.widthPixels * dm.heightPixels)
        ringRect = found
        o.setTarget(found, Core.pointerLevel)
        // Some links/pages change the screen without a click event we can see. If the button is gone and the
        // NEXT screen's own text is showing, she has tapped it herself (nothing else can open that page).
        if (found == null && step.doneWhen.isNotEmpty() && doneForSeq != step.seq && Matcher.textPresent(root, step.doneWhen)) {
            doneForSeq = step.seq
            Core.tap(step.targetId)
        }
    }

    // ---- what the backend asked us to show -----------------------------------------------------------------
    override fun refresh() { handler.removeCallbacks(refreshTask); refreshQueued = false; look() }
    override fun flash() { overlay?.flash() }
    override fun caption(text: String?) { overlay?.setCaption(text) }
    override fun talkLabel(label: String) { overlay?.setTalkLabel(label) }
    override fun talking(on: Boolean) { overlay?.setTalking(on) }
    override fun freeze(title: String, body: String) { overlay?.showFreeze(title, body); ringRect = null; overlay?.setTarget(null, 0) }
    override fun unfreeze() { overlay?.hideFreeze(); refresh() }
    override fun active(on: Boolean) {
        if (on) overlay?.show() else overlay?.hide()
        refresh()
    }
}
