import type { AnimationEffect } from './types.ts';

/** Presentation-only effect lifetime management. It owns no game projection. */
export class AnimationTimeline {
  private readonly active = new Map<string, AnimationEffect>();

  add(effect: AnimationEffect): void {
    this.prune(effect.startedAt);
    if (!this.active.has(effect.id)) {
      this.active.set(effect.id, effect);
    }
  }

  clear(): void {
    this.active.clear();
  }

  effects(now: number): readonly AnimationEffect[] {
    this.prune(now);
    return [...this.active.values()].sort((left, right) => left.startedAt - right.startedAt);
  }

  nextExpiry(): number | null {
    let earliest: number | null = null;
    for (const effect of this.active.values()) {
      const expiry = effect.startedAt + effect.durationMs;
      earliest = earliest === null ? expiry : Math.min(earliest, expiry);
    }
    return earliest;
  }

  private prune(now: number): void {
    for (const [id, effect] of this.active) {
      if (effect.startedAt + effect.durationMs <= now) {
        this.active.delete(id);
      }
    }
  }
}
