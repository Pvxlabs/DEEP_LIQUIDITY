import type { TacticalAssistCellProjection, TacticalAssistProjection } from '../state/presentation-state.ts';

const PENDING_CELLS: readonly TacticalAssistCellProjection[] = [
  {
    id: 'market-state',
    label: 'MARKET STATE',
    value: 'AWAITING',
    detail: 'NO INFERENCE',
    tone: 'neutral',
  },
  {
    id: 'flow-vector',
    label: 'FLOW VECTOR',
    value: 'AWAITING',
    detail: 'STREAM PENDING',
    tone: 'cyan',
  },
  {
    id: 'setup',
    label: 'SETUP',
    value: 'AWAITING',
    detail: 'NO EVALUATION',
    tone: 'warning',
  },
  {
    id: 'attack-window',
    label: 'ATTACK WINDOW',
    value: 'AWAITING',
    detail: 'SERVER DECIDES',
    tone: 'protocol',
  },
  {
    id: 'levels',
    label: 'TARGET / INVALIDATE',
    value: '-- / --',
    detail: 'PENDING',
    tone: 'neutral',
  },
  {
    id: 'boss-intent',
    label: 'MAKER-OMEGA INTENT',
    value: 'AWAITING',
    detail: 'NO LOCK',
    tone: 'short',
  },
];

export interface TacticalAssistProps {
  readonly projection: TacticalAssistProjection | null;
}

export function TacticalAssist({ projection }: TacticalAssistProps) {
  const cells = projection?.cells ?? PENDING_CELLS;

  return (
    <section className="tactical-assist" aria-label="Tactical assist">
      <div className="tactical-assist-inner">
        <div className="assist-intro">
          <span>TACTICAL ASSIST</span>
          <strong>{projection?.phase ?? 'AWAITING'}</strong>
          <small>SERVER PROJECTION / PLAYER DECIDES</small>
        </div>
        {cells.map((cell) => (
          <div className={`assist-cell tone-${cell.tone}`} key={cell.id}>
            <span>{cell.label}</span>
            <strong>{cell.value}</strong>
            <small>{cell.detail}</small>
          </div>
        ))}
      </div>
    </section>
  );
}
