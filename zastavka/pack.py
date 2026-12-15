"""Страница пакета и текстовый отчёт: то, что получает заказчик заставки."""
from __future__ import annotations

import html
import json
from pathlib import Path

STATUS = {'pass': ('Норма', 'ok'), 'warn': ('Внимание', 'warn'), 'fail': ('Не прошло', 'bad'),
          'skip': ('Не применимо', 'mute'), 'info': ('Справочно', 'mute')}

CSS = """
:root{--bg:#f6f7f8;--card:#fff;--ink:#14181d;--mute:#667080;--line:#e3e6ea;--ok:#1f8a4c;--warn:#b26a00;--bad:#c0362c}
@media (prefers-color-scheme:dark){:root{--bg:#0f1215;--card:#181c21;--ink:#eef1f4;--mute:#98a2b0;--line:#2a3038;
--ok:#4cc38a;--warn:#f0b34a;--bad:#ff7b6e}}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--ink);
font:16px/1.5 -apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,Arial,sans-serif}
main{max-width:1120px;margin:0 auto;padding:32px 16px 56px}
h1{font-size:30px;line-height:1.2;margin:0 0 6px}h2{font-size:19px;margin:36px 0 12px}
p{margin:0 0 10px}.lead{color:var(--mute);max-width:70ch}
.verdict{display:inline-block;margin:14px 0 0;padding:6px 12px;border-radius:999px;font-weight:600;
border:1px solid currentColor}.verdict.ok{color:var(--ok)}.verdict.bad{color:var(--bad)}
.row{display:flex;gap:16px;align-items:flex-start}
.card{flex:var(--ar) 1 0;background:var(--card);border:1px solid var(--line);border-radius:14px;padding:12px;min-width:0}
.card video{display:block;width:100%;height:auto;border-radius:8px;background:#000}
@media (max-width:760px){.row{flex-direction:column}.card{flex:none;width:100%}.card.tall{max-width:340px}}
.card h3{font-size:15px;margin:10px 0 2px}.small{font-size:13px;color:var(--mute)}
.sw{display:flex;gap:10px;flex-wrap:wrap}.sw span{display:flex;align-items:center;gap:8px;font:13px ui-monospace,
Menlo,monospace}.sw i{width:28px;height:28px;border-radius:8px;border:1px solid var(--line);display:inline-block}
.scroll{overflow-x:auto}table{border-collapse:collapse;width:100%;font-size:14px;min-width:560px}
th,td{text-align:left;padding:8px 10px;border-bottom:1px solid var(--line);vertical-align:top}
th{color:var(--mute);font-weight:500}.st{font-weight:600;white-space:nowrap}
.st.ok{color:var(--ok)}.st.warn{color:var(--warn)}.st.bad{color:var(--bad)}.st.mute{color:var(--mute)}
pre{background:var(--card);border:1px solid var(--line);border-radius:10px;padding:12px;overflow-x:auto;font-size:13px}
a{color:inherit}footer{margin-top:40px;color:var(--mute);font-size:13px}
"""


def _fmt_value(value, percent: bool = False):
    if isinstance(value, float):
        return f'{value:.0%}' if percent else f'{value:g}'
    if isinstance(value, list):
        return '×'.join(str(v) for v in value) if len(value) == 2 else ', '.join(str(v) for v in value)
    return '—' if value is None else str(value)


def _rows(items):
    out = []
    for i in items:
        label, cls = STATUS[i['status']]
        value = _fmt_value(i['value'], percent=i['id'].startswith('palette'))
        if i['id'].startswith('contrast_') and i['value'] is not None:
            value = f'{i["value"]}:1'
        out.append(f'<tr><td>{html.escape(i["title"])}</td><td class="st {cls}">{label}</td>'
                   f'<td>{html.escape(value)}</td><td>{html.escape(_fmt_value(i["norm"]))}</td>'
                   f'<td class="small">{html.escape(i["note"])}</td></tr>')
    return ''.join(out)


def write(out: Path, manifest: dict, report: dict) -> None:
    brief, style = manifest['brief'], manifest['style']
    title = brief['title'] or brief['name']
    esc = html.escape
    cards = []
    for fmt, o in manifest['outputs'].items():
        tall = ' tall' if o['height'] > o['width'] else ''
        cards.append(
            f'<div class="card{tall}" style="--ar:{o["width"] / o["height"]:.3f}"><video src="{o["video"]}" '
            f'poster="{o["poster"]}" width="{o["width"]}" height="{o["height"]}" autoplay muted loop playsinline>'
            f'</video><h3>{esc(o["label"])}</h3><p class="small">{o["width"]}×{o["height"]}, '
            f'{o["frames"] / 24:.1f} с, {o["bytes"] / 1e6:.1f} МБ · <a href="{o["video"]}" download>MP4</a> · '
            f'<a href="{o["poster"]}" download>обложка PNG</a></p></div>')
    extras = manifest.get('extras', {})
    extra_links = []
    if extras.get('loop'):
        extra_links.append(f'<a href="{extras["loop"]}" download>бесшовный фон для слайда (MP4)</a>')
    if extras.get('gif'):
        extra_links.append(f'<a href="{extras["gif"]}" download>превью для чата (GIF)</a>')
    swatches = ''.join(f'<span><i style="background:{esc(c)}"></i>{esc(c.upper())}</span>' for c in brief['palette'])
    tables = ''.join(
        f'<h3>{esc(manifest["outputs"][fmt]["label"])}</h3><div class="scroll"><table><tr><th>Проверка</th>'
        f'<th>Итог</th><th>Значение</th><th>Норма</th><th>Пояснение</th></tr>{_rows(items)}</table></div>'
        for fmt, items in report['formats'].items())
    c = report['counts']
    verdict = ('<span class="verdict ok">Проверка пройдена</span>' if report['ok']
               else '<span class="verdict bad">Есть замечания: пакет нельзя публиковать</span>')
    t = manifest['timings']
    page = f"""<!doctype html><html lang="ru"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>{esc(title)} · пакет заставок</title>
<style>{CSS}</style></head><body><main>
<h1>{esc(title)}</h1>
<p class="lead">{esc(brief['subtitle'])}</p>
<p class="lead">Пакет заставок в {len(manifest['outputs'])} форматах. Стиль №{style['number']} «{esc(style['name'])}»,
собрано за {t.get('total_s', 0):g} с.</p>
{verdict}
<p class="small">Проверок пройдено: {c['pass']}, с замечанием: {c['warn']}, не пройдено: {c['fail']}.</p>
<h2>Ролики</h2><div class="row">{''.join(cards)}</div>
<p class="small" style="margin-top:12px">{' · '.join(extra_links)}</p>
{'<h2>Палитра бренда</h2><div class="sw">' + swatches + '</div>' if swatches else ''}
<h2>Проверка по брендбуку и техническим требованиям</h2>{tables}
<h2>Как изменить</h2>
<p>Поправьте заголовок, палитру или номер стиля в <a href="brief.json">brief.json</a> и соберите пакет заново.
Сцена хранится как код, поэтому остальное в кадре не изменится.</p>
<pre>python3 zastavka.py make путь/к/этой/папке/brief.json --out packs/{esc(brief['name'])}-v2</pre>
<footer>Собрано инструментом «Заставка» {esc(manifest['tool']['version'])}. Сцены рендерит открытый проект
cpp-3d-styles (лицензия MIT, версия {esc(manifest['engine']['commit'])}). Внешние сервисы и стоковые материалы
не использовались. Полные параметры сборки: <a href="manifest.json">manifest.json</a>,
отчёт проверки: <a href="report.json">report.json</a>.</footer>
</main></body></html>"""
    (out / 'index.html').write_text(page, encoding='utf-8')

    lines = [f'# {title}: отчёт проверки', '',
             f'Стиль №{style["number"]} «{style["name"]}». Итог: '
             + ('проверка пройдена.' if report['ok'] else 'есть непройденные проверки.'), '']
    for fmt, items in report['formats'].items():
        lines += [f'## {manifest["outputs"][fmt]["label"]}', '', '| Проверка | Итог | Значение | Норма | Пояснение |',
                  '|---|---|---|---|---|']
        for i in items:
            value = f'{i["value"]}:1' if i['id'].startswith('contrast_') and i['value'] is not None \
                else _fmt_value(i['value'], percent=i['id'].startswith('palette'))
            lines.append(f'| {i["title"]} | {STATUS[i["status"]][0]} | {value} | {_fmt_value(i["norm"])} | {i["note"]} |')
        lines.append('')
    (out / 'report.md').write_text('\n'.join(lines), encoding='utf-8')
