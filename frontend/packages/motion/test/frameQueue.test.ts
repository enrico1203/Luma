import { describe, it, expect, beforeEach } from 'vitest';
import { createFrameQueue, beginGesture, endGesture, resetGestureLock, setScheduler, resetTicker } from '../src';

function manualScheduler() {
  let t = 0;
  let queue: Array<(t: number) => void> = [];
  return {
    request(cb: (t: number) => void) {
      queue.push(cb);
      return queue.length;
    },
    cancel() {
      queue = [];
    },
    now: () => t,
    pending: () => queue.length,
    frame() {
      t += 16.67;
      const q = queue;
      queue = [];
      for (const cb of q) cb(t);
    },
  };
}

describe('coda degli aggiornamenti', () => {
  let sched: ReturnType<typeof manualScheduler>;
  beforeEach(() => {
    resetTicker();
    resetGestureLock();
    sched = manualScheduler();
    setScheduler(sched);
  });

  it('applica una volta per fotogramma e fonde le chiavi uguali', () => {
    const q = createFrameQueue();
    const applied: string[] = [];
    q.enqueue('temp', () => applied.push('t1'));
    q.enqueue('temp', () => applied.push('t2'));
    q.enqueue('hum', () => applied.push('h1'));
    expect(applied).toEqual([]);
    sched.frame();
    expect(applied).toEqual(['t2', 'h1']);
    sched.frame();
    expect(applied).toEqual(['t2', 'h1']);
  });

  it('aspetta la fine del gesto', () => {
    const q = createFrameQueue();
    const applied: number[] = [];
    beginGesture();
    q.enqueue('a', () => applied.push(1));
    sched.frame();
    sched.frame();
    expect(applied).toEqual([]);
    expect(q.size).toBe(1);
    endGesture();
    sched.frame();
    expect(applied).toEqual([1]);
  });

  it('durante il gesto non tiene acceso il ciclo dei fotogrammi', () => {
    const q = createFrameQueue();
    beginGesture();
    q.enqueue('a', () => {});
    sched.frame();
    expect(sched.pending()).toBe(0);
    endGesture();
    expect(sched.pending()).toBe(1);
  });
});
