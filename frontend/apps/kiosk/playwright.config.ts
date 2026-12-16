import { defineConfig } from '@playwright/test';

const baseURL = 'http://127.0.0.1:4176';
export default defineConfig({
  testDir: 'test/e2e',
  use: { baseURL, viewport: { width: 1024, height: 600 }, locale: 'it-IT' },
  webServer: process.env.LUMA_TEST_KIOSK_VUOTO === '1' ? undefined : { command: 'vite preview --host 127.0.0.1 --port 4176 --strictPort --bypass-lock', url: baseURL },
});
