/// <reference types="vite/client" />
/// <reference types="svelte" />

interface ImportMetaEnv {
  /** '1' avvia il kiosk con il backend finto in memoria */
  readonly VITE_LUMA_DEMO?: string;
  readonly VITE_LUMA_API_BASE?: string;
}
