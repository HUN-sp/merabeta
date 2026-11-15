// Pure helpers for recording: mono Float32 -> 16 kHz -> 16-bit PCM WAV. No ffmpeg, no libraries.

export const TARGET_RATE = 16000

/** Linear-interpolation resample (with a box average when going down, which acts as a cheap low-pass). */
export function resample(input: Float32Array, fromRate: number, toRate: number = TARGET_RATE): Float32Array {
  if (fromRate === toRate || input.length === 0) return input
  const ratio = fromRate / toRate
  const outLength = Math.max(1, Math.floor(input.length / ratio))
  const out = new Float32Array(outLength)
  for (let i = 0; i < outLength; i++) {
    const start = i * ratio
    const end = Math.min(input.length, (i + 1) * ratio)
    if (ratio > 1) {
      let sum = 0
      let count = 0
      for (let j = Math.floor(start); j < Math.ceil(end); j++) {
        sum += input[j]
        count++
      }
      out[i] = count ? sum / count : 0
    } else {
      const j = Math.floor(start)
      const frac = start - j
      const a = input[j]
      const b = input[Math.min(input.length - 1, j + 1)]
      out[i] = a + (b - a) * frac
    }
  }
  return out
}

export function concat(chunks: Float32Array[]): Float32Array {
  let total = 0
  for (const c of chunks) total += c.length
  const out = new Float32Array(total)
  let offset = 0
  for (const c of chunks) {
    out.set(c, offset)
    offset += c.length
  }
  return out
}

/** 16-bit PCM mono WAV (44-byte header). */
export function encodeWav(samples: Float32Array, sampleRate: number = TARGET_RATE): ArrayBuffer {
  const buffer = new ArrayBuffer(44 + samples.length * 2)
  const view = new DataView(buffer)
  const writeText = (offset: number, text: string) => {
    for (let i = 0; i < text.length; i++) view.setUint8(offset + i, text.charCodeAt(i))
  }
  writeText(0, 'RIFF')
  view.setUint32(4, 36 + samples.length * 2, true)
  writeText(8, 'WAVE')
  writeText(12, 'fmt ')
  view.setUint32(16, 16, true) // fmt chunk size
  view.setUint16(20, 1, true) // PCM
  view.setUint16(22, 1, true) // mono
  view.setUint32(24, sampleRate, true)
  view.setUint32(28, sampleRate * 2, true) // byte rate
  view.setUint16(32, 2, true) // block align
  view.setUint16(34, 16, true) // bits per sample
  writeText(36, 'data')
  view.setUint32(40, samples.length * 2, true)
  let offset = 44
  for (let i = 0; i < samples.length; i++) {
    const s = Math.max(-1, Math.min(1, samples[i]))
    view.setInt16(offset, s < 0 ? s * 0x8000 : s * 0x7fff, true)
    offset += 2
  }
  return buffer
}
