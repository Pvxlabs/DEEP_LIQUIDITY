import { useEffect, useRef } from 'react';

import { EFFECT_REGISTRY } from './effectRegistry.ts';
import type { AnimationEffect, AnimationEffectTone } from './types.ts';

export interface AnimationLayerProps {
  readonly effects: readonly AnimationEffect[];
}

/**
 * Read-only visual layer. Canvas and WAAPI use effect descriptors only and do
 * not receive a writable game-state object.
 */
export function AnimationLayer({ effects }: AnimationLayerProps) {
  if (effects.length === 0) {
    return null;
  }

  return (
    <div className="animation-layer" aria-hidden="true" data-testid="animation-layer">
      <CanvasEffects effects={effects} />
      {effects.map((effect) => <EffectCue effect={effect} key={effect.id} />)}
    </div>
  );
}

function EffectCue({ effect }: { readonly effect: AnimationEffect }) {
  const cueRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    const cue = cueRef.current;
    if (cue === null || prefersReducedMotion()) {
      return;
    }
    try {
      cue.animate(cueKeyframes(effect), {
        duration: effect.durationMs,
        easing: 'cubic-bezier(0.15, 0.85, 0.3, 1)',
        fill: 'both',
      });
    } catch {
      // WAAPI is optional; the Canvas and static cue remain valid fallbacks.
    }
  }, [effect]);

  if (effect.kind === 'BOSS_DAMAGE_HIT') {
    return (
      <div
        className={`animation-damage-float animation-cue-${effect.tone.toLowerCase()}`}
        data-damage-float="true"
        data-effect-kind={effect.kind}
        data-effect-target={effect.target}
        ref={cueRef}
      >
        <strong>{effect.valueText ?? effect.label}</strong>
        {effect.subLabel ? <small>{effect.subLabel}</small> : null}
      </div>
    );
  }

  return (
    <div
      className={`animation-cue animation-cue-${effect.tone.toLowerCase()}`}
      data-effect-kind={effect.kind}
      data-effect-target={effect.target}
      ref={cueRef}
    >
      <span>{effect.label}</span>
    </div>
  );
}

function CanvasEffects({ effects }: { readonly effects: readonly AnimationEffect[] }) {
  const canvasRef = useRef<HTMLCanvasElement>(null);

  useEffect(() => {
    const canvas = canvasRef.current;
    if (canvas === null || prefersReducedMotion()) {
      return;
    }
    let context: CanvasRenderingContext2D | null = null;
    try {
      context = canvas.getContext('2d');
    } catch {
      return;
    }
    if (context === null) {
      return;
    }

    let frameId = 0;
    const resize = () => {
      const scale = window.devicePixelRatio || 1;
      const width = Math.max(canvas.clientWidth, window.innerWidth);
      const height = Math.max(canvas.clientHeight, window.innerHeight);
      canvas.width = Math.floor(width * scale);
      canvas.height = Math.floor(height * scale);
      context?.setTransform(scale, 0, 0, scale, 0, 0);
    };
    const draw = (now: number) => {
      const width = Math.max(canvas.clientWidth, window.innerWidth);
      const height = Math.max(canvas.clientHeight, window.innerHeight);
      context?.clearRect(0, 0, width, height);
      for (const effect of effects) {
        const progress = Math.max(0, Math.min(1, (now - effect.startedAt) / effect.durationMs));
        drawEffect(context as CanvasRenderingContext2D, effect, progress, width, height);
      }
      frameId = window.requestAnimationFrame(draw);
    };

    resize();
    window.addEventListener('resize', resize);
    frameId = window.requestAnimationFrame(draw);
    return () => {
      window.cancelAnimationFrame(frameId);
      window.removeEventListener('resize', resize);
    };
  }, [effects]);

  return <canvas className="animation-canvas" ref={canvasRef} />;
}

function drawEffect(
  context: CanvasRenderingContext2D,
  effect: AnimationEffect,
  progress: number,
  width: number,
  height: number,
): void {
  const mode = EFFECT_REGISTRY[effect.kind].canvasMode;
  const color = toneColor(effect.tone);
  const centerX = effect.target === 'PLAYER' ? width * 0.24 : effect.target === 'BOSS' ? width * 0.76 : width * 0.5;
  const centerY = height * 0.43;
  const opacity = Math.max(0, 1 - progress);

  context.save();
  context.globalAlpha = opacity;
  context.globalCompositeOperation = 'lighter';
  context.strokeStyle = color;
  context.fillStyle = color;
  context.shadowColor = color;
  context.shadowBlur = 18;

  if (mode === 'BOLT') {
    context.lineWidth = Math.max(2, width * 0.004);
    context.beginPath();
    context.moveTo(centerX + width * 0.04, 0);
    context.lineTo(centerX - width * 0.02, height * 0.18);
    context.lineTo(centerX + width * 0.03, height * 0.3);
    context.lineTo(centerX - width * 0.04, centerY);
    context.stroke();
  } else if (mode === 'SIGNAL') {
    const stripeWidth = Math.max(8, width * 0.025);
    for (let x = -stripeWidth; x < width + stripeWidth; x += stripeWidth * 3) {
      context.fillRect(x + progress * stripeWidth * 2, 0, stripeWidth, height);
    }
  } else if (mode === 'VECTOR') {
    const direction = effect.kind === 'ACTION_DESCEND' ? -1 : 1;
    const startX = direction > 0 ? width * (0.08 + progress * 0.32) : width * (0.92 - progress * 0.32);
    const endX = direction > 0 ? startX + width * 0.26 : startX - width * 0.26;
    context.lineWidth = Math.max(2, width * 0.006);
    context.beginPath();
    context.moveTo(startX, centerY);
    context.lineTo(endX, centerY);
    context.stroke();
  } else {
    const radius = Math.max(14, Math.min(width, height) * (0.04 + progress * 0.35));
    context.lineWidth = Math.max(1, 5 * (1 - progress));
    context.beginPath();
    context.arc(centerX, centerY, radius, 0, Math.PI * 2);
    context.stroke();
  }
  context.restore();
}

function cueKeyframes(effect: AnimationEffect): Keyframe[] {
  if (effect.kind === 'BOSS_DAMAGE_HIT') {
    return [
      { opacity: 0, transform: 'translateY(10px) scale(0.76)' },
      { opacity: 1, transform: 'translateY(-8px) scale(1.16)', offset: 0.16 },
      { opacity: 1, transform: 'translateY(-26px) scale(1)', offset: 0.45 },
      { opacity: 0, transform: 'translateY(-62px) scale(0.94)', offset: 1 },
    ];
  }
  const axis = effect.target === 'COMMAND_RAIL' ? 'X' : 'Y';
  const travel = effect.target === 'COMMAND_RAIL' ? '26px' : '14px';
  return [
    { opacity: 0, transform: `translate${axis}(${travel}) scale(0.94)` },
    { opacity: 1, transform: `translate${axis}(0) scale(1.03)`, offset: 0.18 },
    { opacity: 0, transform: `translate${axis}(-${travel}) scale(1)`, offset: 1 },
  ];
}

function toneColor(tone: AnimationEffectTone): string {
  switch (tone) {
    case 'LIME': return '#c8ff3d';
    case 'CORAL': return '#ff5d45';
    case 'YELLOW': return '#ffd74a';
    case 'CYAN': return '#57e3d2';
    case 'VIOLET': return '#c9afff';
    case 'NEUTRAL': return '#e9e7de';
  }
}

function prefersReducedMotion(): boolean {
  return typeof window !== 'undefined'
    && typeof window.matchMedia === 'function'
    && window.matchMedia('(prefers-reduced-motion: reduce)').matches;
}
