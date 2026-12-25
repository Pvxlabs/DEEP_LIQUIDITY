import { useState } from 'react';
import type {
  ArenaAgentPolicy,
  ArenaApiClient,
  ArenaDirectionalBias,
  MintArenaAgentKeyResponse,
} from '../api/arena-client.ts';

const AGENT_KEY_STORAGE = 'dl_arena_agent_key_v1';

interface AgentControlPopoverProps {
  readonly client: ArenaApiClient;
  readonly accessToken: string;
  readonly policy: ArenaAgentPolicy | null;
  readonly onPolicyUpdated: (next: ArenaAgentPolicy) => void;
  readonly onClose: () => void;
}

export function AgentControlPopover({
  client,
  accessToken,
  policy,
  onPolicyUpdated,
  onClose,
}: AgentControlPopoverProps) {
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

  const copyText = async (text: string, tag: string) => {
    try {
      await navigator.clipboard.writeText(text);
      setCopiedTag(tag);
      window.setTimeout(() => setCopiedTag(null), 1600);
    } catch {
      setErr('Clipboard unavailable; copy key manually.');
    }
  };

  const handleMintKey = async () => {
    if (typeof client.issueAgentKey !== 'function') return;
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
    if (typeof client.updateAgentPolicy !== 'function') return;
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

  const apiHost =
    client.baseUrl || `${window.location.protocol}//${window.location.hostname}:8000`;
  const wsProto = apiHost.startsWith('https') ? 'wss' : 'ws';
  const wsUrl = `${wsProto}://${apiHost.replace(/^https?:\/\//, '')}/api/v1/arena/agent/stream`;
  const s1Cmd = `ARENA_WS_URL="${wsUrl}" ARENA_API_KEY="${mintedKey || '<MINT_KEY>'}" python3 packages/agent-sdk/arena_microfm_runner.py`;

  return (
    <div className="om-agent-popover" role="dialog" aria-label="AI Agent Dual-Speed Console">
      <header className="om-agent-head">
        <div>
          <strong>AI AGENT // DUAL-SPEED STACK</strong>
          <small>S2 MCP COMMANDER + S1 MICROFM HOT-PATH</small>
        </div>
        <button type="button" className="om-agent-close" onClick={onClose}>
          ✕
        </button>
      </header>

      {policy && (
        <section className="om-agent-block">
          <div className="om-agent-row">
            <span className="om-agent-kicker">
              POLICY v{policy.policy_version} · BY {policy.updated_by}
            </span>
            <button
              type="button"
              disabled={busy}
              className={`om-agent-pause-btn${policy.paused ? ' is-paused' : ''}`}
              onClick={() =>
                void patchPolicy(
                  { paused: !policy.paused },
                  policy.paused ? 'Operator resumed agent execution' : 'Operator paused agent execution',
                )
              }
            >
              {policy.paused ? 'RESUME AGENT' : 'PAUSE AGENT'}
            </button>
          </div>
          <p className="om-agent-note">{policy.note}</p>
          <div className="om-agent-metrics">
            <span>P≥{Math.round(policy.microfm_threshold * 100)}%</span>
            <span>FIRE≥{policy.min_fire_score}/4</span>
            <span>TP +{policy.tp_roe_pct}%</span>
            <span>SL {policy.sl_roe_pct}%</span>
            <span>AEGIS {policy.aegis_roe_pct}%</span>
            <span>SMC: {policy.smc_zone_gate}</span>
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
                  onClick={() => void patchPolicy({ directional_bias: b }, `Manual bias -> ${b}`)}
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
        </section>
      )}

      <section className="om-agent-block">
        <div className="om-agent-row">
          <span className="om-agent-kicker">AGENT BEARER KEY (30D · ARENA SCOPED)</span>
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
              value={mintedKey}
              className="om-agent-key-input"
              onFocus={(e) => e.currentTarget.select()}
              aria-label="Minted Arena Agent Key"
            />
            <div className="om-agent-copy-row">
              <button
                type="button"
                className="om-agent-copy-btn"
                onClick={() => void copyText(mintedKey, 'KEY')}
              >
                {copiedTag === 'KEY' ? 'COPIED KEY ✓' : 'COPY API KEY'}
              </button>
              <button
                type="button"
                className="om-agent-copy-btn"
                onClick={() => void copyText(s1Cmd, 'CMD')}
              >
                {copiedTag === 'CMD' ? 'COPIED S1 CMD ✓' : 'COPY MICROFM CMD'}
              </button>
            </div>
            {expiresAt && (
              <small className="om-agent-exp">EXPIRES {expiresAt.slice(0, 10)} · WS {wsUrl}</small>
            )}
          </>
        ) : (
          <small className="om-agent-exp">
            Mint a <code>dl_ak_...</code> key to connect Gemini MCP (System 2) and MicroFM WS Runner (System 1).
          </small>
        )}
      </section>

      {err && <p className="om-agent-err">{err}</p>}
    </div>
  );
}
