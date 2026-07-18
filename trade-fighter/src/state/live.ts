/** 实盘状态域 · 原型 L411（live）+ L471（retWin/spikeCd）。 */

export interface LiveState {
  on: boolean; // 是否处于实盘模式
  ready: boolean; // 是否已收到首帧、进入 LIVE
  ws: WebSocket | null;
  src: string; // 当前源名
  lastPrice: number;
  tickNet: number; // 本 tick 主动买卖净额累加
  volWin: number[]; // 滚动均量窗口
  lastMsg: number; // 最近一条消息时间戳（Date.now）
  srcIdx: number; // 当前源下标
}

export const live: LiveState = {
  on: false,
  ready: false,
  ws: null,
  src: '',
  lastPrice: 0,
  tickNet: 0,
  volWin: [],
  lastMsg: 0,
  srcIdx: 0,
};

/** 真实插针检测滑窗状态 · 原型 L471。 */
export interface SpikeState {
  retWin: number[];
  spikeCd: number;
}

export const spike: SpikeState = {
  retWin: [],
  spikeCd: 0,
};
