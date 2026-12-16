// Risposte di Luma Agent: una sequenza di righe `data: {...}` (contracts/api.md).

import type { components } from './generati/api';

export type AgentPending = components['schemas']['PendingOut'];

export type AgentEvent =
  | { type: 'text'; text: string }
  | { type: 'tool'; summary: string; status: 'running' | 'done' | 'failed' }
  | ({ type: 'confirm' } & AgentPending)
  | { type: 'error'; code: string; message: string }
  | { type: 'done' };

export async function* readAgentEvents(body: ReadableStream<Uint8Array>): AsyncGenerator<AgentEvent> {
  const reader = body.getReader();
  const decoder = new TextDecoder();
  let rest = '';
  try {
    for (;;) {
      const { done, value } = await reader.read();
      if (done) return;
      rest += decoder.decode(value, { stream: true });
      const lines = rest.split('\n');
      rest = lines.pop()!;
      for (const line of lines) if (line.startsWith('data: ')) yield JSON.parse(line.slice(6)) as AgentEvent;
    }
  } finally {
    reader.releaseLock();
  }
}
