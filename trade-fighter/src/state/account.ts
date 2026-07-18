/** 账户/持仓状态域 · 原型 L512（bal/realized/pos/entry/lev/sizeIdx/levAcc）。 */
import { START_HP, LEV_DEFAULT, SIZE_IDX_DEFAULT } from '../config.ts';

export interface AccountState {
  bal: number; // 已实现权益（不含浮盈）
  realized: number; // 累计已实现盈亏
  pos: number; // 持仓（BTC，正多负空）
  entry: number; // 开仓均价
  lev: number; // 杠杆
  sizeIdx: number; // 当前保证金档位下标
  levAcc: number; // 扳机模拟累加器（RT/LT 微调杠杆）
}

export const account: AccountState = {
  bal: START_HP,
  realized: 0,
  pos: 0,
  entry: 0,
  lev: LEV_DEFAULT,
  sizeIdx: SIZE_IDX_DEFAULT,
  levAcc: 0,
};
