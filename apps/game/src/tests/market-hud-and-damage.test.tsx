import { render, screen } from '@testing-library/react';
import { describe, expect, it, vi } from 'vitest';

import { AnimationEngine } from '../animation/AnimationEngine.ts';
import { AnimationLayer } from '../animation/AnimationLayer.tsx';
import { BattleField } from '../layout/BattleField.tsx';
import {
  parseRealtimeServerMessage,
  RealtimeMessageValidationError,
} from '../realtime/contracts.ts';

const SESSION_ID = 'd87c0e4a-4fb9-4b50-af39-c88e680f06d1';
const EVENT_ID = 'a209acfb-9c48-41c3-a5c0-c9af67d8fd88';

describe('MarketState 5D HUD and Boss damage floating text', () => {
  it('parses 5-dimension MARKET_STATE frames and rejects unknown fields', () => {
    const parsed = parseRealtimeServerMessage({
      type: 'MARKET_STATE',
      session_id: SESSION_ID,
      revision: 4,
      state: {
        symbol: 'BTC-USDT',
        price: 54600.25,
        flow: 0.6,
        timestamp: '2026-12-24T12:00:03Z',
        trend: 'UP',
        volatility: 'HIGH',
        condition: 'SHOCK',
        regime: 'EXPANSION',
        pressure: 'HIGH',
      },
    });

    expect(parsed.type).toBe('MARKET_STATE');
    if (parsed.type === 'MARKET_STATE') {
      expect(parsed.state.trend).toBe('UP');
      expect(parsed.state.volatility).toBe('HIGH');
      expect(parsed.state.condition).toBe('SHOCK');
      expect(parsed.state.regime).toBe('EXPANSION');
      expect(parsed.state.pressure).toBe('HIGH');
    }

    expect(() =>
      parseRealtimeServerMessage({
        type: 'MARKET_STATE',
        session_id: SESSION_ID,
        revision: 4,
        state: {
          symbol: 'BTC-USDT',
          price: 54600.25,
          flow: 0.6,
          timestamp: '2026-12-24T12:00:03Z',
          unknown_field: 'bad',
        },
      }),
    ).toThrow(RealtimeMessageValidationError);
  });

  it('emits and renders BOSS_DAMAGE_HIT floating damage text from BOSS_EVENT metadata', () => {
    vi.spyOn(HTMLCanvasElement.prototype, 'getContext').mockReturnValue(null);
    const engine = new AnimationEngine(() => 10_000);

    const effects = engine.observeBossEvent({
      type: 'BOSS_EVENT',
      event_id: EVENT_ID,
      session_id: SESSION_ID,
      event_type: 'PRESSURE_WAVE',
      severity: 'HIGH',
      tick_number: 2,
      state_revision: 3,
      timestamp: '2026-12-24T12:00:03Z',
      metadata: {
        boss_state: 'ATTACKING',
        state_revision: 3,
        seed_policy: 'MARKET_STATE_V1',
        player_damage: 18,
        market_state: {
          symbol: 'BTC-USDT',
          condition: 'SHOCK',
        },
      },
    });

    const damageEffect = effects.find((item) => item.kind === 'BOSS_DAMAGE_HIT');
    expect(damageEffect).toBeDefined();
    expect(damageEffect?.valueText).toBe('-18 HP');
    expect(damageEffect?.subLabel).toBe('PRESSURE WAVE // SHOCK');

    render(<AnimationLayer effects={effects} />);
    expect(screen.getByText('-18 HP')).toBeInTheDocument();
    expect(screen.getByText('PRESSURE WAVE // SHOCK')).toBeInTheDocument();
  });

  it('renders 5D MARKET_STATE badges in BattleField with SHOCK alert styling', () => {
    render(
      <BattleField
        animationEffects={[]}
        gameState={{
          session_id: SESSION_ID,
          player_hp: 79,
          boss_hp: 100,
          revision: 3,
          status: 'RUNNING',
        }}
        market={{
          symbol: 'BTC-USDT',
          markPrice: '$54,600.25',
          signal: 'SHOCK',
          flow: 'FLOW +60.0%',
          fieldLabel: 'LIVE BITGET WS // BTC-USDT · SHOCK · EXPANSION',
          trend: 'UP',
          volatility: 'HIGH',
          condition: 'SHOCK',
          regime: 'EXPANSION',
          pressure: 'HIGH',
        }}
        events={[]}
      />,
    );

    const dimensions = screen.getByLabelText('Market state dimensions');
    expect(dimensions).toHaveTextContent('TREND');
    expect(dimensions).toHaveTextContent('UP');
    expect(dimensions).toHaveTextContent('VOLATILITY');
    expect(dimensions).toHaveTextContent('HIGH');
    expect(dimensions).toHaveTextContent('CONDITION');
    expect(dimensions).toHaveTextContent('SHOCK');
    expect(dimensions).toHaveTextContent('REGIME');
    expect(dimensions).toHaveTextContent('EXPANSION');
    expect(dimensions).toHaveTextContent('PRESSURE');

    const conditionPill = dimensions.querySelector('[data-market-dimension="condition"]');
    expect(conditionPill?.className).toContain('market-pill-alert');
  });

  it('renders live SVG perpetual futures price chart when market history is present', () => {
    render(
      <BattleField
        animationEffects={[]}
        gameState={{
          session_id: SESSION_ID,
          player_hp: 92,
          boss_hp: 100,
          revision: 5,
          status: 'RUNNING',
        }}
        market={{
          symbol: 'ETH-USDT',
          markPrice: '$1,521.40',
          signal: 'NORMAL',
          flow: 'FLOW +24.5%',
          fieldLabel: 'PERP FEED // ETH-USDT · NORMAL · RANGE',
          trend: 'UP',
          volatility: 'LOW',
          condition: 'NORMAL',
          regime: 'RANGE',
          pressure: 'MEDIUM',
          history: [
            { price: 1518.5, flow: 0.12, timestamp: '2026-12-24T12:00:01Z', condition: 'NORMAL' },
            { price: 1519.8, flow: -0.25, timestamp: '2026-12-24T12:00:02Z', condition: 'NORMAL' },
            { price: 1521.4, flow: 0.245, timestamp: '2026-12-24T12:00:03Z', condition: 'NORMAL' },
          ],
        }}
        events={[]}
      />,
    );

    const chart = screen.getByTestId('market-price-chart');
    expect(chart).toBeInTheDocument();
    expect(chart.querySelector('polyline')).not.toBeNull();
    expect(chart.querySelectorAll('rect').length).toBe(3);
  });
});
