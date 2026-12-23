// Client dell'API usato da kiosk e console. Un metodo per ogni operazione.
//
// I percorsi passano da path(), che accetta solo quelli presenti in
// contracts/openapi.json: un percorso sbagliato è un errore di compilazione.
// I tipi di richieste e risposte vengono da src/generati/api.ts
// (npm run genera-tipi dopo ogni modifica dell'API).

import type { components, paths } from './generati/api';
import type { PathsWithMethod, SuccessResponseJSON } from 'openapi-typescript-helpers';
import { readAgentEvents } from './agent';
import { createHttp, type Http, type HttpOptions, type Method, type RequestOptions } from './http';

/** Schema dell'API per nome, per esempio S<'SetupOut'>. */
export type S<N extends keyof components['schemas']> = components['schemas'][N];

const BASE = '/api/v1';

/** Percorso dell'API senza la base, con i parametri sostituiti. */
export function path<P extends keyof paths>(p: P, params: Record<string, string> = {}): string {
  return p.slice(BASE.length).replace(/\{(\w+)\}/g, (_, name: string) => encodeURIComponent(params[name] ?? ''));
}

export function createClient(options: HttpOptions | Http = {}) {
  const http: Http = 'request' in options ? (options as Http) : createHttp(options as HttpOptions);
  // Il contratto stabilisce sia il metodo ammesso sia la risposta di successo.
  function r<M extends Method, P extends PathsWithMethod<paths, Lowercase<M>>>(
    method: M,
    route: P,
    params?: Record<string, string>,
    options?: RequestOptions,
  ) {
    type Operation = NonNullable<paths[P][Lowercase<M>]>;
    return http.request<SuccessResponseJSON<Operation>>(method, path(route, params), options);
  }

  return {
    http,

    auth: {
      login: (body: S<'LoginIn'>) => r('POST', '/api/v1/auth/login', {}, { body }),
      logout: () => r('POST', '/api/v1/auth/logout'),
      me: () => r('GET', '/api/v1/auth/me'),
      unlockKiosk: (pin: string) => r('POST', '/api/v1/auth/kiosk/unlock', {}, { body: { pin } satisfies S<'PinIn'> }),
      lockKiosk: () => r('POST', '/api/v1/auth/kiosk/lock'),
    },

    devices: {
      command: (id: string, body: S<'CommandIn'>) =>
        r(
          'POST',
          '/api/v1/devices/{device_id}/commands',
          { device_id: id },
          {
            body,
            idempotent: true,
          },
        ),
    },

    history: (query: { device_id: string; metric: string; from: string; to: string; resolution?: string }) =>
      r('GET', '/api/v1/history', {}, { query }),

    media: {
      command: (body: S<'MediaCommand'>) => r('POST', '/api/v1/media/command', {}, { body }),
      queue: () => r('GET', '/api/v1/media/queue'),
      outputs: () => r('GET', '/api/v1/media/outputs'),
    },

    layouts: {
      get: (id: string) => r('GET', '/api/v1/layouts/{layout_id}', { layout_id: id }),
      put: (id: string, body: S<'LayoutIn'>) => r('PUT', '/api/v1/layouts/{layout_id}', { layout_id: id }, { body }),
    },

    routines: {
      list: () => r('GET', '/api/v1/routines', {}, { query: { limit: '500' } }),
      create: (body: S<'RoutineIn'>) => r('POST', '/api/v1/routines', {}, { body, idempotent: true }),
      update: (id: string, body: S<'RoutinePatch'>) =>
        r('PATCH', '/api/v1/routines/{routine_id}', { routine_id: id }, { body }),
      remove: (id: string) => r('DELETE', '/api/v1/routines/{routine_id}', { routine_id: id }),
      test: (id: string) => r('POST', '/api/v1/routines/{routine_id}/test', { routine_id: id }, { idempotent: true, timeoutMs: 200000 }), // una prova può registrare un video
      goals: () => r('GET', '/api/v1/routines/goals'),
      draft: (goalId: string) => r('POST', '/api/v1/routines/goals/{goal_id}/draft', { goal_id: goalId }),
    },

    nodes: {
      enrollments: () => r('GET', '/api/v1/nodes/enrollments'),
      approve: (claimId: string, body: S<'ApproveIn'>) =>
        r(
          'POST',
          '/api/v1/nodes/enrollments/{claim_id}/approve',
          { claim_id: claimId },
          {
            body,
            idempotent: true,
          },
        ),
      reject: (claimId: string) => r('POST', '/api/v1/nodes/enrollments/{claim_id}/reject', { claim_id: claimId }),
      command: (id: string, body: S<'NodeCommandIn'>) =>
        r(
          'POST',
          '/api/v1/nodes/{node_id}/commands',
          { node_id: id },
          {
            body,
            idempotent: true,
          },
        ),
    },

    camera: {
      /** Indirizzo del fotogramma attuale: `t` cambia a ogni richiesta per non usare la copia del browser. */
      frameUrl: (id: string, t: number) => `${BASE}${path('/api/v1/camera/{device_id}/frame', { device_id: id })}?t=${t}`,
      negotiate: (id: string, sdp: string) =>
        r('POST', '/api/v1/camera/{device_id}/webrtc', { device_id: id }, { body: { sdp } satisfies S<'WebRtcDescription'> }),
      clips: (id: string, limit: number) =>
        r('GET', '/api/v1/camera/{device_id}/clips', { device_id: id }, { query: { limit } }),
      /** Riquadri del debug per `seconds` secondi, come eventi `camera_detections` (solo webcam dell'hub). */
      debug: (id: string, seconds: number) =>
        r('POST', '/api/v1/camera/{device_id}/debug', { device_id: id }, { body: { seconds } satisfies S<'DebugIn'> }),
    },

    calendar: {
      events: () => r('GET', '/api/v1/calendar/events'),
      create: (body: S<'CalendarEventIn'>) => r('POST', '/api/v1/calendar/events', {}, { body }),
      update: (calendar: string, id: string, body: S<'CalendarEventPatch'>) =>
        r('PATCH', '/api/v1/calendar/{calendar_id}/events/{event_id}', { calendar_id: calendar, event_id: id }, { body }),
      remove: (calendar: string, id: string) =>
        r('DELETE', '/api/v1/calendar/{calendar_id}/events/{event_id}', { calendar_id: calendar, event_id: id }),
    },
    notifications: {
      list: () => r('GET', '/api/v1/notifications'),
      markRead: () => r('POST', '/api/v1/notifications/read'),
      clear: () => r('DELETE', '/api/v1/notifications'),
    },

    agent: {
      create: () => r('POST', '/api/v1/agent/conversations'),
      get: (id: string) => r('GET', '/api/v1/agent/conversations/{conversation_id}', { conversation_id: id }),
      send: async (id: string, text: string) =>
        readAgentEvents(
          await http.stream('POST', path('/api/v1/agent/conversations/{conversation_id}/messages', { conversation_id: id }), {
            body: { text } satisfies S<'MessageIn'>,
          }),
        ),
      confirm: async (id: string, body: S<'DecisionIn'>) =>
        readAgentEvents(
          await http.stream('POST', path('/api/v1/agent/conversations/{conversation_id}/confirm', { conversation_id: id }), {
            body,
          }),
        ),
    },

    settings: {
      get: () => r('GET', '/api/v1/settings'),
      update: (body: S<'SettingsPatch'>) => r('PATCH', '/api/v1/settings', {}, { body }),
    },

    system: {
      readBrightness: () => r('GET', '/api/v1/system/display/brightness'),
      brightness: (percent: number) =>
        r(
          'PUT',
          '/api/v1/system/display/brightness',
          {},
          {
            body: { percent } satisfies S<'BrightnessIn'>,
          },
        ),
      wifiNetworks: () => r('GET', '/api/v1/system/network/wifi'),
      wifiConnect: (body: S<'WifiConnectIn'>) =>
        r(
          'POST',
          '/api/v1/system/network/wifi/connect',
          {},
          {
            body,
            idempotent: true,
            timeoutMs: 45000,
          },
        ),
    },

    setup: {
      status: () => r('GET', '/api/v1/setup'),
      general: (body: S<'GeneralIn'>) => r('PUT', '/api/v1/setup/general', {}, { body }),
      admin: (body: S<'AdminIn'>) => r('POST', '/api/v1/setup/admin', {}, { body }),
      places: (q: string) => r('GET', '/api/v1/setup/places', {}, { query: { q } }),
      location: (body: S<'Location'>) => r('PUT', '/api/v1/setup/location', {}, { body }),
      tunnel: (token: string) => r('PUT', '/api/v1/setup/tunnel', {}, { body: { token } satisfies S<'TunnelTokenIn'> }),
      complete: () => r('POST', '/api/v1/setup/complete'),
    },

    alarms: {
      snooze: (minutes = 9) =>
        r(
          'POST',
          '/api/v1/alarms/ringing/snooze',
          {},
          {
            body: { minutes } satisfies S<'SnoozeIn'>,
            idempotent: true,
          },
        ),
      dismiss: () => r('POST', '/api/v1/alarms/ringing/dismiss', {}, { idempotent: true }),
    },
  };
}

export type LumaClient = ReturnType<typeof createClient>;
