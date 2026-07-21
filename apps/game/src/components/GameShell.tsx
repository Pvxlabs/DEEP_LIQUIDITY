import type { ActionIntent } from '../engine/action-intent.ts';
import { AnimationLayer } from '../animation/AnimationLayer.tsx';
import type { AnimationEffect } from '../animation/types.ts';
import { TacticalAssist } from '../hud/TacticalAssist.tsx';
import { BattleField } from '../layout/BattleField.tsx';
import { CommandRail } from '../layout/CommandRail.tsx';
import { ScoreDisplay } from '../score/ScoreDisplay.tsx';
import type { GameRoute } from '../routes/game-route.ts';
import { EMPTY_SERVER_PRESENTATION } from '../state/presentation-state.ts';
import type { GamePresentationState } from '../state/presentation-state.ts';
import type { GameViewState } from '../state/view-state.ts';

export interface GameShellProps {
  readonly route: GameRoute;
  readonly viewState: GameViewState;
  readonly presentation?: GamePresentationState;
  readonly onActionIntent?: (intent: ActionIntent) => void;
  readonly animationEffects?: readonly AnimationEffect[];
  readonly transportNotice?: string;
}

export function GameShell({
  route,
  viewState,
  presentation = EMPTY_SERVER_PRESENTATION,
  onActionIntent,
  animationEffects = [],
  transportNotice,
}: GameShellProps) {
  const gameState = viewState.kind === 'ready' ? viewState.gameState : null;

  return (
    <main className="game-shell" data-testid="game-shell">
      <div className="terminal-field" aria-hidden="true">
        <i className="datum-line datum-line-one" />
        <i className="datum-line datum-line-two" />
      </div>
      <AnimationLayer effects={animationEffects} />
      <header className="top-rail">
        <div className="brand">
          <span className="brand-mark" aria-hidden="true" />
          <span>DEEP//LIQUIDITY</span>
        </div>
        <span className="rail-statement">READ FLOW / COMMIT RISK / EXIT ALIVE</span>
        <span className="rail-status">{transportNotice ?? 'SERVER STATE ONLY'}</span>
      </header>
      <TacticalAssist projection={presentation.tacticalAssist} />
      {viewState.kind === 'error' && <p className="transport-error">{viewState.message}</p>}
      <div className="session-strip">
        <span>{route.kind === 'session' ? `SESSION ${route.sessionId}` : 'NO ACTIVE SESSION'}</span>
        <span>{gameState?.status ?? 'AWAITING GAME SESSION'}</span>
      </div>
      <div className="game-workspace">
        <BattleField
          animationEffects={animationEffects}
          gameState={gameState}
          market={presentation.market}
          events={presentation.events}
        />
        <CommandRail
          animationEffects={animationEffects}
          fireControl={presentation.fireControl}
          gameState={gameState}
          onActionIntent={onActionIntent}
          protocols={presentation.protocols}
        />
      </div>
      <ScoreDisplay projection={presentation.score} />
    </main>
  );
}
