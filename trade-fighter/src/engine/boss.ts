/**
 * 庄家 AI（Boss 技能）+ 信号提示 · 原型 L724-752。
 * 三招：插针（操纵价格）、震荡陷阱（信号加噪）、资金费率吸血（持仓抽血）。
 * 实盘无法伪造真实价格，插针招只在模拟盘可用。
 */
import { account } from '../state/account.ts';
import { market } from '../state/market.ts';
import { game } from '../state/game.ts';
import { live } from '../state/live.ts';
import { BOSS, SIM, SIGNAL_THRESH } from '../config.ts';
import { rng } from '../util/rng.ts';
import { bossWarn, dmgPop } from '../ui/announcer.ts';
import { buzz } from '../input/gamepad.ts';
import { hitStop, bigHit } from '../fx/core.ts';
import { fxWhale, fxBolt, fxFlash } from '../fx/dom.ts';

export function bossAI(): void {
  if (market.t < game.nextBossMove) return;
  game.nextBossMove = market.t + BOSS.MOVE_BASE + rng() * BOSS.MOVE_RAND; // 15~40 秒一招
  const roll = rng();
  const canFake = !(live.on && live.ready); // 实盘无法操纵真实价格
  if (roll < BOSS.SPIKE_ROLL && canFake) {
    // 插针
    bossWarn('⚡ 庄家蓄力 —「插针」!');
    buzz(0.5, 0.2, 200);
    fxWhale();
    setTimeout(() => {
      market.impulse =
        (rng() < 0.5 ? -1 : 1) * (SIM.SPIKE_MAG_BASE + rng() * SIM.SPIKE_MAG_RAND);
      market.impulseTicks = SIM.IMPULSE_TICKS;
      fxBolt();
      fxFlash('rgba(255,255,255,.7)');
      setTimeout(() => fxFlash('rgba(255,80,100,.45)'), 130);
      bigHit();
      hitStop(200);
    }, BOSS.SPIKE_DELAY_MS);
  } else if (roll < BOSS.JAM_ROLL) {
    // 震荡陷阱
    bossWarn('🌀 庄家发动 —「震荡陷阱」信号失真 10 秒');
    fxWhale(true);
    fxFlash('rgba(79,182,255,.25)');
    market.jamUntil = market.t + BOSS.JAM_DURATION;
  } else if (account.pos) {
    // 资金费率吸血
    const drain = Math.abs(account.pos) * market.price * BOSS.FUNDING_RATE;
    account.bal -= drain;
    dmgPop(-drain, 'me');
    fxFlash(
      'radial-gradient(circle at 50% 45%,transparent 38%,rgba(255,60,80,.5))',
    );
    bossWarn('🩸 庄家发动 —「资金费率吸血」');
  }
}

/** 方向信号跳变时的轻震动提示 · 原型 checkSignal（L748）。 */
export function checkSignal(f: number): void {
  const s = f > SIGNAL_THRESH ? 1 : f < -SIGNAL_THRESH ? -1 : 0;
  if (game.hintOn && s && s !== game.lastSig && market.t >= market.jamUntil)
    buzz(0.15, 0.1, 40);
  game.lastSig = s;
}
