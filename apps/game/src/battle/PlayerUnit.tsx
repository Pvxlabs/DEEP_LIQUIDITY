export interface PlayerUnitProps {
  readonly effectActive?: boolean;
  readonly hp: number | null;
}

export function PlayerUnit({ effectActive = false, hp }: PlayerUnitProps) {
  return (
    <section
      className="combat-unit combat-unit-player"
      aria-label="DIVER-01 player state"
      data-animation-active={effectActive || undefined}
    >
      <div className="unit-emblem" aria-hidden="true">
        <svg viewBox="0 0 40 40" fill="none">
          <path d="M9 8h22v10l5 5-5 9H9l-5-9 5-5V8Z" stroke="currentColor" strokeWidth="3" />
          <path d="M13 15h14v9H13z" fill="currentColor" />
          <path d="M20 24v8M15 32h10" stroke="currentColor" strokeWidth="3" />
        </svg>
      </div>
      <div className="unit-readout">
        <div className="unit-label-row">
          <span>DIVER-01 // INTEGRITY</span>
          <strong>{hp === null ? '--' : `${hp} HP`}</strong>
        </div>
        {hp === null ? (
          <span className="unit-pending">AWAITING SERVER STATE</span>
        ) : (
          <meter className="unit-meter unit-meter-player" min="0" max="100" value={hp}>
            {hp}
          </meter>
        )}
      </div>
    </section>
  );
}
