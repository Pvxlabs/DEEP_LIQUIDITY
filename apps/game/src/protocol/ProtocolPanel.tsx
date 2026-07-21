import { createActionIntent } from '../engine/action-intent.ts';
import type { ActionIntent } from '../engine/action-intent.ts';
import type { GameState } from '../state/game-state.ts';
import type { ProtocolAvailability, ProtocolProjection } from '../state/presentation-state.ts';

interface ProtocolVisual {
  readonly code: string;
  readonly keyHint: string;
}

const PROTOCOL_VISUALS: readonly ProtocolVisual[] = [
  { code: 'REDOUBLE//CORRUPT', keyHint: 'LB+A / 1' },
  { code: 'LATTICE//FIELD', keyHint: 'LB+B / 2' },
  { code: 'MOMENTUM//DRIVE', keyHint: 'LB+X / 3' },
  { code: 'FAILSAFE//AEGIS', keyHint: 'LB+Y / 4' },
];

export interface ProtocolPanelProps {
  readonly gameState: GameState | null;
  readonly projections: readonly ProtocolProjection[];
  readonly onActionIntent?: (intent: ActionIntent) => void;
}

export function ProtocolPanel({ gameState, projections, onActionIntent }: ProtocolPanelProps) {
  return (
    <section className="protocol-panel" aria-label="Protocols">
      <div className="protocol-heading">
        <strong>PROTOCOLS</strong>
        <span>SERVER VERIFIED</span>
      </div>
      <div className="protocol-grid">
        {PROTOCOL_VISUALS.map((visual) => {
          const projection = projections.find((candidate) => candidate.code === visual.code);
          const availability = projection?.availability ?? 'LOCKED';
          const enabled = gameState?.status === 'RUNNING' && availability === 'READY';

          return (
            <button
              aria-label={`${visual.code} protocol`}
              className="protocol-button"
              data-availability={availability}
              disabled={!enabled}
              key={visual.code}
              onClick={() => onActionIntent?.(createActionIntent('PROTOCOL'))}
              type="button"
            >
              <strong>{visual.code}</strong>
              <span>{visual.keyHint}</span>
              <small>{projection?.statusText ?? 'AWAITING SERVER'}</small>
            </button>
          );
        })}
      </div>
    </section>
  );
}

export type { ProtocolAvailability };
