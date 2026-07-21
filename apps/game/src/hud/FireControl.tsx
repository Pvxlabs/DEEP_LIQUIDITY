import type { FireControlProjection } from '../state/presentation-state.ts';

export interface FireControlProps {
  readonly projection: FireControlProjection | null;
}

export function FireControl({ projection }: FireControlProps) {
  const pressureState = projection?.pressureState ?? 'UNKNOWN';

  return (
    <section className="fire-control" aria-label="Fire control">
      <div className="control-heading">
        <span>FIRE CONTROL</span>
        <small>SERVER CONTROLLED</small>
      </div>
      <div className="control-grid">
        <Readout label="PRESSURE / LEVERAGE" value={projection?.leverage ?? '--'} />
        <Readout label="MARGIN LOAD" value={projection?.marginLoad ?? '--'} />
      </div>
      <div className="pressure-core" data-state={pressureState}>
        <div className="pressure-title">
          <span>PRESSURE CORE</span>
          <strong>{projection?.pressureLabel ?? 'AWAITING PROJECTION'}</strong>
        </div>
        <div className="pressure-meter" aria-hidden="true">
          <span />
        </div>
        <small>{projection?.inputLink ?? 'INPUT PARAMETERS NOT AVAILABLE'}</small>
      </div>
    </section>
  );
}

function Readout({ label, value }: { readonly label: string; readonly value: string }) {
  return (
    <div className="control-readout">
      <span>{label}</span>
      <strong>{value}</strong>
    </div>
  );
}
