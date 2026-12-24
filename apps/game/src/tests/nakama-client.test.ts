import { describe, expect, it, vi } from 'vitest';

import { createNakamaClient } from '../api/nakama-client.ts';

const API_BASE = ['http', '://127.0.0.1:8000'].join('');

describe('createNakamaClient', () => {
  it('exchanges a verified DEEP JWT for a scoped Nakama session grant', async () => {
    const grantPayload = {
      deep_user_id: '11111111-1111-1111-1111-111111111111',
      deep_session_id: '22222222-2222-2222-2222-222222222222',
      nakama_user_id: '33333333-3333-3333-3333-333333333333',
      nakama_session_id: '44444444-4444-4444-4444-444444444444',
      scoped_token: 'eyJhbGciOiJIUzI1NiJ9.payload.sig',
      issued_at: '2026-12-24T13:00:00Z',
      expires_at: '2026-12-24T13:15:00Z',
      replaces_deep_auth: false,
      transport_base_url: ['http', '://127.0.0.1:7350'].join(''),
    };
    const fetchMock = vi.fn().mockResolvedValue(
      new Response(JSON.stringify(grantPayload), {
        status: 200,
        headers: { 'Content-Type': 'application/json' },
      }),
    );

    const client = createNakamaClient(API_BASE, fetchMock);
    const grant = await client.exchangeSession({ accessToken: 'deep-jwt-token' });

    expect(grant).toEqual(grantPayload);
    expect(grant?.replaces_deep_auth).toBe(false);
    expect(fetchMock).toHaveBeenCalledWith(
      `${API_BASE}/api/v1/realtime/nakama/session`,
      expect.objectContaining({
        method: 'POST',
        headers: { Authorization: 'Bearer deep-jwt-token' },
      }),
    );
  });

  it('returns null gracefully when gateway Nakama adapter is disabled (503)', async () => {
    const fetchMock = vi.fn().mockResolvedValue(
      new Response(JSON.stringify({ detail: 'Nakama transport adapter is not enabled.' }), {
        status: 503,
        headers: { 'Content-Type': 'application/json' },
      }),
    );
    const client = createNakamaClient(API_BASE, fetchMock);

    expect(await client.exchangeSession({ accessToken: 'deep-jwt-token' })).toBeNull();
    expect(
      await client.getMatchBinding('55555555-5555-5555-5555-555555555555', {
        accessToken: 'deep-jwt-token',
      }),
    ).toBeNull();
    expect(await client.revokeSession({ accessToken: 'deep-jwt-token' })).toBeNull();
  });

  it('fetches owner match binding and revokes Nakama session cleanly', async () => {
    const bindingPayload = {
      deep_session_id: '55555555-5555-5555-5555-555555555555',
      match_id: '6ae7e219-a122-430d-afff-1934ac5570f3.nakama-p620',
      room_label: 'BTC-USDT:BREACH',
      bound_at: '2026-12-24T13:05:00Z',
    };
    const revokePayload = {
      deep_session_id: '22222222-2222-2222-2222-222222222222',
      revoked_count: 1,
      revoked: true,
    };
    const fetchMock = vi
      .fn()
      .mockResolvedValueOnce(
        new Response(JSON.stringify(bindingPayload), {
          status: 200,
          headers: { 'Content-Type': 'application/json' },
        }),
      )
      .mockResolvedValueOnce(
        new Response(JSON.stringify(revokePayload), {
          status: 200,
          headers: { 'Content-Type': 'application/json' },
        }),
      );

    const client = createNakamaClient(API_BASE, fetchMock);
    const binding = await client.getMatchBinding(bindingPayload.deep_session_id, {
      accessToken: 'deep-jwt-token',
    });
    expect(binding).toEqual(bindingPayload);

    const revoked = await client.revokeSession({ accessToken: 'deep-jwt-token' });
    expect(revoked).toEqual(revokePayload);
  });
});
