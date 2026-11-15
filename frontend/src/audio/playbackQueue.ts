// Plays the helper's lines ONE AT A TIME, never overlapping. Audio is fetched as soon as a line is queued
// (so the next line is ready), but playback only starts when the line before it has finished.
//
// If a line's audio cannot be fetched or the browser blocks autoplay, the caption still advances after a
// reading pause, so Mom is never left looking at a stale caption.

export interface QueueItem {
  id: string
  url: string
  text: string
  lineId: string | null
  reason: string
  /** free label carried through to onStart (the family queue uses it for the contact id) */
  tag?: string
}

export interface QueueEvents {
  /** A line begins (audible or not): show its caption. */
  onStart: (item: QueueItem) => void
  /** true while a line is playing or waiting to play */
  onBusy: (busy: boolean) => void
  /** true when the browser refused to play audio until the user touches the page */
  onBlocked: (blocked: boolean) => void
}

const MIN_READ_MS = 1800
const PER_CHAR_MS = 55

export class PlaybackQueue {
  private items: { item: QueueItem; blob: Promise<string | null> }[] = []
  private running = false
  private generation = 0
  private audio: HTMLAudioElement | null = null
  private finishCurrent: (() => void) | null = null
  private blocked = false
  private urls: string[] = []

  private readonly events: QueueEvents

  constructor(events: QueueEvents) {
    this.events = events
  }

  enqueue(item: QueueItem): void {
    const blob = fetch(item.url)
      .then((r) => (r.ok ? r.blob() : null))
      .then((b) => {
        if (!b) return null
        const url = URL.createObjectURL(b)
        this.urls.push(url)
        return url
      })
      .catch(() => null)
    this.items.push({ item, blob })
    if (!this.running) void this.run()
  }

  /** Stop what is playing and forget everything waiting (a new thing happened; old lines are stale). */
  clear(): void {
    this.generation++
    this.items = []
    this.audio?.pause()
    this.finishCurrent?.()
    this.audio = null
    this.finishCurrent = null
    if (this.running) {
      this.running = false
      this.events.onBusy(false)
    }
    this.revokeUrls()
  }

  /** Call from any user gesture. Lets the next line play if autoplay was blocked. */
  unlock(): void {
    if (this.blocked) {
      this.blocked = false
      this.events.onBlocked(false)
    }
  }

  dispose(): void {
    this.clear()
  }

  private revokeUrls(): void {
    // URLs of lines that may still be playing are revoked later with the next batch; keep the list short.
    if (this.urls.length > 40) {
      for (const u of this.urls.splice(0, this.urls.length - 10)) URL.revokeObjectURL(u)
    }
  }

  private async run(): Promise<void> {
    const generation = ++this.generation
    this.running = true
    this.events.onBusy(true)
    while (this.items.length > 0) {
      const next = this.items.shift()!
      this.events.onStart(next.item)
      const url = await next.blob
      if (generation !== this.generation) return
      await this.playOne(next.item, url, generation)
      if (generation !== this.generation) return
    }
    this.running = false
    this.events.onBusy(false)
  }

  private async playOne(item: QueueItem, url: string | null, generation: number): Promise<void> {
    const readingPause = () => new Promise<void>((resolve) => {
      const timer = setTimeout(resolve, Math.max(MIN_READ_MS, item.text.length * PER_CHAR_MS))
      this.finishCurrent = () => {
        clearTimeout(timer)
        resolve()
      }
    })
    if (!url) {
      await readingPause()
      return
    }
    const audio = new Audio(url)
    this.audio = audio
    const played = await new Promise<boolean>((resolve) => {
      this.finishCurrent = () => resolve(true)
      audio.onended = () => resolve(true)
      audio.onerror = () => resolve(false)
      audio.play().catch((e: unknown) => {
        if (e instanceof DOMException && e.name === 'NotAllowedError' && generation === this.generation) {
          this.blocked = true
          this.events.onBlocked(true)
        }
        resolve(false)
      })
    })
    if (!played && generation === this.generation) await readingPause()
  }
}
