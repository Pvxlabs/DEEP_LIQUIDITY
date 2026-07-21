import type { ScoreProjection } from '../state/presentation-state.ts';

const SCORE_METRICS = [
  ['PERFORMANCE', 'performanceScore'],
  ['DECISION', 'decisionScore'],
  ['RISK', 'riskScore'],
  ['DISCIPLINE', 'disciplineScore'],
] as const;

export interface ScoreDisplayProps {
  readonly projection: ScoreProjection | null;
}

export function ScoreDisplay({ projection }: ScoreDisplayProps) {
  return (
    <section className="score-display" aria-label="Score display">
      <div className="score-total">
        <span>SESSION SCORE</span>
        <strong>{projection === null ? '--' : projection.totalScore}</strong>
        <small>{projection === null ? 'NO VERIFIED SCORE EVENT' : `${projection.status} / ${projection.version}`}</small>
      </div>
      <div className="score-metrics">
        {SCORE_METRICS.map(([label, key]) => (
          <div className="score-metric" key={key}>
            <span>{label}</span>
            <strong>{projection === null ? '--' : projection[key]}</strong>
          </div>
        ))}
      </div>
    </section>
  );
}
