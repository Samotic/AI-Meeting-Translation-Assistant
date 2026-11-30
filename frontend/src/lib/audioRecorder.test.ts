import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { SegmentRecorder, checkRecordingSupport, pickMimeType, toMicrophoneError, type AudioChunk } from './audioRecorder'

// Minimal fakes for the browser media APIs (simulated coverage, no real audio).
class FakeTrack extends EventTarget {
  stopped = false
  stop() {
    this.stopped = true
  }
}
class FakeStream {
  track = new FakeTrack()
  getAudioTracks() {
    return [this.track]
  }
  getTracks() {
    return [this.track]
  }
}
class FakeRecorder {
  static instances: FakeRecorder[] = []
  static isTypeSupported = (t: string) => t === 'audio/webm;codecs=opus'
  state: 'inactive' | 'recording' = 'inactive'
  mimeType: string
  ondataavailable: ((e: { data: Blob }) => void) | null = null
  onstop: (() => void) | null = null
  onerror: (() => void) | null = null
  constructor(_stream: unknown, opts?: { mimeType?: string }) {
    this.mimeType = opts?.mimeType ?? 'audio/webm'
    FakeRecorder.instances.push(this)
  }
  start() {
    this.state = 'recording'
  }
  stop() {
    this.state = 'inactive'
    this.ondataavailable?.({ data: new Blob(['audio-bytes'], { type: this.mimeType }) })
    queueMicrotask(() => this.onstop?.())
  }
}

let now = 0
let stream: FakeStream

beforeEach(() => {
  vi.useFakeTimers()
  now = 0
  FakeRecorder.instances = []
  stream = new FakeStream()
  vi.stubGlobal('MediaRecorder', FakeRecorder)
  vi.stubGlobal('isSecureContext', true)
  Object.defineProperty(navigator, 'mediaDevices', {
    configurable: true,
    value: { getUserMedia: vi.fn(async () => stream) },
  })
})
afterEach(() => {
  vi.useRealTimers()
  vi.unstubAllGlobals()
})

function makeRecorder(chunks: AudioChunk[], extra: { onDeviceLost?: () => void } = {}) {
  return new SegmentRecorder({ segmentMs: 1000, onChunk: (c) => chunks.push(c), now: () => now, ...extra })
}

async function advance(ms: number) {
  now += ms
  await vi.advanceTimersByTimeAsync(ms)
}

describe('SegmentRecorder', () => {
  it('records one standalone recorder per chunk with increasing sequence numbers', async () => {
    const chunks: AudioChunk[] = []
    const rec = makeRecorder(chunks)
    await rec.open()
    rec.start()
    await advance(1000)
    await advance(1000)
    await advance(400)
    await rec.stop()
    expect(FakeRecorder.instances).toHaveLength(3)
    expect(FakeRecorder.instances[0].mimeType).toBe('audio/webm;codecs=opus')
    expect(chunks.map((c) => c.sequence)).toEqual([1, 2])
    expect(chunks.map((c) => c.startMs)).toEqual([0, 1000])
    // The last 400 ms part is shorter than minChunkMs (500) and is dropped.
    expect(stream.track.stopped).toBe(true)
  })

  it('excludes paused time from timestamps and flushes on pause', async () => {
    const chunks: AudioChunk[] = []
    const rec = makeRecorder(chunks)
    await rec.open()
    rec.start()
    await advance(700)
    await rec.pause()
    expect(chunks).toHaveLength(1)
    expect(chunks[0].durationMs).toBe(700)
    now += 5000 // paused for 5 s
    rec.resume()
    await advance(800)
    await rec.stop()
    expect(chunks[1].startMs).toBe(700)
    expect(rec.elapsedMs()).toBe(1500)
  })

  it('delivers nothing after release and reports a lost device', async () => {
    const chunks: AudioChunk[] = []
    const lost = vi.fn()
    const rec = makeRecorder(chunks, { onDeviceLost: lost })
    await rec.open()
    rec.start()
    stream.track.dispatchEvent(new Event('ended'))
    expect(lost).toHaveBeenCalledOnce()
    await advance(800)
    rec.release()
    await vi.runAllTimersAsync()
    expect(chunks).toHaveLength(0)
    expect(stream.track.stopped).toBe(true)
  })
})

describe('microphone errors', () => {
  it('explains permission and device problems', () => {
    expect(toMicrophoneError(new DOMException('x', 'NotAllowedError')).kind).toBe('permission-denied')
    expect(toMicrophoneError(new DOMException('x', 'NotFoundError')).kind).toBe('no-device')
    expect(toMicrophoneError(new DOMException('x', 'NotReadableError')).kind).toBe('device-busy')
    expect(toMicrophoneError(new Error('?')).kind).toBe('unknown')
  })
  it('detects insecure pages', () => {
    expect(checkRecordingSupport({ isSecureContext: false } as unknown as Window)?.kind).toBe('insecure-context')
  })
  it('chooses the first supported format', () => {
    expect(pickMimeType((t) => t === 'audio/mp4')).toBe('audio/mp4')
    expect(pickMimeType(() => false)).toBeUndefined()
  })
})
