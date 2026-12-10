import type { MeetingPhase } from './meetingMachine'

/**
 * What the neural core shows. Derived only from real events: the meeting
 * phase (microphone / session lifecycle), parts still being processed by the
 * backend, and the summary request. Nothing here is simulated.
 *
 * The backend recognises and translates each part in one request, so the UI
 * cannot tell the two steps apart; a part in flight is shown as
 * "transcribing and translating" instead of inventing separate stages.
 */
export type CoreState = 'standby' | 'starting' | 'listening' | 'processing' | 'summarizing' | 'paused' | 'error'

export type SummaryActivity = 'idle' | 'generating'

export interface CoreView {
  state: CoreState
  label: string
  detail: string
}

function partsText(n: number): string {
  return `${n} part${n === 1 ? '' : 's'}`
}

export function coreView(phase: MeetingPhase, pending: number, summary: SummaryActivity = 'idle'): CoreView {
  switch (phase) {
    case 'requesting-permission':
      return { state: 'starting', label: 'Awaiting microphone', detail: 'Allow access in the browser prompt' }
    case 'recording':
      return {
        state: 'listening',
        label: 'Listening',
        detail: pending > 0 ? `Transcribing and translating ${partsText(pending)}` : 'Microphone on',
      }
    case 'paused':
      return { state: 'paused', label: 'Paused', detail: pending > 0 ? `Finishing ${partsText(pending)}` : 'Microphone off' }
    case 'stopping':
      return { state: 'processing', label: 'Processing audio', detail: 'Stopping the microphone' }
    case 'processing':
      return {
        state: 'processing',
        label: 'Processing audio',
        detail: pending > 0 ? `Transcribing and translating ${partsText(pending)}` : 'Saving the meeting',
      }
    case 'error':
      return { state: 'error', label: 'Attention needed', detail: 'See the message below' }
    case 'completed':
      return summary === 'generating'
        ? { state: 'summarizing', label: 'Generating summary', detail: 'Writing it from the transcript' }
        : { state: 'standby', label: 'System ready', detail: 'Meeting saved' }
    case 'idle':
    default:
      return { state: 'standby', label: 'System ready', detail: 'Microphone off' }
  }
}
