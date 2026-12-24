import { useEffect, useRef, useState } from 'react';

import { AnimationEngine } from '../animation/AnimationEngine.ts';
import type { AnimationEffect } from '../animation/types.ts';
import type { AuthenticatedRequestContext, GameApiClient } from '../api/game-client.ts';
import { GameShell } from '../components/GameShell.tsx';
import type { ActionIntent } from '../engine/action-intent.ts';
import type { GameRoute } from '../routes/game-route.ts';
import {
  EMPTY_SERVER_PRESENTATION,
  type GamePresentationState,
  type PresentationEvent,
} from '../state/presentation-state.ts';
import {
  createErrorGameViewState,
  createLoadingGameViewState,
  createReadyGameViewState,
  type GameViewState,
} from '../state/view-state.ts';
import type { BossEventMessage, MarketStateMessage } from './contracts.ts';
import { createRestActionIntentSender, type RealtimeGameClient } from './client.ts';

export interface AuthenticatedGameRuntime {
  readonly realtimeClient: RealtimeGameClient;
  readonly gameApiClient: GameApiClient;
  readonly requestContext: AuthenticatedRequestContext;
}

export interface GameSessionRuntimeProps {
  readonly route: Extract<GameRoute, { readonly kind: 'session' }>;
  readonly runtime: AuthenticatedGameRuntime;
}

export function GameSessionRuntime({ route, runtime }: GameSessionRuntimeProps) {
  const [viewState, setViewState] = useState<GameViewState>(createLoadingGameViewState());
  const [presentation, setPresentation] = useState<GamePresentationState>(EMPTY_SERVER_PRESENTATION);
  const [transportNotice, setTransportNotice] = useState<string>('STREAM CONNECTING');
  const [animationEffects, setAnimationEffects] = useState<readonly AnimationEffect[]>([]);
  const animationEngineRef = useRef<AnimationEngine | null>(null);
  if (animationEngineRef.current === null) {
    animationEngineRef.current = new AnimationEngine();
  }
  const animationEngine = animationEngineRef.current;

  useEffect(() => {
    const nextExpiry = animationEngine.nextExpiry();
    if (nextExpiry === null) {
      return;
    }
    const timeout = window.setTimeout(
      () => setAnimationEffects(animationEngine.effects()),
      Math.max(1, nextExpiry - Date.now()),
    );
    return () => window.clearTimeout(timeout);
  }, [animationEffects, animationEngine]);

  useEffect(() => {
    const connection = runtime.realtimeClient.connect(route.sessionId, {
      onConnectionState: (state) => {
        setTransportNotice(`STREAM ${state}`);
      },
      onStateProjection: (projection) => {
        setAnimationEffects(animationEngine.observeState(projection));
      },
      onStateUpdate: (state) => {
        setViewState(createReadyGameViewState(state));
        const running = state.status === 'RUNNING';
        const protocolAvailability = running ? 'READY' : 'LOCKED';
        const protocolStatus = running ? 'READY · -18 BOSS / +8 HP' : `LOCKED · ${state.status}`;
        if (state.status === 'COMPLETED' || state.status === 'FAILED') {
          setTransportNotice(
            state.boss_hp <= 0 ? 'BREACH VICTORY' : 'BREACH TERMINATED',
          );
        }
        setPresentation((current) => ({
          ...current,
          sessionStatus: state.status,
          protocols: [
            { code: 'REDOUBLE//CORRUPT', availability: protocolAvailability, statusText: protocolStatus },
            { code: 'LATTICE//FIELD', availability: protocolAvailability, statusText: protocolStatus },
            { code: 'MOMENTUM//DRIVE', availability: protocolAvailability, statusText: protocolStatus },
            { code: 'FAILSAFE//AEGIS', availability: protocolAvailability, statusText: protocolStatus },
          ],
        }));
      },
      onMarketState: (message) => {
        setPresentation((current) => ({
          ...current,
          market: projectMarketState(message, current.market),
        }));
      },
      onBossEvent: (event) => {
        setAnimationEffects(animationEngine.observeBossEvent(event));
        setPresentation((current) => ({
          ...current,
          events: appendEvent(current.events, projectBossEvent(event)),
        }));
      },
      onStaleState: (state) => {
        setTransportNotice(`STALE REVISION ${state.revision} REJECTED`);
      },
      onRevisionGap: (expectedRevision, receivedRevision) => {
        setTransportNotice(`PROJECTION GAP ${expectedRevision}-${receivedRevision}`);
      },
      onError: (message) => {
        setTransportNotice(message);
      },
    });
    return () => connection.disconnect();
  }, [animationEngine, route.sessionId, runtime]);

  const submitAction = (intent: ActionIntent) => {
    setAnimationEffects(animationEngine.observeActionIntent(intent));
    const actionSender = createRestActionIntentSender((message) =>
      runtime.gameApiClient.submitAction(
        message.session_id,
        { type: message.action_type },
        runtime.requestContext,
      ),
    );
    void actionSender
      .send(route.sessionId, intent)
      .catch((error: unknown) => {
        setViewState(
          createErrorGameViewState(
            error instanceof Error ? error.message : 'Game action could not be submitted.',
          ),
        );
      });
  };

  return (
    <GameShell
      route={route}
      viewState={viewState}
      presentation={presentation}
      animationEffects={animationEffects}
      onActionIntent={submitAction}
      transportNotice={transportNotice}
    />
  );
}

function appendEvent(
  events: readonly PresentationEvent[],
  event: PresentationEvent,
): readonly PresentationEvent[] {
  return [...events, event].slice(-20);
}

function projectMarketState(
  message: MarketStateMessage,
  previous: GamePresentationState['market'],
): GamePresentationState['market'] {
  const { symbol, price, flow, timestamp, trend, volatility, condition, regime, pressure } =
    message.state;
  const formattedPrice = price.toLocaleString('en-US', {
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  });
  const flowPct = `${flow >= 0 ? '+' : ''}${(flow * 100).toFixed(1)}%`;
  const signal = condition ?? trend ?? 'LIVE FEED';
  const fieldParts = [symbol, condition ?? 'NORMAL', regime ?? 'LIVE'].filter(Boolean);
  const prevHistory = previous?.symbol === symbol ? (previous.history ?? []) : [];
  const nextHistory = [
    ...prevHistory,
    {
      price,
      flow,
      timestamp,
      condition: condition ?? null,
    },
  ].slice(-60);
  return {
    symbol,
    markPrice: `$${formattedPrice}`,
    signal,
    flow: `FLOW ${flowPct}`,
    fieldLabel: `PERP FEED // ${fieldParts.join(' · ')}`,
    trend: trend ?? null,
    volatility: volatility ?? null,
    condition: condition ?? null,
    regime: regime ?? null,
    pressure: pressure ?? null,
    history: nextHistory,
  };
}

function projectBossEvent(event: BossEventMessage): PresentationEvent {
  const baseLabel = event.event_type.replace(/_/g, ' ');
  const damage = event.metadata.player_damage;
  const damageTag =
    typeof damage === 'number' && Number.isInteger(damage) && damage > 0 ? ` (-${damage} HP)` : '';
  const marketMeta = event.metadata.market_state;
  const condition =
    typeof marketMeta === 'object' && marketMeta !== null && !Array.isArray(marketMeta)
      ? (marketMeta as Record<string, unknown>).condition
      : null;
  const conditionTag = typeof condition === 'string' && condition.length > 0 ? ` [${condition}]` : '';
  return {
    eventId: event.event_id,
    stateRevision: event.state_revision,
    timestamp: event.timestamp,
    message: `${baseLabel}${conditionTag}${damageTag}`,
    tone: event.severity === 'HIGH' ? 'warning' : event.severity === 'MEDIUM' ? 'protocol' : 'cyan',
  };
}
