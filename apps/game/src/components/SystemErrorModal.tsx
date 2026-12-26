import { useEffect } from 'react';

export interface SystemErrorInfo {
  readonly message: string;
  readonly status?: number | null;
}

export interface SystemErrorDescriptor {
  readonly kind: 'network' | 'auth' | 'gateway';
  readonly title: string;
  readonly titleCn: string;
  readonly description: string;
}

const NETWORK_ERROR_RE =
  /failed to fetch|networkerror|typeerror|load failed|fetch failed|network request failed|err_network|net::err/i;
const AUTH_ERROR_RE =
  /unauthorized|forbidden|session expired|invalid token|expired token|jwt|authentication required/i;

export function describeSystemError(
  error: string | SystemErrorInfo | null | undefined,
): SystemErrorDescriptor & { readonly raw: string } {
  const raw =
    typeof error === 'string'
      ? error
      : error?.message?.trim()
        ? error.message
        : 'Unknown gateway error.';
  const status = typeof error === 'object' && error !== null ? (error.status ?? null) : null;

  if (status === 401 || status === 403 || AUTH_ERROR_RE.test(raw)) {
    return {
      kind: 'auth',
      title: 'SESSION EXPIRED',
      titleCn: '鉴权失效',
      description: '登录或鉴权会话已过期，请重新连接或刷新会话。',
      raw,
    };
  }

  if (NETWORK_ERROR_RE.test(raw)) {
    return {
      kind: 'network',
      title: 'CONNECTION LOST',
      titleCn: '连接中断',
      description: '无法连接到交易网关，可能是服务正在重启或网络瞬断。',
      raw,
    };
  }

  if (status !== null && status >= 500) {
    return {
      kind: 'gateway',
      title: 'GATEWAY ERROR',
      titleCn: '网关异常',
      description: '网关服务响应异常，请稍后重置刷新或检查服务状态。',
      raw,
    };
  }

  return {
    kind: 'gateway',
    title: 'GATEWAY ERROR',
    titleCn: '网关异常',
    description: '交易网关返回异常响应，请重置刷新后重试。',
    raw,
  };
}

export interface SystemErrorModalProps {
  readonly error: string | SystemErrorInfo;
  readonly onReset: () => void;
  readonly onDismiss: () => void;
}

export function SystemErrorModal({ error, onReset, onDismiss }: SystemErrorModalProps) {
  const descriptor = describeSystemError(error);

  useEffect(() => {
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === 'Escape') {
        event.stopPropagation();
        onDismiss();
      }
    };
    window.addEventListener('keydown', onKeyDown);
    return () => {
      window.removeEventListener('keydown', onKeyDown);
    };
  }, [onDismiss]);

  return (
    <div
      className="sniped-error-backdrop"
      role="dialog"
      aria-modal="true"
      aria-labelledby="sniped-error-title"
      data-testid="arena-error-modal"
      onClick={(event) => {
        if (event.target === event.currentTarget) {
          onDismiss();
        }
      }}
    >
      <section className="sniped-error-modal" onClick={(event) => event.stopPropagation()}>
        <header className="sniped-error-head">
          <span className="sniped-error-kicker">SNIPED // SYSTEM ALERT</span>
          <button
            type="button"
            className="sniped-error-close"
            aria-label="关闭错误弹窗"
            onClick={onDismiss}
          >
            ✕
          </button>
        </header>

        <div className={`sniped-error-body is-${descriptor.kind}`}>
          <span className="sniped-error-glyph" aria-hidden="true">
            !
          </span>
          <div className="sniped-error-copy">
            <div className="sniped-error-title-row">
              <h2 id="sniped-error-title">{descriptor.title}</h2>
              <span className="sniped-error-title-cn">{descriptor.titleCn}</span>
            </div>
            <p className="sniped-error-reason">{descriptor.description}</p>
          </div>
        </div>

        <div className="sniped-error-raw-row">
          <span>RAW</span>
          <code>{descriptor.raw}</code>
        </div>

        <footer className="sniped-error-actions">
          <button
            type="button"
            className="sniped-error-btn is-primary"
            data-testid="arena-error-reset"
            onClick={onReset}
          >
            <strong>重置刷新</strong>
            <span>RESET &amp; REFRESH</span>
          </button>
          <button
            type="button"
            className="sniped-error-btn"
            data-testid="arena-error-dismiss"
            onClick={onDismiss}
          >
            <strong>关闭</strong>
            <span>DISMISS</span>
          </button>
        </footer>
      </section>
    </div>
  );
}
