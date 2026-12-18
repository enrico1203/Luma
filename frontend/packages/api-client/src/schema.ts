import type { components } from './generati/api';

// Stato del WebSocket e modelli dell’interfaccia. Le risposte REST vengono
// da generati/api.ts, prodotto a partire da contracts/openapi.json.

export type Capability =
  | 'switch'
  | 'brightness'
  | 'color'
  | 'effect'
  | 'temperature'
  | 'humidity'
  | 'pressure'
  | 'illuminance'
  | 'uv_index'
  | 'voc_index'
  | 'motion'
  | 'camera'
  | (string & {});

export type Rgb = [number, number, number];

export interface DeviceState {
  on?: boolean;
  /** 0–100 */
  brightness?: number;
  color?: Rgb;
  effect?: string;
  /** effetto audio-reattivo attivo (striscia LED) */
  sound_reactive?: boolean;
  temperature?: number;
  humidity?: number;
  pressure?: number;
  illuminance?: number;
  uv_index?: number;
  voc_index?: number;
  motion?: boolean;
  last_motion_at?: string | null;
  /** telecamera: registra le clip quando rileva movimento */
  record_motion?: boolean;
  [key: string]: unknown;
}

export interface Device {
  id: string;
  name: string;
  room_id: string | null;
  kind: string;
  source: { type: string; node_id?: string; [key: string]: unknown };
  online: boolean;
  capabilities: Capability[];
  state: DeviceState;
  updated_at: string;
}

export interface Room {
  id: string;
  name: string;
}

export type ModuleStatus = 'ok' | 'error' | 'off';

export interface NodeInfo {
  id: string;
  name: string;
  online: boolean;
  uplink: 'mqtt' | 'lora';
  /** ponte LoRa usato, per i nodi solo LoRa */
  gateway?: string | null;
  version?: string;
  rev?: number;
  desired_rev?: number;
  applied_rev?: number | null;
  ip?: string | null;
  uptime_s?: number;
  rssi?: number | null;
  snr?: number | null;
  last_error?: string | null;
  last_seen?: string | null;
  modules: Record<string, ModuleStatus>;
}

export interface PendingNode {
  id: string;
  /** codice mostrato sull'e-ink del nodo */
  code: string;
  model: string;
  hostname?: string;
  found_at: string;
  hardware: {
    lora: boolean;
    camera: boolean;
    env_hat: boolean;
    eink: boolean;
  };
}

export type ConnectorStatus = 'ok' | 'error' | 'disabled' | 'starting';

export interface Connector<D = unknown> {
  id: string;
  name: string;
  status: ConnectorStatus;
  last_error?: string | null;
  updated_at?: string;
  data?: D;
}

export interface WeatherData {
  temperature_c: number;
  condition: string;
  place: string;
  humidity?: number;
  wind_kmh?: number;
  uv_index?: number | null;
  sunrise?: string;
  sunset?: string;
  pollen?: Array<{ name: string; grains_m3: number }>;
  days?: Array<{
    date: string;
    condition: string;
    min_c: number;
    max_c: number;
    rain_percent: number | null;
    uv_index?: number | null;
  }>;
}

export interface SpeedtestData {
  download_mbps?: number;
  upload_mbps?: number;
  ping_ms?: number;
  measured_at?: string;
  /** misura in corso */
  running?: boolean;
  history?: Array<{ measured_at: string; download_mbps: number; upload_mbps: number; ping_ms: number }>;
}

export interface NewsData {
  items: Array<{ title: string; url: string; source: string; published_at: string | null }>;
}

export interface CalendarEvent {
  id: string;
  /** `local` per il calendario dell'hub, altrimenti l'id del connettore */
  calendar?: string;
  start: string;
  /** esclusa: per un evento di tutto il giorno è la mezzanotte del giorno dopo */
  end?: string | null;
  title: string;
  all_day?: boolean;
  location?: string | null;
  notes?: string | null;
  editable?: boolean;
}

export interface CalendarInfo {
  id: string;
  type: 'local' | 'google_calendar' | 'microsoft_calendar' | 'calendar' | string;
  name: string;
  writable: boolean;
  connected: boolean;
}

/** Calendario dell'hub nello stato: eventi locali più quelli dei calendari collegati. */
export interface CalendarState {
  calendars?: CalendarInfo[];
  events?: CalendarEvent[];
}

export interface CalendarData {
  events: CalendarEvent[];
}

export interface WasteData {
  next: Array<{ date: string; types: string[] }>;
}

export interface ParcelsData {
  items: Array<{ id: string; label?: string; carrier?: string; status: 'in_transito' | 'in_consegna' | 'consegnato' | 'problema'; eta?: string | null }>;
}

/** Trigger, condizione o azione: tipi e parametri in GET /routines/blocks. */
export type Block = components['schemas']['Block'];
export type RoutineDefinition = components['schemas']['RoutineDefinition'];

/** Routine completa restituita da GET /routines. */
export type Routine = components['schemas']['RoutineOut'];
/** Il WebSocket trasmette solo i dati dell’elenco. */
export type RoutineSummary = Pick<Routine, 'id' | 'name' | 'enabled' | 'updated_at'>;


/** Stato della rete calcolato da luma-hostd (piano, sezione 7). */
export type NetworkState = 'online' | 'no_internet' | 'no_link';

// Forme scritte dal backend nello stato del WebSocket (contracts/api.md).
export interface SystemState {
  version: string;
  network: {
    /** false se luma-hostd non risponde */
    available: boolean;
    state?: NetworkState;
    /** da quando vale state (ISO 8601) */
    state_since?: string | null;
    primary?: 'ethernet' | 'wifi' | null;
    backend?: string;
    ethernet?: { interfaces: Array<{ carrier: boolean; addresses: string[] }> };
    wifi?: { addresses?: string[]; connected?: boolean; ssid?: string | null; signal?: number | null } | null;
  };
  setup: {
    completed: boolean;
    has_admin: boolean;
    steps: { admin: boolean; location: boolean; tunnel: boolean };
  };
  display: {
    theme: 'auto' | 'light' | 'dark';
    /** secondi senza tocchi prima dello schermo a riposo (0 = mai) */
    idle_s: number;
    idle_brightness: number;
    /** esce dal riposo quando la webcam dell'hub vede qualcuno */
    wake_on_presence: boolean;
    /** luminosità calcolata dalla luce che vede la webcam dell'hub */
    auto_brightness: boolean;
  };
  /** c'è un PIN per le impostazioni del display */
  display_pin_set: boolean;
  tunnel?: { configured: boolean; connected?: boolean };
  mqtt?: { connected: boolean };
  /** Luma Agent è attivo e configurato */
  agent?: { enabled: boolean };
  /** ascolto di "Hey Luma" */
  voice?: { status: 'off' | 'starting' | 'ok' | 'error'; detail: string | null };
}

export interface MediaState {
  playing: boolean;
  track: {
    title: string;
    artist: string;
    album?: string;
    art_url?: string | null;
    duration_ms: number;
  } | null;
  position_ms: number;
  /** istante a cui si riferisce position_ms */
  position_at: string;
  shuffle: boolean;
  repeat: 'off' | 'context' | 'track';
  volume: number;
  liked: boolean;
  source: { kind: 'playlist' | 'album' | 'radio' | 'other'; name: string; service: string } | null;
  queue_length: number;
  output_name: string;
}

export interface Alarm {
  id: string;
  time: string;
  label: string;
  days: number[];
  enabled: boolean;
  next_at?: string | null;
}

export interface AlarmsState {
  items: Record<string, Alarm>;
  /** promemoria da fare che hanno una scadenza */
  reminders?: Record<string, { text: string; due_at: string }>;
  /** sveglia che sta suonando, se c'è */
  ringing: { alarm_id: string; label: string; since: string } | null;
}

export type CardKind =
  | 'device'
  | 'sensor'
  | 'camera'
  | 'calendar'
  | 'media'
  | 'waste'
  | 'parcels'
  | 'weather'
  | 'news'
  | 'alarm'
  | 'routines'
  | 'nodes'
  | 'forecast'
  | 'clock_analog'
  | 'clock_digital'
  | 'clock_words'
  | 'world_clock'
  | 'sun'
  | 'moon'
  | 'month'
  | 'air'
  | 'speedtest';

export type CardSize = 'small' | 'medium' | 'large';

export interface LayoutCard {
  id: string;
  kind: CardKind;
  /** dispositivo o nodo a cui si riferisce la scheda */
  ref?: string | null;
  size: CardSize;
}

export interface Layout {
  id: string;
  cards: LayoutCard[];
  updated_at?: string;
}

export interface State {
  devices: Record<string, Device>;
  rooms: Record<string, Room>;
  nodes: Record<string, NodeInfo>;
  connectors: Record<string, Connector>;
  routines: Record<string, RoutineSummary>;
  system: SystemState;
  media: MediaState | null;
  alarms: AlarmsState;
  calendar?: CalendarState;
}

export type CommandStatus = 'sent' | 'confirmed' | 'expired' | 'failed';

export interface CommandAccepted {
  command_id: string;
  status: CommandStatus;
}

export interface CommandResultEvent {
  kind: 'command_result';
  command_id: string;
  status: CommandStatus;
  device_id?: string;
  detail?: string;
}

/** Solo per il display: cosa ha sentito il microfono dell'hub. */
export interface VoiceEvent {
  kind: 'voice';
  phase: 'listening' | 'phrase' | 'idle';
  text?: string;
}

export type LiveEvent =
  | CommandResultEvent
  | { kind: 'motion'; device_id: string; at: string }
  | VoiceEvent
  | { kind: 'notification'; id: number; title: string; text: string; level: 'info' | 'warning' }
  | { kind: string; [key: string]: unknown };

export type ServerMessage =
  | { type: 'snapshot'; seq: number; state: State }
  | { type: 'patch'; seq: number; path: string; value?: unknown; op?: 'replace' | 'remove' }
  | { type: 'event'; seq: number; event: LiveEvent };

export type ClientMessage = { type: 'resume'; seq: number };

export interface ApiErrorBody {
  error: { code: string; message: string; details?: Record<string, unknown> };
}

export interface Page<T> {
  items: T[];
  next_cursor: string | null;
}

/** Un punto dello storico, come GET /history lo restituisce. */
export type HistoryPoint = components['schemas']['Point'];

export type Clip = components['schemas']['ClipOut'];

/** Rete WiFi come la restituisce luma-hostd (wifi_scan). */
export interface WifiNetwork {
  ssid: string;
  /** 0–100 */
  signal: number;
  secure: boolean;
  /** è la rete a cui l'hub è collegato */
  in_use: boolean;
  /** NetworkManager ne ha già la password */
  saved: boolean;
}

export interface Place {
  id: string;
  name: string;
  region?: string;
  lat: number;
  lon: number;
}

export interface PinResult {
  ok: true;
  expires_at: string;
}

export interface LoginResult {
  access_token: string;
  refresh_token: string;
  expires_in: number;
}
