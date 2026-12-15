"""Командная строка «Заставки»."""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from . import __version__, check, engine, pipeline


def cmd_styles(a) -> int:
    if a.curated:
        rows = [{'n': n, 'name': engine.recipe(n).get('style', ''), 'signature': note}
                for n, note in engine.CURATED.items()]
    else:
        query, missed = engine.translate(' '.join(a.query))
        if missed:
            print(f'Слова вне словаря пропущены: {", ".join(missed)}', file=sys.stderr)
        if not query:
            print('Опишите картинку: материал, свет, движение. Или покажите проверенные стили: --curated',
                  file=sys.stderr)
            return 2
        rows = engine.find(query, limit=a.limit, simple=a.simple, filters={'mood': a.mood, 'colour': a.colour})
    if a.json:
        print(json.dumps(rows, ensure_ascii=False, indent=2))
    else:
        for r in rows:
            print(f'№{r["n"]:<4} {r.get("name", "")}\n      {r.get("signature", "")}')
    if a.sheet and rows:
        from PIL import Image, ImageDraw
        w, h = 480, 270
        sheet = Image.new('RGB', (w * len(rows), h), 'black')
        draw = ImageDraw.Draw(sheet)
        for i, r in enumerate(rows):
            sheet.paste(Image.open(engine.still(r['n'])).convert('RGB').resize((w, h)), (i * w, 0))
            draw.rectangle((i * w, 0, i * w + 58, 22), fill='black')
            draw.text((i * w + 6, 5), f'№{r["n"]}', fill='white')
        Path(a.sheet).parent.mkdir(parents=True, exist_ok=True)
        sheet.save(a.sheet)
        print(f'Контактный лист: {a.sheet}')
    return 0


def cmd_make(a) -> int:
    brief = pipeline.read_brief(a.brief)
    for key in ('style', 'quality', 'reframe', 'frames'):
        if getattr(a, key) is not None:
            brief[key] = getattr(a, key)
    name = str(brief.get('name') or '').strip() or 'zastavka'
    if not a.out and (Path(name).name != name or name in ('.', '..')):
        raise pipeline.BriefError('Поле name: короткое имя без косых черт. Или укажите папку через --out.')
    out = Path(a.out or Path('packs') / name)
    manifest = pipeline.make_pack(brief, out, jobs=a.jobs)
    report = json.loads((out / 'report.json').read_text(encoding='utf-8'))
    _print_report(report, manifest['outputs'])
    return 0 if report['ok'] else 1


def _print_report(report: dict, outputs: dict | None = None) -> None:
    marks = {'pass': 'норма    ', 'warn': 'ВНИМАНИЕ ', 'fail': 'НЕ ПРОШЛО', 'skip': 'пропуск  ', 'info': 'справочно'}
    for fmt, items in report['formats'].items():
        print(f'\n{outputs[fmt]["label"] if outputs and fmt in outputs else fmt}')
        for i in items:
            value = '' if i['value'] is None else f' {i["value"]}'
            note = f' ({i["note"]})' if i['note'] else ''
            print(f'  {marks[i["status"]]} {i["title"]}:{value}{note}')
    c = report['counts']
    print(f'\nИтог: {"проверка пройдена" if report["ok"] else "есть непройденные проверки"} '
          f'(норма {c["pass"]}, внимание {c["warn"]}, не прошло {c["fail"]})')


def cmd_check(a) -> int:
    if a.video:
        palette = [c.strip() for c in (a.palette or '').split(',') if c.strip()]
        items = check.check_video(Path(a.video), palette)
        report = {'formats': {Path(a.video).name: items}, **check.summarise(items)}
        if a.json:
            print(json.dumps(report, ensure_ascii=False, indent=2))
        else:
            _print_report(report)
        return 0 if report['ok'] else 1
    if not a.pack:
        print('Укажите папку пакета или ролик: --video файл.mp4 --palette "#21A038,#0B1F35"', file=sys.stderr)
        return 2
    report = check.check_pack(Path(a.pack))
    manifest = json.loads((Path(a.pack) / 'manifest.json').read_text(encoding='utf-8'))
    if a.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        _print_report(report, manifest['outputs'])
    return 0 if report['ok'] else 1


def cmd_batch(a) -> int:
    briefs = sorted(Path(a.folder).glob('*.json'))
    if not briefs:
        print(f'В папке {a.folder} нет брифов (*.json).', file=sys.stderr)
        return 2
    rows, failed = [], 0
    for path in briefs:
        out = Path(a.out) / path.stem
        try:
            manifest = pipeline.make_pack(path, out, jobs=a.jobs, log=lambda *_: None)
            report = json.loads((out / 'report.json').read_text(encoding='utf-8'))
            rows.append((path.stem, 'проверка пройдена' if report['ok'] else 'ЕСТЬ ЗАМЕЧАНИЯ',
                         f'{manifest["timings"]["total_s"]} с'))
            failed += 0 if report['ok'] else 1
        except Exception as e:  # один плохой бриф не останавливает пачку
            rows.append((path.stem, 'ОШИБКА', str(e)))
            failed += 1
    for name, state, note in rows:
        print(f'{name:<28} {state:<20} {note}')
    return 1 if failed else 0


def cmd_ui(a) -> int:
    from . import ui
    ui.serve(port=a.port, open_browser=not a.no_open)
    return 0


def main(argv=None) -> int:
    p = argparse.ArgumentParser(prog='zastavka', description=__doc__)
    p.add_argument('--version', action='version', version=__version__)
    sub = p.add_subparsers(dest='command', required=True)

    s = sub.add_parser('styles', help='Подобрать стиль по описанию картинки')
    s.add_argument('query', nargs='*', help='Материал, свет, движение. По-русски или по-английски')
    s.add_argument('--curated', action='store_true', help='Стили, проверенные как фирменные фоны')
    s.add_argument('--simple', action='store_true', help='Только сдержанные сцены с одной идеей')
    s.add_argument('--mood')
    s.add_argument('--colour')
    s.add_argument('--limit', type=int, default=3, choices=range(1, 9))
    s.add_argument('--sheet', help='Сохранить контактный лист с превью в PNG')
    s.add_argument('--json', action='store_true')
    s.set_defaults(run=cmd_styles)

    m = sub.add_parser('make', help='Собрать пакет заставок по брифу')
    m.add_argument('brief', help='Файл брифа (JSON)')
    m.add_argument('--out', help='Новая папка пакета. По умолчанию packs/<name>')
    m.add_argument('--style', type=int, help='Номер стиля вместо указанного в брифе')
    m.add_argument('--quality', choices=['hd', 'draft'])
    m.add_argument('--reframe', choices=['native', 'crop'])
    m.add_argument('--frames', type=int)
    m.add_argument('--jobs', type=int, help='Параллельных потоков рендера')
    m.set_defaults(run=cmd_make)

    c = sub.add_parser('check', help='Проверить пакет или любой ролик по брендбуку')
    c.add_argument('pack', nargs='?', help='Папка пакета')
    c.add_argument('--video', help='Проверить отдельный MP4, в том числе сделанный не «Заставкой»')
    c.add_argument('--palette', help='Палитра бренда через запятую, для --video')
    c.add_argument('--json', action='store_true')
    c.set_defaults(run=cmd_check)

    b = sub.add_parser('batch', help='Собрать пакеты по всем брифам из папки')
    b.add_argument('folder')
    b.add_argument('--out', default='packs')
    b.add_argument('--jobs', type=int)
    b.set_defaults(run=cmd_batch)

    u = sub.add_parser('ui', help='Открыть веб-интерфейс на этом компьютере')
    u.add_argument('--port', type=int, default=8765)
    u.add_argument('--no-open', action='store_true', help='Не открывать браузер')
    u.set_defaults(run=cmd_ui)

    a = p.parse_args(argv)
    try:
        return a.run(a)
    except (pipeline.BriefError, engine.EngineError, FileNotFoundError, OSError) as e:
        print(f'Ошибка: {e}', file=sys.stderr)
        return 2


if __name__ == '__main__':
    sys.exit(main())
