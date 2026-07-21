export const ACTION_TYPES = ['ASCEND', 'DESCEND', 'EXFIL', 'PROTOCOL'] as const;

export type ActionType = (typeof ACTION_TYPES)[number];

export interface ActionIntent {
  readonly type: ActionType;
}

export function createActionIntent(type: ActionType): ActionIntent {
  return { type };
}
