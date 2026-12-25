import { useEffect, useState } from 'react';
import type {
  ArenaAgentPolicy,
  ArenaConditionalTriggers,
  ArenaApiClient,
  ArenaDirectionalBias,
  ArenaRoundSnapshot,
  MintArenaAgentKeyResponse,
} from '../api/arena-client.ts';

import { SmcConfigDrawer } from './SmcConfigDrawer.tsx';
import type { SmcConfig } from './smart-money-concepts.ts';

export type SettingsTab = 'account' | 'exchange' | 'smc' | 'ai-mcp' | 'preferences';
export type ExchangeVenue = 'BITGET' | 'BINANCE' | 'BYBIT' | 'HYPERLIQUID';
export type ExchangeRouteMode = 'ARENA_PUBLIC' | 'PAPER_STAGING';

export interface StoredExchangeConfig {
  readonly venue: ExchangeVenue;
  readonly mode: ExchangeRouteMode;
  readonly apiKey: string;
  readonly apiSecret: string;
  readonly passphrase: string;
  readonly updatedAt: string | null;
}

const AGENT_KEY_STORAGE = 'dl_arena_agent_key_v1';
export const EXCHANGE_CONFIG_STORAGE = 'sniped_exchange_api_v1';

const DEFAULT_EXCHANGE_CONFIG: StoredExchangeConfig = {
  venue: 'BITGET',
  mode: 'ARENA_PUBLIC',
  apiKey: '',
  apiSecret: '',
  passphrase: '',
  updatedAt: null,
};

export function readStoredExchangeConfig(): StoredExchangeConfig {
  try {
    const raw = window.localStorage.getItem(EXCHANGE_CONFIG_STORAGE);
    if (!raw) return DEFAULT_EXCHANGE_CONFIG;
    const parsed = JSON.parse(raw) as Partial<StoredExchangeConfig>;
    const venue: ExchangeVenue =
      parsed.venue === 'BINANCE' || parsed.venue === 'BYBIT' || parsed.venue === 'HYPERLIQUID'
        ? parsed.venue
        : 'BITGET';
    const mode: ExchangeRouteMode =
      parsed.mode === 'PAPER_STAGING' ? 'PAPER_STAGING' : 'ARENA_PUBLIC';
    return {
      venue,
      mode,
      apiKey: typeof parsed.apiKey === 'string' ? parsed.apiKey : '',
      apiSecret: typeof parsed.apiSecret === 'string' ? parsed.apiSecret : '',
      passphrase: typeof parsed.passphrase === 'string' ? parsed.passphrase : '',
      updatedAt: typeof parsed.updatedAt === 'string' ? parsed.updatedAt : null,
    };
  } catch {
    return DEFAULT_EXCHANGE_CONFIG;
  }
}

export function formatExchangeSummary(cfg: StoredExchangeConfig): string {
  return cfg.apiKey.trim() ? `${cfg.venue} · SAVED` : `${cfg.venue} · PUBLIC`;
}

export interface SettingsModalProps {
  readonly initialTab: SettingsTab;
  readonly client: ArenaApiClient;
  readonly accessToken: string | null;
  readonly userEmail?: string | null;
  readonly stats?: ArenaRoundSnapshot['stats'] | null;
  readonly policy: ArenaAgentPolicy | null;
  readonly smcConfig: SmcConfig;
  readonly onSmcConfigChange: (next: SmcConfig) => void;
  readonly sfxMuted: boolean;
  readonly onToggleSfx: () => void;
  readonly onPolicyUpdated: (next: ArenaAgentPolicy) => void;
  readonly triggers?: ArenaConditionalTriggers | null;
  readonly onTriggersUpdated?: (next: ArenaConditionalTriggers) => void;
  readonly onExchangeConfigChange?: (next: StoredExchangeConfig) => void;
  readonly onTabChange?: (tab: SettingsTab) => void;
  readonly onOpenLogin?: () => void;
  readonly onLogout?: () => void;
  readonly onClose: () => void;
}

const HOTKEYS: readonly { readonly keys: string; readonly action: string }[] = [
  { keys: 'A / ↑', action: 'Open or Stack LONG' },
  { keys: 'S / ↓', action: 'Open or Stack SHORT' },
  { keys: 'X / SPACE', action: 'Close Position Flat' },
  { keys: '1', action: 'Overdrive 2x Asymmetric (10s +12s)' },
  { keys: '2', action: 'Aegis Bunker (-65% DD + Liq Immune 8s)' },
  { keys: '3', action: 'Flip Pivot (1.2x Counter Reverse)' },
  { keys: '4', action: 'Lock Ratchet (45% Floor + Trail TP)' },
  { keys: 'ENTER', action: 'Start Next Round' },
];

const NAV_ITEMS: readonly { readonly id: SettingsTab; readonly label: string }[] = [
  { id: 'account', label: 'Account' },
  { id: 'exchange', label: 'Exchange API' },
  { id: 'smc', label: 'Smart Money (SMC)' },
  { id: 'ai-mcp', label: 'AI Agent & MCP' },
  { id: 'preferences', label: 'Preferences' },
];

export function SettingsModal({
  initialTab,
  client,
  accessToken,
  userEmail,
  stats,
  policy,
  smcConfig,
  onSmcConfigChange,
  sfxMuted,
  onToggleSfx,
  onPolicyUpdated,
  triggers = null,
  onTriggersUpdated,
  onExchangeConfigChange,
  onTabChange,
  onOpenLogin,
  onLogout,
  onClose,
}: SettingsModalProps) {
  const [activeTab, setActiveTab] = useState<SettingsTab>(initialTab);
  const [exchangeCfg, setExchangeCfg] = useState<StoredExchangeConfig>(() =>
    readStoredExchangeConfig(),
  );
  const [showSecrets, setShowSecrets] = useState(false);
  const [exchangeSavedTag, setExchangeSavedTag] = useState<string | null>(null);

  const [mintedKey, setMintedKey] = useState<string>(() => {
    try {
      return window.localStorage.getItem(AGENT_KEY_STORAGE) ?? '';
    } catch {
      return '';
    }
  });
  const [expiresAt, setExpiresAt] = useState<string>('');
  const [busy, setBusy] = useState(false);
  const [copiedTag, setCopiedTag] = useState<string | null>(null);
  const [err, setErr] = useState<string | null>(null);

  useEffect(() => {
    setActiveTab(initialTab);
  }, [initialTab]);

  useEffect(() => {
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === 'Escape') {
        onClose();
      }
    };
    window.addEventListener('keydown', onKeyDown);
    return () => window.removeEventListener('keydown', onKeyDown);
  }, [onClose]);

  const copyText = async (text: string, tag: string) => {
    setErr(null);
    try {
      if (navigator.clipboard && typeof navigator.clipboard.writeText === 'function') {
        await navigator.clipboard.writeText(text);
        setCopiedTag(tag);
        window.setTimeout(() => setCopiedTag(null), 1600);
        return;
      }
    } catch {
      // Fall through to execCommand fallback (required on non-HTTPS LAN/Tailscale URLs)
    }
    try {
      const ta = document.createElement('textarea');
      ta.value = text;
      ta.setAttribute('readonly', '');
      ta.style.position = 'fixed';
      ta.style.top = '-9999px';
      ta.style.left = '-9999px';
      document.body.appendChild(ta);
      ta.focus();
      ta.select();
      ta.setSelectionRange(0, text.length);
      const ok = document.execCommand('copy');
      document.body.removeChild(ta);
      if (ok) {
        setCopiedTag(tag);
        window.setTimeout(() => setCopiedTag(null), 1600);
        return;
      }
    } catch {
      // ignore and fall through
    }
    setErr('Clipboard blocked by browser; select the URL box above and press ⌘C / Ctrl+C.');
  };

  const handleSaveExchange = () => {
    const next: StoredExchangeConfig = {
      ...exchangeCfg,
      apiKey: exchangeCfg.apiKey.trim(),
      apiSecret: exchangeCfg.apiSecret.trim(),
      passphrase: exchangeCfg.passphrase.trim(),
      updatedAt: new Date().toISOString(),
    };
    try {
      window.localStorage.setItem(EXCHANGE_CONFIG_STORAGE, JSON.stringify(next));
    } catch {
      // ignore storage errors
    }
    setExchangeCfg(next);
    onExchangeConfigChange?.(next);
    setExchangeSavedTag('SAVED');
    window.setTimeout(() => setExchangeSavedTag(null), 1800);
  };

  const handleClearExchange = () => {
    const next: StoredExchangeConfig = {
      ...DEFAULT_EXCHANGE_CONFIG,
      venue: exchangeCfg.venue,
    };
    try {
      window.localStorage.removeItem(EXCHANGE_CONFIG_STORAGE);
    } catch {
      // ignore storage errors
    }
    setExchangeCfg(next);
    onExchangeConfigChange?.(next);
    setExchangeSavedTag('CLEARED');
    window.setTimeout(() => setExchangeSavedTag(null), 1800);
  };

  const handleMintKey = async () => {
    if (!accessToken || typeof client.issueAgentKey !== 'function') return;
    setBusy(true);
    setErr(null);
    try {
      const res: MintArenaAgentKeyResponse = await client.issueAgentKey(
        accessToken,
        'ARENA_DUAL_AGENT',
        30,
      );
      setMintedKey(res.api_key);
      setExpiresAt(res.expires_at);
      try {
        window.localStorage.setItem(AGENT_KEY_STORAGE, res.api_key);
      } catch {
        // ignore storage errors
      }
    } catch (e) {
      setErr(e instanceof Error ? e.message : 'Failed to issue agent key.');
    } finally {
      setBusy(false);
    }
  };

  const patchPolicy = async (
    patch: {
      readonly paused?: boolean;
      readonly directional_bias?: ArenaDirectionalBias;
      readonly auto_next_round?: boolean;
    },
    reason: string,
  ) => {
    if (!accessToken || typeof client.updateAgentPolicy !== 'function') return;
    setBusy(true);
    setErr(null);
    try {
      const updated = await client.updateAgentPolicy(
        {
          actor: 'HUMAN',
          reason,
          ...patch,
        },
        accessToken,
      );
      onPolicyUpdated(updated);
    } catch (e) {
      setErr(e instanceof Error ? e.message : 'Policy update failed.');
    } finally {
      setBusy(false);
    }
  };

  const handleClearTriggers = async () => {
    if (!accessToken || typeof client.clearAgentTriggers !== 'function') return;
    setBusy(true);
    setErr(null);
    try {
      const cleared = await client.clearAgentTriggers(accessToken);
      onTriggersUpdated?.(cleared);
    } catch (e) {
      setErr(e instanceof Error ? e.message : 'Failed to clear conditional triggers.');
    } finally {
      setBusy(false);
    }
  };

  const proto =
    typeof window !== 'undefined' && window.location.protocol === 'https:' ? 'https' : 'http';
  const host = typeof window !== 'undefined' ? window.location.hostname || '127.0.0.1' : '127.0.0.1';
  const apiHost = client.baseUrl || `${proto}:${'//'}${host}:8000`;
  const wsProto = apiHost.startsWith('https') ? 'wss' : 'ws';
  const wsUrl = `${wsProto}:${'//'}${apiHost.replace(/^https?:\/\//, '')}/api/v1/arena/agent/stream`;
  const remoteMcpUrl = `${apiHost}/api/v1/arena/mcp?api_key=${mintedKey || '<MINT_30D_KEY>'}`;
  const sdkCmd = `SNIPED_API_KEY="${mintedKey || '<MINT_30D_KEY>'}" SNIPED_WS_URL="${wsUrl}" python3 packages/agent-sdk/examples/orderflow_breakout_agent.py`;
  const mcpJson = JSON.stringify(
    {
      mcpServers: {
        sniped: {
          url: `${apiHost}/api/v1/arena/mcp`,
          headers: {
            Authorization: `Bearer ${mintedKey || '<MINT_30D_KEY>'}`,
          },
        },
      },
    },
    null,
    2,
  );

  const rounds = stats?.rounds_played ?? 0;
  const wins = stats?.wins ?? 0;
  const winRate = rounds > 0 ? `${Math.round((wins / rounds) * 100)}%` : '--';
  const netPnl = stats?.cumulative_pnl ?? 0;
  const formattedPnl = `${netPnl >= 0 ? '+' : '-'}$${Math.abs(netPnl).toFixed(2)}`;

  return (
    <div
      className="sniped-settings-backdrop"
      role="dialog"
      aria-modal="true"
      aria-label="SNIPED Settings"
      onClick={(event) => {
        if (event.target === event.currentTarget) {
          onClose();
        }
      }}
    >
      <div className="sniped-settings-shell">
        <aside className="sniped-settings-nav" aria-label="Settings sections">
          <div className="sniped-settings-brand">
            <span className="brand-mark" aria-hidden="true" />
            <span>SETTINGS</span>
          </div>
          <div className="sniped-nav-list" role="tablist" aria-orientation="vertical">
            {NAV_ITEMS.map((item) => (
              <button
                key={item.id}
                type="button"
                role="tab"
                aria-selected={activeTab === item.id}
                className={`sniped-nav-btn${activeTab === item.id ? ' is-active' : ''}`}
                onClick={() => {
                  setActiveTab(item.id);
                  onTabChange?.(item.id);
                }}
              >
                {item.label}
              </button>
            ))}
          </div>
          <div className="sniped-nav-foot">
            <span>SNIPED v1.0</span>
          </div>
        </aside>

        <section className="sniped-settings-body">
          <header className="sniped-settings-head">
            <h2>
              {activeTab === 'account'
                ? 'ACCOUNT & SESSION'
                : activeTab === 'exchange'
                  ? 'EXCHANGE API'
                  : activeTab === 'smc'
                    ? 'SMART MONEY CONCEPTS (SMC)'
                    : activeTab === 'ai-mcp'
                      ? 'AI AGENT & MCP'
                      : 'PREFERENCES & HOTKEYS'}
            </h2>
            <button
              type="button"
              className="sniped-close-btn"
              aria-label="Close settings"
              onClick={onClose}
            >
              ✕
            </button>
          </header>

          <div className="sniped-settings-scroll">
            {activeTab === 'account' && (
              <div className="sniped-pane">
                <div className="sniped-card sniped-account-hero">
                  <div className="sniped-account-id">
                    <span className="sniped-avatar is-lg" aria-hidden="true">
                      {accessToken ? (userEmail?.[0]?.toUpperCase() ?? 'O') : 'G'}
                    </span>
                    <div>
                      <strong>{accessToken ? userEmail || 'Authenticated Operator' : 'Guest Session'}</strong>
                      <span className="sniped-meta-line">
                        {accessToken ? 'JWT AUTO-REFRESH ACTIVE' : 'SIGN IN TO UNLOCK LIVE ROUNDS & AGENT API'}
                      </span>
                    </div>
                  </div>
                  {accessToken ? (
                    onLogout && (
                      <button
                        type="button"
                        className="sniped-btn is-danger"
                        onClick={() => {
                          onClose();
                          onLogout();
                        }}
                      >
                        SIGN OUT
                      </button>
                    )
                  ) : (
                    onOpenLogin && (
                      <button
                        type="button"
                        className="sniped-btn is-accent"
                        onClick={() => {
                          onClose();
                          onOpenLogin();
                        }}
                      >
                        SIGN IN
                      </button>
                    )
                  )}
                </div>

                <div className="sniped-metric-grid">
                  <div className="sniped-metric-cell">
                    <span>SESSION NET PnL</span>
                    <strong className={netPnl >= 0 ? 'txt-up' : 'txt-down'}>{formattedPnl}</strong>
                  </div>
                  <div className="sniped-metric-cell">
                    <span>ROUNDS</span>
                    <strong>{rounds}</strong>
                  </div>
                  <div className="sniped-metric-cell">
                    <span>WIN RATE</span>
                    <strong>{winRate}</strong>
                  </div>
                  <div className="sniped-metric-cell">
                    <span>WIN STREAK</span>
                    <strong>{stats?.win_streak ?? 0}</strong>
                  </div>
                </div>
              </div>
            )}

            {activeTab === 'exchange' && (
              <div className="sniped-pane">
                <div className="sniped-security-strip">
                  <span className="sniped-badge-live">PUBLIC FEED</span>
                  <span>LOCAL BROWSER VAULT ONLY · NEVER SENT TO ARENA ENDPOINTS</span>
                </div>

                <div className="sniped-card">
                  <div className="sniped-row-head">
                    <span className="sniped-kicker">VENUE</span>
                    <div className="sniped-seg">
                      {(['BITGET', 'BINANCE', 'BYBIT', 'HYPERLIQUID'] as const).map((v) => (
                        <button
                          key={v}
                          type="button"
                          className={exchangeCfg.venue === v ? 'is-active' : ''}
                          onClick={() => setExchangeCfg((prev) => ({ ...prev, venue: v }))}
                        >
                          {v}
                        </button>
                      ))}
                    </div>
                  </div>

                  <div className="sniped-row-head">
                    <span className="sniped-kicker">EXECUTION ROUTE</span>
                    <div className="sniped-seg">
                      <button
                        type="button"
                        className={exchangeCfg.mode === 'ARENA_PUBLIC' ? 'is-active' : ''}
                        onClick={() =>
                          setExchangeCfg((prev) => ({ ...prev, mode: 'ARENA_PUBLIC' }))
                        }
                      >
                        ARENA SIM
                      </button>
                      <button
                        type="button"
                        className={exchangeCfg.mode === 'PAPER_STAGING' ? 'is-active' : ''}
                        onClick={() =>
                          setExchangeCfg((prev) => ({ ...prev, mode: 'PAPER_STAGING' }))
                        }
                      >
                        STAGING KEY
                      </button>
                    </div>
                  </div>
                </div>

                <div className="sniped-card">
                  <div className="sniped-row-head">
                    <span className="sniped-kicker">{exchangeCfg.venue} CREDENTIALS</span>
                    <button
                      type="button"
                      className="sniped-btn-ghost"
                      onClick={() => setShowSecrets((s) => !s)}
                    >
                      {showSecrets ? 'HIDE' : 'REVEAL'}
                    </button>
                  </div>

                  <label className="sniped-field">
                    <span>API KEY</span>
                    <input
                      type={showSecrets ? 'text' : 'password'}
                      value={exchangeCfg.apiKey}
                      onChange={(e) =>
                        setExchangeCfg((prev) => ({ ...prev, apiKey: e.target.value }))
                      }
                      placeholder={`bg_... (${exchangeCfg.venue})`}
                      autoComplete="off"
                    />
                  </label>

                  <label className="sniped-field">
                    <span>API SECRET</span>
                    <input
                      type={showSecrets ? 'text' : 'password'}
                      value={exchangeCfg.apiSecret}
                      onChange={(e) =>
                        setExchangeCfg((prev) => ({ ...prev, apiSecret: e.target.value }))
                      }
                      placeholder="••••••••••••••••"
                      autoComplete="off"
                    />
                  </label>

                  {exchangeCfg.venue === 'BITGET' && (
                    <label className="sniped-field">
                      <span>PASSPHRASE</span>
                      <input
                        type={showSecrets ? 'text' : 'password'}
                        value={exchangeCfg.passphrase}
                        onChange={(e) =>
                          setExchangeCfg((prev) => ({ ...prev, passphrase: e.target.value }))
                        }
                        placeholder="Optional for Bitget V2"
                        autoComplete="off"
                      />
                    </label>
                  )}

                  <div className="sniped-actions-row">
                    <button
                      type="button"
                      className="sniped-btn is-accent"
                      onClick={handleSaveExchange}
                    >
                      {exchangeSavedTag === 'SAVED' ? 'SAVED ✓' : 'SAVE LOCAL CONFIG'}
                    </button>
                    <button
                      type="button"
                      className="sniped-btn"
                      onClick={handleClearExchange}
                    >
                      {exchangeSavedTag === 'CLEARED' ? 'CLEARED' : 'CLEAR'}
                    </button>
                    {exchangeCfg.updatedAt && (
                      <span className="sniped-meta-right">
                        UPDATED {exchangeCfg.updatedAt.slice(0, 10)}
                      </span>
                    )}
                  </div>
                </div>
              </div>
            )}

            {activeTab === 'smc' && (
              <SmcConfigDrawer config={smcConfig} onChange={onSmcConfigChange} />
            )}

            {activeTab === 'ai-mcp' && (
              <div className="sniped-pane">
                {!accessToken ? (
                  <div className="sniped-card sniped-empty-auth">
                    <span className="sniped-kicker">AUTHENTICATION REQUIRED</span>
                    {onOpenLogin && (
                      <button
                        type="button"
                        className="sniped-btn is-accent"
                        onClick={() => {
                          onClose();
                          onOpenLogin();
                        }}
                      >
                        SIGN IN TO CONFIGURE AI AGENT
                      </button>
                    )}
                  </div>
                ) : (
                  <>
                    <div className="sniped-card">
                      <div className="sniped-row-head">
                        <span className="sniped-kicker">
                          CONNECT YOUR OWN AI (REMOTE MCP · ZERO TERMINAL)
                        </span>
                        <button
                          type="button"
                          disabled={busy}
                          className="om-agent-mint-btn"
                          onClick={() => void handleMintKey()}
                        >
                          {mintedKey ? 'ROTATE KEY' : 'MINT 30D KEY'}
                        </button>
                      </div>

                      {mintedKey ? (
                        <>
                          <input
                            type="text"
                            readOnly
                            value={remoteMcpUrl}
                            className="om-agent-key-input"
                            onFocus={(e) => e.currentTarget.select()}
                            aria-label="Remote MCP URL"
                          />
                          <div className="sniped-copy-grid">
                            <button
                              type="button"
                              className="om-agent-copy-btn"
                              onClick={() => void copyText(remoteMcpUrl, 'MCP_URL')}
                            >
                              {copiedTag === 'MCP_URL' ? 'COPIED MCP URL ✓' : 'COPY MCP URL'}
                            </button>
                            <button
                              type="button"
                              className="om-agent-copy-btn"
                              onClick={() => void copyText(mcpJson, 'MCP')}
                            >
                              {copiedTag === 'MCP' ? 'COPIED MCP JSON ✓' : 'COPY MCP JSON'}
                            </button>
                            <button
                              type="button"
                              className="om-agent-copy-btn"
                              onClick={() => void copyText(mintedKey, 'KEY')}
                            >
                              {copiedTag === 'KEY' ? 'COPIED KEY ✓' : 'COPY API KEY'}
                            </button>
                          </div>
                          <small className="om-agent-exp">
                            Paste the MCP URL into Gemini, Claude, or ChatGPT — zero terminal or
                            Python required.
                            {expiresAt ? ` Expires ${expiresAt.slice(0, 10)}.` : ''}
                          </small>
                        </>
                      ) : (
                        <small className="om-agent-exp">
                          Mint a 30-day key to get a one-click Remote MCP URL for your own AI.
                          SNIPED never runs built-in platform bots.
                        </small>
                      )}
                    </div>

                    {policy && (
                      <div className="sniped-card">
                        <div className="sniped-row-head">
                          <span className="sniped-kicker">OPERATOR EXECUTION GUARDRAILS</span>
                          <button
                            type="button"
                            disabled={busy}
                            className={`om-agent-pause-btn${policy.paused ? ' is-paused' : ''}`}
                            onClick={() =>
                              void patchPolicy(
                                { paused: !policy.paused },
                                policy.paused
                                  ? 'Operator resumed agent execution'
                                  : 'Operator paused agent execution',
                              )
                            }
                          >
                            {policy.paused ? 'RESUME AGENT' : 'PAUSE AGENT'}
                          </button>
                        </div>
                        <div className="om-agent-bias-bar">
                          <span>BIAS</span>
                          <div className="om-agent-seg">
                            {(['BOTH', 'LONG_ONLY', 'SHORT_ONLY'] as const).map((b) => (
                              <button
                                key={b}
                                type="button"
                                disabled={busy}
                                className={policy.directional_bias === b ? 'is-active' : ''}
                                onClick={() =>
                                  void patchPolicy({ directional_bias: b }, `Manual bias -> ${b}`)
                                }
                              >
                                {b === 'BOTH' ? 'BOTH' : b === 'LONG_ONLY' ? 'LONG' : 'SHORT'}
                              </button>
                            ))}
                          </div>
                          <button
                            type="button"
                            disabled={busy}
                            className={`om-agent-auto-btn${policy.auto_next_round ? ' is-on' : ''}`}
                            onClick={() =>
                              void patchPolicy(
                                { auto_next_round: !policy.auto_next_round },
                                `Auto next round -> ${!policy.auto_next_round}`,
                              )
                            }
                          >
                            {policy.auto_next_round ? 'AUTO-NEXT ON' : 'AUTO-NEXT OFF'}
                          </button>
                        </div>
                      </div>
                    )}

                    <div className="sniped-card">
                      <div className="sniped-row-head">
                        <span className="sniped-kicker">
                          ACTIVE AI CONDITIONAL TRIGGERS (TRANSPARENT RULES)
                        </span>
                        {triggers?.enabled && (
                          <button
                            type="button"
                            disabled={busy}
                            className="sniped-btn-ghost"
                            onClick={() => void handleClearTriggers()}
                          >
                            CLEAR TRIGGERS
                          </button>
                        )}
                      </div>
                      {triggers?.enabled ? (
                        <div className="om-agent-triggers-list">
                          <small className="om-agent-exp">
                            BY {triggers.actor} · v{triggers.version}
                            {triggers.note ? ` · ${triggers.note}` : ''}
                          </small>
                          {triggers.long_when && (
                            <pre className="sniped-code-box">LONG WHEN: {triggers.long_when}</pre>
                          )}
                          {triggers.short_when && (
                            <pre className="sniped-code-box">SHORT WHEN: {triggers.short_when}</pre>
                          )}
                          {triggers.close_when && (
                            <pre className="sniped-code-box">CLOSE WHEN: {triggers.close_when}</pre>
                          )}
                          <div className="om-agent-metrics">
                            {triggers.overdrive_roe_pct !== null && (
                              <span>OVERDRIVE≥+{triggers.overdrive_roe_pct}%</span>
                            )}
                            {triggers.lock_roe_pct !== null && (
                              <span>LOCK≥+{triggers.lock_roe_pct}%</span>
                            )}
                            {triggers.aegis_roe_pct !== null && (
                              <span>AEGIS≤{triggers.aegis_roe_pct}%</span>
                            )}
                            {triggers.tp_roe_pct !== null && (
                              <span>TP≥+{triggers.tp_roe_pct}%</span>
                            )}
                            {triggers.sl_roe_pct !== null && (
                              <span>SL≤{triggers.sl_roe_pct}%</span>
                            )}
                          </div>
                        </div>
                      ) : (
                        <small className="om-agent-exp">
                          No conditional triggers armed. Ask your own AI (via Remote MCP) to arm
                          transparent formula rules — every condition is shown here verbatim.
                        </small>
                      )}
                    </div>

                    <details className="sniped-card">
                      <summary className="sniped-kicker" style={{ cursor: 'pointer' }}>
                        DEVELOPER · REMOTE MCP JSON &amp; OPEN PYTHON SDK (ADVANCED)
                      </summary>
                      <div style={{ marginTop: 10 }}>
                        <div className="sniped-row-head">
                          <span className="sniped-kicker">STREAMABLE HTTP MCP JSON</span>
                          <button
                            type="button"
                            className="sniped-btn-ghost"
                            onClick={() => void copyText(mcpJson, 'MCP')}
                          >
                            {copiedTag === 'MCP' ? 'COPIED ✓' : 'COPY JSON'}
                          </button>
                        </div>
                        <pre className="sniped-code-box">{mcpJson}</pre>
                        <div className="sniped-row-head" style={{ marginTop: 8 }}>
                          <span className="sniped-kicker">OPEN PYTHON SDK (WEBSOCKET)</span>
                          <button
                            type="button"
                            className="sniped-btn-ghost"
                            onClick={() => void copyText(sdkCmd, 'CMD')}
                          >
                            {copiedTag === 'CMD' ? 'COPIED ✓' : 'COPY SDK CMD'}
                          </button>
                        </div>
                        <pre className="sniped-code-box">{sdkCmd}</pre>
                      </div>
                    </details>

                    {err && <p className="om-agent-err">{err}</p>}
                  </>
                )}
              </div>
            )}

            {activeTab === 'preferences' && (
              <div className="sniped-pane">
                <div className="sniped-card sniped-pref-row">
                  <div>
                    <span className="sniped-kicker">AUDIO SFX</span>
                  </div>
                  <button
                    type="button"
                    className={`sniped-btn${sfxMuted ? '' : ' is-accent'}`}
                    onClick={onToggleSfx}
                  >
                    {sfxMuted ? 'SFX OFF' : 'SFX ON'}
                  </button>
                </div>

                <div className="sniped-card">
                  <span className="sniped-kicker">KEYBOARD SHORTCUTS</span>
                  <div className="sniped-hotkey-grid">
                    {HOTKEYS.map((hk) => (
                      <div key={hk.keys} className="sniped-hotkey-row">
                        <kbd>{hk.keys}</kbd>
                        <span>{hk.action}</span>
                      </div>
                    ))}
                  </div>
                </div>
              </div>
            )}
          </div>
        </section>
      </div>
    </div>
  );
}
