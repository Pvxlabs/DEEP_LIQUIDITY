export interface AuthSessionTokens {
  readonly access_token: string;
  readonly refresh_token: string;
  readonly expires_in: number;
}

export interface AuthClient {
  register(input: {
    readonly email: string;
    readonly username: string;
    readonly password: string;
  }): Promise<void>;
  login(input: {
    readonly email: string;
    readonly password: string;
  }): Promise<AuthSessionTokens>;
  refresh(refreshToken: string): Promise<AuthSessionTokens>;
  logout(accessToken: string): Promise<void>;
}

export function createAuthClient(
  apiBaseUrl: string,
  fetchImplementation: typeof fetch = fetch,
): AuthClient {
  const baseUrl = apiBaseUrl.replace(/\/$/, '');

  const parseError = async (response: Response, fallback: string): Promise<string> => {
    try {
      const body = (await response.json()) as { detail?: unknown };
      if (typeof body.detail === 'string' && body.detail.trim().length > 0) {
        return body.detail;
      }
    } catch {
      // Fall back to status message.
    }
    return `${fallback} (HTTP ${response.status})`;
  };

  return {
    async register(input) {
      const response = await fetchImplementation(`${baseUrl}/auth/register`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(input),
      });
      if (!response.ok) {
        throw new Error(await parseError(response, 'Registration failed'));
      }
    },
    async login(input) {
      const response = await fetchImplementation(`${baseUrl}/auth/login`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(input),
      });
      if (!response.ok) {
        throw new Error(await parseError(response, 'Login failed'));
      }
      return (await response.json()) as AuthSessionTokens;
    },
    async refresh(refreshToken) {
      const response = await fetchImplementation(`${baseUrl}/auth/refresh`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ refresh_token: refreshToken }),
      });
      if (!response.ok) {
        throw new Error(await parseError(response, 'Session refresh failed'));
      }
      return (await response.json()) as AuthSessionTokens;
    },
    async logout(accessToken) {
      await fetchImplementation(`${baseUrl}/auth/logout`, {
        method: 'POST',
        headers: { Authorization: `Bearer ${accessToken}` },
      });
    },
  };
}
