import { afterEach, describe, expect, it, vi } from 'vitest';

import { readPublicRuntimeConfig } from '../api/game-client.ts';
import {
  normalizeApiBaseUrl,
  resolveApiBaseUrl,
  resolvePublicApiUrl,
  resolveRealtimeBaseUrl,
} from '../api/runtime-config.ts';
import { createGameStreamUrl } from '../realtime/client.ts';

afterEach(() => {
  vi.unstubAllGlobals();
});

describe('runtime API / WebSocket base resolution', () => {
  it('treats blank or "/" API bases as same-origin for REST', () => {
    expect(normalizeApiBaseUrl('')).toBe('');
    expect(normalizeApiBaseUrl('/')).toBe('');
    expect(normalizeApiBaseUrl(' https://api.example.com/// ')).toBe('https://api.example.com');
    expect(resolveApiBaseUrl({ VITE_API_BASE_URL: '' })).toBe('');
    expect(resolveApiBaseUrl({ VITE_API_BASE_URL: '/' })).toBe('');
    expect(resolveApiBaseUrl({ VITE_API_BASE_URL: '' , VITE_GAME_API_BASE_URL: '/' })).toBe('');
    expect(
      resolveApiBaseUrl({
        VITE_API_BASE_URL: '',
        VITE_GAME_API_BASE_URL: 'https://api.example.com/',
      }),
    ).toBe('https://api.example.com');
  });

  it('derives same-origin wss://<host> over HTTPS and ws://<host> over HTTP', () => {
    vi.stubGlobal('window', {
      location: {
        protocol: 'https:',
        host: 'sniped.example.com',
        origin: 'https://sniped.example.com',
      },
    });
    expect(resolveRealtimeBaseUrl('', {})).toBe('wss://sniped.example.com');
    expect(resolvePublicApiUrl('')).toBe('https://sniped.example.com');
    expect(createGameStreamUrl('', 'session-1')).toBe(
      'wss://sniped.example.com/api/v1/game/session-1/stream',
    );

    vi.stubGlobal('window', {
      location: {
        protocol: 'http:',
        host: '100.77.218.95:5173',
        origin: 'http://100.77.218.95:5173',
      },
    });
    expect(resolveRealtimeBaseUrl('', {})).toBe('ws://100.77.218.95:5173');
    expect(resolvePublicApiUrl('')).toBe('http://100.77.218.95:5173');
  });

  it('reads blank public runtime config as same-origin endpoints', () => {
    vi.stubGlobal('window', {
      location: {
        protocol: 'https:',
        host: 'sniped.example.com',
        origin: 'https://sniped.example.com',
      },
    });
    expect(readPublicRuntimeConfig({})).toEqual({
      apiBaseUrl: '',
      realtimeBaseUrl: 'wss://sniped.example.com',
    });
    expect(
      readPublicRuntimeConfig({
        VITE_GAME_API_BASE_URL: 'http://127.0.0.1:8000',
        VITE_GAME_REALTIME_BASE_URL: 'ws://127.0.0.1:8000/',
      }),
    ).toEqual({
      apiBaseUrl: 'http://127.0.0.1:8000',
      realtimeBaseUrl: 'ws://127.0.0.1:8000',
    });
  });
});
