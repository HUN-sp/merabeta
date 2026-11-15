package com.merabeta.helper

import android.accessibilityservice.AccessibilityService
import android.animation.ValueAnimator
import android.content.Context
import android.graphics.Canvas
import android.graphics.Color
import android.graphics.Paint
import android.graphics.Path
import android.graphics.PixelFormat
import android.graphics.Rect
import android.graphics.RectF
import android.graphics.Typeface
import android.graphics.drawable.GradientDrawable
import android.os.SystemClock
import android.util.TypedValue
import android.view.Gravity
import android.view.MotionEvent
import android.view.View
import android.view.WindowManager
import android.view.animation.LinearInterpolator
import android.widget.LinearLayout
import android.widget.TextView
import kotlin.math.sin

private fun Context.dp(v: Float): Float = TypedValue.applyDimension(TypedValue.COMPLEX_UNIT_DIP, v, resources.displayMetrics)

/** The pulsing red ring and bobbing arrow. Touches pass straight through it (it is drawn, never touched). */
class RingView(ctx: Context) : View(ctx) {
    var target: Rect? = null
        set(value) { field = value; invalidate() }
    var level = 0
        set(value) { field = value; invalidate() }

    private var phase = 0f
    private var flashUntil = 0L
    private val red = Color.rgb(255, 31, 75)
    private val paint = Paint(Paint.ANTI_ALIAS_FLAG).apply { style = Paint.Style.STROKE }
    private val fill = Paint(Paint.ANTI_ALIAS_FLAG).apply { style = Paint.Style.FILL }
    private val animator = ValueAnimator.ofFloat(0f, 1f).apply {
        duration = 1400
        repeatCount = ValueAnimator.INFINITE
        interpolator = LinearInterpolator()
        addUpdateListener { phase = it.animatedValue as Float; if (target != null) invalidate() }
    }

    fun flash() { flashUntil = SystemClock.uptimeMillis() + 700; invalidate() }

    override fun onAttachedToWindow() { super.onAttachedToWindow(); animator.start() }
    override fun onDetachedFromWindow() { animator.cancel(); super.onDetachedFromWindow() }

    override fun onDraw(canvas: Canvas) {
        val t = target ?: return
        val loc = IntArray(2)
        getLocationOnScreen(loc)
        val speed = 1f + level * 0.35f
        val pulse = 1f + (0.05f + 0.01f * level) * sin(phase * speed * 2f * Math.PI.toFloat())
        val pad = context.dp(10f + 5f * level)
        val stroke = context.dp(5f + 3f * level)
        val r = RectF(t)
        r.offset(-loc[0].toFloat(), -loc[1].toFloat())
        r.inset(-pad, -pad)
        val cx = r.centerX(); val cy = r.centerY()
        r.set(cx - r.width() / 2 * pulse, cy - r.height() / 2 * pulse, cx + r.width() / 2 * pulse, cy + r.height() / 2 * pulse)
        val radius = context.dp(22f)

        if (SystemClock.uptimeMillis() < flashUntil) {
            fill.color = Color.argb(70, 255, 31, 75)
            canvas.drawRoundRect(r, radius, radius, fill)
            postInvalidateOnAnimation()
        }
        paint.color = Color.argb(70, 255, 31, 75)           // soft glow
        paint.strokeWidth = stroke + context.dp(12f)
        canvas.drawRoundRect(r, radius, radius, paint)
        paint.color = Color.WHITE                            // white outline for contrast on any colour
        paint.strokeWidth = stroke + context.dp(5f)
        canvas.drawRoundRect(r, radius, radius, paint)
        paint.color = red
        paint.strokeWidth = stroke
        canvas.drawRoundRect(r, radius, radius, paint)

        // Arrow: below the ring pointing up if there is room, otherwise above pointing down.
        val bob = context.dp(8f) * sin(phase * 2f * Math.PI.toFloat())
        val size = context.dp(34f + 8f * level)
        val below = r.bottom + size * 2.2f < height
        val dir = if (below) 1f else -1f
        val tipY = (if (below) r.bottom else r.top) + dir * (context.dp(6f) + bob)
        val path = Path().apply {
            moveTo(cx, tipY)
            lineTo(cx - size * 0.7f, tipY + dir * size * 1.1f)
            lineTo(cx - size * 0.28f, tipY + dir * size * 1.1f)
            lineTo(cx - size * 0.28f, tipY + dir * size * 2.0f)
            lineTo(cx + size * 0.28f, tipY + dir * size * 2.0f)
            lineTo(cx + size * 0.28f, tipY + dir * size * 1.1f)
            lineTo(cx + size * 0.7f, tipY + dir * size * 1.1f)
            close()
        }
        fill.color = Color.WHITE
        paint.color = Color.WHITE
        paint.strokeWidth = context.dp(6f)
        paint.strokeJoin = Paint.Join.ROUND
        canvas.drawPath(path, paint)
        fill.color = red
        canvas.drawPath(path, fill)
    }
}

/**
 * Everything the helper draws over other apps. All of these are accessibility overlays (no extra permission),
 * and only two can be touched: the "hold to talk" button and the calm freeze screen.
 */
class Overlay(private val svc: AccessibilityService) {
    private val wm = svc.getSystemService(Context.WINDOW_SERVICE) as WindowManager
    private val ring = RingView(svc)
    private val caption = TextView(svc)
    private val talk = TextView(svc)
    private var freezeView: View? = null
    private var active = false

    private val notTouchable = WindowManager.LayoutParams.FLAG_NOT_FOCUSABLE or
        WindowManager.LayoutParams.FLAG_NOT_TOUCHABLE or
        WindowManager.LayoutParams.FLAG_LAYOUT_IN_SCREEN or
        WindowManager.LayoutParams.FLAG_LAYOUT_NO_LIMITS

    init {
        caption.apply {
            setTextColor(Color.WHITE)
            setTextSize(TypedValue.COMPLEX_UNIT_SP, 20f)
            typeface = Typeface.DEFAULT_BOLD
            setPadding(svc.dp(18f).toInt(), svc.dp(12f).toInt(), svc.dp(18f).toInt(), svc.dp(12f).toInt())
            maxLines = 5
            background = GradientDrawable().apply { setColor(Color.argb(225, 24, 28, 48)); cornerRadius = svc.dp(20f) }
            visibility = View.GONE
        }
        talk.apply {
            setTextColor(Color.WHITE)
            setTextSize(TypedValue.COMPLEX_UNIT_SP, 22f)
            typeface = Typeface.DEFAULT_BOLD
            gravity = Gravity.CENTER
            setPadding(svc.dp(30f).toInt(), svc.dp(18f).toInt(), svc.dp(30f).toInt(), svc.dp(18f).toInt())
            text = "Hold to talk"
            setOnTouchListener { _, ev ->
                when (ev.actionMasked) {
                    MotionEvent.ACTION_DOWN -> Core.startTalk()
                    MotionEvent.ACTION_UP, MotionEvent.ACTION_CANCEL -> Core.stopTalk()
                }
                true
            }
        }
        setTalking(false)
    }

    private fun overlayParams(w: Int, h: Int, flags: Int, gravity: Int = Gravity.TOP or Gravity.START, y: Int = 0) =
        WindowManager.LayoutParams(w, h, WindowManager.LayoutParams.TYPE_ACCESSIBILITY_OVERLAY, flags, PixelFormat.TRANSLUCENT)
            .also { it.gravity = gravity; it.y = y }

    private fun addRing() = wm.addView(ring, overlayParams(-1, -1, notTouchable))

    private fun addCaption() = wm.addView(
        caption,
        overlayParams(-2, -2, notTouchable, Gravity.TOP or Gravity.CENTER_HORIZONTAL, svc.dp(54f).toInt())
            .also { it.width = (svc.resources.displayMetrics.widthPixels - svc.dp(24f)).toInt() },
    )

    private fun addTalk() = wm.addView(
        talk,
        overlayParams(
            -2, -2,
            WindowManager.LayoutParams.FLAG_NOT_FOCUSABLE or WindowManager.LayoutParams.FLAG_LAYOUT_IN_SCREEN,
            Gravity.BOTTOM or Gravity.CENTER_HORIZONTAL, svc.dp(96f).toInt(),
        ),
    )

    fun show() {
        if (active) return
        active = true
        addRing(); addCaption(); addTalk()
    }

    fun hide() {
        if (!active) return
        active = false
        hideFreeze()
        runCatching { wm.removeView(talk) }
        runCatching { wm.removeView(caption) }
        runCatching { wm.removeView(ring) }
        caption.visibility = View.GONE
        ring.target = null
    }

    fun setTarget(rect: Rect?, level: Int) { ring.level = level; ring.target = rect }
    fun flash() = ring.flash()

    fun setCaption(text: String?) {
        if (text.isNullOrBlank()) { caption.visibility = View.GONE; return }
        caption.text = text
        caption.visibility = View.VISIBLE
        runCatching { wm.updateViewLayout(caption, caption.layoutParams) }
    }

    fun setTalkLabel(label: String) { talk.text = label }

    fun setTalking(on: Boolean) {
        talk.background = GradientDrawable().apply {
            setColor(if (on) Color.rgb(220, 70, 20) else Color.rgb(61, 79, 214))
            cornerRadius = svc.dp(40f)
        }
    }

    /** The calm "stop, family is being called" screen. It really blocks touches to the app underneath. */
    fun showFreeze(title: String, body: String) {
        if (!active) return
        hideFreeze()
        val box = LinearLayout(svc).apply {
            orientation = LinearLayout.VERTICAL
            gravity = Gravity.CENTER
            setBackgroundColor(Color.rgb(233, 237, 255))
            setPadding(svc.dp(32f).toInt(), 0, svc.dp(32f).toInt(), 0)
            isClickable = true
        }
        box.addView(TextView(svc).apply {
            text = title; gravity = Gravity.CENTER; setTextColor(Color.rgb(27, 34, 80))
            setTextSize(TypedValue.COMPLEX_UNIT_SP, 32f); typeface = Typeface.DEFAULT_BOLD
        })
        box.addView(TextView(svc).apply {
            text = body; gravity = Gravity.CENTER; setTextColor(Color.rgb(58, 65, 102))
            setTextSize(TypedValue.COMPLEX_UNIT_SP, 22f); setPadding(0, svc.dp(18f).toInt(), 0, 0)
        })
        freezeView = box
        wm.addView(
            box,
            overlayParams(-1, -1, WindowManager.LayoutParams.FLAG_NOT_FOCUSABLE or
                WindowManager.LayoutParams.FLAG_LAYOUT_IN_SCREEN or WindowManager.LayoutParams.FLAG_LAYOUT_NO_LIMITS),
        )
        // keep the caption and the talk button above the freeze screen
        runCatching { wm.removeView(caption) }; addCaption()
        runCatching { wm.removeView(talk) }; addTalk()
    }

    fun hideFreeze() {
        freezeView?.let { runCatching { wm.removeView(it) } }
        freezeView = null
    }
}
