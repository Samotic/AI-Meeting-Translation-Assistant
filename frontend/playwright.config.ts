import { defineConfig, devices } from '@playwright/test'

// End-to-end tests run against the explicitly labelled demo adapter
// (VITE_API_MODE=mock) with Chrome's fake microphone. They check the UI flow,
// not real speech recognition or translation.
export default defineConfig({
  testDir: './e2e',
  timeout: 60_000,
  reporter: 'list',
  use: {
    baseURL: 'http://localhost:5174',
    permissions: ['microphone'],
    launchOptions: {
      args: ['--use-fake-ui-for-media-stream', '--use-fake-device-for-media-stream'],
      // Optional: point to an existing Chrome instead of `npx playwright install chromium`.
      executablePath: process.env.PW_CHROMIUM_PATH || undefined,
    },
  },
  projects: [
    { name: 'desktop', use: { ...devices['Desktop Chrome'], viewport: { width: 1366, height: 900 } } },
    { name: 'mobile', use: { ...devices['Desktop Chrome'], viewport: { width: 375, height: 800 }, isMobile: false } },
  ],
  webServer: {
    command: 'npx vite --mode mock --port 5174 --strictPort',
    env: { VITE_SEGMENT_MS: '3000' },
    url: 'http://localhost:5174',
    reuseExistingServer: false,
  },
})
