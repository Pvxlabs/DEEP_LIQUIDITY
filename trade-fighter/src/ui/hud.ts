/** HUD / 血条 / 仓位 / 信号 / 战绩刷新 · 原型 refresh（L1278）。 */
import { account } from '../state/account.ts';
import { market } from '../state/market.ts';
import { stat } from '../state/stats.ts';
import { live } from '../state/live.ts';
import { ROUND_HP, HP_SCALE, SIZES, PREDICT_THRESH, SMOOTH_WIN } from '../config.ts';
import { $, css } from '../util/dom.ts';
import { fmt } from '../util/format.ts';
import { profit, equity, upnl, liqPrice } from '../engine/account.ts';
import { refreshSpecials } from './skillbar.ts';

let lastPrice = market.price;

export function refresh(): void {
  const pe = $('priceEl');
  pe.textContent = fmt(market.price, 1);
  pe.className = 'price num ' + (market.price >= lastPrice ? 'up' : 'down');
  lastPrice = market.price;
  // 血条：净利润 P 对称结算。你的 HP=(ROUND_HP+P)*HP_SCALE（可超限过载，基线 100 HP），
  // 庄家 HP=(ROUND_HP-max(0,P))*HP_SCALE。（更正原型 L1281 过期注释「你的HP=400+P」）
  const P = profit();
  const myHP = (ROUND_HP + P) * HP_SCALE;
  const bossHP = (ROUND_HP - Math.max(0, P)) * HP_SCALE;
  const myPct = Math.max(0, Math.min(100, (myHP / (ROUND_HP * HP_SCALE)) * 100));
  const bossPct = Math.max(0, Math.min(100, (bossHP / (ROUND_HP * HP_SCALE)) * 100));
  const f1 = $('p1Fill');
  f1.style.width = myPct + '%';
  $('p2Fill').style.width = bossPct + '%';
  f1.classList.toggle('over', P > 0);
  $('p1Lag').style.width = myPct + '%';
  $('p2Lag').style.width = bossPct + '%';
  $('p1Val').textContent = fmt(Math.max(0, myHP), 0) + ' HP';
  $('p2Val').textContent = fmt(Math.max(0, bossHP), 0) + ' HP';
  $('eqEl').textContent = fmt(equity(), 0) + ' U';
  // 技能/攻击力
  const szTxt = SIZES[account.sizeIdx] + ' U×' + account.lev + '倍';
  $('szA').textContent = szTxt;
  $('szB').textContent = szTxt;
  $('levEl').textContent = account.lev + '×';
  $('levBar').style.width = account.lev + '%';
  $('lv2').textContent = String(account.lev);
  $('lv3').textContent = String(account.lev);
  $('flames').textContent =
    '🔥'.repeat(Math.max(1, Math.ceil(account.lev / 20))) +
    (account.lev >= 80 ? '☠' : '');
  // 仓位
  const posEl = $('posEl');
  if (account.pos) {
    posEl.textContent =
      (account.pos > 0 ? '多 ' : '空 ') + fmt(Math.abs(account.pos), 2) + ' BTC';
    posEl.style.color = account.pos > 0 ? css('--long') : css('--short');
    $('entryEl').textContent = fmt(account.entry, 1);
    const u = upnl(),
      ue = $('upnlEl');
    ue.textContent = (u >= 0 ? '+' : '') + fmt(u) + ' U';
    ue.className = 'num ' + (u >= 0 ? 'pnl-pos' : 'pnl-neg');
    $('liqEl').textContent = fmt(liqPrice(), 1);
  } else {
    posEl.textContent = '无';
    posEl.style.color = '';
    $('entryEl').textContent = $('upnlEl').textContent = $('liqEl').textContent =
      '--';
  }
  // 信号
  const hist = market.flowHist;
  const sm =
    hist.slice(-SMOOTH_WIN).reduce((a, b) => a + b, 0) /
    Math.max(1, Math.min(SMOOTH_WIN, hist.length));
  const pr = $('predictEl');
  if (market.t < market.jamUntil) {
    pr.textContent = '信号失真 🌀';
    pr.className = 'predict num jam';
  } else if (sm > PREDICT_THRESH) {
    pr.textContent = '看涨 ▲';
    pr.className = 'predict num up';
  } else if (sm < -PREDICT_THRESH) {
    pr.textContent = '看跌 ▼';
    pr.className = 'predict num down';
  } else {
    pr.textContent = '震荡 —';
    pr.className = 'predict num';
  }
  const f = hist.length ? hist[hist.length - 1] : 0;
  $('flowVal').textContent =
    '净流入 ' + (f >= 0 ? '+' : '') + (f * 100).toFixed(0) + '%';
  const _sym = $('symEl');
  if (live.ready) {
    _sym.textContent = 'BTC-USDT · 🔴 LIVE · ' + live.src;
    _sym.style.color = '#3EE6A8';
  } else if (live.on) {
    _sym.textContent = 'BTC-USDT · 📡 连接中…';
    _sym.style.color = '#FFD437';
  } else {
    _sym.textContent = 'BTC-USDT 永续 · 模拟盘（点击接入实盘）';
    _sym.style.color = '';
  }
  refreshSpecials();
  $('stShots').textContent = String(stat.shots);
  const _tot = stat.wins + stat.losses;
  $('stWin').textContent = _tot
    ? Math.round((stat.wins / _tot) * 100) + '% (' + stat.wins + '/' + _tot + ')'
    : '--';
  $('stCombo').textContent = '×' + stat.maxCombo;
  $('stBest').textContent = stat.bestHit > 0 ? '+' + fmt(stat.bestHit, 0) + ' U' : '--';
  $('stFee').textContent = fmt(stat.fees, 1) + ' U';
}
