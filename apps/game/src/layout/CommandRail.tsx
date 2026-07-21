import { createActionIntent } from '../engine/action-intent.ts';
import type { ActionIntent, ActionType } from '../engine/action-intent.ts';
import type { AnimationEffect } from '../animation/types.ts';
import { FireControl } from '../hud/FireControl.tsx';
import { ProtocolPanel } from '../protocol/ProtocolPanel.tsx';
import type { GameState } from '../state/game-state.ts';
import type { FireControlProjection, ProtocolProjection } from '../state/presentation-state.ts';

interface PrimaryCommand {
  readonly type: ActionType;
  readonly key: string;
  readonly title: string;
  readonly detail: string;
  readonly style: 'ascend' | 'descend' | 'exfil';
}

const PRIMARY_COMMANDS: readonly PrimaryCommand[] = [
  {
    type: 'ASCEND',
    key: 'A',
    title: 'ASCEND // COMMIT',
    detail: 'UPWARD DEPLOYMENT',
    style: 'ascend',
  },
  {
    type: 'DESCEND',
    key: 'B',
    title: 'DESCEND // COMMIT',
    detail: 'DOWNWARD DEPLOYMENT',
    style: 'descend',
  },
  {
    type: 'EXFIL',
    key: 'X',
    title: 'EXFIL // POSITION',
    detail: 'SERVER VALIDATES EXIT',
    style: 'exfil',
  },
];

export interface CommandRailProps {
  readonly animationEffects: readonly AnimationEffect[];
  readonly gameState: GameState | null;
  readonly fireControl: FireControlProjection | null;
  readonly protocols: readonly ProtocolProjection[];
  readonly onActionIntent?: (intent: ActionIntent) => void;
}

export function CommandRail({
  animationEffects,
  gameState,
  fireControl,
  protocols,
  onActionIntent,
}: CommandRailProps) {
  const acceptsIntent = gameState?.status === 'RUNNING';

  return (
    <aside className="command-rail" aria-label="Command stack">
      <header className="command-title">
        <strong>COMMAND<br />STACK</strong>
        <span>DIVER-01<br />MANUAL INPUT</span>
      </header>
      <div className="primary-command-grid">
        {PRIMARY_COMMANDS.map((command) => (
          <button
            aria-label={command.type}
            className={`primary-command command-${command.style}${hasActionEffect(animationEffects, command.type) ? ' is-action-feedback' : ''}`}
            disabled={!acceptsIntent}
            key={command.type}
            onClick={() => onActionIntent?.(createActionIntent(command.type))}
            type="button"
          >
            <span className="command-key" aria-hidden="true">{command.key}</span>
            <span>
              <strong>{command.title}</strong>
              <small>{command.detail}</small>
            </span>
          </button>
        ))}
      </div>
      <FireControl projection={fireControl} />
      <ProtocolPanel gameState={gameState} projections={protocols} onActionIntent={onActionIntent} />
    </aside>
  );
}

function hasActionEffect(effects: readonly AnimationEffect[], action: ActionType): boolean {
  const effectKind = action === 'ASCEND'
    ? 'ACTION_ASCEND'
    : action === 'DESCEND'
      ? 'ACTION_DESCEND'
      : action === 'EXFIL'
        ? 'ACTION_EXFIL'
        : null;
  return effectKind !== null && effects.some((effect) => effect.kind === effectKind);
}
