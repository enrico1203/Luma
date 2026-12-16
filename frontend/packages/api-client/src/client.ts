// Client tipizzato dell'API. Un metodo per ogni operazione usata dai frontend.

import { createHttp, type Http, type HttpOptions } from './http';
import { endpoints as ep } from './endpoints';
import type {
  CardSize,
  Capability,
  Clip,
  CommandAccepted,
  History,
  Layout,
  LoginResult,
  MediaOutput,
  MediaQueueItem,
  NodeInfo,
  Page,
  PendingNode,
  PinResult,
  Place,
  Routine,
  RoutineDraft,
  RoutineGoal,
  RoutineTestResult,
  State,
  SystemState,
  WifiNetwork,
} from './schema';

export type MediaAction =
  | { action: 'play' }
  | { action: 'pause' }
  | { action: 'next' }
  | { action: 'previous' }
  | { action: 'seek'; position_ms: number }
  | { action: 'volume'; volume: number }
  | { action: 'shuffle'; shuffle: boolean }
  | { action: 'repeat'; repeat: 'off' | 'context' | 'track' }
  | { action: 'like'; liked: boolean }
  | { action: 'transfer'; output_id: string };

export interface NodeConfirmation {
  code: string;
  /** configurazione completa secondo contracts/schemas/node-config.schema.json */
  config: Record<string, unknown>;
}

export function createClient(options: HttpOptions | Http = {}) {
  const http: Http = 'request' in options ? (options as Http) : createHttp(options as HttpOptions);
  const r = http.request;

  return {
    http,
    state: () => r<State>('GET', ep.state),

    auth: {
      login: (username: string, password: string) => r<LoginResult>('POST', ep.login, { body: { username, password } }),
      verifyPin: (pin: string) => r<PinResult>('POST', ep.pin, { body: { pin } }),
    },

    devices: {
      command: (id: string, capability: Capability, value: unknown, idempotencyKey?: string) =>
        r<CommandAccepted>('POST', ep.deviceCommands(id), { body: { capability, value }, idempotent: true, idempotencyKey }),
    },

    media: {
      command: (deviceId: string, a: MediaAction) =>
        r<CommandAccepted>('POST', ep.deviceCommands(deviceId), { body: { capability: 'media_player', value: a }, idempotent: true }),
      queue: () => r<Page<MediaQueueItem>>('GET', ep.mediaQueue),
      outputs: () => r<Page<MediaOutput>>('GET', ep.mediaOutputs),
    },

    history: (deviceId: string, capability: Capability, from: Date, to: Date, bucket: '15m' | '1h' | '1d' = '15m') =>
      r<History>('GET', ep.history, {
        query: { device_id: deviceId, capability, from: from.toISOString(), to: to.toISOString(), bucket },
      }),

    camera: {
      frameUrl: (deviceId: string, t?: number) => http.mediaUrl(http.url(ep.cameraFrame(deviceId), t ? { t } : undefined)),
      streamUrl: (deviceId: string) => http.mediaUrl(http.url(ep.cameraStream(deviceId))),
      clips: (deviceId: string, limit = 20, cursor?: string) =>
        r<Page<Clip>>('GET', ep.cameraClips(deviceId), { query: { limit, cursor } }),
      mediaUrl: (path: string) => http.mediaUrl(path),
    },

    routines: {
      create: (draft: RoutineDraft) => r<Routine>('POST', ep.routines, { body: draft, idempotent: true }),
      update: (id: string, patch: Partial<RoutineDraft>) => r<Routine>('PATCH', ep.routine(id), { body: patch }),
      remove: (id: string) => r<void>('DELETE', ep.routine(id)),
      test: (draft: RoutineDraft) => r<RoutineTestResult>('POST', ep.routineTest, { body: draft, idempotent: true }),
      goals: () => r<Page<RoutineGoal>>('GET', ep.routineGoals),
    },

    nodes: {
      pending: () => r<Page<PendingNode>>('GET', ep.pendingNodes),
      confirm: (pendingId: string, c: NodeConfirmation) =>
        r<NodeInfo>('POST', ep.confirmNode(pendingId), { body: c, idempotent: true }),
      command: (id: string, name: string, args: Record<string, unknown> = {}) =>
        r<CommandAccepted>('POST', ep.nodeCommands(id), { body: { name, args }, idempotent: true }),
    },

    layouts: {
      get: (id: string) => r<Layout>('GET', ep.layout(id)),
      put: (id: string, cards: Layout['cards']) => r<Layout>('PUT', ep.layout(id), { body: { cards } }),
    },

    system: {
      wifiNetworks: () => r<Page<WifiNetwork>>('GET', ep.wifiNetworks),
      wifiConnect: (ssid: string, password: string | null, hidden = false) =>
        r<CommandAccepted>('POST', ep.wifiConnect, { body: { ssid, password, hidden }, idempotent: true, timeoutMs: 45000 }),
      display: (patch: Partial<SystemState['display']>) => r<SystemState['display']>('POST', ep.display, { body: patch }),
      setup: {
        admin: (username: string, password: string) => r<void>('POST', ep.setupAdmin, { body: { username, password } }),
        places: (q: string) => r<Page<Place>>('GET', ep.setupPlaces, { query: { q } }),
        location: (placeId: string) => r<void>('POST', ep.setupLocation, { body: { place_id: placeId } }),
        tunnel: (token: string) => r<void>('POST', ep.setupTunnel, { body: { token } }),
        complete: () => r<void>('POST', ep.setupComplete),
        qrUrl: () => http.mediaUrl(http.url(ep.setupQr)),
      },
    },

    alarms: {
      snooze: (id: string, minutes = 9) => r<void>('POST', ep.alarmSnooze(id), { body: { minutes }, idempotent: true }),
      dismiss: (id: string) => r<void>('POST', ep.alarmDismiss(id), { idempotent: true }),
    },
  };
}

export type LumaClient = ReturnType<typeof createClient>;
export type { CardSize };
