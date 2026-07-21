export interface PrototypeMigrationBoundary {
  readonly source: string;
  readonly target: string;
  readonly ownership: 'visual' | 'input';
  readonly status: 'prepared';
}

export const PROTOTYPE_MIGRATION_BOUNDARIES: readonly PrototypeMigrationBoundary[] = [
  {
    source: 'DEEP//LIQUIDITY UI',
    target: 'components/GameShell.tsx',
    ownership: 'visual',
    status: 'prepared',
  },
  {
    source: 'DIVER-01',
    target: 'components/fighters/',
    ownership: 'visual',
    status: 'prepared',
  },
  {
    source: 'MAKER-OMEGA',
    target: 'components/fighters/',
    ownership: 'visual',
    status: 'prepared',
  },
  {
    source: 'Command Stack',
    target: 'components/commands/',
    ownership: 'input',
    status: 'prepared',
  },
  {
    source: 'Fire Control',
    target: 'components/fire-control/',
    ownership: 'visual',
    status: 'prepared',
  },
];
