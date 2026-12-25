// Procedural Web Audio API synthesizer for SNIPED tactical & arcade settlement SFX.
// Zero external asset dependencies; gracefully no-ops in headless/test environments.

class ArenaSfxEngine {
  private ctx: AudioContext | null = null;
  private muted = false;
  private lastZoneCombatAtMs = 0;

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

  /** Helper: synthesize one crisp metallic gold-coin strike with inharmonic bell partials. */
  private strikeCoin(ctx: AudioContext, startTime: number, baseFreq: number, peakGain: number, ringSec: number): void {
    const partials: readonly [ OscillatorType, number, number, number ][] = [
      ['sine', 1.0, 1.0, ringSec],
      ['triangle', 2.756, 0.42, ringSec * 0.68],
      ['sine', 4.18, 0.24, Math.min(0.075, ringSec * 0.36)],
    ];
    for (const [wave, ratio, weight, dur] of partials) {
      const osc = ctx.createOscillator();
      const gain = ctx.createGain();
      osc.type = wave;
      osc.frequency.setValueAtTime(baseFreq * ratio, startTime);
      gain.gain.setValueAtTime(0.0005, startTime);
      gain.gain.linearRampToValueAtTime(peakGain * weight, startTime + 0.0025);
      gain.gain.exponentialRampToValueAtTime(0.0005, startTime + dur);
      osc.connect(gain);
      gain.connect(ctx.destination);
      osc.start(startTime);
      osc.stop(startTime + dur + 0.01);
    }
  }

  /** Crisp sci-fi laser rifle / railgun shot when firing LONG or SHORT. */
  playLaserFire(side: 'LONG' | 'SHORT', combo = 1): void {
    const ctx = this.ensureContext();
    if (!ctx) return;
    const now = ctx.currentTime;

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
    gain.gain.linearRampToValueAtTime(0.18, now + 0.008);
    gain.gain.exponentialRampToValueAtTime(0.001, now + 0.2);

    osc.connect(filter);
    filter.connect(gain);
    gain.connect(ctx.destination);
    osc.start(now);
    osc.stop(now + 0.21);

    const hi = ctx.createOscillator();
    const hiGain = ctx.createGain();
    hi.type = 'triangle';
    hi.frequency.setValueAtTime((side === 'LONG' ? 2600 : 1900) * pitch, now);
    hi.frequency.exponentialRampToValueAtTime(side === 'LONG' ? 420 : 260, now + 0.11);
    hiGain.gain.setValueAtTime(0.11, now);
    hiGain.gain.exponentialRampToValueAtTime(0.001, now + 0.13);
    hi.connect(hiGain);
    hiGain.connect(ctx.destination);
    hi.start(now);
    hi.stop(now + 0.14);

    const sub = ctx.createOscillator();
    const subGain = ctx.createGain();
    sub.type = 'sine';
    sub.frequency.setValueAtTime(155, now);
    sub.frequency.exponentialRampToValueAtTime(42, now + 0.1);
    subGain.gain.setValueAtTime(0.2, now);
    subGain.gain.exponentialRampToValueAtTime(0.001, now + 0.11);
    sub.connect(subGain);
    subGain.connect(ctx.destination);
    sub.start(now);
    sub.stop(now + 0.12);
  }

  /** Position closed -> crisp gold coin-to-vault cash-in clink. */
  playClose(isProfit: boolean): void {
    const ctx = this.ensureContext();
    if (!ctx) return;
    const now = ctx.currentTime;

    if (isProfit) {
      // Crisp 3-coin cash-in cascade (C6 -> E6 -> G6 metallic coin clinks)
      this.strikeCoin(ctx, now, 1046.5, 0.095, 0.18);
      this.strikeCoin(ctx, now + 0.056, 1318.51, 0.108, 0.22);
      this.strikeCoin(ctx, now + 0.115, 1567.98, 0.122, 0.28);
    } else {
      // Tactile muted coin settle clink on stop-loss close
      this.strikeCoin(ctx, now, 880.0, 0.068, 0.13);
      this.strikeCoin(ctx, now + 0.055, 659.25, 0.058, 0.16);
    }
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

    gain.gain.setValueAtTime(0.12, now);
    gain.gain.exponentialRampToValueAtTime(0.001, now + 0.24);
    osc.connect(gain);
    gain.connect(ctx.destination);
    osc.start(now);
    osc.stop(now + 0.25);
  }

  /** 60s Round Settlement overlay -> uplifting victory fanfare + coin shimmer, or clean defeat cue. */
  playSettlement(isWin: boolean): void {
    const ctx = this.ensureContext();
    if (!ctx) return;
    const now = ctx.currentTime;

    if (isWin) {
      // Bright C-major9 victory arpeggio + celebratory double coin clink at the crest
      const notes = [523.25, 659.25, 783.99, 987.77, 1318.51];
      notes.forEach((freq, idx) => {
        const t = now + idx * 0.058;
        const osc = ctx.createOscillator();
        const gain = ctx.createGain();
        osc.type = 'triangle';
        osc.frequency.setValueAtTime(freq, t);
        const dur = idx === notes.length - 1 ? 0.36 : 0.2;
        gain.gain.setValueAtTime(0.001, t);
        gain.gain.linearRampToValueAtTime(0.13, t + 0.008);
        gain.gain.exponentialRampToValueAtTime(0.0008, t + dur);
        osc.connect(gain);
        gain.connect(ctx.destination);
        osc.start(t);
        osc.stop(t + dur + 0.01);
      });
      this.strikeCoin(ctx, now + 0.24, 1567.98, 0.095, 0.24);
      this.strikeCoin(ctx, now + 0.305, 2093.0, 0.105, 0.3);
      return;
    }

    // Defeat: smooth low-passed descending minor motif (clear feedback without harsh buzz)
    const lossNotes = [293.66, 233.08, 196.0, 146.83];
    lossNotes.forEach((freq, idx) => {
      const t = now + idx * 0.088;
      const dur = idx === lossNotes.length - 1 ? 0.34 : 0.19;
      const osc = ctx.createOscillator();
      const filter = ctx.createBiquadFilter();
      const gain = ctx.createGain();
      osc.type = 'sawtooth';
      osc.frequency.setValueAtTime(freq, t);
      if (idx === lossNotes.length - 1) {
        osc.frequency.exponentialRampToValueAtTime(freq * 0.92, t + dur);
      }
      filter.type = 'lowpass';
      filter.frequency.setValueAtTime(860 - idx * 130, t);
      gain.gain.setValueAtTime(0.001, t);
      gain.gain.linearRampToValueAtTime(0.105, t + 0.01);
      gain.gain.exponentialRampToValueAtTime(0.0008, t + dur);
      osc.connect(filter);
      filter.connect(gain);
      gain.connect(ctx.destination);
      osc.start(t);
      osc.stop(t + dur + 0.01);
    });
  }

  /** Ultra-short, quiet tempered-glass crackle (~58ms) when price shatters an OB or FVG. */
  playZoneCombat(kind: 'FVG_CLEARED' | 'OB_BROKEN' | 'OB_DEFENDED', isBullish: boolean): void {
    const nowMs = typeof performance !== 'undefined' ? performance.now() : Date.now();
    if (nowMs - this.lastZoneCombatAtMs < 380) return;
    this.lastZoneCombatAtMs = nowMs;

    const ctx = this.ensureContext();
    if (!ctx) return;
    const now = ctx.currentTime;

    if (kind === 'OB_DEFENDED') {
      const osc = ctx.createOscillator();
      const gain = ctx.createGain();
      osc.type = 'sine';
      osc.frequency.setValueAtTime(isBullish ? 2100 : 1780, now);
      gain.gain.setValueAtTime(0.016, now);
      gain.gain.exponentialRampToValueAtTime(0.0005, now + 0.038);
      osc.connect(gain);
      gain.connect(ctx.destination);
      osc.start(now);
      osc.stop(now + 0.042);
      return;
    }

    // 1. Micro high-passed fracture crack snap (~34ms) with 3 tiny crack impulses
    if (typeof ctx.createBuffer === 'function' && typeof ctx.createBufferSource === 'function') {
      const durSec = 0.036;
      const frames = Math.max(64, Math.floor(ctx.sampleRate * durSec));
      const buf = ctx.createBuffer(1, frames, ctx.sampleRate);
      const data = buf.getChannelData(0);
      const s1 = Math.floor(frames * 0.28);
      const s2 = Math.floor(frames * 0.58);
      for (let i = 0; i < frames; i++) {
        const env =
          i < s1
            ? Math.exp(-i / (frames * 0.07))
            : i < s2
              ? 0.75 * Math.exp(-(i - s1) / (frames * 0.06))
              : 0.5 * Math.exp(-(i - s2) / (frames * 0.08));
        data[i] = (Math.random() * 2 - 1) * env;
      }
      const noise = ctx.createBufferSource();
      noise.buffer = buf;

      const bp = ctx.createBiquadFilter();
      bp.type = 'bandpass';
      bp.frequency.setValueAtTime(kind === 'OB_BROKEN' ? 4200 : 4850, now);
      bp.Q.setValueAtTime(3.4, now);

      const nGain = ctx.createGain();
      nGain.gain.setValueAtTime(kind === 'OB_BROKEN' ? 0.034 : 0.026, now);
      nGain.gain.exponentialRampToValueAtTime(0.0005, now + durSec);

      noise.connect(bp);
      bp.connect(nGain);
      nGain.connect(ctx.destination);
      noise.start(now);
      noise.stop(now + durSec + 0.005);
    }

    // 2. Delicate crystalline splinter tings (~52ms, very low volume so it never fatigues)
    const base = kind === 'OB_BROKEN' ? (isBullish ? 3280 : 2960) : isBullish ? 3720 : 3420;
    const splinters: readonly [number, number, number][] = [
      [base, 0, 0.017],
      [base * 1.53, 0.011, 0.012],
    ];
    for (const [freq, offset, vol] of splinters) {
      const osc = ctx.createOscillator();
      const gain = ctx.createGain();
      osc.type = 'sine';
      const t = now + offset;
      osc.frequency.setValueAtTime(freq, t);
      osc.frequency.exponentialRampToValueAtTime(freq * 0.92, t + 0.048);
      gain.gain.setValueAtTime(vol, t);
      gain.gain.exponentialRampToValueAtTime(0.0004, t + 0.05);
      osc.connect(gain);
      gain.connect(ctx.destination);
      osc.start(t);
      osc.stop(t + 0.055);
    }
  }
}

export const arenaSfx = new ArenaSfxEngine();
