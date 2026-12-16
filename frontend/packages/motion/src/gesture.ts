// Riconoscimento dei gesti con i pointer event: tocco, pressione lunga,
// trascinamento e scorrimento con soglie. Più riconoscitori possono ascoltare
// lo stesso dito (per esempio una scheda dentro le pagine della Home): il primo
// che supera la propria soglia se lo prende e gli altri vengono annullati.

import { VelocityTracker } from './velocity';
import { beginGesture, endGesture } from './gestureLock';
import { markInput } from './perf';

export type Axis = 'x' | 'y' | 'both';

export interface GesturePoint {
  x: number;
  y: number;
  t: number;
  pointerId: number;
}

export interface DragState {
  startX: number;
  startY: number;
  x: number;
  y: number;
  dx: number;
  dy: number;
  /** px al secondo */
  vx: number;
  vy: number;
  /** il trascinamento è iniziato dopo una pressione lunga */
  afterLongPress: boolean;
  pointerId: number;
}

export interface SwipeInfo {
  direction: 'left' | 'right' | 'up' | 'down';
  velocity: number;
  distance: number;
}

export interface GestureOptions {
  /** direzioni in cui il riconoscitore prende il trascinamento */
  axis?: Axis;
  /** px prima di considerare il movimento un trascinamento */
  dragThreshold?: number;
  /** ms per la pressione lunga; false la disattiva */
  longPress?: number | false;
  /** movimento tollerato durante la pressione lunga */
  longPressTolerance?: number;
  /** dopo una pressione lunga il movimento diventa un trascinamento libero */
  dragAfterLongPress?: boolean;
  /** se false il trascinamento parte solo dopo la pressione lunga */
  dragWithoutLongPress?: boolean;
  /** soglie dello scorrimento rapido */
  swipeDistance?: number;
  swipeVelocity?: number;
  enabled?: boolean;
  onDown?(p: GesturePoint): void;
  onTap?(p: GesturePoint): void;
  onLongPress?(p: GesturePoint): void;
  onDragStart?(s: DragState): void;
  onDrag?(s: DragState): void;
  onDragEnd?(s: DragState): void;
  onSwipe?(s: SwipeInfo): void;
  /** il dito è stato preso da un altro gesto o il sistema l'ha annullato */
  onCancel?(): void;
  onUp?(p: GesturePoint): void;
}

export interface Timers {
  set(cb: () => void, ms: number): unknown;
  clear(h: unknown): void;
}

const defaultTimers: Timers = {
  set: (cb, ms) => setTimeout(cb, ms),
  clear: (h) => clearTimeout(h as ReturnType<typeof setTimeout>),
};

type Phase = 'idle' | 'pressing' | 'longpressed' | 'dragging' | 'done';

/** Arena di un dito: i riconoscitori interessati, nell'ordine dal più interno. */
export class Arena {
  members: GestureRecognizer[] = [];
  owner: GestureRecognizer | null = null;

  add(r: GestureRecognizer) {
    if (!this.members.includes(r)) this.members.push(r);
  }

  claim(r: GestureRecognizer): boolean {
    if (this.owner && this.owner !== r) return false;
    if (!this.owner) {
      this.owner = r;
      for (const m of this.members) if (m !== r) m.cancel();
    }
    return true;
  }

  move(x: number, y: number, t: number) {
    if (this.owner) {
      this.owner.move(x, y, t);
      return;
    }
    for (const m of [...this.members]) {
      m.move(x, y, t);
      if (this.owner) break;
    }
  }

  up(x: number, y: number, t: number) {
    if (this.owner) {
      this.owner.up(x, y, t);
      return;
    }
    // Il tocco va solo al più interno che lo gestisce.
    let tapped = false;
    for (const m of [...this.members]) {
      if (!tapped && m.wantsTap()) {
        m.up(x, y, t);
        tapped = true;
      } else m.cancel();
    }
  }

  cancel() {
    for (const m of [...this.members]) m.cancel();
  }
}

export class GestureRecognizer {
  options: GestureOptions;
  private phase: Phase = 'idle';
  private start: GesturePoint | null = null;
  private tracker = new VelocityTracker();
  private timer: unknown = null;
  private arena: Arena | null = null;
  private last = { x: 0, y: 0, t: 0 };
  private longPressed = false;
  private holdsLock = false;
  private timers: Timers;

  constructor(options: GestureOptions, timers: Timers = defaultTimers) {
    this.options = options;
    this.timers = timers;
  }

  get active(): boolean {
    return this.phase !== 'idle' && this.phase !== 'done';
  }

  get dragging(): boolean {
    return this.phase === 'dragging';
  }

  wantsTap(): boolean {
    return !!this.options.onTap && this.phase === 'pressing';
  }

  down(x: number, y: number, t: number, pointerId = 1, arena: Arena | null = null) {
    if (this.options.enabled === false) return;
    this.clearTimer();
    this.arena = arena;
    arena?.add(this);
    this.phase = 'pressing';
    this.longPressed = false;
    this.start = { x, y, t, pointerId };
    this.last = { x, y, t };
    this.tracker.reset();
    this.tracker.add(x, y, t);
    this.options.onDown?.(this.start);
    const lp = this.options.longPress ?? false;
    if (lp !== false && (this.options.onLongPress || this.options.dragAfterLongPress)) {
      this.timer = this.timers.set(() => this.fireLongPress(), lp);
    }
  }

  move(x: number, y: number, t: number) {
    if (!this.start || !this.active) return;
    this.last = { x, y, t };
    this.tracker.add(x, y, t);
    const dx = x - this.start.x;
    const dy = y - this.start.y;
    const o = this.options;

    if (this.phase === 'pressing') {
      const tol = o.longPressTolerance ?? 10;
      if (Math.hypot(dx, dy) > tol) this.clearTimer();
      if (o.dragWithoutLongPress === false) {
        if (Math.hypot(dx, dy) > tol) this.cancel();
        return;
      }
      const th = o.dragThreshold ?? 8;
      const axis = o.axis ?? 'both';
      const ax = Math.abs(dx);
      const ay = Math.abs(dy);
      let wants = false;
      if (axis === 'both') wants = Math.hypot(dx, dy) > th;
      else if (axis === 'x') wants = ax > th && ax > ay;
      else wants = ay > th && ay > ax;
      if (wants) {
        if (!this.hasDragHandlers()) return;
        if (this.arena && !this.arena.claim(this)) return;
        this.beginDrag(t);
      } else if (axis !== 'both' && Math.hypot(dx, dy) > th * 1.5 && !this.arena?.owner) {
        // Movimento nella direzione sbagliata: lascio il dito agli altri.
        if (this.arena && this.arena.members.length > 1) this.cancel();
      }
      return;
    }

    if (this.phase === 'longpressed') {
      const tol = o.longPressTolerance ?? 10;
      if (Math.hypot(dx, dy) > tol / 2 && o.dragAfterLongPress) this.beginDrag(t);
      return;
    }

    if (this.phase === 'dragging') o.onDrag?.(this.state(t));
  }

  up(x: number, y: number, t: number) {
    if (!this.start || !this.active) return;
    this.move(x, y, t);
    if (!this.active) return;
    this.clearTimer();
    const o = this.options;
    const p: GesturePoint = { x, y, t, pointerId: this.start.pointerId };
    if (this.phase === 'dragging') {
      const s = this.state(t, true);
      o.onDragEnd?.(s);
      this.maybeSwipe(s);
    } else if (this.phase === 'pressing') {
      o.onTap?.(p);
    }
    o.onUp?.(p);
    this.finish();
  }

  cancel() {
    if (!this.active) return;
    this.clearTimer();
    const wasDragging = this.phase === 'dragging';
    if (wasDragging) this.options.onDragEnd?.(this.state(this.last.t, true));
    this.options.onCancel?.();
    this.finish();
  }

  private hasDragHandlers() {
    const o = this.options;
    return !!(o.onDragStart || o.onDrag || o.onDragEnd || o.onSwipe);
  }

  private fireLongPress() {
    this.timer = null;
    if (this.phase !== 'pressing' || !this.start) return;
    if (this.arena && !this.arena.claim(this)) return;
    this.phase = 'longpressed';
    this.longPressed = true;
    if (!this.holdsLock) {
      beginGesture();
      this.holdsLock = true;
    }
    this.options.onLongPress?.({ ...this.start, t: this.last.t });
  }

  private beginDrag(t: number) {
    this.phase = 'dragging';
    if (!this.holdsLock) {
      beginGesture();
      this.holdsLock = true;
    }
    markInput(t);
    const s = this.state(t);
    this.options.onDragStart?.(s);
    this.options.onDrag?.(s);
  }

  private maybeSwipe(s: DragState) {
    const o = this.options;
    if (!o.onSwipe) return;
    const minD = o.swipeDistance ?? 40;
    const minV = o.swipeVelocity ?? 400;
    const horizontal = Math.abs(s.dx) >= Math.abs(s.dy);
    const d = horizontal ? s.dx : s.dy;
    const v = horizontal ? s.vx : s.vy;
    if (Math.abs(d) >= minD || Math.abs(v) >= minV) {
      if (Math.sign(d) !== Math.sign(v) && Math.abs(v) >= minV) return;
      const direction = horizontal ? (d < 0 ? 'left' : 'right') : d < 0 ? 'up' : 'down';
      o.onSwipe({ direction, velocity: Math.abs(v), distance: Math.abs(d) });
    }
  }

  private state(t: number, final = false): DragState {
    const s = this.start!;
    const { vx, vy } = this.tracker.get(final ? t : undefined);
    return {
      startX: s.x,
      startY: s.y,
      x: this.last.x,
      y: this.last.y,
      dx: this.last.x - s.x,
      dy: this.last.y - s.y,
      vx,
      vy,
      afterLongPress: this.longPressed,
      pointerId: s.pointerId,
    };
  }

  private clearTimer() {
    if (this.timer !== null) this.timers.clear(this.timer);
    this.timer = null;
  }

  private finish() {
    this.phase = 'done';
    this.clearTimer();
    if (this.holdsLock) {
      this.holdsLock = false;
      endGesture();
    }
    this.start = null;
    this.arena = null;
  }
}
