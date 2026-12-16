import { expect, test } from 'vitest';
import { readAgentEvents } from '../src/agent';

test('ricompone gli eventi spezzati tra un blocco e l’altro, anche a metà di una lettera accentata', async () => {
  const bytes = new TextEncoder().encode('data: {"type":"text","text":"È buio"}\n\ndata: {"type":"done"}\n\n');
  const body = new ReadableStream<Uint8Array>({
    start(c) {
      for (const b of bytes) c.enqueue(new Uint8Array([b]));
      c.close();
    },
  });
  const events = [];
  for await (const e of readAgentEvents(body)) events.push(e);
  expect(events).toEqual([{ type: 'text', text: 'È buio' }, { type: 'done' }]);
});
