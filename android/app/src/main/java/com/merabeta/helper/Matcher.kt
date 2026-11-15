package com.merabeta.helper

import android.graphics.Rect
import android.view.accessibility.AccessibilityNodeInfo

/**
 * One search term from the workflow's `real` block (see backend/app/workflow.py RealSpec).
 *   "text"        the node's text / description / hint / view id CONTAINS it (case-insensitive)
 *   "=text"       the node's whole text equals it
 *   "class:Edit"  the widget class name ends with it
 * Only this phone ever looks at the screen: nothing matched here is sent to the server.
 */
class Needle(raw: String) {
    private val mode: Int
    private val text: String

    init {
        when {
            raw.startsWith("=") -> { mode = EXACT; text = raw.substring(1).trim().lowercase() }
            raw.startsWith("class:") -> { mode = CLASS; text = raw.substring(6).trim().lowercase() }
            else -> { mode = CONTAINS; text = raw.trim().lowercase() }
        }
    }

    fun matches(node: AccessibilityNodeInfo): Boolean {
        if (text.isEmpty()) return false
        if (mode == CLASS) return node.className?.toString()?.lowercase()?.endsWith(text) == true
        for (part in arrayOf(node.text, node.contentDescription, node.hintText)) {
            val s = part?.toString()?.trim()?.lowercase() ?: continue
            if (mode == EXACT) {
                if (s == text) return true
            } else if (s.contains(text)) {
                return true
            }
        }
        if (mode == CONTAINS) {
            val id = node.viewIdResourceName?.lowercase()
            if (id != null && id.contains(text)) return true
        }
        return false
    }

    private companion object {
        const val EXACT = 0
        const val CONTAINS = 1
        const val CLASS = 2
    }
}

object Matcher {
    private const val MAX_NODES = 3000

    fun needles(raw: List<String>): List<Needle> = raw.map { Needle(it) }

    /** Where the red ring goes: the first needle (they are in order of preference) that is visible on screen. */
    fun findTarget(root: AccessibilityNodeInfo, needles: List<Needle>, screenArea: Int): Rect? {
        for (needle in needles) {
            val hits = collect(root, 8) { needle.matches(it) }
            if (hits.isEmpty()) continue
            val best = hits.firstOrNull { clickableAncestorOrSelf(it) != null } ?: hits.first()
            return pointerBounds(best, screenArea)
        }
        return null
    }

    /** True if any of the needles can be seen anywhere on the current screen. */
    fun textPresent(root: AccessibilityNodeInfo, needles: List<Needle>): Boolean =
        needles.any { n -> collect(root, 1) { n.matches(it) }.isNotEmpty() }

    /**
     * Did this click land on the thing described by the needles?
     * Yes if the clicked node sits inside the ring we drew, or the node (or one just below it) matches the needles.
     */
    fun isTap(source: AccessibilityNodeInfo, needles: List<Needle>, ring: Rect?): Boolean {
        if (ring != null) {
            val b = Rect()
            source.getBoundsInScreen(b)
            if (!b.isEmpty) {
                val wide = Rect(ring).apply { inset(-24, -24) }
                val small = b.width().toLong() * b.height() <= 1.7 * ring.width().toLong() * ring.height() + 4000
                if (small && wide.contains(b.centerX(), b.centerY())) return true
            }
        }
        return matchesWithin(source, needles, 3)
    }

    private fun matchesWithin(node: AccessibilityNodeInfo, needles: List<Needle>, depth: Int): Boolean {
        if (needles.any { it.matches(node) }) return true
        if (depth == 0) return false
        for (i in 0 until node.childCount) {
            val child = node.getChild(i) ?: continue
            if (matchesWithin(child, needles, depth - 1)) return true
        }
        return false
    }

    private fun clickableAncestorOrSelf(node: AccessibilityNodeInfo): AccessibilityNodeInfo? {
        var cur: AccessibilityNodeInfo? = node
        var hops = 0
        while (cur != null && hops < 7) {
            if (cur.isClickable) return cur
            cur = cur.parent
            hops++
        }
        return null
    }

    private fun pointerBounds(node: AccessibilityNodeInfo, screenArea: Int): Rect {
        val own = Rect().also { node.getBoundsInScreen(it) }
        val clickable = clickableAncestorOrSelf(node) ?: return own
        val box = Rect().also { clickable.getBoundsInScreen(it) }
        // A huge clickable container (a whole list) is not "the button": keep the node's own box then.
        return if (box.width().toLong() * box.height() > 0.5 * screenArea) own else box
    }

    /** Visible nodes (breadth first, so the top of the tree wins) that satisfy `test`, at most `limit`. */
    private fun collect(root: AccessibilityNodeInfo, limit: Int, test: (AccessibilityNodeInfo) -> Boolean): List<AccessibilityNodeInfo> {
        val out = ArrayList<AccessibilityNodeInfo>()
        val queue = ArrayDeque<AccessibilityNodeInfo>()
        queue.add(root)
        var seen = 0
        while (queue.isNotEmpty() && seen < MAX_NODES && out.size < limit) {
            val node = queue.removeFirst()
            seen++
            if (!node.isVisibleToUser) continue
            if (test(node)) out.add(node)
            for (i in 0 until node.childCount) {
                node.getChild(i)?.let { queue.add(it) }
            }
        }
        return out
    }
}
