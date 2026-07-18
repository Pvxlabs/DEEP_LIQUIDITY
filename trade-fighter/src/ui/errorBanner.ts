/** 页面级报错横幅 · 原型 window.onerror（L390-399）。任何未捕获错误直接上屏。 */
export function installErrorBanner(): void {
  window.onerror = function (msg, _src, line): void {
    let bar = document.getElementById('errBar');
    if (!bar) {
      bar = document.createElement('div');
      bar.id = 'errBar';
      bar.style.cssText =
        'position:fixed;top:0;left:0;right:0;z-index:99;background:#B01F3E;color:#fff;font:12px/1.5 monospace;padding:6px 12px;white-space:pre-wrap';
      document.body.appendChild(bar);
    }
    bar.textContent = '⚠ 页面错误: ' + msg + ' (line ' + line + ')';
  };
}
