// Stima della velocità del dito sugli ultimi campioni (px al secondo).

interface Sample {
  x: number;
  y: number;
  t: number;
}

export class VelocityTracker {
  private samples: Sample[] = [];
  constructor(private windowMs = 100) {}

  reset() {
    this.samples = [];
  }

  add(x: number, y: number, t: number) {
    this.samples.push({ x, y, t });
    const limit = t - this.windowMs;
    while (this.samples.length > 2 && this.samples[0].t < limit) this.samples.shift();
  }

  get(now?: number): { vx: number; vy: number } {
    const s = this.samples;
    if (s.length < 2) return { vx: 0, vy: 0 };
    const last = s[s.length - 1];
    // Se il dito è fermo da un po' prima del rilascio, la velocità è zero.
    if (now !== undefined && now - last.t > 60) return { vx: 0, vy: 0 };
    const first = s[0];
    const dt = (last.t - first.t) / 1000;
    if (dt <= 0) return { vx: 0, vy: 0 };
    return { vx: (last.x - first.x) / dt, vy: (last.y - first.y) / dt };
  }
}
