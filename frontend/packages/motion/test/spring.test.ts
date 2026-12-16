import { describe, it, expect, beforeEach } from 'vitest';
import { SpringValue, Springs, springConfig, presets, projection, rubberband, setScheduler, resetTicker } from '../src';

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
    advance(frames: number, ms = 1000 / 60) {
      for (let i = 0; i < frames; i++) {
        t += ms;
        const q = queue;
        queue = [];
        for (const cb of q) cb(t);
      }
    },
  };
}

describe('SpringValue', () => {
  it('raggiunge l\'obiettivo e si ferma', () => {
    const s = new SpringValue(0, presets.standard);
    s.target = 100;
    let steps = 0;
    while (!s.step(16.67) && steps < 600) steps++;
    expect(s.value).toBe(100);
    expect(s.velocity).toBe(0);
    // circa mezzo secondo con response 0,42
    expect(steps * 16.67).toBeLessThan(1500);
  });

  it('senza rimbalzo con dampingRatio 1 non supera l\'obiettivo', () => {
    const s = new SpringValue(0, springConfig(0.4, 1));
    s.target = 100;
    let max = 0;
    for (let i = 0; i < 200; i++) {
      s.step(16.67);
      max = Math.max(max, s.value);
    }
    expect(max).toBeLessThanOrEqual(100.01);
  });

  it('con dampingRatio basso rimbalza', () => {
    const s = new SpringValue(0, springConfig(0.4, 0.4));
    s.target = 100;
    let max = 0;
    for (let i = 0; i < 200; i++) {
      s.step(16.67);
      max = Math.max(max, s.value);
    }
    expect(max).toBeGreaterThan(105);
  });

  it('il passo è indipendente dalla frequenza dei fotogrammi', () => {
    const a = new SpringValue(0);
    const b = new SpringValue(0);
    a.target = b.target = 50;
    for (let i = 0; i < 30; i++) a.step(16);
    for (let i = 0; i < 60; i++) b.step(8);
    expect(Math.abs(a.value - b.value)).toBeLessThan(0.5);
  });
});

describe('Springs', () => {
  let sched: ReturnType<typeof manualScheduler>;
  beforeEach(() => {
    resetTicker();
    sched = manualScheduler();
    setScheduler(sched);
  });

  it('chiama onUpdate una volta per fotogramma con tutti i valori', () => {
    const calls: Array<Record<string, number>> = [];
    const s = new Springs({ x: 0, y: 0 }, (v) => calls.push({ ...v }));
    s.to({ x: 100, y: 50 });
    sched.advance(3);
    expect(calls.length).toBe(3);
    expect(calls[2].x).toBeGreaterThan(0);
    expect(calls[2].y).toBeGreaterThan(0);
  });

  it('eredita la velocità quando cambia obiettivo a metà corsa', () => {
    const s = new Springs({ x: 0 }, () => {});
    s.to({ x: 100 });
    sched.advance(10);
    const v = s.velocity('x');
    const pos = s.get('x');
    expect(v).toBeGreaterThan(0);
    s.to({ x: 0 });
    // subito dopo il cambio la velocità è quella di prima, non zero
    expect(s.velocity('x')).toBe(v);
    sched.advance(1);
    // continua ancora un poco nella direzione precedente
    expect(s.get('x')).toBeGreaterThan(pos);
  });

  it('usa la velocità passata al rilascio', () => {
    const s = new Springs({ x: 0 }, () => {});
    s.to({ x: 0 }, { velocity: { x: 3000 } });
    sched.advance(4);
    expect(s.get('x')).toBeGreaterThan(20);
  });

  it('stop ferma tutto dove si trova', async () => {
    const s = new Springs({ x: 0 }, () => {});
    const done = s.to({ x: 100 });
    sched.advance(5);
    const here = s.get('x');
    s.stop();
    await done;
    sched.advance(5);
    expect(s.get('x')).toBe(here);
    expect(s.moving).toBe(false);
  });

  it('la promessa si risolve a riposo', async () => {
    const s = new Springs({ x: 0 }, () => {});
    let resolved = false;
    s.to({ x: 10 }).then(() => (resolved = true));
    sched.advance(200);
    await Promise.resolve();
    expect(resolved).toBe(true);
    expect(s.get('x')).toBe(10);
  });
});

describe('utilità', () => {
  it('projection va avanti nella direzione della velocità', () => {
    expect(projection(0, 1000)).toBeGreaterThan(100);
    expect(projection(0, -1000)).toBeLessThan(-100);
    expect(projection(10, 0)).toBe(10);
  });

  it('rubberband resta sotto la dimensione', () => {
    expect(rubberband(10000, 300)).toBeLessThan(300);
    expect(rubberband(-50, 300)).toBeLessThan(0);
    expect(Math.abs(rubberband(50, 300))).toBeLessThan(50);
  });
});
