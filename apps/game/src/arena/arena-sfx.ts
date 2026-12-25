// Procedural Web Audio API synthesizer for tactical sniper & laser cannon SFX.
// Zero external asset dependencies; gracefully no-ops in headless/test environments.

class ArenaSfxEngine {
  private ctx: AudioContext | null = null;
  private muted = false;

  constructor() {
    try {
      const saved = typeof window !== 'undefined' ? window.localStorage.getItem('dl.arena.sfx_muted') : null;
      this.muted = saved === '1';
    } catch {
      this.muted = false;
    }
  }

  isMuted(): boolean {
    return this.muted;
  }

  setMuted(next: boolean): void {
    this.muted = next;
    try {
      if (typeof window !== 'undefined') {
        window.localStorage.setItem('dl.arena.sfx_muted', next ? '1' : '0');
      }
    } catch {
      // ignore storage failures
    }
  }

  private ensureContext(): AudioContext | null {
    if (this.muted || typeof window === 'undefined') return null;
    const AudioCtx =
      window.AudioContext ||
      (window as unknown as { webkitAudioContext?: typeof AudioContext }).webkitAudioContext;
    if (!AudioCtx) return null;
    if (!this.ctx) {
      try {
        this.ctx = new AudioCtx();
      } catch {
        return null;
      }
    }
    if (this.ctx.state === 'suspended') {
      void this.ctx.resume().catch(() => {});
    }
    return this.ctx;
  }

  /** Crisp sci-fi laser rifle / railgun shot when firing LONG or SHORT. */
  playLaserFire(side: 'LONG' | 'SHORT', combo = 1): void {
    const ctx = this.ensureContext();
    if (!ctx) return;
    const now = ctx.currentTime;

    // 1. Primary plasma laser sweep
    const osc = ctx.createOscillator();
    const gain = ctx.createGain();
    osc.type = 'sawtooth';
    const pitch = 1 + Math.min(4, Math.max(0, combo - 1)) * 0.14;
    const startFreq = (side === 'LONG' ? 1680 : 1240) * pitch;
    const endFreq = side === 'LONG' ? 190 : 110;
    osc.frequency.setValueAtTime(startFreq, now);
    osc.frequency.exponentialRampToValueAtTime(endFreq, now + 0.17);

    const filter = ctx.createBiquadFilter();
    filter.type = 'bandpass';
    filter.frequency.setValueAtTime(side === 'LONG' ? 2200 : 1500, now);
    filter.Q.setValueAtTime(2.4, now);

    gain.gain.setValueAtTime(0.001, now);
    gain.gain.linearRampToValueAtTime(0.22, now + 0.008);
    gain.gain.exponentialRampToValueAtTime(0.001, now + 0.21);

    osc.connect(filter);
    filter.connect(gain);
    gain.connect(ctx.destination);
    osc.start(now);
    osc.stop(now + 0.22);

    // 2. High-energy harmonic "pew" shimmer
    const hi = ctx.createOscillator();
    const hiGain = ctx.createGain();
    hi.type = 'triangle';
    hi.frequency.setValueAtTime((side === 'LONG' ? 2600 : 1900) * pitch, now);
    hi.frequency.exponentialRampToValueAtTime(side === 'LONG' ? 420 : 260, now + 0.12);
    hiGain.gain.setValueAtTime(0.14, now);
    hiGain.gain.exponentialRampToValueAtTime(0.001, now + 0.14);
    hi.connect(hiGain);
    hiGain.connect(ctx.destination);
    hi.start(now);
    hi.stop(now + 0.15);

    // 3. Punchy sub-bass recoil thump
    const sub = ctx.createOscillator();
    const subGain = ctx.createGain();
    sub.type = 'sine';
    sub.frequency.setValueAtTime(160, now);
    sub.frequency.exponentialRampToValueAtTime(42, now + 0.11);
    subGain.gain.setValueAtTime(0.24, now);
    subGain.gain.exponentialRampToValueAtTime(0.001, now + 0.12);
    sub.connect(subGain);
    subGain.connect(ctx.destination);
    sub.start(now);
    sub.stop(now + 0.13);
  }

  /** Lock-in / close position cue. */
  playClose(isProfit: boolean): void {
    const ctx = this.ensureContext();
    if (!ctx) return;
    const now = ctx.currentTime;
    const freqs = isProfit ? [660, 990] : [320, 210];
    freqs.forEach((f, idx) => {
      const osc = ctx.createOscillator();
      const gain = ctx.createGain();
      osc.type = 'triangle';
      const t = now + idx * 0.055;
      osc.frequency.setValueAtTime(f, t);
      gain.gain.setValueAtTime(0.14, t);
      gain.gain.exponentialRampToValueAtTime(0.001, t + 0.14);
      osc.connect(gain);
      gain.connect(ctx.destination);
      osc.start(t);
      osc.stop(t + 0.15);
    });
  }

  /** Futuristic skill activation cue. */
  playSkill(code: 'OVERDRIVE' | 'AEGIS' | 'FLIP' | 'LOCK'): void {
    const ctx = this.ensureContext();
    if (!ctx) return;
    const now = ctx.currentTime;
    const osc = ctx.createOscillator();
    const gain = ctx.createGain();

    if (code === 'OVERDRIVE') {
      osc.type = 'sawtooth';
      osc.frequency.setValueAtTime(240, now);
      osc.frequency.exponentialRampToValueAtTime(1400, now + 0.24);
    } else if (code === 'AEGIS') {
      osc.type = 'sine';
      osc.frequency.setValueAtTime(520, now);
      osc.frequency.exponentialRampToValueAtTime(1040, now + 0.22);
    } else if (code === 'FLIP') {
      osc.type = 'triangle';
      osc.frequency.setValueAtTime(980, now);
      osc.frequency.exponentialRampToValueAtTime(360, now + 0.09);
      osc.frequency.exponentialRampToValueAtTime(1180, now + 0.19);
    } else {
      osc.type = 'square';
      osc.frequency.setValueAtTime(880, now);
      osc.frequency.setValueAtTime(1320, now + 0.07);
    }

    gain.gain.setValueAtTime(0.13, now);
    gain.gain.exponentialRampToValueAtTime(0.001, now + 0.25);
    osc.connect(gain);
    gain.connect(ctx.destination);
    osc.start(now);
    osc.stop(now + 0.26);
  }

  /** Victory fanfare or liquidation power-down. */
  playSettlement(isWin: boolean): void {
    const ctx = this.ensureContext();
    if (!ctx) return;
    const now = ctx.currentTime;
    const notes = isWin ? [523.25, 659.25, 783.99, 1046.5] : [310, 233, 155];
    notes.forEach((freq, idx) => {
      const osc = ctx.createOscillator();
      const gain = ctx.createGain();
      osc.type = isWin ? 'triangle' : 'sawtooth';
      const t = now + idx * (isWin ? 0.07 : 0.1);
      osc.frequency.setValueAtTime(freq, t);
      gain.gain.setValueAtTime(0.16, t);
      gain.gain.exponentialRampToValueAtTime(0.001, t + 0.28);
      osc.connect(gain);
      gain.connect(ctx.destination);
      osc.start(t);
      osc.stop(t + 0.3);
    });
  }

  /** Subtle crystalline shield-break or defense cue for SMC FVG/OB combat events. */
  playZoneCombat(kind: 'FVG_CLEARED' | 'OB_BROKEN' | 'OB_DEFENDED', isBullish: boolean): void {
    const ctx = this.ensureContext();
    if (!ctx) return;
    const now = ctx.currentTime;

    if (kind === 'OB_DEFENDED') {
      const osc = ctx.createOscillator();
      const gain = ctx.createGain();
      osc.type = 'sine';
      osc.frequency.setValueAtTime(isBullish ? 920 : 620, now);
      osc.frequency.exponentialRampToValueAtTime(isBullish ? 1240 : 480, now + 0.08);
      gain.gain.setValueAtTime(0.065, now);
      gain.gain.exponentialRampToValueAtTime(0.001, now + 0.09);
      osc.connect(gain);
      gain.connect(ctx.destination);
      osc.start(now);
      osc.stop(now + 0.1);
      return;
    }

    const isOb = kind === 'OB_BROKEN';
    const freqs = isBullish ? (isOb ? [760, 1480] : [980, 1620]) : isOb ? [540, 290] : [720, 410];
    freqs.forEach((f, idx) => {
      const osc = ctx.createOscillator();
      const gain = ctx.createGain();
      osc.type = 'triangle';
      const t = now + idx * 0.038;
      osc.frequency.setValueAtTime(f, t);
      osc.frequency.exponentialRampToValueAtTime(f * (isBullish ? 1.18 : 0.84), t + 0.09);
      gain.gain.setValueAtTime(isOb ? 0.105 : 0.08, t);
      gain.gain.exponentialRampToValueAtTime(0.001, t + 0.1);
      osc.connect(gain);
      gain.connect(ctx.destination);
      osc.start(t);
      osc.stop(t + 0.11);
    });
  }
}

export const arenaSfx = new ArenaSfxEngine();
