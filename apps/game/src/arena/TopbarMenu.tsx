import { useEffect, useRef, useState } from 'react';
import type { ArenaAgentPolicy } from '../api/arena-client.ts';
import type { SettingsTab } from './SettingsModal.tsx';

export interface TopbarMenuProps {
  readonly accessToken: string | null;
  readonly userEmail?: string | null;
  readonly agentPolicy: ArenaAgentPolicy | null;
  readonly exchangeSummary: string;
  readonly sfxMuted: boolean;
  readonly onToggleSfx: () => void;
  readonly onOpenSettings: (tab: SettingsTab) => void;
  readonly onOpenLogin?: () => void;
  readonly onLogout?: () => void;
}

function getAccountLabel(accessToken: string | null, userEmail?: string | null): string {
  if (!accessToken) {
    return 'GUEST';
  }
  const clean = (userEmail ?? '').trim();
  if (!clean) {
    return 'OPERATOR';
  }
  const atIdx = clean.indexOf('@');
  const handle = atIdx > 0 ? clean.slice(0, atIdx) : clean;
  return handle.length > 14 ? `${handle.slice(0, 13)}…` : handle.toUpperCase();
}

function getInitial(accessToken: string | null, userEmail?: string | null): string {
  if (!accessToken) {
    return 'G';
  }
  const clean = (userEmail ?? '').trim();
  return clean ? clean[0].toUpperCase() : 'O';
}

export function TopbarMenu({
  accessToken,
  userEmail,
  agentPolicy,
  exchangeSummary,
  sfxMuted,
  onToggleSfx,
  onOpenSettings,
  onOpenLogin,
  onLogout,
}: TopbarMenuProps) {
  const [open, setOpen] = useState(false);
  const anchorRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    if (!open) return;
    const onPointerDown = (event: MouseEvent) => {
      if (anchorRef.current && !anchorRef.current.contains(event.target as Node)) {
        setOpen(false);
      }
    };
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === 'Escape') {
        setOpen(false);
      }
    };
    document.addEventListener('mousedown', onPointerDown);
    window.addEventListener('keydown', onKeyDown);
    return () => {
      document.removeEventListener('mousedown', onPointerDown);
      window.removeEventListener('keydown', onKeyDown);
    };
  }, [open]);

  const handleSelectTab = (tab: SettingsTab) => {
    setOpen(false);
    onOpenSettings(tab);
  };

  const agentBadge = !accessToken
    ? 'LOCKED'
    : agentPolicy
      ? agentPolicy.paused
        ? 'PAUSED'
        : `v${agentPolicy.policy_version}`
      : 'READY';

  const accountLabel = getAccountLabel(accessToken, userEmail);
  const initial = getInitial(accessToken, userEmail);

  return (
    <div className="sniped-menu-anchor" ref={anchorRef}>
      <button
        type="button"
        className={`sniped-menu-trigger${open ? ' is-open' : ''}${accessToken ? ' is-authed' : ''}`}
        aria-haspopup="menu"
        aria-expanded={open}
        aria-label="Account and settings menu"
        onClick={() => setOpen((prev) => !prev)}
      >
        <span className="sniped-avatar" aria-hidden="true">
          {initial}
        </span>
        <span className="sniped-trigger-label">{accountLabel}</span>
        <span className={`sniped-caret${open ? ' is-open' : ''}`} aria-hidden="true">
          ▾
        </span>
      </button>

      {open && (
        <div className="sniped-dropdown" role="menu" aria-label="SNIPED Menu">
          <div className="sniped-dd-header">
            <div className="sniped-dd-ident">
              <strong>{accessToken ? userEmail || 'Authenticated Operator' : 'Guest Session'}</strong>
              <span className={`sniped-dd-status${accessToken ? ' is-live' : ''}`}>
                <i className="sniped-status-dot" aria-hidden="true" />
                {accessToken ? 'LIVE SESSION' : 'READ-ONLY'}
              </span>
            </div>
          </div>

          <div className="sniped-dd-group">
            <button
              type="button"
              role="menuitem"
              className="sniped-dd-item"
              onClick={() => handleSelectTab('account')}
            >
              <span>Account &amp; Session</span>
              <span className="sniped-dd-meta">{accessToken ? 'ACTIVE' : 'GUEST'}</span>
            </button>

            <button
              type="button"
              role="menuitem"
              className="sniped-dd-item"
              onClick={() => handleSelectTab('exchange')}
            >
              <span>Exchange API</span>
              <span className="sniped-dd-meta">{exchangeSummary}</span>
            </button>

            <button
              type="button"
              role="menuitem"
              className="sniped-dd-item"
              onClick={() => handleSelectTab('ai-mcp')}
            >
              <span>AI Agent &amp; MCP</span>
              <span
                className={`sniped-dd-meta${
                  agentBadge === 'PAUSED'
                    ? ' is-warn'
                    : accessToken && agentBadge !== 'LOCKED'
                      ? ' is-accent'
                      : ''
                }`}
              >
                {agentBadge}
              </span>
            </button>

            <button
              type="button"
              role="menuitem"
              className="sniped-dd-item"
              onClick={() => handleSelectTab('preferences')}
            >
              <span>Preferences &amp; Hotkeys</span>
              <span className="sniped-dd-meta">KEYS</span>
            </button>
          </div>

          <div className="sniped-dd-divider" role="separator" />

          <div className="sniped-dd-group">
            <button
              type="button"
              role="menuitemcheckbox"
              aria-checked={!sfxMuted}
              className="sniped-dd-item"
              onClick={onToggleSfx}
            >
              <span>Audio SFX</span>
              <span className={`sniped-dd-pill${sfxMuted ? '' : ' is-on'}`}>
                {sfxMuted ? 'OFF' : 'ON'}
              </span>
            </button>
          </div>

          {(accessToken ? Boolean(onLogout) : Boolean(onOpenLogin)) && (
            <>
              <div className="sniped-dd-divider" role="separator" />
              <div className="sniped-dd-group">
                {accessToken && onLogout ? (
                  <button
                    type="button"
                    role="menuitem"
                    className="sniped-dd-item is-danger"
                    onClick={() => {
                      setOpen(false);
                      onLogout();
                    }}
                  >
                    <span>Sign Out</span>
                    <span className="sniped-dd-meta">EXIT</span>
                  </button>
                ) : (
                  onOpenLogin && (
                    <button
                      type="button"
                      role="menuitem"
                      className="sniped-dd-item is-primary"
                      onClick={() => {
                        setOpen(false);
                        onOpenLogin();
                      }}
                    >
                      <span>Sign In / Register</span>
                      <span className="sniped-dd-meta">AUTH</span>
                    </button>
                  )
                )}
              </div>
            </>
          )}
        </div>
      )}
    </div>
  );
}
