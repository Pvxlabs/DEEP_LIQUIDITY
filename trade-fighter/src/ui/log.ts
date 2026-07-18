/** 战报 · 原型 addLog（L517）。最多保留 30 条，最新在顶。 */
export type LogClass = 'g' | 'r' | 'y' | 'b' | '';

export function addLog(txt: string, cls?: LogClass): void {
  const ul = document.getElementById('logList');
  if (!ul) return;
  const li = document.createElement('li');
  if (cls) li.className = cls;
  const tm = document.createElement('span');
  tm.className = 'tm';
  tm.textContent = new Date().toTimeString().slice(0, 8);
  li.appendChild(tm);
  li.appendChild(document.createTextNode(txt));
  ul.prepend(li);
  while (ul.childElementCount > 30) ul.lastElementChild?.remove();
}
