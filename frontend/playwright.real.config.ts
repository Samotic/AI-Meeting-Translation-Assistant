import { defineConfig, devices } from '@playwright/test'

// End-to-end tests against a REAL backend (speech recognition, translation,
// summary) with Chrome playing an audio file as the microphone.
// They do not start any server: see docs/LIVE_MEETING_MVP.md ("Real end-to-end
// tests") for the backend configurations each tag needs.
//
//   E2E_BASE_URL   frontend built for that backend (default http://localhost:5180)
//   E2E_SPEECH     WAV file with English speech (required for speech tests)
//   E2E_SILENCE    WAV file with silence
//   E2E_STATE_DIR  folder for saved browser state between runs (meeting tokens)
const speech = process.env.E2E_SPEECH ?? ''
const silence = process.env.E2E_SILENCE ?? ''
const fakeMic = (file: string) => ['--use-fake-ui-for-media-stream', '--use-fake-device-for-media-stream', `--use-file-for-fake-audio-capture=${file}`]

export default defineConfig({
  testDir: './e2e-real',
  timeout: 240_000,
  workers: 1,
  reporter: 'list',
  use: {
    ...devices['Desktop Chrome'],
    viewport: { width: 1366, height: 900 },
    baseURL: process.env.E2E_BASE_URL ?? 'http://localhost:5180',
    launchOptions: { executablePath: process.env.PW_CHROMIUM_PATH || undefined },
  },
  projects: [
    { name: 'speech', grepInvert: /@silence|@nomic/, use: { permissions: ['microphone'], launchOptions: { args: fakeMic(speech) } } },
    { name: 'silence', grep: /@silence/, use: { permissions: ['microphone'], launchOptions: { args: fakeMic(silence) } } },
    // No fake permission UI and no granted permission: Chrome denies the microphone.
    { name: 'nomic', grep: /@nomic/, use: { permissions: [], launchOptions: { args: ['--use-fake-device-for-media-stream', '--deny-permission-prompts'] } } },
  ],
})
