import { defineConfig } from '@playwright/test';

const baseURL = 'http://127.0.0.1:4174';
export default defineConfig({
  testDir: './e2e',
  outputDir: './test-results',
  use: { baseURL },
  webServer: process.env.LUMA_TEST_HUB_VUOTO === '1' ? undefined : {
    command: 'vite preview --host 127.0.0.1 --port 4174 --strictPort',
    url: baseURL,
  },
});
