import { render, screen } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';

import { AnimationLayer } from '../animation/AnimationLayer.tsx';
import type { AnimationEffect } from '../animation/types.ts';

const effect: AnimationEffect = {
  id: 'event:a209acfb-9c48-41c3-a5c0-c9af67d8fd88',
  kind: 'LIQUIDITY_SPIKE',
  source: 'EVENT',
  target: 'BATTLEFIELD',
  tone: 'YELLOW',
  label: 'LIQUIDITY SPIKE',
  revision: 4,
  startedAt: 1_000,
  durationMs: 900,
};

afterEach(() => {
  vi.restoreAllMocks();
});

describe('AnimationLayer', () => {
  it('retains a static visual cue when Canvas is unavailable', () => {
    vi.spyOn(HTMLCanvasElement.prototype, 'getContext').mockReturnValue(null);

    render(<AnimationLayer effects={[effect]} />);

    expect(screen.getByTestId('animation-layer')).toBeInTheDocument();
    expect(screen.getByText('LIQUIDITY SPIKE')).toBeInTheDocument();
  });
});
