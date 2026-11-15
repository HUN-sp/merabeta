import path from 'node:path'
import { defineConfig } from '@playwright/test'

// Starts backend + frontend itself (mock mode). Run: npm run e2e
// The fake-device flags let the recorder run without a real microphone (this does NOT prove the real mic works),
// and autoplay is allowed so the helper's mock beeps can play in a headless browser.
export default defineConfig({
  testDir: './e2e',
  timeout: 60_000,
  workers: 1,
  use: {
    baseURL: 'http://127.0.0.1:5173',
    viewport: { width: 1280, height: 820 },
    permissions: ['microphone'],
    launchOptions: {
      args: [
        '--use-fake-device-for-media-stream',
        '--use-fake-ui-for-media-stream',
        '--autoplay-policy=no-user-gesture-required',
      ],
    },
  },
  webServer: {
    command: 'powershell -NoProfile -File ../scripts/dev.ps1',
    url: 'http://127.0.0.1:5173/api/health',
    reuseExistingServer: true,
    timeout: 60_000,
    // The e2e backend keeps its saved family setup in data/e2e (git-ignored), never in the real data folder.
    env: {
      LIVE_APIS: 'false',
      ESCALATE_AFTER_SECONDS: '0', // the older tests expect a score of 3 to call the family at once (review-p1.spec covers the window)
      DEFAULT_PACK_ID: 'marwadi-hindi', // keeps the older tests independent of the pack chosen in .env
      MERABETA_DATA_DIR: path.join(process.cwd(), '..', 'data', 'e2e'),
      // The Record page saves into the e2e folder too, never over your real reference_voice.wav or inputs/.
      MERABETA_REFERENCE_VOICE: path.join(process.cwd(), '..', 'data', 'e2e', 'reference_voice.wav'),
      MERABETA_BENCHMARK_DIR: path.join(process.cwd(), '..', 'data', 'e2e', 'benchmark'),
    },
  },
})
