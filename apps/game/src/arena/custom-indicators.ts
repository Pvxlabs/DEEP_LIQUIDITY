export type CustomIndicatorKind = 'EMA' | 'SMA' | 'BBANDS' | 'DONCHIAN' | 'FORMULA';

export interface CustomIndicatorSpec {
  readonly id: string;
  readonly kind: CustomIndicatorKind;
  readonly period: number;
  readonly mult?: number;
  readonly formula?: string;
  readonly name?: string;
  readonly color: string;
  readonly enabled: boolean;
}

export interface IndicatorCandle {
  readonly open: number;
  readonly high: number;
  readonly low: number;
  readonly close: number;
  readonly volume?: number;
  readonly flow?: number;
}

export interface EvaluatedCustomIndicator {
  readonly spec: CustomIndicatorSpec;
  readonly label: string;
  readonly mid: readonly (number | null)[];
  readonly upper?: readonly (number | null)[];
  readonly lower?: readonly (number | null)[];
  readonly latestMid: number | null;
  readonly isPriceScale: boolean;
  readonly error?: string;
}

export interface FormulaPreset {
  readonly name: string;
  readonly formula: string;
}

export const FORMULA_PRESETS: readonly FormulaPreset[] = [
  { name: 'Mid 9/21', formula: '(ema(close, 9) + ema(close, 21)) / 2' },
  { name: 'Keltner Hi', formula: 'ema(hlc3, 14) + 1.5 * stdev(close, 20)' },
  { name: 'Spread bp', formula: '(ema(close, 9) - ema(close, 21)) / close * 10000' },
  { name: 'RSI 14', formula: 'rsi(close, 14)' },
];

export const CUSTOM_INDICATORS_STORAGE_KEY = 'sniped.custom_indicators.v1';

export const CUSTOM_INDICATOR_COLORS = [
  '#38bdf8',
  '#f472b6',
  '#a78bfa',
  '#f5b942',
  '#2dd4bf',
  '#fb7185',
] as const;

export const DEFAULT_CUSTOM_INDICATORS: readonly CustomIndicatorSpec[] = [
  { id: 'preset-ema-9', kind: 'EMA', period: 9, color: '#38bdf8', enabled: false },
  { id: 'preset-ema-21', kind: 'EMA', period: 21, color: '#f472b6', enabled: false },
  { id: 'preset-bb-20', kind: 'BBANDS', period: 20, mult: 2.0, color: '#a78bfa', enabled: false },
];

export function formatCustomIndicatorLabel(spec: CustomIndicatorSpec): string {
  if (spec.kind === 'FORMULA') {
    const customName = spec.name?.trim();
    if (customName) return customName;
    const raw = (spec.formula ?? '').trim();
    return raw.length > 22 ? `${raw.slice(0, 21)}…` : raw || 'FORMULA';
  }
  if (spec.kind === 'BBANDS') {
    const m = spec.mult ?? 2.0;
    return `BB ${spec.period} (${m}σ)`;
  }
  if (spec.kind === 'DONCHIAN') {
    return `DON ${spec.period}`;
  }
  return `${spec.kind} ${spec.period}`;
}

export function loadCustomIndicators(): CustomIndicatorSpec[] {
  try {
    const raw = window.localStorage.getItem(CUSTOM_INDICATORS_STORAGE_KEY);
    if (!raw) return [...DEFAULT_CUSTOM_INDICATORS];
    const parsed = JSON.parse(raw) as unknown;
    if (!Array.isArray(parsed)) return [...DEFAULT_CUSTOM_INDICATORS];
    const valid: CustomIndicatorSpec[] = [];
    for (const item of parsed) {
      if (!item || typeof item !== 'object') continue;
      const obj = item as Partial<CustomIndicatorSpec>;
      const validKind =
        obj.kind === 'EMA' ||
        obj.kind === 'SMA' ||
        obj.kind === 'BBANDS' ||
        obj.kind === 'DONCHIAN' ||
        obj.kind === 'FORMULA';
      if (!validKind || typeof obj.id !== 'string' || typeof obj.color !== 'string') continue;

      if (obj.kind === 'FORMULA') {
        if (typeof obj.formula !== 'string' || obj.formula.trim().length === 0) continue;
        valid.push({
          id: obj.id,
          kind: 'FORMULA',
          period: 14,
          formula: obj.formula.trim().slice(0, 160),
          name: typeof obj.name === 'string' && obj.name.trim() ? obj.name.trim().slice(0, 24) : undefined,
          color: obj.color,
          enabled: Boolean(obj.enabled),
        });
        continue;
      }

      if (
        typeof obj.period === 'number' &&
        Number.isFinite(obj.period) &&
        obj.period >= 2 &&
        obj.period <= 200
      ) {
        valid.push({
          id: obj.id,
          kind: obj.kind,
          period: Math.round(obj.period),
          mult: typeof obj.mult === 'number' && Number.isFinite(obj.mult) ? obj.mult : undefined,
          color: obj.color,
          enabled: Boolean(obj.enabled),
        });
      }
    }
    return valid;
  } catch {
    return [...DEFAULT_CUSTOM_INDICATORS];
  }
}

export function saveCustomIndicators(items: readonly CustomIndicatorSpec[]): void {
  try {
    window.localStorage.setItem(CUSTOM_INDICATORS_STORAGE_KEY, JSON.stringify(items));
  } catch {
    // Ignore storage errors in restricted contexts.
  }
}

// ---------------------------------------------------------------------------
// Safe Zero-Eval Formula Expression Parser & Vectorized Evaluator
// ---------------------------------------------------------------------------

type Token =
  | { readonly type: 'num'; readonly value: number }
  | { readonly type: 'id'; readonly value: string }
  | { readonly type: 'op'; readonly value: '+' | '-' | '*' | '/' }
  | { readonly type: 'lparen' }
  | { readonly type: 'rparen' }
  | { readonly type: 'comma' };

type AstNode =
  | { readonly kind: 'num'; readonly value: number }
  | { readonly kind: 'var'; readonly name: string }
  | { readonly kind: 'unary'; readonly op: '+' | '-'; readonly expr: AstNode }
  | { readonly kind: 'binary'; readonly op: '+' | '-' | '*' | '/'; readonly left: AstNode; readonly right: AstNode }
  | { readonly kind: 'call'; readonly name: string; readonly args: readonly AstNode[] };

const ALLOWED_VARS = new Set([
  'close', 'c',
  'open', 'o',
  'high', 'h',
  'low', 'l',
  'volume', 'v',
  'flow',
  'hl2', 'hlc3', 'ohlc4',
  'vwap',
]);

const FUNC_ARITY: Record<string, readonly [number, number]> = {
  ema: [2, 2],
  sma: [2, 2],
  rsi: [2, 2],
  stdev: [2, 2],
  highest: [2, 2],
  lowest: [2, 2],
  shift: [2, 2],
  ref: [2, 2],
  abs: [1, 1],
  min: [2, 2],
  max: [2, 2],
  clamp: [3, 3],
};

function tokenize(input: string): Token[] {
  const tokens: Token[] = [];
  let i = 0;
  const n = input.length;
  while (i < n) {
    const ch = input[i];
    if (ch === ' ' || ch === '\t' || ch === '\n' || ch === '\r') {
      i++;
      continue;
    }
    if ((ch >= '0' && ch <= '9') || (ch === '.' && i + 1 < n && input[i + 1] >= '0' && input[i + 1] <= '9')) {
      let j = i;
      let dotSeen = false;
      while (j < n) {
        const c = input[j];
        if (c >= '0' && c <= '9') {
          j++;
        } else if (c === '.' && !dotSeen) {
          dotSeen = true;
          j++;
        } else {
          break;
        }
      }
      const num = Number.parseFloat(input.slice(i, j));
      if (!Number.isFinite(num)) throw new Error(`Invalid number near "${input.slice(i, j)}"`);
      tokens.push({ type: 'num', value: num });
      i = j;
      continue;
    }
    if ((ch >= 'a' && ch <= 'z') || (ch >= 'A' && ch <= 'Z') || ch === '_') {
      let j = i;
      while (j < n) {
        const c = input[j];
        if (
          (c >= 'a' && c <= 'z') ||
          (c >= 'A' && c <= 'Z') ||
          (c >= '0' && c <= '9') ||
          c === '_'
        ) {
          j++;
        } else {
          break;
        }
      }
      tokens.push({ type: 'id', value: input.slice(i, j).toLowerCase() });
      i = j;
      continue;
    }
    if (ch === '+' || ch === '-' || ch === '*' || ch === '/') {
      tokens.push({ type: 'op', value: ch });
      i++;
      continue;
    }
    if (ch === '(') {
      tokens.push({ type: 'lparen' });
      i++;
      continue;
    }
    if (ch === ')') {
      tokens.push({ type: 'rparen' });
      i++;
      continue;
    }
    if (ch === ',') {
      tokens.push({ type: 'comma' });
      i++;
      continue;
    }
    throw new Error(`Unexpected character "${ch}"`);
  }
  return tokens;
}

function parseFormulaAst(expr: string): AstNode {
  const trimmed = expr.trim();
  if (!trimmed) throw new Error('Formula cannot be empty');
  if (trimmed.length > 160) throw new Error('Formula exceeds 160 chars');
  const tokens = tokenize(trimmed);
  let pos = 0;

  const peek = () => tokens[pos];
  const consume = () => tokens[pos++];

  function parseAddSub(): AstNode {
    let left = parseMulDiv();
    while (pos < tokens.length) {
      const t = peek();
      if (t?.type === 'op' && (t.value === '+' || t.value === '-')) {
        consume();
        const right = parseMulDiv();
        left = { kind: 'binary', op: t.value, left, right };
      } else {
        break;
      }
    }
    return left;
  }

  function parseMulDiv(): AstNode {
    let left = parseUnary();
    while (pos < tokens.length) {
      const t = peek();
      if (t?.type === 'op' && (t.value === '*' || t.value === '/')) {
        consume();
        const right = parseUnary();
        left = { kind: 'binary', op: t.value, left, right };
      } else {
        break;
      }
    }
    return left;
  }

  function parseUnary(): AstNode {
    const t = peek();
    if (t?.type === 'op' && (t.value === '+' || t.value === '-')) {
      consume();
      return { kind: 'unary', op: t.value, expr: parseUnary() };
    }
    return parsePrimary();
  }

  function parsePrimary(): AstNode {
    const t = peek();
    if (!t) throw new Error('Unexpected end of formula');
    if (t.type === 'num') {
      consume();
      return { kind: 'num', value: t.value };
    }
    if (t.type === 'lparen') {
      consume();
      const inner = parseAddSub();
      if (peek()?.type !== 'rparen') throw new Error('Missing closing ")"');
      consume();
      return inner;
    }
    if (t.type === 'id') {
      consume();
      if (peek()?.type === 'lparen') {
        consume();
        const arity = FUNC_ARITY[t.value];
        if (!arity) throw new Error(`Unknown function "${t.value}"`);
        const args: AstNode[] = [];
        if (peek()?.type !== 'rparen') {
          while (true) {
            args.push(parseAddSub());
            if (peek()?.type === 'comma') {
              consume();
            } else {
              break;
            }
          }
        }
        if (peek()?.type !== 'rparen') throw new Error(`Missing ")" after ${t.value}(...)`);
        consume();
        if (args.length < arity[0] || args.length > arity[1]) {
          throw new Error(`${t.value}() expects ${arity[0]} args, got ${args.length}`);
        }
        return { kind: 'call', name: t.value, args };
      }
      if (!ALLOWED_VARS.has(t.value)) {
        throw new Error(`Unknown variable "${t.value}"`);
      }
      return { kind: 'var', name: t.value };
    }
    throw new Error('Invalid syntax');
  }

  const root = parseAddSub();
  if (pos < tokens.length) {
    throw new Error('Unexpected trailing token');
  }
  return root;
}

function seriesSma(src: readonly (number | null)[], period: number): (number | null)[] {
  const n = src.length;
  const p = Math.max(1, Math.min(200, Math.round(period)));
  const out: (number | null)[] = new Array(n).fill(null);
  let sum = 0;
  let valid = 0;
  for (let i = 0; i < n; i++) {
    const v = src[i];
    if (v !== null && Number.isFinite(v)) {
      sum += v;
      valid++;
    }
    if (i >= p) {
      const old = src[i - p];
      if (old !== null && Number.isFinite(old)) {
        sum -= old;
        valid--;
      }
    }
    if (i >= p - 1 && valid === p) {
      out[i] = sum / p;
    }
  }
  return out;
}

function seriesEma(src: readonly (number | null)[], period: number): (number | null)[] {
  const n = src.length;
  const p = Math.max(1, Math.min(200, Math.round(period)));
  const alpha = 2 / (p + 1);
  const out: (number | null)[] = new Array(n).fill(null);
  let cur: number | null = null;
  for (let i = 0; i < n; i++) {
    const v = src[i];
    if (v === null || !Number.isFinite(v)) continue;
    cur = cur === null ? v : alpha * v + (1 - alpha) * cur;
    out[i] = cur;
  }
  return out;
}

function seriesStdev(src: readonly (number | null)[], period: number): (number | null)[] {
  const n = src.length;
  const p = Math.max(2, Math.min(200, Math.round(period)));
  const out: (number | null)[] = new Array(n).fill(null);
  for (let i = p - 1; i < n; i++) {
    let sum = 0;
    let ok = true;
    for (let j = i - p + 1; j <= i; j++) {
      const v = src[j];
      if (v === null || !Number.isFinite(v)) {
        ok = false;
        break;
      }
      sum += v;
    }
    if (!ok) continue;
    const mean = sum / p;
    let varSum = 0;
    for (let j = i - p + 1; j <= i; j++) {
      const d = (src[j] as number) - mean;
      varSum += d * d;
    }
    out[i] = Math.sqrt(varSum / p);
  }
  return out;
}

function seriesRsi(src: readonly (number | null)[], period: number): (number | null)[] {
  const n = src.length;
  const p = Math.max(2, Math.min(200, Math.round(period)));
  const out: (number | null)[] = new Array(n).fill(null);
  for (let i = p; i < n; i++) {
    let gains = 0;
    let losses = 0;
    let ok = true;
    for (let j = i - p + 1; j <= i; j++) {
      const cur = src[j];
      const prev = src[j - 1];
      if (cur === null || prev === null || !Number.isFinite(cur) || !Number.isFinite(prev)) {
        ok = false;
        break;
      }
      const diff = cur - prev;
      if (diff >= 0) gains += diff;
      else losses -= diff;
    }
    if (!ok) continue;
    if (losses <= 1e-12) {
      out[i] = 100;
    } else {
      const rs = gains / losses;
      out[i] = 100 - 100 / (1 + rs);
    }
  }
  return out;
}

function seriesExtrema(
  src: readonly (number | null)[],
  period: number,
  mode: 'high' | 'low',
): (number | null)[] {
  const n = src.length;
  const p = Math.max(1, Math.min(200, Math.round(period)));
  const out: (number | null)[] = new Array(n).fill(null);
  for (let i = p - 1; i < n; i++) {
    let best = mode === 'high' ? -Infinity : Infinity;
    let ok = true;
    for (let j = i - p + 1; j <= i; j++) {
      const v = src[j];
      if (v === null || !Number.isFinite(v)) {
        ok = false;
        break;
      }
      if (mode === 'high' ? v > best : v < best) best = v;
    }
    if (ok && Number.isFinite(best)) out[i] = best;
  }
  return out;
}

function seriesShift(src: readonly (number | null)[], offset: number): (number | null)[] {
  const n = src.length;
  const k = Math.max(0, Math.min(200, Math.round(offset)));
  const out: (number | null)[] = new Array(n).fill(null);
  for (let i = k; i < n; i++) {
    out[i] = src[i - k];
  }
  return out;
}

function computeRollingVwap(candles: readonly IndicatorCandle[], window = 60): number[] {
  const n = candles.length;
  const out = new Array<number>(n);
  for (let i = 0; i < n; i++) {
    const from = Math.max(0, i - window + 1);
    let pv = 0;
    let vv = 0;
    for (let j = from; j <= i; j++) {
      const b = candles[j];
      const tp = (b.high + b.low + b.close) / 3;
      const vol = Math.max(b.volume ?? 1, 1e-6);
      pv += tp * vol;
      vv += vol;
    }
    out[i] = vv > 0 ? pv / vv : candles[i].close;
  }
  return out;
}

export function validateFormula(expr: string): { readonly ok: true } | { readonly ok: false; readonly error: string } {
  try {
    parseFormulaAst(expr);
    return { ok: true };
  } catch (err) {
    return { ok: false, error: err instanceof Error ? err.message : 'Invalid formula' };
  }
}

export function evaluateFormula(
  expr: string,
  candles: readonly IndicatorCandle[],
): { readonly ok: true; readonly series: (number | null)[] } | { readonly ok: false; readonly error: string } {
  let ast: AstNode;
  try {
    ast = parseFormulaAst(expr);
  } catch (err) {
    return { ok: false, error: err instanceof Error ? err.message : 'Invalid formula' };
  }

  const n = candles.length;
  if (n === 0) return { ok: true, series: [] };

  let vwapCache: number[] | null = null;

  const evalConst = (node: AstNode): number => {
    const s = evalNode(node);
    for (let i = s.length - 1; i >= 0; i--) {
      if (s[i] !== null && Number.isFinite(s[i] as number)) return s[i] as number;
    }
    return 14;
  };

  const evalNode = (node: AstNode): (number | null)[] => {
    switch (node.kind) {
      case 'num':
        return new Array<number>(n).fill(node.value);
      case 'var': {
        switch (node.name) {
          case 'close':
          case 'c':
            return candles.map((b) => b.close);
          case 'open':
          case 'o':
            return candles.map((b) => b.open);
          case 'high':
          case 'h':
            return candles.map((b) => b.high);
          case 'low':
          case 'l':
            return candles.map((b) => b.low);
          case 'volume':
          case 'v':
            return candles.map((b) => b.volume ?? 0);
          case 'flow':
            return candles.map((b) => b.flow ?? 0);
          case 'hl2':
            return candles.map((b) => (b.high + b.low) / 2);
          case 'hlc3':
            return candles.map((b) => (b.high + b.low + b.close) / 3);
          case 'ohlc4':
            return candles.map((b) => (b.open + b.high + b.low + b.close) / 4);
          case 'vwap':
            if (!vwapCache) vwapCache = computeRollingVwap(candles, 60);
            return vwapCache;
          default:
            return new Array<null>(n).fill(null);
        }
      }
      case 'unary': {
        const inner = evalNode(node.expr);
        if (node.op === '+') return inner;
        return inner.map((v) => (v === null ? null : -v));
      }
      case 'binary': {
        const L = evalNode(node.left);
        const R = evalNode(node.right);
        const out: (number | null)[] = new Array(n).fill(null);
        for (let i = 0; i < n; i++) {
          const a = L[i];
          const b = R[i];
          if (a === null || b === null) continue;
          let res: number;
          if (node.op === '+') res = a + b;
          else if (node.op === '-') res = a - b;
          else if (node.op === '*') res = a * b;
          else {
            if (Math.abs(b) <= 1e-12) continue;
            res = a / b;
          }
          if (Number.isFinite(res)) out[i] = res;
        }
        return out;
      }
      case 'call': {
        const { name, args } = node;
        if (name === 'ema') return seriesEma(evalNode(args[0]), evalConst(args[1]));
        if (name === 'sma') return seriesSma(evalNode(args[0]), evalConst(args[1]));
        if (name === 'rsi') return seriesRsi(evalNode(args[0]), evalConst(args[1]));
        if (name === 'stdev') return seriesStdev(evalNode(args[0]), evalConst(args[1]));
        if (name === 'highest') return seriesExtrema(evalNode(args[0]), evalConst(args[1]), 'high');
        if (name === 'lowest') return seriesExtrema(evalNode(args[0]), evalConst(args[1]), 'low');
        if (name === 'shift' || name === 'ref') return seriesShift(evalNode(args[0]), evalConst(args[1]));
        if (name === 'abs') return evalNode(args[0]).map((v) => (v === null ? null : Math.abs(v)));
        if (name === 'min' || name === 'max') {
          const A = evalNode(args[0]);
          const B = evalNode(args[1]);
          return A.map((a, i) => {
            const b = B[i];
            if (a === null || b === null) return null;
            return name === 'min' ? Math.min(a, b) : Math.max(a, b);
          });
        }
        if (name === 'clamp') {
          const X = evalNode(args[0]);
          const LO = evalNode(args[1]);
          const HI = evalNode(args[2]);
          return X.map((x, i) => {
            const lo = LO[i];
            const hi = HI[i];
            if (x === null || lo === null || hi === null) return null;
            return Math.max(lo, Math.min(hi, x));
          });
        }
        return new Array<null>(n).fill(null);
      }
    }
  };

  return { ok: true, series: evalNode(ast) };
}

export function evaluateCustomIndicator(
  spec: CustomIndicatorSpec,
  allCandles: readonly IndicatorCandle[],
  visibleStart: number,
): EvaluatedCustomIndicator {
  const n = allCandles.length;
  const p = Math.max(2, Math.min(200, Math.round(spec.period)));
  let fullMid: (number | null)[] = new Array(n).fill(null);
  let fullUpper: (number | null)[] | undefined;
  let fullLower: (number | null)[] | undefined;
  let error: string | undefined;

  if (spec.kind === 'FORMULA') {
    const res = evaluateFormula(spec.formula ?? '', allCandles);
    if (res.ok) {
      fullMid = res.series;
    } else {
      error = res.error;
    }
  } else if (spec.kind === 'EMA') {
    fullMid = seriesEma(
      allCandles.map((c) => c.close),
      p,
    );
  } else if (spec.kind === 'SMA') {
    fullMid = seriesSma(
      allCandles.map((c) => c.close),
      p,
    );
  } else if (spec.kind === 'BBANDS') {
    const mult = spec.mult ?? 2.0;
    fullMid = seriesSma(
      allCandles.map((c) => c.close),
      p,
    );
    const sd = seriesStdev(
      allCandles.map((c) => c.close),
      p,
    );
    fullUpper = fullMid.map((m, i) => (m !== null && sd[i] !== null ? m + mult * (sd[i] as number) : null));
    fullLower = fullMid.map((m, i) => (m !== null && sd[i] !== null ? m - mult * (sd[i] as number) : null));
  } else if (spec.kind === 'DONCHIAN') {
    fullUpper = seriesExtrema(
      allCandles.map((c) => c.high),
      p,
      'high',
    );
    fullLower = seriesExtrema(
      allCandles.map((c) => c.low),
      p,
      'low',
    );
    fullMid = fullUpper.map((hi, i) => {
      const lo = fullLower?.[i] ?? null;
      return hi !== null && lo !== null ? 0.5 * (hi + lo) : null;
    });
  }

  const mid = fullMid.slice(visibleStart);
  const upper = fullUpper ? fullUpper.slice(visibleStart) : undefined;
  const lower = fullLower ? fullLower.slice(visibleStart) : undefined;
  let latestMid: number | null = null;
  for (let i = mid.length - 1; i >= 0; i--) {
    if (mid[i] !== null) {
      latestMid = mid[i];
      break;
    }
  }

  const refPrice = n > 0 ? allCandles[n - 1].close : 0;
  const isPriceScale =
    spec.kind !== 'FORMULA'
      ? true
      : latestMid !== null && refPrice > 0
        ? latestMid >= refPrice * 0.5 && latestMid <= refPrice * 1.5
        : true;

  return {
    spec,
    label: formatCustomIndicatorLabel(spec),
    mid,
    upper,
    lower,
    latestMid,
    isPriceScale,
    error,
  };
}
