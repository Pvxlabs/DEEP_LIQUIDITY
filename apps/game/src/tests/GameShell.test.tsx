import { fireEvent, render, screen } from '@testing-library/react';

import { GameShell } from '../components/GameShell.tsx';
import type { ActionIntent } from '../engine/action-intent.ts';
import type { GamePresentationState } from '../state/presentation-state.ts';
import { createReadyGameViewState } from '../state/view-state.ts';

const presentation: GamePresentationState = {
  sessionStatus: 'RUNNING',
  market: {
    symbol: 'BTC-USDT PERP',
    markPrice: '67200.0',
    signal: 'FLOW ALIGNED',
    flow: 'NET +0.72',
    fieldLabel: 'VERIFIED MARKET FIELD',
  },
  tacticalAssist: {
    phase: 'OBSERVE',
    cells: [
      {
        id: 'market-state',
        label: 'MARKET STATE',
        value: 'TRENDING',
        detail: 'SERVER VERIFIED',
        tone: 'long',
      },
    ],
  },
  fireControl: {
    leverage: '10X',
    marginLoad: '100U',
    pressureLabel: 'NOMINAL',
    pressureState: 'NORMAL',
    inputLink: 'SERVER LINKED',
  },
  protocols: [
    {
      code: 'REDOUBLE//CORRUPT',
      availability: 'READY',
      statusText: 'READY',
    },
  ],
  score: {
    version: 'v1',
    status: 'FINAL',
    performanceScore: 40,
    decisionScore: 25,
    riskScore: 20,
    disciplineScore: 15,
    totalScore: 100,
  },
  events: [
    {
      eventId: 'a209acfb-9c48-41c3-a5c0-c9af67d8fd88',
      stateRevision: 9,
      timestamp: '2026-07-21T09:00:00Z',
      message: 'ACTION ACCEPTED',
      tone: 'cyan',
    },
  ],
};

describe('GameShell', () => {
  it('renders server-owned session state and command intents', () => {
    const intents: ActionIntent[] = [];

    render(
      <GameShell
        route={{ kind: 'session', sessionId: 'd87c0e4a-4fb9-4b50-af39-c88e680f06d1' }}
        presentation={presentation}
        onActionIntent={(intent) => intents.push(intent)}
        viewState={createReadyGameViewState({
          session_id: 'd87c0e4a-4fb9-4b50-af39-c88e680f06d1',
          player_hp: 87,
          boss_hp: 52,
          revision: 9,
          status: 'RUNNING',
        })}
      />,
    );

    expect(screen.getByTestId('game-shell')).toHaveTextContent('DEEP//LIQUIDITY');
    expect(screen.getByText('DIVER-01 // INTEGRITY')).toBeVisible();
    expect(screen.getByText('87 HP')).toBeVisible();
    expect(screen.getByText('MAKER-OMEGA // CONTROL')).toBeVisible();
    expect(screen.getByText('TACTICAL ASSIST')).toBeVisible();
    expect(screen.getByText('FIRE CONTROL')).toBeVisible();
    expect(screen.getByText('PROTOCOLS')).toBeVisible();
    expect(screen.getByText('SESSION SCORE')).toBeVisible();
    expect(screen.getByRole('button', { name: 'ASCEND' })).toBeEnabled();

    fireEvent.click(screen.getByRole('button', { name: 'ASCEND' }));
    fireEvent.click(screen.getByRole('button', { name: 'REDOUBLE//CORRUPT protocol' }));

    expect(intents).toEqual([{ type: 'ASCEND' }, { type: 'PROTOCOL' }]);
  });
});
