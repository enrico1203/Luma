// Dati di esempio del backend finto. Stanno solo qui: il codice dei client
// non contiene nomi, brani o impegni.

import type {
  Alarm,
  Clip,
  Connector,
  Device,
  Layout,
  MediaOutput,
  MediaQueueItem,
  NodeInfo,
  PendingNode,
  Place,
  Routine,
  RoutineGoal,
  State,
  WifiNetwork,
} from '../schema';

export interface Scenario {
  /** simula l'assenza di collegamento: il display mostra la schermata WiFi */
  noLink?: boolean;
  /** simula la prima accensione */
  firstBoot?: boolean;
  /** fa suonare una sveglia dopo qualche secondo */
  alarm?: boolean;
  /** musica in pausa all'avvio */
  paused?: boolean;
}

function at(now: Date, hh: number, mm: number, dayOffset = 0): Date {
  const d = new Date(now);
  d.setDate(d.getDate() + dayOffset);
  d.setHours(hh, mm, 0, 0);
  return d;
}

const iso = (d: Date) => d.toISOString();
const minutesAgo = (now: Date, m: number) => new Date(now.getTime() - m * 60000);

function dateOnly(d: Date): string {
  const y = d.getFullYear();
  const m = String(d.getMonth() + 1).padStart(2, '0');
  const day = String(d.getDate()).padStart(2, '0');
  return `${y}-${m}-${day}`;
}

export const demoTracks = [
  { title: 'Luci di Novembre', artist: 'Nova Riva', album: 'Città Lente', duration_ms: 241000 },
  { title: 'Finestre accese', artist: 'Nova Riva', album: 'Città Lente', duration_ms: 198000 },
  { title: 'Marea bassa', artist: 'I Pontili', album: 'Lungolago', duration_ms: 226000 },
  { title: 'Ultimo tram', artist: 'Clara Vento', album: 'Fermate', duration_ms: 187000 },
  { title: 'Campi d’inverno', artist: 'Nova Riva', album: 'Città Lente', duration_ms: 254000 },
];

export function createDemoState(now: Date, scenario: Scenario = {}): State {
  const devices: Record<string, Device> = {
    led: {
      id: 'led',
      name: 'Striscia LED',
      room_id: 'soggiorno',
      kind: 'light',
      source: { type: 'wled' },
      online: true,
      capabilities: ['switch', 'brightness', 'color', 'effect'],
      state: { on: true, brightness: 70, color: [255, 122, 0], effect: 'onda', sound_reactive: true },
      updated_at: iso(minutesAgo(now, 30)),
    },
    giardino: {
      id: 'giardino',
      name: 'Giardino',
      room_id: 'giardino',
      kind: 'sensor',
      source: { type: 'node' },
      node_id: 'n2',
      online: true,
      capabilities: ['temperature', 'humidity', 'pressure', 'illuminance', 'uv_index', 'voc_index'],
      state: { temperature: 8.4, humidity: 71, pressure: 1014, illuminance: 3, uv_index: 0, voc_index: 96, pressure_trend: 'stabile' },
      updated_at: iso(minutesAgo(now, 2)),
    },
    ingresso: {
      id: 'ingresso',
      name: 'Ingresso',
      room_id: 'ingresso',
      kind: 'camera',
      source: { type: 'node' },
      node_id: 'n1',
      online: true,
      capabilities: ['camera', 'motion'],
      state: { motion: false, last_motion_at: iso(minutesAgo(now, 18)), record_motion: true },
      updated_at: iso(minutesAgo(now, 18)),
    },
    lettore: {
      id: 'lettore',
      name: 'LUMA Hub',
      room_id: 'soggiorno',
      kind: 'media_player',
      source: { type: 'spotify' },
      online: true,
      capabilities: ['media_player'],
      state: {},
      updated_at: iso(now),
    },
  };

  const nodes: Record<string, NodeInfo> = {
    n1: {
      id: 'n1',
      name: 'Nodo 1',
      online: true,
      uplink: 'mqtt',
      version: '0.1.0',
      rev: 4,
      desired_rev: 4,
      ip: '192.0.2.21',
      uptime_s: 86400 * 3,
      rssi: -58,
      modules: { camera: 'ok', eink: 'ok', lora_gateway: 'ok' },
      last_seen: iso(minutesAgo(now, 0)),
    },
    n2: {
      id: 'n2',
      name: 'Nodo 2',
      online: true,
      uplink: 'lora',
      gateway: 'n1',
      version: '0.1.0',
      rev: 12,
      desired_rev: 12,
      ip: null,
      uptime_s: 86400 * 6,
      rssi: -87,
      snr: 7.5,
      modules: { env_hat: 'ok', eink: 'ok' },
      last_seen: iso(minutesAgo(now, 2)),
    },
  };

  const track = demoTracks[0];
  const connectors: Record<string, Connector> = {
    weather: {
      id: 'weather',
      name: 'Meteo',
      status: 'ok',
      data: { temperature_c: 8, condition: 'sereno', place: 'Codroipo', sunrise: iso(at(now, 7, 41)), sunset: iso(at(now, 16, 33)) },
    },
    calendar: {
      id: 'calendar',
      name: 'Calendario',
      status: 'ok',
      data: {
        events: [
          { id: 'e1', start: iso(at(now, 18, 30)), title: 'Palestra', kind: 'event' },
          { id: 'e2', start: iso(at(now, 20, 45)), title: 'Revisione progetto IoT', kind: 'event' },
          { id: 'e3', start: iso(at(now, 21, 30)), title: 'Porta fuori la plastica', kind: 'reminder' },
          { id: 'e4', start: iso(at(now, 9, 0, 1)), title: 'Dentista', kind: 'event' },
        ],
      },
    },
    waste: {
      id: 'waste',
      name: 'Raccolta differenziata',
      status: 'ok',
      data: { next: [{ date: dateOnly(at(now, 0, 0, 1)), types: ['plastica'] }, { date: dateOnly(at(now, 0, 0, 3)), types: ['umido'] }] },
    },
    parcels: {
      id: 'parcels',
      name: 'Pacchi',
      status: 'ok',
      data: { items: [{ id: 'p1', label: 'Libri', carrier: 'Corriere', status: 'in_transito', eta: dateOnly(at(now, 0, 0, 1)) }] },
    },
    spotify: { id: 'spotify', name: 'Spotify', status: 'ok' },
  };

  const routines: Record<string, Routine> = {
    r1: {
      id: 'r1',
      name: 'Arrivo a casa',
      enabled: true,
      mode: 'sensor',
      triggers: [{ kind: 'motion', device_id: 'ingresso' }],
      conditions: [{ kind: 'time_range', after: '17:00', before: '23:00' }],
      actions: [{ kind: 'device', device_id: 'led', capability: 'switch', value: true }],
    },
    r2: {
      id: 'r2',
      name: 'Buongiorno',
      enabled: true,
      mode: 'sensor',
      triggers: [{ kind: 'time', at: '07:00' }],
      conditions: [],
      actions: [{ kind: 'device', device_id: 'led', capability: 'effect', value: 'tramonto' }],
    },
    r3: {
      id: 'r3',
      name: 'Raccolta',
      enabled: true,
      mode: 'goal',
      goal_id: 'rifiuti',
      triggers: [{ kind: 'waste', at: '21:30', when: 'eve' }],
      conditions: [],
      actions: [{ kind: 'notify', text: 'Porta fuori i rifiuti' }],
    },
    r4: {
      id: 'r4',
      name: 'Notte',
      enabled: false,
      mode: 'sensor',
      triggers: [{ kind: 'time', at: '23:00' }],
      conditions: [],
      actions: [{ kind: 'device', device_id: 'led', capability: 'switch', value: false }],
    },
  };

  const alarms: Record<string, Alarm> = {
    a1: { id: 'a1', time: '07:00', label: 'Sveglia', days: [1, 2, 3, 4, 5], enabled: true, ringing: false },
  };

  return {
    devices,
    rooms: {
      soggiorno: { id: 'soggiorno', name: 'Soggiorno' },
      giardino: { id: 'giardino', name: 'Giardino' },
      ingresso: { id: 'ingresso', name: 'Ingresso' },
    },
    nodes,
    connectors,
    routines,
    system: {
      version: '0.1.0-demo',
      network: scenario.noLink
        ? { status: 'no_link', via: null, ssid: null, signal: null, since: iso(minutesAgo(now, 1)) }
        : { status: 'ok', via: 'wifi', ssid: 'Casa', signal: 72 },
      setup: scenario.firstBoot ? { completed: false, done: [] } : { completed: true, done: ['lingua', 'rete', 'account', 'posizione', 'tunnel'] },
      display: { theme: 'auto', brightness: 80, idle_s: 120, pin_set: true },
      tunnel: { status: 'ok' },
    },
    media: {
      device_id: 'lettore',
      playing: !scenario.paused,
      track: { ...track, art_url: null },
      position_ms: 102000,
      position_at: iso(now),
      shuffle: true,
      repeat: 'off',
      volume: 65,
      liked: true,
      source: { kind: 'playlist', name: 'Sera tranquilla', service: 'Spotify' },
      queue_length: 12,
      output_name: 'LUMA Hub',
    },
    alarms,
  };
}

export function demoLayout(): Layout {
  return {
    id: 'kiosk',
    cards: [
      { id: 'c-led', kind: 'device', ref: 'led', size: 'large' },
      { id: 'c-giardino', kind: 'sensor', ref: 'giardino', size: 'medium' },
      { id: 'c-ingresso', kind: 'camera', ref: 'ingresso', size: 'medium' },
      { id: 'c-oggi', kind: 'calendar', size: 'large' },
      { id: 'c-musica', kind: 'media', size: 'medium' },
      { id: 'c-raccolta', kind: 'waste', size: 'small' },
      { id: 'c-pacchi', kind: 'parcels', size: 'small' },
      { id: 'c-meteo', kind: 'weather', size: 'medium' },
      { id: 'c-sveglia', kind: 'alarm', size: 'small' },
      { id: 'c-routine', kind: 'routines', size: 'small' },
      { id: 'c-nodi', kind: 'nodes', size: 'large' },
    ],
  };
}

/** Temperatura plausibile di una giornata di dicembre, con minimo all'alba. */
export function demoTemperature(t: Date): number {
  const h = t.getHours() + t.getMinutes() / 60;
  // curva: minimo verso le 6:30, massimo verso le 14
  const phase = ((h - 14 + 24) % 24) / 24;
  const base = 5.9 + 4.7 * Math.cos(phase * 2 * Math.PI);
  const ripple = 0.25 * Math.sin(t.getTime() / 3.6e6);
  return Math.round((base + ripple) * 10) / 10;
}

export function demoHistory(capability: string, from: Date, to: Date, bucket: string) {
  const step = bucket === '1d' ? 86400000 : bucket === '1h' ? 3600000 : 900000;
  const points = [];
  for (let t = from.getTime(); t <= to.getTime(); t += step) {
    const d = new Date(t);
    let value: number;
    if (capability === 'temperature') value = demoTemperature(d);
    else if (capability === 'humidity') value = Math.round(70 + 8 * Math.sin(t / 2e7));
    else if (capability === 'pressure') value = Math.round(1013 + 2 * Math.sin(t / 5e7));
    else value = Math.round(50 + 30 * Math.sin(t / 1e7));
    points.push({ ts: d.toISOString(), value, min: value - 0.6, max: value + 0.6 });
  }
  return points;
}

export function demoClips(now: Date): Clip[] {
  const list: Array<[number, number]> = [
    [18, 12],
    [26, 8],
    [39, 21],
  ];
  const clips: Clip[] = list.map(([ago, dur], i) => ({
    id: `clip${i + 1}`,
    device_id: 'ingresso',
    started_at: iso(minutesAgo(now, ago)),
    duration_s: dur,
    thumbnail_url: `/api/v1/camera/ingresso/clips/clip${i + 1}/thumbnail`,
    video_url: `/api/v1/camera/ingresso/clips/clip${i + 1}/video`,
  }));
  clips.push({
    id: 'clip4',
    device_id: 'ingresso',
    started_at: iso(at(now, 18, 20, -1)),
    duration_s: 15,
    thumbnail_url: '/api/v1/camera/ingresso/clips/clip4/thumbnail',
    video_url: '/api/v1/camera/ingresso/clips/clip4/video',
  });
  return clips;
}

export function demoGoals(): RoutineGoal[] {
  const g = (id: string, title: string, description: string, needs: string[], missing: string[], draft: RoutineGoal['draft']): RoutineGoal => ({
    id,
    title,
    description,
    needs,
    missing,
    draft,
  });
  return [
    g('ingresso', 'Avvisami quando qualcuno è all’ingresso', 'Usa il movimento della telecamera', ['motion'], [], {
      name: 'Qualcuno all’ingresso',
      enabled: true,
      mode: 'goal',
      goal_id: 'ingresso',
      triggers: [{ kind: 'motion', device_id: 'ingresso' }],
      conditions: [],
      actions: [{ kind: 'notify', text: 'Movimento all’ingresso' }],
    }),
    g('buio', 'Accendi la luce quando fa buio', 'Usa la luce misurata in giardino', ['illuminance', 'switch'], [], {
      name: 'Luce della sera',
      enabled: true,
      mode: 'goal',
      goal_id: 'buio',
      triggers: [{ kind: 'sensor', device_id: 'giardino', capability: 'illuminance', op: 'lt', value: 20 }],
      conditions: [{ kind: 'time_range', after: '16:00', before: null }],
      actions: [
        { kind: 'device', device_id: 'led', capability: 'effect', value: 'onda' },
        { kind: 'device', device_id: 'led', capability: 'brightness', value: 70 },
      ],
    }),
    g('rifiuti', 'Ricordami di portare fuori i rifiuti', 'La sera prima della raccolta', [], [], {
      name: 'Raccolta',
      enabled: true,
      mode: 'goal',
      goal_id: 'rifiuti',
      triggers: [{ kind: 'waste', at: '21:30', when: 'eve' }],
      conditions: [],
      actions: [{ kind: 'notify', text: 'Porta fuori i rifiuti' }],
    }),
    g('gelo', 'Avvisami se in giardino sta per gelare', 'Sotto 1 grado', ['temperature'], [], {
      name: 'Gelo in giardino',
      enabled: true,
      mode: 'goal',
      goal_id: 'gelo',
      triggers: [{ kind: 'sensor', device_id: 'giardino', capability: 'temperature', op: 'lt', value: 1 }],
      conditions: [],
      actions: [{ kind: 'notify', text: 'In giardino sta per gelare' }],
    }),
    g('nodo', 'Avvisami se un nodo smette di rispondere', 'Per tutti i nodi', [], [], {
      name: 'Nodo non raggiungibile',
      enabled: true,
      mode: 'goal',
      goal_id: 'nodo',
      triggers: [{ kind: 'offline', device_id: 'giardino' }],
      conditions: [],
      actions: [{ kind: 'notify', text: 'Un nodo non risponde' }],
    }),
    g('sveglia', 'Svegliami con meteo e calendario', 'Serve un altoparlante sull’hub', ['media_player'], ['speaker'], {
      name: 'Buongiorno',
      enabled: true,
      mode: 'goal',
      goal_id: 'sveglia',
      triggers: [{ kind: 'time', at: '07:00' }],
      conditions: [],
      actions: [{ kind: 'notify', text: 'Meteo e impegni di oggi' }],
    }),
  ];
}

export function demoPendingNodes(now: Date): PendingNode[] {
  return [
    {
      id: 'p-7f3a',
      code: '4827',
      model: 'Raspberry Pi Zero 2 W',
      hostname: 'luma-node',
      found_at: iso(minutesAgo(now, 1)),
      hardware: { lora: true, camera: false, env_hat: true, eink: true },
    },
  ];
}

export function demoWifi(): WifiNetwork[] {
  return [
    { ssid: 'Casa', signal: 82, secure: true, known: true, active: false },
    { ssid: 'Casa 5G', signal: 64, secure: true, known: false, active: false },
    { ssid: 'Vicini', signal: 41, secure: true, known: false, active: false },
    { ssid: 'Ospiti', signal: 30, secure: false, known: false, active: false },
  ];
}

export function demoQueue(): MediaQueueItem[] {
  const out: MediaQueueItem[] = [];
  for (let i = 0; i < 12; i++) {
    const t = demoTracks[(i + 1) % demoTracks.length];
    out.push({ title: t.title, artist: t.artist, art_url: null });
  }
  return out;
}

export function demoOutputs(): MediaOutput[] {
  return [
    { id: 'hub', name: 'LUMA Hub', active: true },
    { id: 'tv', name: 'Televisore', active: false },
  ];
}

export function demoPlaces(): Place[] {
  return [
    { id: 'codroipo', name: 'Codroipo', region: 'Friuli-Venezia Giulia', lat: 45.96, lon: 12.98 },
    { id: 'udine', name: 'Udine', region: 'Friuli-Venezia Giulia', lat: 46.06, lon: 13.24 },
    { id: 'pordenone', name: 'Pordenone', region: 'Friuli-Venezia Giulia', lat: 45.96, lon: 12.66 },
    { id: 'trieste', name: 'Trieste', region: 'Friuli-Venezia Giulia', lat: 45.65, lon: 13.78 },
    { id: 'venezia', name: 'Venezia', region: 'Veneto', lat: 45.44, lon: 12.32 },
    { id: 'milano', name: 'Milano', region: 'Lombardia', lat: 45.46, lon: 9.19 },
    { id: 'roma', name: 'Roma', region: 'Lazio', lat: 41.9, lon: 12.5 },
  ];
}
