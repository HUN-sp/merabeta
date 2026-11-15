package com.merabeta.helper

import android.Manifest
import android.app.Activity
import android.content.ComponentName
import android.content.Intent
import android.graphics.Color
import android.graphics.Typeface
import android.net.Uri
import android.os.Build
import android.os.Bundle
import android.provider.Settings
import android.text.InputType
import android.util.TypedValue
import android.view.Gravity
import android.view.View
import android.widget.Button
import android.widget.EditText
import android.widget.LinearLayout
import android.widget.ScrollView
import android.widget.TextView
import java.net.HttpURLConnection
import java.net.URL

/** Set-up screen: who it helps, what it can and cannot do, and the three switches the owner must turn on. */
class MainActivity : Activity() {
    private lateinit var server: EditText
    private lateinit var pack: EditText
    private lateinit var workflow: EditText
    private lateinit var checklist: TextView
    private lateinit var status: TextView
    private lateinit var toggle: Button

    private fun sp(v: Float) = TypedValue.applyDimension(TypedValue.COMPLEX_UNIT_DIP, v, resources.displayMetrics).toInt()

    private fun label(text: String, size: Float = 16f, bold: Boolean = false, color: Int = Color.rgb(40, 44, 70)) =
        TextView(this).apply {
            this.text = text
            setTextSize(TypedValue.COMPLEX_UNIT_SP, size)
            setTextColor(color)
            if (bold) typeface = Typeface.DEFAULT_BOLD
            setPadding(0, sp(8f), 0, sp(4f))
        }

    private fun button(text: String, onClick: () -> Unit) = Button(this).apply {
        this.text = text
        isAllCaps = false
        setOnClickListener { onClick() }
    }

    private fun field(hint: String, value: String) = EditText(this).apply {
        this.hint = hint
        setText(value)
        setSingleLine()
        inputType = InputType.TYPE_CLASS_TEXT or InputType.TYPE_TEXT_VARIATION_URI
    }

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        Core.init(applicationContext)
        val col = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            setPadding(sp(20f), sp(28f), sp(20f), sp(28f))
        }
        col.addView(label("MeraBeta Helper", 28f, true))
        col.addView(label(
            "A prototype that helps a parent on THEIR OWN phone. It looks at the screen and draws a red ring around " +
                "the button to press, and tells which button was pressed. It can never press, type or send anything " +
                "for anyone: Android is not even given that permission. Turn it on only on a phone whose owner agrees, " +
                "and use test messages only (no real OTPs, bank or private chats).",
        ))

        col.addView(label("1. Server address (the computer running MeraBeta, same Wi-Fi)", 16f, true))
        server = field("http://192.168.1.5:8000", Core.serverUrl)
        col.addView(server)
        col.addView(button("Check connection") { checkServer() })

        col.addView(label("2. Language pack and task", 16f, true))
        pack = field("hindi", Core.packId)
        workflow = field("parent_leave_approval", Core.workflowId)
        col.addView(pack)
        col.addView(workflow)

        col.addView(label("3. Permissions", 16f, true))
        col.addView(button("Allow microphone and notifications") { askPermissions() })
        col.addView(button("Turn on in Accessibility settings") {
            startActivity(Intent(Settings.ACTION_ACCESSIBILITY_SETTINGS))
        })
        col.addView(label(
            "If the Accessibility switch is greyed out: Settings > Apps > MeraBeta Helper > menu (three dots) > " +
                "Allow restricted settings, then try again.",
            13f,
        ))
        checklist = label("", 16f)
        col.addView(checklist)

        toggle = button("Start helper") { toggleHelper() }
        col.addView(toggle)
        status = label("", 16f, true, Color.rgb(31, 58, 138))
        col.addView(status)

        setContentView(ScrollView(this).apply { addView(col) })
        Core.onStatus = { runOnUiThread { status.text = it } }
    }

    override fun onResume() {
        super.onResume()
        refreshChecklist()
    }

    override fun onDestroy() {
        if (Core.onStatus != null) Core.onStatus = null
        super.onDestroy()
    }

    private fun accessibilityOn(): Boolean {
        val enabled = Settings.Secure.getString(contentResolver, Settings.Secure.ENABLED_ACCESSIBILITY_SERVICES) ?: return false
        val me = ComponentName(this, HelperAccessibilityService::class.java).flattenToString()
        return enabled.split(':').any { it.equals(me, ignoreCase = true) }
    }

    private fun refreshChecklist() {
        val mic = if (Core.hasMic()) "ON" else "OFF"
        val acc = if (accessibilityOn()) "ON" else "OFF"
        checklist.text = "Microphone: $mic\nAccessibility (the ring): $acc"
        toggle.text = if (Core.running) "Stop helper" else "Start helper"
    }

    private fun askPermissions() {
        val perms = mutableListOf(Manifest.permission.RECORD_AUDIO)
        if (Build.VERSION.SDK_INT >= 33) perms.add(Manifest.permission.POST_NOTIFICATIONS)
        requestPermissions(perms.toTypedArray(), 1)
    }

    override fun onRequestPermissionsResult(requestCode: Int, permissions: Array<out String>, grantResults: IntArray) {
        super.onRequestPermissionsResult(requestCode, permissions, grantResults)
        refreshChecklist()
    }

    private fun save() {
        Core.serverUrl = server.text.toString()
        Core.packId = pack.text.toString().ifBlank { "hindi" }
        Core.workflowId = workflow.text.toString().ifBlank { "parent_leave_approval" }
    }

    private fun checkServer() {
        save()
        status.text = "Checking…"
        Thread {
            val result = try {
                val c = URL(Core.httpBase() + "/api/health").openConnection() as HttpURLConnection
                c.connectTimeout = 4000
                c.readTimeout = 4000
                if (c.responseCode == 200) "Server reachable" else "Server answered ${c.responseCode}"
            } catch (e: Exception) {
                "Cannot reach the server: ${e.javaClass.simpleName}. Same Wi-Fi? Is the backend started with --host 0.0.0.0 and the firewall open?"
            }
            runOnUiThread { status.text = result }
        }.start()
    }

    private fun toggleHelper() {
        if (Core.running) {
            startService(Intent(this, KeepAliveService::class.java).setAction(KeepAliveService.ACTION_STOP))
            toggle.postDelayed({ refreshChecklist() }, 400)
            return
        }
        save()
        if (!Core.hasMic()) { status.text = "Allow the microphone first (step 3)"; return }
        if (!accessibilityOn()) status.text = "Note: Accessibility is OFF, so no red ring will show yet."
        startForegroundService(Intent(this, KeepAliveService::class.java))
        toggle.postDelayed({ refreshChecklist() }, 600)
    }
}
