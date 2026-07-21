export type GameRoute = { readonly kind: 'home' } | { readonly kind: 'session'; readonly sessionId: string };

export function resolveGameRoute(pathname: string): GameRoute {
  const match = /^\/game\/([0-9a-f-]+)$/i.exec(pathname);
  return match === null ? { kind: 'home' } : { kind: 'session', sessionId: match[1] };
}
