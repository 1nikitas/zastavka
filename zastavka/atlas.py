"""Полный каталог стилей (интерфейс открытого проекта cpp-3d-styles) с панелью «Заставки» поверх.

Каталог берётся из официального релиза проекта и не изменяется на диске: при выдаче страницы
в неё добавляются стили и скрипт панели. Панель следит, какой стиль открыт в каталоге,
показывает его в цветах бренда с заголовком из брифа, собирает пакет и открывает результат.
"""
from __future__ import annotations

import os
from pathlib import Path

from . import engine

ATLAS = Path(os.environ.get('ZASTAVKA_ATLAS', engine.ROOT / 'atlas'))


def release_root() -> Path | None:
    """Папка распакованного релиза с index.html или None, если каталог не установлен."""
    if not ATLAS.is_dir():
        return None
    if (ATLAS / 'index.html').is_file():
        return ATLAS.resolve()
    for child in sorted(ATLAS.iterdir()):
        if child.is_dir() and (child / 'index.html').is_file():
            return child.resolve()
    return None


def page(root: Path) -> bytes:
    """Страница каталога с подключённой панелью «Заставки»."""
    html = (root / 'index.html').read_text(encoding='utf-8')
    tail = '<link rel="stylesheet" href="/bridge.css"><script src="/bridge.js" defer></script>'
    cut = html.rfind('</body>')
    html = html[:cut] + tail + html[cut:] if cut >= 0 else html + tail
    return html.encode('utf-8')


BRIDGE_CSS = r"""
/* Панель открыта: каталог живёт в оставшейся части окна. Трансформация делает body опорой для его
   закреплённых элементов, поэтому глобус, вкладки, поиск и нижняя панель встают по центру свободного места. */
@media (min-width:1100px){
html.zs-shift body.mapping{width:calc(100vw - 432px);transform:translateZ(0)}
html.zs-shift #zs-panel{top:16px}
/* Экран открытого стиля в каталоге рассчитан в долях окна и сам не сужается: уменьшаем его целиком
   до свободной ширины, а освободившиеся полосы сверху и снизу закрываем тем же фоном. */
html.zs-shift body.mapping #player:not(:fullscreen){right:auto;width:100vw;transform:scale(var(--zs-k,1));transform-origin:0 50%}
html.zs-shift body.mapping.playing::before{content:"";position:fixed;inset:0;z-index:9;background:#0b0c0b}
}
#zs{position:fixed;inset:0;pointer-events:none;z-index:90;color:#f6f4ef;
font-family:-apple-system,BlinkMacSystemFont,"Helvetica Neue",Arial,sans-serif;font-size:14px;line-height:1.45}
#zs *{box-sizing:border-box}
#zs>*{pointer-events:auto}
#zs [hidden]{display:none!important}
/* Название продукта в шапке каталога и подпись об источнике каталога под ним. */
#zs-source{position:absolute;left:30px;top:76px;font-size:11px;letter-spacing:.02em;color:#8b8c85;text-decoration:none}
#zs-source:hover{color:#f6f4ef;text-decoration:underline}
#zs.zs-detail #zs-source{display:none}
#zs-fab{position:absolute;right:24px;bottom:96px;display:flex;align-items:center;gap:10px;padding:14px 20px;
border:0;border-radius:999px;background:#f0ce8d;color:#191915;font-family:inherit;font-size:15px;font-weight:650;
line-height:1;cursor:pointer;box-shadow:0 10px 30px rgba(0,0,0,.5)}
#zs-fab:hover{background:#f6dba6}
#zs-fab small{font-size:12px;font-weight:500;opacity:.75}
/* На экране открытого стиля правый нижний угол занят кнопками каталога: уходим наверх по центру. */
#zs.zs-detail #zs-fab{right:auto;bottom:auto;left:50%;top:14px;translate:-50% 0}
#zs.zs-open #zs-fab{display:none}
#zs.zs-detail.zs-has-inline #zs-fab{display:none}
#zs-inline{display:inline-flex;align-items:center;justify-content:center;height:42px;margin:0 8px 0 0;padding:0 18px;
border:1.5px solid #f0ce8d;border-radius:28px;background:transparent;color:#f0ce8d;font-family:inherit;font-size:14px;
font-weight:600;line-height:1;white-space:nowrap;cursor:pointer}
#zs-inline:hover{background:rgba(240,206,141,.14)}
#zs-inline:focus-visible{outline:2px solid #f0ce8d;outline-offset:2px}
#zs-drop{position:absolute;inset:0;display:grid;place-items:center;padding:40px;text-align:center;pointer-events:none!important;
background:rgba(11,12,11,.82);border:3px dashed #f0ce8d;border-radius:18px;margin:10px;color:#f6f4ef;font-size:24px;font-weight:600;line-height:1.35}
#zs-fab.zs-pulse{animation:zs-pulse .7s ease-out}
@keyframes zs-pulse{0%{scale:1}35%{scale:1.07}100%{scale:1}}
.zs-plus{display:grid;place-items:center;width:20px;height:20px;border-radius:50%;background:#191915;color:#f0ce8d;
font-size:16px;line-height:1}
#zs-panel{position:absolute;right:16px;top:84px;bottom:16px;width:min(400px,calc(100vw - 32px));overflow-y:auto;
padding:16px;border-radius:22px;background:rgba(21,22,20,.92);border:1px solid rgba(255,255,255,.13);
-webkit-backdrop-filter:blur(20px);backdrop-filter:blur(20px);box-shadow:0 18px 60px rgba(0,0,0,.6);
overscroll-behavior:contain}
#zs:not(.zs-open) #zs-panel{display:none}
.zs-head{display:flex;align-items:center;gap:8px;margin-bottom:12px}
.zs-head b{font-size:18px;flex:1}
.zs-x{border:1px solid rgba(255,255,255,.16);background:transparent;color:#f6f4ef;width:32px;height:32px;
border-radius:50%;font-size:18px;line-height:1;cursor:pointer;padding:0;flex:none}
.zs-x:hover{border-color:rgba(255,255,255,.4)}
.zs-step{display:flex;align-items:center;gap:8px;margin:14px 0 6px;color:#b2b3ab;font-size:12px;
letter-spacing:.04em;text-transform:uppercase}
.zs-step:first-of-type{margin-top:0}
.zs-step i{display:grid;place-items:center;width:18px;height:18px;border-radius:50%;border:1px solid #6d6e67;
font-style:normal;font-size:11px;color:#f6f4ef}
.zs-style{display:flex;align-items:center;gap:10px;margin-bottom:8px}
.zs-style img{width:92px;aspect-ratio:16/9;object-fit:cover;border-radius:8px;border:1px solid rgba(255,255,255,.14)}
.zs-style b{display:block}.zs-style span{color:#b2b3ab;font-size:13px}
.zs-tabs{display:flex;gap:6px;margin-bottom:8px}
.zs-tabs button,.zs-q label{flex:1;border:1px solid rgba(255,255,255,.16);background:transparent;color:#f6f4ef;
border-radius:999px;padding:6px 8px;font-family:inherit;font-size:13px;cursor:pointer;text-align:center}
.zs-tabs button[aria-pressed=true]{background:#f6f4ef;color:#191915;border-color:#f6f4ef}
.zs-shot{display:flex;justify-content:center;border-radius:12px;background:#0c0d0b;padding:8px;min-height:120px}
.zs-shot img{display:block;max-width:100%;max-height:280px;aspect-ratio:var(--ar,1.778);border-radius:8px;
background:#22231f;transition:opacity .2s}
.zs-shot.busy img{opacity:.4}
#zs label{display:block;color:#b2b3ab;font-size:12px;margin:8px 0 4px}
#zs input[type=text]{width:100%;padding:9px 11px;border-radius:10px;border:1px solid rgba(255,255,255,.16);
background:rgba(255,255,255,.05);color:#f6f4ef;font-family:inherit;font-size:14px}
#zs input:focus-visible,#zs button:focus-visible,#zs a:focus-visible{outline:2px solid #f0ce8d;outline-offset:2px}
.zs-colours{display:flex;align-items:center;gap:8px;flex-wrap:wrap}
.zs-colours input[type=color]{width:44px;height:36px;padding:0;border:1px solid rgba(255,255,255,.2);
border-radius:10px;background:transparent;cursor:pointer}
.zs-colours code{font-family:ui-monospace,Menlo,monospace;font-size:12px;color:#b2b3ab}
.zs-colours button{border:1px solid rgba(255,255,255,.16);background:transparent;color:#f6f4ef;border-radius:999px;
min-width:30px;height:30px;padding:0 9px;font-family:inherit;font-size:13px;cursor:pointer}
.zs-sw{display:flex;align-items:center;gap:5px}
.zs-logo{display:flex;align-items:center;gap:8px;flex-wrap:wrap}
.zs-logo img{height:38px;max-width:120px;object-fit:contain;border-radius:8px;padding:4px;
background:repeating-conic-gradient(#3b3c37 0 25%,#2a2b27 0 50%) 0 0/12px 12px}
.zs-logo span{flex:1;min-width:80px;color:#b2b3ab;font-size:12px;overflow:hidden;text-overflow:ellipsis}
.zs-logo button{border:1px solid rgba(255,255,255,.16);background:transparent;color:#f6f4ef;border-radius:999px;
height:32px;padding:0 12px;font-family:inherit;font-size:13px;cursor:pointer}
.zs-logo button:hover,.zs-colours button:hover{border-color:rgba(255,255,255,.4)}
#zs-msg a{color:inherit;font-weight:600}
.zs-row{display:flex;gap:6px;margin-bottom:6px}
.zs-row select{flex:1;min-width:0;padding:8px 10px;border-radius:10px;border:1px solid rgba(255,255,255,.16);
background:#1d1e1b;color:#f6f4ef;font-family:inherit;font-size:13px}
.zs-row input[type=text]{flex:1;min-width:0}
.zs-row button{border:1px solid rgba(255,255,255,.16);background:transparent;color:#f6f4ef;border-radius:999px;
padding:0 12px;font-family:inherit;font-size:13px;cursor:pointer;white-space:nowrap}
.zs-row button:hover{border-color:rgba(255,255,255,.4)}
.zs-norms{margin-top:12px;border:1px solid rgba(255,255,255,.13);border-radius:12px;padding:9px 12px}
.zs-norms summary{cursor:pointer;font-size:13px}
.zs-grid{display:grid;grid-template-columns:1fr 1fr;gap:8px 10px;margin-top:8px}
#zs .zs-grid label{margin:0}
#zs input[type=number]{width:100%;margin-top:4px;padding:8px 10px;border-radius:10px;border:1px solid rgba(255,255,255,.16);
background:rgba(255,255,255,.05);color:#f6f4ef;font-family:inherit;font-size:14px}
.zs-hint{margin:8px 0 2px;font-size:12px;color:#8b8c85}
.zs-credit button{border:0;background:none;padding:0;color:#b2b3ab;font:inherit;text-decoration:underline;cursor:pointer}
.zs-q{display:flex;gap:6px}
#zs .zs-q label{margin:0;color:#f6f4ef;font-size:13px;display:flex;align-items:center;justify-content:center;gap:6px}
.zs-q input{accent-color:#f0ce8d;margin:0}
#zs-go{width:100%;margin-top:12px;padding:13px;border:0;border-radius:12px;background:#f0ce8d;color:#191915;
font-family:inherit;font-size:15px;font-weight:650;cursor:pointer}
#zs-go:hover{background:#f6dba6}#zs-go[disabled]{opacity:.6;cursor:progress}
#zs-msg{min-height:1.4em;margin:10px 0 0;font-size:13px;color:#b2b3ab}
#zs-msg.ok{color:#8fd9a8}#zs-msg.bad{color:#ff9a8e}
#zs-msg button,.zs-recent button{border:0;background:none;padding:0;color:inherit;font:inherit;font-weight:600;
text-decoration:underline;cursor:pointer}
.zs-recent{display:flex;flex-direction:column;gap:6px}
.zs-recent button{display:flex;align-items:center;gap:8px;text-align:left;text-decoration:none;font-weight:400;color:#f6f4ef}
.zs-recent img{width:56px;aspect-ratio:16/9;object-fit:cover;border-radius:6px;border:1px solid rgba(255,255,255,.14);flex:none}
.zs-recent span{font-size:13px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.zs-credit{margin:12px 0 0;font-size:12px;color:#7f8079}
#zs-sheet{position:absolute;inset:3vh 3vw;display:flex;flex-direction:column;border-radius:22px;overflow:hidden;
background:#121311;border:1px solid rgba(255,255,255,.16);box-shadow:0 30px 90px rgba(0,0,0,.75)}
.zs-sheet-bar{display:flex;align-items:center;gap:14px;padding:12px 16px;border-bottom:1px solid rgba(255,255,255,.1)}
.zs-sheet-bar b{font-size:16px;flex:1}.zs-sheet-bar a{color:#f0ce8d;font-size:13px}
#zs-frame{flex:1;width:100%;border:0;background:#0f1215}
@media (max-width:640px){#zs-panel{top:auto;height:74vh;right:8px;left:8px;bottom:8px;width:auto}
#zs-fab{right:12px;bottom:84px}#zs.zs-detail #zs-fab{top:8px}#zs-sheet{inset:8px}}
@media (prefers-reduced-motion:reduce){#zs-fab.zs-pulse{animation:none}.zs-shot img{transition:none}}
"""

BRIDGE_JS = r"""
(() => {
  if (window.__zastavka) return; window.__zastavka = true;
  let items = [];
  try { items = JSON.parse(document.getElementById('manifest').textContent); } catch (e) { return; }
  const byId = new Map(items.map(x => [x.id, x]));
  const FORMATS = {'16x9': ['Слайд', 16 / 9], '9x16': ['Сторис', 9 / 16], '1x1': ['Пост', 1]};
  const st = {item: null, fmt: '16x9', colours: ['#21A038', '#0B8A6F', '#C8F169'], logo: null, preset: '', seq: 0, timer: 0, busy: false};
  let presets = [];
  const el = (tag, props, ...kids) => { const n = Object.assign(document.createElement(tag), props || {}); n.append(...kids); return n; };
  const root = el('div', {id: 'zs'});
  root.innerHTML = `
  <button id="zs-fab" type="button"><span class="zs-plus">+</span><span>Создать заставку</span><small id="zs-fab-style"></small></button>
  <aside id="zs-panel" aria-label="Создать заставку: бриф, предпросмотр и сборка">
    <div class="zs-head"><b>Создать заставку</b><button class="zs-x" id="zs-close" type="button" aria-label="Свернуть панель">×</button></div>
    <div class="zs-step"><i>1</i>Стиль-референс: откройте любой в каталоге</div>
    <div class="zs-style" id="zs-style"></div>
    <div class="zs-tabs" id="zs-tabs"></div>
    <div class="zs-shot busy" id="zs-shot"><img id="zs-img" alt="Предпросмотр обложки"></div>
    <div class="zs-step"><i>2</i>Ваш бренд: текст, логотип, цвета, нормы</div>
    <div class="zs-row"><select id="zs-preset" aria-label="Пресет бренда"></select>
      <button id="zs-preset-save" type="button">Сохранить пресет</button><button id="zs-preset-del" type="button" hidden>Удалить</button></div>
    <div class="zs-row" id="zs-preset-name" hidden><input id="zs-preset-title" type="text" maxlength="60" placeholder="Название пресета, например «Розница»" aria-label="Название пресета">
      <button id="zs-preset-ok" type="button">Сохранить</button></div>
    <label for="zs-title">Заголовок</label><input id="zs-title" type="text" maxlength="120" value="Итоги хакатона агентной разработки">
    <label for="zs-sub">Подзаголовок</label><input id="zs-sub" type="text" maxlength="160" value="Церемония награждения · декабрь 2026">
    <label for="zs-kick">Рубрика</label><input id="zs-kick" type="text" maxlength="60" value="Демо-день">
    <label>Логотип</label><div class="zs-logo" id="zs-logo"></div>
    <input id="zs-logo-file" type="file" accept="image/png,image/jpeg,image/webp" hidden>
    <label>Цвета бренда, от одного до трёх</label><div class="zs-colours" id="zs-colours"></div>
    <details class="zs-norms"><summary>Нормы проверки по брендбуку</summary>
      <div class="zs-grid">
        <label>Фирменная гамма, не меньше %<input id="zs-n-gamut" type="number" min="30" max="100" step="1" value="85"></label>
        <label>Допуск по тону, градусов<input id="zs-n-hue" type="number" min="10" max="60" step="1" value="25"></label>
        <label>Контраст текста, не меньше<input id="zs-n-contrast" type="number" min="2" max="12" step="0.1" value="4.5"></label>
        <label>Вес ролика, не больше МБ<input id="zs-n-mb" type="number" min="0.5" max="500" step="0.5" value="25"></label>
      </div>
      <p class="zs-hint">Нормы сохраняются в пресете вместе с цветами и логотипом. Подложку под заголовком генератор подбирает под заданный контраст.</p>
    </details>
    <div class="zs-step"><i>3</i>Пакет: слайд, сторис и пост</div>
    <div class="zs-q"><label><input type="radio" name="zs-q" value="draft" checked>Черновик · секунды</label>
      <label><input type="radio" name="zs-q" value="hd">Full HD · ~1 мин</label></div>
    <button id="zs-go" type="button">Собрать пакет</button>
    <p id="zs-msg" role="status"></p>
    <div id="zs-recent-box" hidden><div class="zs-step">Недавние пакеты</div><div class="zs-recent" id="zs-recent"></div></div>
    <p class="zs-credit"><button id="zs-reset" type="button">Сбросить мои настройки</button></p>
    <p class="zs-credit">Каталог и стили: открытый проект cpp-3d-styles (MIT). Панель «Заставка» работает поверх него: перенос цветов бренда, заголовок, три формата и проверка по брендбуку.</p>
  </aside>
  <div id="zs-drop" hidden>Отпустите файл: логотип встанет в кадр, цвета бренда подберутся из него</div>
  <div id="zs-sheet" role="dialog" aria-label="Готовый пакет" hidden>
    <div class="zs-sheet-bar"><b id="zs-sheet-title">Пакет</b><a id="zs-sheet-zip" download>Скачать всё одним архивом</a><a id="zs-sheet-link" target="_blank" rel="noopener">Открыть в новой вкладке</a>
      <button class="zs-x" id="zs-sheet-close" type="button" aria-label="Закрыть пакет">×</button></div>
    <iframe id="zs-frame" title="Страница пакета"></iframe>
  </div>`;
  document.documentElement.append(root);  // вне body: панель не сжимается вместе с каталогом
  const $ = id => document.getElementById(id);
  // Клавиши и жесты внутри панели не должны доходить до каталога: у него свои горячие клавиши и вращение.
  for (const type of ['keydown', 'keyup', 'keypress', 'pointerdown', 'pointerup', 'mousedown', 'mouseup', 'click', 'dblclick', 'wheel', 'touchstart', 'touchmove'])
    root.addEventListener(type, e => e.stopPropagation());

  const say = (text, bad) => { $('zs-msg').className = bad ? 'bad' : ''; $('zs-msg').textContent = text || ''; };
  const remember = open => { try { localStorage.setItem('zastavka-panel', open ? '1' : '0'); } catch (e) {} };
  function setOpen(open, keep) {
    root.classList.toggle('zs-open', open); document.documentElement.classList.toggle('zs-shift', open);
    if (!keep) remember(open); if (open) refresh();
  }
  function brief() {
    return {title: $('zs-title').value, subtitle: $('zs-sub').value, kicker: $('zs-kick').value, palette: st.colours.filter(Boolean),
      style: st.item.number, formats: ['16x9', '9x16', '1x1'], quality: root.querySelector('input[name=zs-q]:checked').value,
      logo_id: st.logo ? st.logo.id : null, norms: norms()};
  }
  // Нормы проверки бренд задаёт сам; пустое поле уйдёт на сервер как ошибка с понятным текстом.
  function norms() {
    const v = id => { const n = parseFloat($(id).value); return Number.isFinite(n) ? n : null; };
    const g = v('zs-n-gamut');
    return {gamut_pass: g === null ? null : g / 100, hue_tolerance: v('zs-n-hue'), contrast_pass: v('zs-n-contrast'), max_mb: v('zs-n-mb')};
  }
  function setNorms(n) {
    n = n || {}; const pick = (key, d) => (typeof n[key] === 'number' ? n[key] : d);
    $('zs-n-gamut').value = Math.round(pick('gamut_pass', 0.85) * 100); $('zs-n-hue').value = pick('hue_tolerance', 25);
    $('zs-n-contrast').value = pick('contrast_pass', 4.5); $('zs-n-mb').value = pick('max_mb', 25);
  }
  async function loadPresets(selected) {
    try { presets = (await (await fetch('/api/presets')).json()).presets; } catch (e) { presets = []; }
    const sel = $('zs-preset');
    sel.replaceChildren(el('option', {value: '', textContent: presets.length ? 'Пресет не выбран' : 'Пресетов пока нет'}),
      ...presets.map(p => el('option', {value: p.id, textContent: p.name})));
    sel.value = selected && presets.some(p => p.id === selected) ? selected : '';
    st.preset = sel.value; $('zs-preset-del').hidden = !sel.value;
  }
  function applyPreset(id) {
    const p = presets.find(x => x.id === id); st.preset = p ? id : ''; $('zs-preset-del').hidden = !p;
    if (!p) { save(); return; }
    if (p.palette.length) st.colours = p.palette.slice(0, 3);
    st.logo = p.logo_id ? {id: p.logo_id, name: 'логотип пресета'} : null;
    setNorms(p.norms); $('zs-kick').value = p.kicker || '';
    const q = root.querySelector('input[name=zs-q][value="' + p.quality + '"]'); if (q) q.checked = true;
    drawColours(); drawLogo(); say('Пресет «' + p.name + '» применён.'); schedule(0);
  }
  // Свои настройки (текст, цвета, логотип) запоминаются в этом браузере и подставляются при следующем запуске.
  function save() {
    try { localStorage.setItem('zastavka-brief', JSON.stringify({title: $('zs-title').value, sub: $('zs-sub').value, kick: $('zs-kick').value, colours: st.colours, logo: st.logo, norms: norms(), preset: st.preset})); } catch (e) {}
  }
  function restore() {
    try {
      const d = JSON.parse(localStorage.getItem('zastavka-brief') || 'null'); if (!d) return;
      if (typeof d.title === 'string') $('zs-title').value = d.title;
      if (typeof d.sub === 'string') $('zs-sub').value = d.sub;
      if (typeof d.kick === 'string') $('zs-kick').value = d.kick;
      if (Array.isArray(d.colours) && d.colours.length && d.colours.every(c => /^#[0-9a-f]{6}$/i.test(c))) st.colours = d.colours.slice(0, 3);
      if (d.logo && /^[0-9a-f]{16}$/.test(d.logo.id)) st.logo = {id: d.logo.id, name: String(d.logo.name || 'логотип').slice(0, 80)};
      if (d.norms && typeof d.norms === 'object') setNorms(d.norms);
      if (typeof d.preset === 'string') st.preset = d.preset;
    } catch (e) {}
  }
  function drawLogo() {
    const pickFile = el('button', {type: 'button', textContent: st.logo ? 'Заменить' : 'Загрузить свой логотип'});
    pickFile.onclick = () => $('zs-logo-file').click();
    if (!st.logo) { $('zs-logo').replaceChildren(pickFile, el('span', {textContent: 'PNG с прозрачным фоном. Цвета бренда подберутся из него.'})); return; }
    const img = el('img', {src: '/logo/' + st.logo.id + '.png', alt: 'Ваш логотип'});
    img.onerror = () => { st.logo = null; drawLogo(); save(); };
    const del = el('button', {type: 'button', textContent: 'Убрать'});
    del.onclick = () => { st.logo = null; drawLogo(); schedule(0); };
    $('zs-logo').replaceChildren(img, el('span', {textContent: st.logo.name}), pickFile, del);
  }
  function drawStyle() {
    const x = st.item;
    $('zs-style').replaceChildren(el('img', {src: '/still/' + x.number + '.webp', alt: ''}),
      el('div', null, el('b', {textContent: 'Стиль №' + x.number}), el('span', {textContent: x.style || x.title || ''})));
    $('zs-fab-style').textContent = 'стиль №' + x.number;
  }
  function drawTabs() {
    $('zs-tabs').replaceChildren(...Object.entries(FORMATS).map(([key, [label]]) => {
      const b = el('button', {type: 'button', textContent: label + ' ' + key.replace('x', ':')});
      b.setAttribute('aria-pressed', key === st.fmt);
      b.onclick = () => { st.fmt = key; drawTabs(); refresh(); };
      return b;
    }));
    $('zs-shot').style.setProperty('--ar', FORMATS[st.fmt][1]);
  }
  function drawColours() {
    const rows = st.colours.map((value, i) => {
      const pick = el('input', {type: 'color', value, ariaLabel: 'Цвет бренда ' + (i + 1)}), code = el('code', {textContent: value.toUpperCase()});
      pick.oninput = () => { st.colours[i] = pick.value.toUpperCase(); code.textContent = st.colours[i]; schedule(); };
      const del = el('button', {type: 'button', textContent: '×', ariaLabel: 'Убрать цвет ' + (i + 1)});
      del.onclick = () => { st.colours.splice(i, 1); drawColours(); schedule(); };
      return el('span', {className: 'zs-sw'}, pick, code, ...(st.colours.length > 1 ? [del] : []));
    });
    if (st.colours.length < 3) {
      const add = el('button', {type: 'button', textContent: '+ цвет'});
      add.onclick = () => { st.colours.push('#2F5BFF'); drawColours(); schedule(); };
      rows.push(add);
    }
    $('zs-colours').replaceChildren(...rows);
  }
  function schedule(ms) { save(); clearTimeout(st.timer); st.timer = setTimeout(refresh, ms === undefined ? 450 : ms); }
  async function refresh() {
    if (!st.item || !root.classList.contains('zs-open')) return;
    const mine = ++st.seq; $('zs-shot').classList.add('busy');
    try {
      const r = await fetch('/api/preview?fmt=' + st.fmt, {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(brief())});
      if (mine !== st.seq) return;
      if (!r.ok) { say((await r.json()).error, true); return; }
      const img = $('zs-img'), old = img.src; img.src = URL.createObjectURL(await r.blob());
      if (old.startsWith('blob:')) URL.revokeObjectURL(old);
      $('zs-shot').classList.remove('busy'); if (!st.busy && $('zs-msg').className === 'bad') say('');
    } catch (e) { say('Нет связи с программой «Заставка».', true); }
  }
  function pick(id) {
    const x = byId.get(id); if (!x || (st.item && st.item.id === id)) return;
    st.item = x; drawStyle(); schedule(0);
    const fab = $('zs-fab'); fab.classList.remove('zs-pulse'); void fab.offsetWidth; fab.classList.add('zs-pulse');
  }
  function showPack(url, title, zip) {
    $('zs-sheet-title').textContent = title || 'Пакет'; $('zs-sheet-link').href = url; $('zs-frame').src = url;
    $('zs-sheet-zip').href = zip || '#'; $('zs-sheet-zip').hidden = !zip;
    $('zs-sheet').hidden = false; $('zs-sheet-close').focus();
  }
  function hidePack() { $('zs-sheet').hidden = true; $('zs-frame').removeAttribute('src'); }
  async function loadRecent() {
    try {
      const d = await (await fetch('/api/packs')).json();
      $('zs-recent-box').hidden = !d.packs.length;
      $('zs-recent').replaceChildren(...d.packs.slice(0, 4).map(p => {
        const b = el('button', {type: 'button'}, el('img', {src: p.poster, alt: ''}), el('span', {textContent: (p.ok ? '' : 'С замечаниями · ') + p.title}));
        b.onclick = () => showPack(p.page, p.title, p.zip); return b;
      }));
    } catch (e) {}
  }
  $('zs-fab').onclick = () => { setOpen(true); $('zs-title').focus({preventScroll: true}); };
  $('zs-close').onclick = () => { setOpen(false); $('zs-fab').focus(); };
  $('zs-sheet-close').onclick = hidePack;
  $('zs-reset').onclick = () => { try { localStorage.removeItem('zastavka-brief'); } catch (e) {} location.reload(); };
  async function uploadLogo(file) {
    if (!file) return;
    if (file.size > 3000000) { say('Логотип: файл до 3 МБ.', true); return; }
    say('Загружаю логотип…');
    try {
      const data = await new Promise((ok, bad) => { const r = new FileReader(); r.onload = () => ok(String(r.result).split(',')[1]); r.onerror = bad; r.readAsDataURL(file); });
      const r = await fetch('/api/logo', {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify({data})});
      const d = await r.json(); if (!r.ok) { say(d.error, true); return; }
      st.logo = {id: d.id, name: file.name};
      if (d.colours.length) { st.colours = d.colours; drawColours(); say('Логотип добавлен, цвета бренда взяты из него. Их можно поправить.'); }
      else say('Логотип добавлен. Цветных оттенков в нём нет, палитра осталась прежней.');
      drawLogo(); schedule(0);
    } catch (err) { say('Не удалось загрузить логотип.', true); }
  }
  $('zs-logo-file').onchange = e => { const file = e.target.files[0]; e.target.value = ''; uploadLogo(file); };
  // Перетаскивание файла на любое место страницы; остальные перетаскивания каталога не трогаем.
  const hasFiles = e => !!(e.dataTransfer && [...e.dataTransfer.types].includes('Files'));
  for (const type of ['dragenter', 'dragover', 'dragleave', 'drop'])
    window.addEventListener(type, e => {
      if (!hasFiles(e)) return;
      e.preventDefault(); e.stopPropagation();
      if (type === 'dragenter' || type === 'dragover') $('zs-drop').hidden = false;
      else if (type === 'dragleave') { if (e.relatedTarget === null) $('zs-drop').hidden = true; }
      else {
        $('zs-drop').hidden = true;
        const file = [...e.dataTransfer.files].find(f => ['image/png', 'image/jpeg', 'image/webp'].includes(f.type));
        setOpen(true);
        if (!file) say('Перетащите картинку: PNG, JPG или WebP.', true); else uploadLogo(file);
      }
    }, {capture: true});
  // Кнопка «Создать в этом стиле» рядом с «Copy recipe» на экране стиля; каталог может перерисовать панель.
  function syncInline() {
    const open = root.classList.contains('zs-detail'), box = document.getElementById('recipeButton');
    let btn = $('zs-inline');
    if (open && box && box.parentNode && !btn) {
      btn = el('button', {id: 'zs-inline', type: 'button', textContent: 'Создать в этом стиле'});
      btn.onclick = e => { e.stopPropagation(); setOpen(true); $('zs-title').focus({preventScroll: true}); };
      box.parentNode.insertBefore(btn, box);
    }
    root.classList.toggle('zs-has-inline', !!$('zs-inline'));
  }
  addEventListener('keydown', e => { if (e.key === 'Escape' && !$('zs-sheet').hidden) { e.stopPropagation(); e.preventDefault(); hidePack(); } }, true);
  root.addEventListener('input', e => {
    if (e.target.id === 'zs-preset-title') return;
    if (e.target.type === 'text' || e.target.type === 'number' || e.target.name === 'zs-q') schedule();
  });
  $('zs-preset').onchange = e => applyPreset(e.target.value);
  $('zs-preset-save').onclick = () => {
    const p = presets.find(x => x.id === st.preset);
    $('zs-preset-name').hidden = false; $('zs-preset-title').value = p ? p.name : ''; $('zs-preset-title').focus();
  };
  $('zs-preset-title').onkeydown = e => { if (e.key === 'Enter') { e.preventDefault(); $('zs-preset-ok').click(); } };
  $('zs-preset-ok').onclick = async () => {
    const body = {name: $('zs-preset-title').value, palette: st.colours.filter(Boolean), logo_id: st.logo ? st.logo.id : null, norms: norms(),
      kicker: $('zs-kick').value, quality: root.querySelector('input[name=zs-q]:checked').value};
    try {
      const r = await fetch('/api/presets', {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(body)});
      const d = await r.json(); if (!r.ok) { say(d.error, true); return; }
      $('zs-preset-name').hidden = true; await loadPresets(d.id); save();
      say('Пресет «' + body.name.trim() + '» сохранён: цвета, логотип, рубрика и нормы проверки.');
    } catch (e) { say('Не удалось сохранить пресет.', true); }
  };
  $('zs-preset-del').onclick = async () => {
    if (!st.preset) return;
    try {
      const r = await fetch('/api/presets/delete', {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify({id: st.preset})});
      if (r.ok) { await loadPresets(''); save(); say('Пресет удалён.'); }
    } catch (e) { say('Не удалось удалить пресет.', true); }
  };
  $('zs-go').onclick = async () => {
    if (!st.item || st.busy) return;
    const title = $('zs-title').value || 'Пакет';
    let d;
    try {
      const r = await fetch('/api/make', {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(brief())});
      d = await r.json(); if (!r.ok) { say(d.error, true); return; }
    } catch (e) { say('Нет связи с программой «Заставка».', true); return; }
    st.busy = true; $('zs-go').disabled = true; $('zs-go').textContent = 'Собираю…'; say('Рендер и кодирование роликов');
    const poll = setInterval(async () => {
      let j; try { j = await (await fetch('/api/job/' + d.job)).json(); } catch (e) { return; }
      if (j.state === 'queued') say('В очереди: идёт другая сборка');
      else if (j.log && j.log.length) say(j.log[j.log.length - 1].trim());
      if (j.state !== 'done' && j.state !== 'error') return;
      clearInterval(poll); st.busy = false; $('zs-go').disabled = false; $('zs-go').textContent = 'Собрать пакет';
      if (j.state === 'error') { say('Сборка не удалась: ' + j.error, true); return; }
      const open = el('button', {type: 'button', textContent: 'Открыть пакет'}); open.onclick = () => showPack(j.pack, title, j.zip);
      $('zs-msg').className = j.ok ? 'ok' : 'bad';
      $('zs-msg').replaceChildren(j.ok ? 'Проверка по брендбуку пройдена. ' : 'Есть замечания по брендбуку. ', open, ' · ',
        el('a', {href: j.zip, download: '', textContent: 'Скачать ZIP'}));
      showPack(j.pack, title, j.zip); loadRecent();
    }, 700);
  };
  // В шапке стоит название продукта; источник каталога подписан рядом и указан в панели.
  const wordmark = document.getElementById('wordmark'), origin = document.getElementById('origin');
  if (wordmark) wordmark.textContent = 'Заставка';
  if (origin) { origin.title = 'Заставка · на главную'; origin.setAttribute('aria-label', 'Заставка, на главную'); }
  const retitle = () => { if (document.title.includes('C++ 3D Styles')) document.title = document.title.replace('C++ 3D Styles', 'Заставка'); };
  retitle(); setInterval(retitle, 500);
  const fit = () => document.documentElement.style.setProperty('--zs-k', Math.max(0.5, (innerWidth - 432) / innerWidth).toFixed(4));
  addEventListener('resize', fit); fit();
  st.item = items.find(x => x.number === 539) || items[0];
  restore(); drawStyle(); drawTabs(); drawColours(); drawLogo(); loadRecent(); loadPresets(st.preset);
  let saved = null; try { saved = localStorage.getItem('zastavka-panel'); } catch (e) {}
  const forced = new URLSearchParams(location.search).has('zastavka');
  setOpen(forced || (saved === null ? innerWidth >= 1100 : saved === '1'), true);
  setInterval(() => { const id = location.hash.slice(1); root.classList.toggle('zs-detail', byId.has(id)); pick(id); syncInline(); }, 250);
})();

// ---- Русский язык для интерфейса каталога. Переводятся подписи и кнопки; названия и описания стилей остаются как в каталоге.
(() => {
  const RU = {'All': 'Все', 'Bookmarks': 'Закладки', 'Filters': 'Фильтры', 'Play all': 'Смотреть все',
    'Same style, new subject': 'Тот же стиль, другой сюжет', 'Browse as index': 'Показать списком', 'Back to canvas': 'Вернуться к холсту',
    'Download bookmarks': 'Скачать закладки', 'Restore bookmarks…': 'Восстановить закладки…', 'Get all C++ source': 'Скачать весь исходный код C++',
    'Keyboard shortcuts': 'Горячие клавиши', 'Download': 'Скачать', 'bookmarks': 'закладки', 'Filter styles': 'Фильтр стилей',
    'Clear filters': 'Сбросить фильтры', 'Show styles': 'Показать стили', 'Drag to explore': 'Тяните, чтобы осмотреться',
    'Scroll to zoom': 'Колесо меняет масштаб', 'Group by': 'Группировка', 'Shuffle': 'Перемешать', 'Collection': 'Коллекция',
    'Find a style': 'Найти стиль', 'Search styles, subjects or numbers': 'Стиль, сюжет или номер', 'Search': 'Поиск',
    'Clear search': 'Очистить поиск', 'More options': 'Ещё', 'Add bookmarks from a downloaded JSON file': 'Добавить закладки из файла JSON',
    'Download bookmarks as a JSON file': 'Скачать закладки файлом JSON', 'Bookmark style': 'В закладки', 'Arrange styles': 'Расположение стилей',
    'Pause motion (Space)': 'Остановить движение (Пробел)', 'Pause motion': 'Остановить движение', 'Enter fullscreen': 'На весь экран',
    'Fullscreen (F)': 'На весь экран (F)', 'Fullscreen': 'На весь экран', 'Surface': 'Поверхность', 'Globe': 'Глобус', 'Bubbles': 'Пузыри',
    'Drift': 'Дрейф', 'Shuffle (J)': 'Перемешать (J)', 'Zoom out': 'Отдалить', 'Zoom out (−)': 'Отдалить (−)', 'Fit all (0)': 'Показать всё (0)',
    'Fit all': 'Показать всё', 'Zoom in': 'Приблизить', 'Zoom in (+)': 'Приблизить (+)', 'All styles': 'Все стили',
    'Copy recipe': 'Скопировать рецепт', 'Compare': 'Сравнить', 'Index or canvas': 'Список или холст', 'Change surface': 'Сменить поверхность',
    'Couldn’t play this clip. Check that you extracted the entire library.': 'Не удалось воспроизвести ролик. Проверьте, что каталог распакован целиком.',
    'Space': 'Пробел', 'Zoom or fit canvas': 'Масштаб или показать всё', 'Previous / next': 'Назад / вперёд', 'Toggle bookmark': 'Закладка',
    'Play / pause': 'Пуск / пауза', 'Step one frame': 'Шаг на кадр', 'Change speed': 'Скорость', 'Continuous play': 'Непрерывный показ',
    'Compare with control': 'Сравнить с контрольным', 'Z or scroll': 'Z или колесо', 'View recipe': 'Показать рецепт', 'Back to styles': 'К стилям',
    'Back to styles (Esc)': 'К стилям (Esc)', 'Copy the recipe for your agent': 'Скопировать рецепт для агента', 'View recipe (I)': 'Показать рецепт (I)',
    'Close recipe': 'Закрыть рецепт', 'Pause': 'Пауза', 'Play': 'Пуск', 'Frame': 'Кадр', 'Playback speed (R)': 'Скорость (R)', 'Playback speed': 'Скорость',
    'Continuous play (A)': 'Непрерывный показ (A)', 'Compare the two takes (C)': 'Сравнить два дубля (C)',
    'Zoom in (Z) · Drag to pan': 'Приблизить (Z) · тяните, чтобы сдвинуть', 'Previous style': 'Предыдущий стиль', 'Previous (←)': 'Назад (←)',
    'Next style': 'Следующий стиль', 'Next (→)': 'Вперёд (→)', 'Close': 'Закрыть', 'Group and sort styles': 'Группировка и порядок', 'Add': 'Добавить',
    'Drag to rotate': 'Тяните, чтобы вращать', 'Shake to shuffle': 'Встряхните, чтобы перемешать', 'Recipe': 'Рецепт', 'Form': 'Форма',
    'Light and camera': 'Свет и камера', 'Timing': 'Ритм'};
  const RULES = [[/^Frame (\d+)$/, 'Кадр $1'], [/^Show (\d+) styles?$/, 'Показать: $1'], [/^Bookmarks · (\d+)$/, 'Закладки · $1']];
  const tr = text => {
    const key = text.trim(); if (!key) return null;
    if (Object.prototype.hasOwnProperty.call(RU, key)) return text.replace(key, RU[key]);
    for (const [re, to] of RULES) if (re.test(key)) return text.replace(key, key.replace(re, to));
    if (key.includes(' · ')) {
      const parts = key.split(' · ');
      if (parts.some(part => Object.prototype.hasOwnProperty.call(RU, part.trim())))
        return text.replace(key, parts.map(part => RU[part.trim()] || part).join(' · '));
    }
    return null;
  };
  const skip = node => { const e = node.nodeType === 1 ? node : node.parentElement; return !e || Boolean(e.closest('#zs, script, style, [contenteditable]')); };
  const word = node => { const v = tr(node.nodeValue || ''); if (v !== null && v !== node.nodeValue) node.nodeValue = v; };
  const fix = root => {
    if (skip(root)) return;
    const walker = document.createTreeWalker(root, NodeFilter.SHOW_TEXT);
    let node; while ((node = walker.nextNode())) if (!skip(node)) word(node);
    for (const e of [root, ...root.querySelectorAll('[title],[aria-label],[placeholder]')])
      for (const name of ['title', 'aria-label', 'placeholder']) {
        const v = e.getAttribute(name); if (!v) continue;
        const t = tr(v); if (t !== null && t !== v) e.setAttribute(name, t);
      }
  };
  fix(document.body); document.documentElement.lang = 'ru';
  new MutationObserver(list => {
    for (const m of list) {
      if (m.type === 'characterData') { if (!skip(m.target)) word(m.target); continue; }
      for (const n of m.addedNodes) { if (n.nodeType === 1) fix(n); else if (n.nodeType === 3 && !skip(n)) word(n); }
    }
  }).observe(document.body, {childList: true, subtree: true, characterData: true});
})();
"""
