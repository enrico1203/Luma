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
  | 'media_player'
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
  sunrise?: string;
  sunset?: string;
}

export interface CalendarEvent {
  id: string;
  start: string;
  end?: string | null;
  title: string;
  kind: 'event' | 'reminder';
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

export type Comparison = 'lt' | 'gt';

export type Trigger =
  | { kind: 'sensor'; device_id: string; capability: Capability; op: Comparison; value: number }
  | { kind: 'time'; at: string; days?: number[] }
  | { kind: 'motion'; device_id: string }
  | { kind: 'sun'; event: 'sunrise' | 'sunset'; offset_min?: number }
  | { kind: 'offline'; device_id: string }
  | { kind: string; [key: string]: unknown };

export type Condition =
  | { kind: 'time_range'; after?: string | null; before?: string | null }
  | { kind: 'device_state'; device_id: string; capability: Capability; op: Comparison | 'eq'; value: unknown }
  | { kind: string; [key: string]: unknown };

export type Action =
  | { kind: 'device'; device_id: string; capability: Capability; value: unknown }
  | { kind: 'notify'; text: string }
  | { kind: 'media'; action: 'play' | 'pause'; name?: string; uri?: string }
  | { kind: 'wait'; seconds: number }
  | { kind: string; [key: string]: unknown };

export interface RoutineDraft {
  name: string;
  enabled: boolean;
  mode: 'sensor' | 'goal';
  goal_id?: string | null;
  triggers: Trigger[];
  conditions: Condition[];
  actions: Action[];
}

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
  };
  /** c'è un PIN per le impostazioni del display */
  display_pin_set: boolean;
  tunnel?: { configured: boolean; connected?: boolean };
  mqtt?: { connected: boolean };
}

export interface MediaState {
  device_id: string;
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
  | 'alarm'
  | 'routines'
  | 'nodes';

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

export type LiveEvent =
  | CommandResultEvent
  | { kind: 'motion'; device_id: string; at: string }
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

export interface Clip {
  id: string;
  device_id: string;
  started_at: string;
  duration_s: number;
  thumbnail_url: string;
  video_url: string;
}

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

export interface MediaQueueItem {
  title: string;
  artist: string;
  art_url?: string | null;
}

export interface MediaOutput {
  id: string;
  name: string;
  active: boolean;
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
