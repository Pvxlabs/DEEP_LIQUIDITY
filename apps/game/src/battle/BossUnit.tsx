export interface BossUnitProps {
  readonly effectActive?: boolean;
  readonly hp: number | null;
}

export function BossUnit({ effectActive = false, hp }: BossUnitProps) {
  return (
    <section
      className="combat-unit combat-unit-boss"
      aria-label="MAKER-OMEGA boss state"
      data-animation-active={effectActive || undefined}
    >
      <div className="unit-readout">
        <div className="unit-label-row">
          <strong>{hp === null ? '--' : `${hp} HP`}</strong>
          <span>MAKER-OMEGA // CONTROL</span>
        </div>
        {hp === null ? (
          <span className="unit-pending unit-pending-boss">AWAITING SERVER STATE</span>
        ) : (
          <meter className="unit-meter unit-meter-boss" min="0" max="100" value={hp}>
            {hp}
          </meter>
        )}
      </div>
      <div className="unit-emblem unit-emblem-boss" aria-hidden="true">
        <svg viewBox="0 0 40 40" fill="none">
          <circle cx="20" cy="20" r="13" stroke="currentColor" strokeWidth="3" />
          <path d="M12 28c0-9 3-15 8-15s8 6 8 15M12 28h6v-6h4v6h6" stroke="currentColor" strokeWidth="3" />
        </svg>
      </div>
    </section>
  );
}
