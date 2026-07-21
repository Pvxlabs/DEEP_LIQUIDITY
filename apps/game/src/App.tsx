import { GameShell } from './components/GameShell.tsx';
import {
  GameSessionRuntime,
  type AuthenticatedGameRuntime,
} from './realtime/game-session-runtime.tsx';
import { resolveGameRoute } from './routes/game-route.ts';
import { createLoadingGameViewState } from './state/view-state.ts';

export interface AppProps {
  /** Injected by the authenticated API Gateway composition layer. */
  readonly runtime?: AuthenticatedGameRuntime;
}

export function App({ runtime }: AppProps) {
  const route = resolveGameRoute(window.location.pathname);

  if (route.kind === 'session' && runtime !== undefined) {
    return <GameSessionRuntime route={route} runtime={runtime} />;
  }

  return (
    <GameShell
      route={route}
      viewState={createLoadingGameViewState()}
      transportNotice={route.kind === 'session' ? 'AUTHENTICATED RUNTIME REQUIRED' : undefined}
    />
  );
}
