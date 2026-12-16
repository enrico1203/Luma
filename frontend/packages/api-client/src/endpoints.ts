// Tutti i percorsi dell'API usati dai client, in un posto solo.
// Le convenzioni sono in contracts/api.md; i percorsi che il contratto non
// fissa ancora sono proposte da allineare a contracts/openapi.json.

const e = encodeURIComponent;

export const endpoints = {
  state: '/state',
  login: '/auth/login',
  refresh: '/auth/refresh',
  pin: '/auth/pin',
  deviceCommands: (id: string) => `/devices/${e(id)}/commands`,
  history: '/history',
  cameraFrame: (id: string) => `/camera/${e(id)}/frame`,
  cameraStream: (id: string) => `/camera/${e(id)}/stream`,
  cameraClips: (id: string) => `/camera/${e(id)}/clips`,
  routines: '/routines',
  routine: (id: string) => `/routines/${e(id)}`,
  routineTest: '/routines/test',
  routineGoals: '/routines/goals',
  pendingNodes: '/nodes/pending',
  confirmNode: (id: string) => `/nodes/pending/${e(id)}/confirm`,
  nodeCommands: (id: string) => `/nodes/${e(id)}/commands`,
  layout: (id: string) => `/layouts/${e(id)}`,
  wifiNetworks: '/system/wifi/networks',
  wifiConnect: '/system/wifi/connect',
  display: '/system/display',
  setupAdmin: '/system/setup/admin',
  setupPlaces: '/system/setup/places',
  setupLocation: '/system/setup/location',
  setupTunnel: '/system/setup/tunnel',
  setupComplete: '/system/setup/complete',
  setupQr: '/system/setup/qr.svg',
  mediaQueue: '/media/queue',
  mediaOutputs: '/media/outputs',
  alarmSnooze: (id: string) => `/alarms/${e(id)}/snooze`,
  alarmDismiss: (id: string) => `/alarms/${e(id)}/dismiss`,
  ws: '/ws',
} as const;
