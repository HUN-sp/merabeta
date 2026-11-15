package com.merabeta.helper

import android.Manifest
import android.content.Context
import android.content.pm.PackageManager
import android.media.AudioAttributes
import android.media.AudioFormat
import android.media.AudioRecord
import android.media.MediaPlayer
import android.media.MediaRecorder
import android.os.Handler
import android.os.Looper
import okhttp3.OkHttpClient
import okhttp3.Request
import okhttp3.Response
import okhttp3.WebSocket
import okhttp3.WebSocketListener
import okio.ByteString.Companion.toByteString
import org.json.JSONObject
import java.io.ByteArrayOutputStream
import java.io.File
import java.net.URLEncoder
import java.util.concurrent.TimeUnit

/** What the accessibility service shows on screen. Always called on the main thread. */
interface UiSink {
    fun refresh()                              // the step or ring size changed: look for the button again
    fun flash()                                // a wrong tap: flash the ring
    fun caption(text: String?)                 // what the helper is saying, in English
    fun talkLabel(label: String)
    fun talking(on: Boolean)
    fun freeze(title: String, body: String)
    fun unfreeze()
    fun active(on: Boolean)                    // helper started / stopped: show or hide everything
}

/** One step of the workflow as the phone needs it. The server decides the step; the phone only finds the button. */
class RealStep(
    val id: String,
    val targetId: String,
    val find: List<Needle>,
    val doneWhen: List<Needle>,
    val allow: Map<String, List<Needle>>,
    val highRisk: Boolean,
    val seq: Int,
)

/**
 * The helper's brain on the phone: one WebSocket to the MeraBeta backend, the helper's voice, the microphone.
 *
 * Zero agency: nothing in this app presses, types or swipes for anyone. It reports what the person REALLY
 * touched (`tap`) and the backend decides everything else.
 */
object Core {
    const val OTHER = "__other__"         // a tap on something that is not the target
    private const val IDLE_MS = 15_000L

    private lateinit var appCtx: Context
    private val main = Handler(Looper.getMainLooper())
    private val http: OkHttpClient by lazy {
        OkHttpClient.Builder().connectTimeout(8, TimeUnit.SECONDS).readTimeout(45, TimeUnit.SECONDS)
            .pingInterval(20, TimeUnit.SECONDS).build()
    }

    // ---- settings -----------------------------------------------------------------------------------------
    private fun prefs() = appCtx.getSharedPreferences("merabeta", Context.MODE_PRIVATE)
    var serverUrl: String
        get() = prefs().getString("server", "") ?: ""
        set(v) { prefs().edit().putString("server", v.trim().trimEnd('/')).apply() }
    var packId: String
        get() = prefs().getString("pack", "hindi") ?: "hindi"
        set(v) { prefs().edit().putString("pack", v.trim()).apply() }
    var workflowId: String
        get() = prefs().getString("workflow", "parent_leave_approval") ?: "parent_leave_approval"
        set(v) { prefs().edit().putString("workflow", v.trim()).apply() }

    // ---- live state ---------------------------------------------------------------------------------------
    @Volatile var step: RealStep? = null
    @Volatile var pointerLevel = 0
    @Volatile var frozen = false
    @Volatile var connected = false
    @Volatile var running = false
    var ui: UiSink? = null
    var onStatus: ((String) -> Unit)? = null
    private var strings: Map<String, String> = emptyMap()
    private var sessionId: String? = null
    private var socket: WebSocket? = null
    private var retry = 0
    private var stepSeq = 0

    fun init(ctx: Context) {
        if (!::appCtx.isInitialized) appCtx = ctx.applicationContext
    }

    fun hasMic() = appCtx.checkSelfPermission(Manifest.permission.RECORD_AUDIO) == PackageManager.PERMISSION_GRANTED

    private fun status(text: String) = main.post { onStatus?.invoke(text) }

    // ---- connection ---------------------------------------------------------------------------------------
    fun start() {
        if (running) return
        running = true
        retry = 0
        ui?.active(true)
        open()
    }

    fun stop() {
        running = false
        connected = false
        main.removeCallbacksAndMessages(null)
        socket?.close(1000, null)
        socket = null
        speaker.clear()
        step = null
        frozen = false
        sessionId = null
        ui?.unfreeze()
        ui?.caption(null)
        ui?.active(false)
        ui?.refresh()
        status("Stopped")
    }

    private fun wsUrl(): String? {
        var base = serverUrl.trim()
        if (base.isEmpty()) return null
        if (!base.contains("://")) base = "http://$base"
        base = base.replaceFirst("https://", "wss://").replaceFirst("http://", "ws://")
        fun enc(s: String) = URLEncoder.encode(s, "UTF-8")
        val sb = StringBuilder("$base/ws/session?client=phone&pack=${enc(packId)}&workflow=${enc(workflowId)}")
        sessionId?.let { sb.append("&session=").append(enc(it)) }
        return sb.toString()
    }

    fun httpBase(): String {
        var base = serverUrl.trim()
        if (!base.contains("://")) base = "http://$base"
        return base.trimEnd('/')
    }

    private fun open() {
        val url = wsUrl()
        if (url == null) {
            running = false
            status("Type the server address first")
            return
        }
        status("Connecting…")
        socket = http.newWebSocket(Request.Builder().url(url).build(), object : WebSocketListener() {
            override fun onOpen(webSocket: WebSocket, response: Response) {
                main.post { connected = true; retry = 0; onStatus?.invoke("Connected") }
            }

            override fun onMessage(webSocket: WebSocket, text: String) {
                val msg = runCatching { JSONObject(text) }.getOrNull() ?: return
                main.post { handle(msg) }
            }

            override fun onClosed(webSocket: WebSocket, code: Int, reason: String) = lost(webSocket)
            override fun onFailure(webSocket: WebSocket, t: Throwable, response: Response?) = lost(webSocket)
        })
    }

    private fun lost(webSocket: WebSocket) {
        main.post {
            if (webSocket !== socket) return@post
            connected = false
            if (!running) return@post
            status("Reconnecting…")
            retry++
            main.postDelayed({ if (running) open() }, minOf(5000L, 1000L * retry))
        }
    }

    // ---- messages from the backend --------------------------------------------------------------------------
    private fun handle(msg: JSONObject) {
        when (msg.optString("type")) {
            "session_ready" -> {
                sessionId = msg.optString("session_id")
                strings = msg.optJSONObject("strings")?.let { o -> o.keys().asSequence().associateWith { o.optString(it) } } ?: emptyMap()
                step = null
                frozen = false
                ui?.unfreeze()
                ui?.talkLabel(strings["ui.hold_to_talk"] ?: "Hold to talk")
                status("Ready: " + (msg.optJSONObject("workflow")?.optString("title") ?: ""))
            }
            "step_started" -> {
                val real = msg.optJSONObject("real")
                step = real?.let {
                    fun list(o: org.json.JSONArray?) = (0 until (o?.length() ?: 0)).map { i -> o!!.getString(i) }
                    val allowObj = it.optJSONObject("allow")
                    val allow = allowObj?.keys()?.asSequence()?.associateWith { k -> Matcher.needles(list(allowObj.optJSONArray(k))) } ?: emptyMap()
                    RealStep(
                        id = msg.optString("step_id"), targetId = msg.optString("target_element_id"),
                        find = Matcher.needles(list(it.optJSONArray("find"))),
                        doneWhen = Matcher.needles(list(it.optJSONArray("done_when"))),
                        allow = allow, highRisk = msg.optBoolean("high_risk"), seq = ++stepSeq,
                    )
                }
                pointerLevel = 0
                if (real == null) status("This step has no real-phone rule")
                ui?.refresh()
            }
            "pointer_pulse" -> {
                pointerLevel = when (msg.optString("size")) { "large" -> 1; "xlarge" -> 2; else -> 0 }
                ui?.refresh()
                if (msg.optString("reason") in setOf("wrong_tap", "refusal")) ui?.flash()
            }
            "speak" -> if (msg.optString("audience") == "mom") {
                val caption = msg.optString("caption").ifBlank { msg.optString("text") }
                speaker.enqueue(msg.optString("audio_url"), caption)
            }
            "freeze" -> {
                frozen = true
                ui?.freeze(msg.optString("title"), msg.optString("body"))
            }
            "unfreeze" -> { frozen = false; ui?.unfreeze() }
            "workflow_completed" -> { step = null; ui?.refresh() }
            "transcript" -> status("Heard: " + msg.optString("text"))
            "error" -> status("Problem: " + msg.optString("code"))
        }
    }

    // ---- what the person really did (the ONLY things sent upward) -------------------------------------------
    fun tap(elementId: String) {
        if (!connected || frozen) return
        speaker.clear()
        cancelIdle()
        socket?.send(JSONObject().put("type", "tap").put("element_id", elementId).toString())
    }

    private fun sendHesitate() {
        if (!connected || frozen || step == null) return
        socket?.send(JSONObject().put("type", "hesitate").put("seconds", IDLE_MS / 1000.0).toString())
    }

    // ---- idle: "she has not touched anything for a while" ---------------------------------------------------
    private val idleTask = Runnable { sendHesitate() }
    fun cancelIdle() = main.removeCallbacks(idleTask)
    private fun armIdle() { cancelIdle(); if (running && connected && !frozen) main.postDelayed(idleTask, IDLE_MS) }
    fun userActive() = cancelIdle()

    // ---- the helper's voice -------------------------------------------------------------------------------
    private val speaker by lazy {
        Speaker(
            ctx = appCtx, http = http, main = main, base = { httpBase() },
            onCaption = { ui?.caption(it) },
            onIdle = { armIdle() },
        )
    }

    // ---- hold to talk -------------------------------------------------------------------------------------
    private val recorder = Recorder()
    private var talking = false

    fun startTalk() {
        if (!connected) { status("Not connected"); return }
        if (!hasMic()) { status("Allow the microphone in the helper app first"); return }
        speaker.clear()
        cancelIdle()
        if (recorder.start()) {
            talking = true
            ui?.talking(true)
            ui?.talkLabel(strings["ui.listening"] ?: "Listening…")
        } else {
            status("Could not open the microphone")
        }
    }

    fun stopTalk() {
        if (!talking) return
        talking = false
        val pcm = recorder.stop()
        ui?.talking(false)
        ui?.talkLabel(strings["ui.hold_to_talk"] ?: "Hold to talk")
        if (pcm.size < 16000 * 2 * 4 / 10) { armIdle(); return }       // under 0.4 s: ignore
        ui?.caption(strings["ui.thinking"] ?: "Thinking…")
        socket?.send(wav(pcm, 16000).toByteString())
    }

    private fun wav(pcm: ByteArray, rate: Int): ByteArray {
        val out = ByteArrayOutputStream(44 + pcm.size)
        fun le32(v: Int) = byteArrayOf(v.toByte(), (v shr 8).toByte(), (v shr 16).toByte(), (v shr 24).toByte())
        fun le16(v: Int) = byteArrayOf(v.toByte(), (v shr 8).toByte())
        out.write("RIFF".toByteArray()); out.write(le32(36 + pcm.size)); out.write("WAVE".toByteArray())
        out.write("fmt ".toByteArray()); out.write(le32(16)); out.write(le16(1)); out.write(le16(1))
        out.write(le32(rate)); out.write(le32(rate * 2)); out.write(le16(2)); out.write(le16(16))
        out.write("data".toByteArray()); out.write(le32(pcm.size)); out.write(pcm)
        return out.toByteArray()
    }
}

/** Plays the helper's lines one at a time. Anything the person does stops it and drops the queue. */
class Speaker(
    private val ctx: Context,
    private val http: OkHttpClient,
    private val main: Handler,
    private val base: () -> String,
    private val onCaption: (String?) -> Unit,
    private val onIdle: () -> Unit,
) {
    private class Item(val url: String, val caption: String)

    private val queue = ArrayDeque<Item>()
    private var player: MediaPlayer? = null
    private var busy = false
    private var generation = 0

    fun enqueue(url: String, caption: String) = main.post {
        queue.add(Item(url, caption))
        if (!busy) next()
    }

    fun clear() = main.post {
        generation++
        queue.clear()
        stopPlayer()
        busy = false
    }

    private fun stopPlayer() {
        player?.let { runCatching { it.stop() }; it.release() }
        player = null
    }

    private fun next() {
        val item = queue.removeFirstOrNull()
        if (item == null) { busy = false; onIdle(); return }
        busy = true
        val gen = generation
        onCaption(item.caption)
        Thread {
            val file = runCatching { download(item.url) }.getOrNull()
            main.post {
                if (gen != generation) { file?.delete(); return@post }
                if (file == null) next() else play(file, gen)
            }
        }.start()
    }

    private fun download(path: String): File {
        val url = if (path.startsWith("http")) path else base() + path
        http.newCall(Request.Builder().url(url).build()).execute().use { r ->
            if (!r.isSuccessful) error("speech ${r.code}")
            val f = File.createTempFile("line", ".wav", ctx.cacheDir)
            f.outputStream().use { out -> r.body!!.byteStream().copyTo(out) }
            return f
        }
    }

    private fun play(file: File, gen: Int) {
        val done = {
            file.delete()
            if (gen == generation) { stopPlayer(); next() }
        }
        try {
            val p = MediaPlayer()
            p.setAudioAttributes(AudioAttributes.Builder().setUsage(AudioAttributes.USAGE_MEDIA)
                .setContentType(AudioAttributes.CONTENT_TYPE_SPEECH).build())
            p.setDataSource(file.path)
            p.setOnCompletionListener { done() }
            p.setOnErrorListener { _, _, _ -> done(); true }
            p.prepare()
            player = p
            p.start()
        } catch (e: Exception) {
            done()
        }
    }
}

/** 16 kHz mono microphone capture for hold-to-talk. At most 28 s (the speech service takes 30 s). */
class Recorder {
    private var rec: AudioRecord? = null
    private var thread: Thread? = null
    private val data = ByteArrayOutputStream()
    @Volatile var isOn = false
        private set

    fun start(): Boolean {
        val rate = 16000
        val min = AudioRecord.getMinBufferSize(rate, AudioFormat.CHANNEL_IN_MONO, AudioFormat.ENCODING_PCM_16BIT)
        val r = try {
            AudioRecord(MediaRecorder.AudioSource.MIC, rate, AudioFormat.CHANNEL_IN_MONO, AudioFormat.ENCODING_PCM_16BIT, maxOf(min, rate))
        } catch (e: Exception) { return false }
        if (r.state != AudioRecord.STATE_INITIALIZED) { r.release(); return false }
        synchronized(data) { data.reset() }
        isOn = true
        r.startRecording()
        rec = r
        thread = Thread {
            val buf = ByteArray(4096)
            while (isOn) {
                val n = r.read(buf, 0, buf.size)
                if (n > 0) synchronized(data) {
                    data.write(buf, 0, n)
                    if (data.size() >= rate * 2 * 28) isOn = false
                }
            }
        }.also { it.start() }
        return true
    }

    fun stop(): ByteArray {
        isOn = false
        thread?.join(600)
        rec?.let { runCatching { it.stop() }; it.release() }
        rec = null
        return synchronized(data) { data.toByteArray() }
    }
}
