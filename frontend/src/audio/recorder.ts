import { noiseMixer } from './noise.ts'
import { concat, encodeWav, resample, TARGET_RATE } from './wav.ts'

// Records the microphone in the browser and returns a 16 kHz mono WAV. Hold-to-talk: start() on press, stop() on release.
// Uses an AudioWorklet loaded from a Blob (no extra file to serve).

const WORKLET_SOURCE = `
class Capture extends AudioWorkletProcessor {
  process(inputs) {
    const channel = inputs[0] && inputs[0][0]
    if (channel && channel.length) this.port.postMessage(channel.slice(0))
    return true
  }
}
registerProcessor('merabeta-capture', Capture)
`

export class Recorder {
  private stream: MediaStream | null = null
  private context: AudioContext | null = null
  private node: AudioWorkletNode | null = null
  private source: MediaStreamAudioSourceNode | null = null
  private chunks: Float32Array[] = []
  private starting: Promise<void> | null = null
  private cancelled = false
  private raw = false
  /** loudness (RMS, 0..1) of the most recent audio, for a level meter */
  level = 0

  /** Resolves when the microphone is live. Rejects if permission is denied or there is no microphone. */
  start(options: { raw?: boolean } = {}): Promise<void> {
    this.cancelled = false
    this.raw = options.raw === true
    this.level = 0
    this.chunks = []
    this.starting = this.open()
    return this.starting
  }

  private async open(): Promise<void> {
    if (!navigator.mediaDevices?.getUserMedia) throw new Error('no_microphone_api')
    // Raw (the Record page): no echo cancelling or noise suppression, so your own files hold the plain voice.
    const stream = await navigator.mediaDevices.getUserMedia({
      audio: this.raw
        ? { channelCount: 1, echoCancellation: false, noiseSuppression: false, autoGainControl: true }
        : { channelCount: 1, echoCancellation: true, noiseSuppression: true },
    })
    if (this.cancelled) {
      stream.getTracks().forEach((t) => t.stop())
      return
    }
    const context = new AudioContext()
    const url = URL.createObjectURL(new Blob([WORKLET_SOURCE], { type: 'text/javascript' }))
    try {
      await context.audioWorklet.addModule(url)
    } finally {
      URL.revokeObjectURL(url)
    }
    const source = context.createMediaStreamSource(stream)
    const node = new AudioWorkletNode(context, 'merabeta-capture', { numberOfInputs: 1, numberOfOutputs: 0 })
    node.port.onmessage = (e: MessageEvent<Float32Array>) => {
      this.chunks.push(e.data)
      let sum = 0
      for (let i = 0; i < e.data.length; i++) sum += e.data[i] * e.data[i]
      this.level = Math.sqrt(sum / e.data.length)
    }
    source.connect(node)
    if (context.state === 'suspended') await context.resume()
    this.stream = stream
    this.context = context
    this.source = source
    this.node = node
    if (this.cancelled) await this.teardown()
  }

  /** Stops recording and returns the WAV (null if nothing was recorded or it was cancelled). */
  async stop(): Promise<{ wav: ArrayBuffer; seconds: number; rate: number } | null> {
    this.cancelled = true
    try {
      await this.starting
    } catch {
      return null
    }
    const rate = this.context?.sampleRate ?? TARGET_RATE
    await this.teardown()
    const samples = concat(this.chunks)
    this.chunks = []
    if (samples.length === 0) return null
    if (this.raw) {
      // Your own voice files: full quality (up to 44.1 kHz), and NEVER with the household-noise test mixed in.
      const outRate = Math.min(rate, 44100)
      const out = resample(samples, rate, outRate)
      return { wav: encodeWav(out, outRate), seconds: out.length / outRate, rate: outRate }
    }
    // The household-noise test (demo panel) adds its noise here, BEFORE the recording goes to speech-to-text.
    const mono16k = noiseMixer.mixInto(resample(samples, rate, TARGET_RATE))
    return { wav: encodeWav(mono16k, TARGET_RATE), seconds: mono16k.length / TARGET_RATE, rate: TARGET_RATE }
  }

  /** Release the microphone without producing audio. */
  async cancel(): Promise<void> {
    this.cancelled = true
    try {
      await this.starting
    } catch {
      /* nothing to release */
    }
    await this.teardown()
    this.chunks = []
  }

  private async teardown(): Promise<void> {
    this.node?.port.close()
    this.source?.disconnect()
    this.node?.disconnect()
    this.stream?.getTracks().forEach((t) => t.stop())
    const context = this.context
    this.node = this.source = this.stream = this.context = null
    if (context && context.state !== 'closed') await context.close().catch(() => undefined)
  }
}
