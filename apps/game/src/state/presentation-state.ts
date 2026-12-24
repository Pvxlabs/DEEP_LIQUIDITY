import type { GameSessionStatus } from './game-state.ts';

export type PresentationTone = 'neutral' | 'long' | 'short' | 'warning' | 'cyan' | 'protocol';

export interface MarketTickPoint {
  readonly price: number;
  readonly flow: number;
  readonly timestamp: string;
  readonly condition?: string | null;
}

export interface MarketProjection {
  readonly symbol: string;
  readonly markPrice: string;
  readonly signal: string;
  readonly flow: string;
  readonly fieldLabel: string;
  readonly trend?: string | null;
  readonly volatility?: string | null;
  readonly condition?: string | null;
  readonly regime?: string | null;
  readonly pressure?: string | null;
  readonly history?: readonly MarketTickPoint[];
}

export interface TacticalAssistCellProjection {
  readonly id: string;
  readonly label: string;
  readonly value: string;
  readonly detail: string;
  readonly tone: PresentationTone;
}

export interface TacticalAssistProjection {
  readonly phase: string;
  readonly cells: readonly TacticalAssistCellProjection[];
}

export type FireControlState = 'NORMAL' | 'ELEVATED' | 'CRITICAL';

export interface FireControlProjection {
  readonly leverage: string;
  readonly marginLoad: string;
  readonly pressureLabel: string;
  readonly pressureState: FireControlState;
  readonly inputLink: string;
}

export type ProtocolAvailability = 'LOCKED' | 'READY' | 'ACTIVE' | 'COOLDOWN';

export interface ProtocolProjection {
  readonly code: string;
  readonly availability: ProtocolAvailability;
  readonly statusText: string;
}

export interface ScoreProjection {
  readonly version: string;
  readonly status: 'PENDING' | 'FINAL';
  readonly performanceScore: number;
  readonly decisionScore: number;
  readonly riskScore: number;
  readonly disciplineScore: number;
  readonly totalScore: number;
}

export interface PresentationEvent {
  readonly eventId: string;
  readonly stateRevision: number;
  readonly timestamp: string;
  readonly message: string;
  readonly tone: PresentationTone;
}

export interface GamePresentationState {
  readonly sessionStatus: GameSessionStatus | null;
  readonly market: MarketProjection | null;
  readonly tacticalAssist: TacticalAssistProjection | null;
  readonly fireControl: FireControlProjection | null;
  readonly protocols: readonly ProtocolProjection[];
  readonly score: ScoreProjection | null;
  readonly events: readonly PresentationEvent[];
}

export const EMPTY_SERVER_PRESENTATION: GamePresentationState = {
  sessionStatus: null,
  market: null,
  tacticalAssist: null,
  fireControl: null,
  protocols: [],
  score: null,
  events: [],
};
