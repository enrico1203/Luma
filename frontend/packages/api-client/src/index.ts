export * from './schema';
export { ApiError, createHttp, newIdempotencyKey } from './http';
export type { Auth, Http, HttpOptions, RequestOptions, Method } from './http';
export { createClient, path } from './client';
export { readAgentEvents } from './agent';
export type { AgentEvent, AgentPending } from './agent';
export { createApi } from './api';
export type { Api } from './api';
export type { LumaClient, S } from './client';
export { LiveConnection, nextDelay, sameOriginWsUrl } from './live';
export type { LiveOptions, LiveMessage, LiveStatus, SocketLike, SocketFactory, Backoff } from './live';
export { applyPatch, getPath, splitPath } from './patch';
export { trackCommands } from './commands';
export type { CommandTracker } from './commands';

import { createClient } from './client';
import { LiveConnection, sameOriginWsUrl, type SocketFactory } from './live';
import { trackCommands } from './commands';
import type { HttpOptions } from './http';

export interface ConnectOptions extends HttpOptions {
  wsUrl?: string;
  socket?: SocketFactory;
}

/** Client REST, connessione WebSocket e tracciamento dei comandi insieme. */
export function connect(options: ConnectOptions = {}) {
  const client = createClient(options);
  const live = new LiveConnection({ url: options.wsUrl ?? sameOriginWsUrl((options.baseUrl ?? '/api/v1') + '/ws'), socket: options.socket });
  const commands = trackCommands(live);
  return { client, live, commands };
}

export type Luma = ReturnType<typeof connect>;
