import type { ServerInfo } from '../types/api'

/** One sentence on where speech is processed, from the backend's /health answer. */
export function processingText(info: ServerInfo | null, demo: boolean): string {
  if (demo) return 'Demo mode: no audio leaves this browser tab and the text is sample text.'
  if (!info) return 'The backend did not say where speech is processed. Depending on its configuration, audio may be sent to a cloud service (Groq).'
  if (info.cloud) {
    return 'This backend uses Groq, a cloud service: audio parts and transcript text are sent to Groq for speech recognition, translation, the summary and answers to your questions about the meeting, under Groq’s own terms.'
  }
  return 'Speech recognition, translation, the summary and answers to questions run on the computer that runs the backend. No cloud AI service is used.'
}

const ACK_PREFIX = 'meeting-translator:privacy-ack:'

/** The privacy notice is confirmed once per processing location; a change (e.g. Groq enabled) asks again. */
export function ackKey(info: ServerInfo | null, demo: boolean): string {
  return ACK_PREFIX + (demo ? 'demo' : info?.cloud === false ? 'local' : 'cloud')
}

export function readAck(key: string): boolean {
  try {
    return window.localStorage.getItem(key) === 'yes'
  } catch {
    return false
  }
}

export function writeAck(key: string, value: boolean): void {
  try {
    if (value) window.localStorage.setItem(key, 'yes')
    else window.localStorage.removeItem(key)
  } catch {
    /* storage blocked: the page keeps the answer in memory */
  }
}
