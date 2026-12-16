import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest';
import { GestureRecognizer, Arena, isGestureActive, resetGestureLock, resetTicker } from '../src';

beforeEach(() => {
  vi.useFakeTimers();
  resetGestureLock();
  resetTicker();
});
afterEach(() => {
  vi.useRealTimers();
});

describe('GestureRecognizer', () => {
  it('un tocco breve è un tap', () => {
    const onTap = vi.fn();
    const onDragStart = vi.fn();
    const r = new GestureRecognizer({ onTap, onDragStart, longPress: 450, onLongPress: () => {} });
    r.down(100, 100, 0);
    r.move(102, 101, 50);
    r.up(102, 101, 80);
    expect(onTap).toHaveBeenCalledOnce();
    expect(onDragStart).not.toHaveBeenCalled();
  });

  it('oltre la soglia diventa trascinamento e niente tap', () => {
    const onTap = vi.fn();
    const onDrag = vi.fn();
    const onDragEnd = vi.fn();
    const r = new GestureRecognizer({ onTap, onDrag, onDragEnd, dragThreshold: 8 });
    r.down(0, 0, 0);
    r.move(5, 0, 10);
    expect(onDrag).not.toHaveBeenCalled();
    r.move(20, 0, 20);
    expect(onDrag).toHaveBeenCalled();
    expect(isGestureActive()).toBe(true);
    r.up(40, 0, 40);
    expect(onTap).not.toHaveBeenCalled();
    expect(onDragEnd).toHaveBeenCalledOnce();
    expect(isGestureActive()).toBe(false);
  });

  it('calcola la velocità del rilascio', () => {
    let end: { vx: number } | null = null;
    const r = new GestureRecognizer({ onDragEnd: (s) => (end = s) });
    r.down(0, 0, 0);
    for (let i = 1; i <= 10; i++) r.move(i * 10, 0, i * 10);
    r.up(100, 0, 100);
    // 10 px ogni 10 ms = 1000 px/s
    expect(end!.vx).toBeGreaterThan(900);
    expect(end!.vx).toBeLessThan(1100);
  });

  it('se il dito si ferma prima di alzarsi la velocità è zero', () => {
    let end: { vx: number } | null = null;
    const r = new GestureRecognizer({ onDragEnd: (s) => (end = s) });
    r.down(0, 0, 0);
    for (let i = 1; i <= 10; i++) r.move(i * 10, 0, i * 10);
    r.up(100, 0, 400);
    expect(end!.vx).toBe(0);
  });

  it('pressione lunga dopo il tempo indicato', () => {
    const onLongPress = vi.fn();
    const onTap = vi.fn();
    const r = new GestureRecognizer({ onLongPress, onTap, longPress: 450 });
    r.down(0, 0, 0);
    vi.advanceTimersByTime(460);
    expect(onLongPress).toHaveBeenCalledOnce();
    r.up(0, 0, 500);
    expect(onTap).not.toHaveBeenCalled();
  });

  it('muoversi annulla la pressione lunga', () => {
    const onLongPress = vi.fn();
    const r = new GestureRecognizer({ onLongPress, longPress: 450, longPressTolerance: 10 });
    r.down(0, 0, 0);
    r.move(30, 0, 100);
    vi.advanceTimersByTime(500);
    expect(onLongPress).not.toHaveBeenCalled();
  });

  it('dopo la pressione lunga il movimento trascina', () => {
    const onDrag = vi.fn();
    const r = new GestureRecognizer({ onLongPress: () => {}, longPress: 400, dragAfterLongPress: true, dragWithoutLongPress: false, onDrag });
    r.down(0, 0, 0);
    vi.advanceTimersByTime(410);
    r.move(30, 30, 500);
    expect(onDrag).toHaveBeenCalled();
    expect(onDrag.mock.calls[0][0].afterLongPress).toBe(true);
  });

  it('riconosce lo scorrimento rapido', () => {
    const onSwipe = vi.fn();
    const r = new GestureRecognizer({ axis: 'x', onSwipe });
    r.down(500, 100, 0);
    r.move(480, 100, 10);
    r.move(420, 100, 30);
    r.up(400, 100, 40);
    expect(onSwipe).toHaveBeenCalledOnce();
    expect(onSwipe.mock.calls[0][0].direction).toBe('left');
  });
});

describe('Arena', () => {
  it('l\'elemento interno vince sul tocco, quello esterno sullo scorrimento orizzontale', () => {
    const arena = new Arena();
    const cardTap = vi.fn();
    const cardCancel = vi.fn();
    const pagerDrag = vi.fn();
    const card = new GestureRecognizer({ onTap: cardTap, onCancel: cardCancel, longPress: 450, onLongPress: () => {} });
    const pager = new GestureRecognizer({ axis: 'x', onDrag: pagerDrag });
    card.down(100, 100, 0, 1, arena);
    pager.down(100, 100, 0, 1, arena);
    arena.move(130, 102, 30);
    expect(pagerDrag).toHaveBeenCalled();
    expect(cardCancel).toHaveBeenCalled();
    arena.up(150, 102, 60);
    expect(cardTap).not.toHaveBeenCalled();
  });

  it('un tocco va solo all\'elemento più interno', () => {
    const arena = new Arena();
    const inner = vi.fn();
    const outer = vi.fn();
    new GestureRecognizer({ onTap: inner }).down(0, 0, 0, 1, arena);
    new GestureRecognizer({ onTap: outer }).down(0, 0, 0, 1, arena);
    arena.up(0, 0, 50);
    expect(inner).toHaveBeenCalledOnce();
    expect(outer).not.toHaveBeenCalled();
  });

  it('il pager orizzontale lascia il movimento verticale all\'interno', () => {
    const arena = new Arena();
    const innerDrag = vi.fn();
    const pagerCancel = vi.fn();
    const inner = new GestureRecognizer({ axis: 'y', onDrag: innerDrag });
    const pager = new GestureRecognizer({ axis: 'x', onDrag: () => {}, onCancel: pagerCancel });
    inner.down(0, 0, 0, 1, arena);
    pager.down(0, 0, 0, 1, arena);
    arena.move(2, 30, 20);
    expect(innerDrag).toHaveBeenCalled();
    expect(pagerCancel).toHaveBeenCalled();
  });
});
