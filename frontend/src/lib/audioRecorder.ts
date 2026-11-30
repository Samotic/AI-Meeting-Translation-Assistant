/**
 * Records the microphone as a series of standalone audio files.
 *
 * docs/asr/integration.md (T04) requires every uploaded chunk to be a
 * complete file. MediaRecorder.start(timeslice) only puts the container
 * header in the first blob, so instead one MediaRecorder is started per
 * chunk and stopped when the chunk is full.
 */

export interface AudioChunk {
  blob: Blob
  /** 1, 2, 3 … in recording order. */
  sequence: number
  /** Recording time (pauses excluded) at which the chunk starts, in ms. */
  startMs: number
  durationMs: number
}

export type MicrophoneErrorKind =
  | 'unsupported'
  | 'insecure-context'
  | 'permission-denied'
  | 'no-device'
  | 'device-busy'
  | 'unknown'

export class MicrophoneError extends Error {
  readonly kind: MicrophoneErrorKind
  constructor(kind: MicrophoneErrorKind, message: string) {
    super(message)
    this.name = 'MicrophoneError'
    this.kind = kind
  }
}

const MIME_CANDIDATES = [
  'audio/webm;codecs=opus',
  'audio/webm',
  'audio/ogg;codecs=opus',
  'audio/mp4',
]

/** Pick a format the browser can record and the backend accepts (webm, ogg, mp4). */
export function pickMimeType(isSupported: (t: string) => boolean = (t) => MediaRecorder.isTypeSupported(t)): string | undefined {
  try {
    return MIME_CANDIDATES.find((t) => isSupported(t))
  } catch {
    return undefined // let the browser choose
  }
}

/** Explain why recording cannot start, or return null if it can. */
export function checkRecordingSupport(win: Window = window): MicrophoneError | null {
  if (!win.isSecureContext) {
    return new MicrophoneError(
      'insecure-context',
      'The microphone only works on https:// pages or on localhost. Open the app through http://localhost or an https address.',
    )
  }
  if (!win.navigator.mediaDevices?.getUserMedia || typeof (win as unknown as { MediaRecorder?: unknown }).MediaRecorder === 'undefined') {
    return new MicrophoneError(
      'unsupported',
      'This browser cannot record audio. Use a recent version of Chrome, Edge, Firefox or Safari.',
    )
  }
  return null
}

/** Turn a getUserMedia error into a message the user can act on. */
export function toMicrophoneError(err: unknown): MicrophoneError {
  if (err instanceof MicrophoneError) return err
  const name = err instanceof DOMException || err instanceof Error ? err.name : ''
  switch (name) {
    case 'NotAllowedError':
    case 'SecurityError':
      return new MicrophoneError(
        'permission-denied',
        'Microphone access was blocked. Click the lock or microphone icon in the address bar, allow the microphone for this site, then try again.',
      )
    case 'NotFoundError':
    case 'OverconstrainedError':
      return new MicrophoneError('no-device', 'No microphone was found. Connect a microphone and try again.')
    case 'NotReadableError':
    case 'AbortError':
      return new MicrophoneError(
        'device-busy',
        'The microphone could not be started. It may be in use by another app; close that app and try again.',
      )
    default:
      return new MicrophoneError('unknown', 'The microphone could not be started. Please try again.')
  }
}

export interface SegmentRecorderOptions {
  segmentMs: number
  onChunk: (chunk: AudioChunk) => void
  /** Called if the microphone disappears while recording (unplugged, revoked). */
  onDeviceLost?: () => void
  /** Chunks shorter than this (e.g. a pause right after a chunk boundary) are dropped. */
  minChunkMs?: number
  now?: () => number
}

export class SegmentRecorder {
  private readonly opts: Required<Omit<SegmentRecorderOptions, 'onDeviceLost'>> & Pick<SegmentRecorderOptions, 'onDeviceLost'>
  private stream: MediaStream | null = null
  private audioContext: AudioContext | null = null
  private analyser: AnalyserNode | null = null
  private recorder: MediaRecorder | null = null
  private rotateTimer: ReturnType<typeof setTimeout> | null = null
  private pendingStops: Promise<void>[] = []
  private sequence = 0
  private activeMs = 0
  private runningSince: number | null = null
  private released = false
  readonly mimeType: string | undefined

  constructor(options: SegmentRecorderOptions) {
    this.opts = {
      minChunkMs: 500,
      now: () => performance.now(),
      ...options,
    }
    this.mimeType = pickMimeType()
  }

  /** Ask for the microphone. Must be called from a user action. */
  async open(): Promise<void> {
    const unsupported = checkRecordingSupport()
    if (unsupported) throw unsupported
    try {
      this.stream = await navigator.mediaDevices.getUserMedia({
        audio: { echoCancellation: true, noiseSuppression: true, channelCount: 1 },
      })
    } catch (err) {
      throw toMicrophoneError(err)
    }
    if (this.released) {
      // The page was closed while the permission prompt was open.
      this.stopTracks()
      return
    }
    for (const track of this.stream.getAudioTracks()) {
      track.addEventListener('ended', this.handleTrackEnded)
    }
    try {
      const Ctx = window.AudioContext ?? (window as unknown as { webkitAudioContext?: typeof AudioContext }).webkitAudioContext
      if (Ctx) {
        this.audioContext = new Ctx()
        const source = this.audioContext.createMediaStreamSource(this.stream)
        this.analyser = this.audioContext.createAnalyser()
        this.analyser.fftSize = 256
        this.analyser.smoothingTimeConstant = 0.75
        source.connect(this.analyser) // not connected to the speakers
      }
    } catch {
      this.analyser = null // visualisation is optional
    }
  }

  get isOpen(): boolean {
    return !!this.stream && !this.released
  }

  get isRecording(): boolean {
    return this.runningSince != null
  }

  getAnalyser(): AnalyserNode | null {
    return this.analyser
  }

  /** Recording time so far, excluding pauses. */
  elapsedMs(): number {
    return this.activeMs + (this.runningSince != null ? this.opts.now() - this.runningSince : 0)
  }

  start(): void {
    if (!this.stream || this.released || this.runningSince != null) return
    this.runningSince = this.opts.now()
    void this.audioContext?.resume().catch(() => undefined)
    this.startChunk()
  }

  /** Stop the current chunk (it is still delivered) and stop the clock. */
  async pause(): Promise<void> {
    if (this.runningSince == null) return
    this.clearRotate()
    this.activeMs += this.opts.now() - this.runningSince
    this.runningSince = null
    this.stopChunk()
    await this.settle()
  }

  resume(): void {
    this.start()
  }

  /** Stop recording, deliver the last chunk, then release the microphone. */
  async stop(): Promise<void> {
    await this.pause()
    this.release()
  }

  /** Free the microphone and audio graph. Safe to call more than once. */
  release(): void {
    if (this.released) return
    this.released = true
    this.clearRotate()
    if (this.runningSince != null) {
      this.activeMs += this.opts.now() - this.runningSince
      this.runningSince = null
    }
    if (this.recorder && this.recorder.state !== 'inactive') {
      try {
        this.recorder.stop()
      } catch {
        /* already stopped */
      }
    }
    this.recorder = null
    this.stopTracks()
    this.analyser = null
    void this.audioContext?.close().catch(() => undefined)
    this.audioContext = null
  }

  private startChunk(): void {
    if (!this.stream) return
    const recorder = this.mimeType ? new MediaRecorder(this.stream, { mimeType: this.mimeType }) : new MediaRecorder(this.stream)
    const parts: Blob[] = []
    const startMs = this.elapsedMs()
    let resolveStop: () => void = () => undefined
    this.pendingStops.push(new Promise<void>((r) => (resolveStop = r)))

    recorder.ondataavailable = (e) => {
      if (e.data && e.data.size > 0) parts.push(e.data)
    }
    recorder.onstop = () => {
      const durationMs = Math.max(0, this.elapsedMs() - startMs)
      const blob = new Blob(parts, { type: recorder.mimeType || this.mimeType || 'audio/webm' })
      // Skip empty chunks and slivers; they would only come back as EMPTY_AUDIO / NO_SPEECH.
      // After release() (page closed) nothing is delivered.
      if (!this.released && blob.size > 0 && durationMs >= this.opts.minChunkMs) {
        this.sequence += 1
        this.opts.onChunk({ blob, sequence: this.sequence, startMs, durationMs })
      }
      resolveStop()
    }
    recorder.onerror = () => resolveStop()

    this.recorder = recorder
    recorder.start() // no timeslice: one complete file per chunk
    this.rotateTimer = setTimeout(() => this.rotate(), this.opts.segmentMs)
  }

  private stopChunk(): void {
    const r = this.recorder
    this.recorder = null
    if (r && r.state !== 'inactive') r.stop()
  }

  private rotate(): void {
    if (this.runningSince == null || this.released) return
    this.stopChunk()
    this.startChunk()
  }

  private async settle(): Promise<void> {
    const pending = this.pendingStops
    this.pendingStops = []
    await Promise.all(pending)
  }

  private clearRotate(): void {
    if (this.rotateTimer) clearTimeout(this.rotateTimer)
    this.rotateTimer = null
  }

  private stopTracks(): void {
    for (const track of this.stream?.getTracks() ?? []) {
      track.removeEventListener('ended', this.handleTrackEnded)
      track.stop()
    }
    this.stream = null
  }

  private handleTrackEnded = () => {
    if (!this.released) this.opts.onDeviceLost?.()
  }
}
