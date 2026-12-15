#!/usr/bin/env python3
"""MCP-сервер «Заставки»: те же команды как инструменты для любого агента с поддержкой MCP.

Транспорт stdio, сообщения JSON-RPC 2.0 по одному в строке. Зависимостей сверх самой «Заставки» нет.
Подключение на примере Claude Code:  claude mcp add zastavka -- python3 /путь/к/zastavka/mcp_server.py
"""
from __future__ import annotations

import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))

from zastavka import __version__, check, engine, pipeline  # noqa: E402

PROTOCOLS = ('2025-06-18', '2025-03-26', '2024-11-05')
PALETTE = {'type': 'array', 'items': {'type': 'string'}, 'description': 'Цвета бренда в HEX, от одного до трёх'}
TOOLS = [
    {'name': 'zastavka_styles',
     'description': 'Подобрать стиль заставки по описанию картинки или показать стили, проверенные как фирменные фоны.',
     'inputSchema': {'type': 'object', 'properties': {
         'query': {'type': 'string', 'description': 'Материал, свет, движение. По-русски или по-английски'},
         'curated': {'type': 'boolean', 'description': 'Показать проверенные стили вместо поиска'},
         'limit': {'type': 'integer', 'minimum': 1, 'maximum': 8}}}},
    {'name': 'zastavka_make',
     'description': 'Собрать пакет заставок по брифу: ролики 16:9, 9:16 и 1:1 в цветах бренда, обложки и отчёт '
                    'проверки по брендбуку. Возвращает путь к странице пакета и результаты проверок.',
     'inputSchema': {'type': 'object', 'required': ['title'], 'properties': {
         'title': {'type': 'string'}, 'subtitle': {'type': 'string'}, 'kicker': {'type': 'string'},
         'palette': PALETTE,
         'style': {'type': 'integer', 'description': 'Номер стиля. Если не задан, нужен query'},
         'query': {'type': 'string', 'description': 'Описание картинки для автоматического подбора стиля'},
         'formats': {'type': 'array', 'items': {'type': 'string', 'enum': ['16x9', '9x16', '1x1']}},
         'quality': {'type': 'string', 'enum': ['draft', 'hd'], 'description': 'draft собирается за секунды'},
         'name': {'type': 'string', 'description': 'Короткое имя пакета латиницей'}}}},
    {'name': 'zastavka_check_video',
     'description': 'Проверить любой MP4 на формат, вес, пустые кадры и долю фирменной палитры.',
     'inputSchema': {'type': 'object', 'required': ['video', 'palette'], 'properties': {
         'video': {'type': 'string', 'description': 'Путь к файлу MP4'}, 'palette': PALETTE}}},
]
MARKS = {'pass': 'норма', 'warn': 'ВНИМАНИЕ', 'fail': 'НЕ ПРОШЛО', 'skip': 'не применимо', 'info': 'справочно'}


def _report_text(report: dict) -> str:
    lines = []
    for fmt, items in report['formats'].items():
        lines.append(f'{fmt}:')
        for i in items:
            value = '' if i['value'] is None else f' {i["value"]}'
            lines.append(f'  {MARKS[i["status"]]}: {i["title"]}{value}' + (f' ({i["note"]})' if i['note'] else ''))
    lines.append('Итог: ' + ('проверка пройдена' if report['ok'] else 'есть непройденные проверки'))
    return '\n'.join(lines)


def call(name: str, args: dict) -> str:
    if name == 'zastavka_styles':
        if args.get('curated') or not args.get('query'):
            rows = [{'n': n, 'name': engine.recipe(n).get('style', ''), 'signature': note}
                    for n, note in engine.CURATED.items()]
        else:
            query, _ = engine.translate(args['query'])
            rows = engine.find(query or args['query'], limit=int(args.get('limit') or 3), simple=True)
        return '\n'.join(f'№{r["n"]} {r.get("name", "")}: {r.get("signature", "")}' for r in rows) or 'Ничего не найдено.'
    if name == 'zastavka_make':
        brief = {k: v for k, v in args.items() if v is not None}
        brief.setdefault('name', 'zastavka')
        out = ROOT / 'packs' / f'{brief["name"]}-{time.strftime("%Y%m%d-%H%M%S")}'
        pipeline.make_pack(brief, out, log=lambda *a: print(*a, file=sys.stderr))
        report = json.loads((out / 'report.json').read_text(encoding='utf-8'))
        return f'Страница пакета: {out / "index.html"}\n' + _report_text(report)
    if name == 'zastavka_check_video':
        items = check.check_video(Path(args['video']), list(args.get('palette') or []))
        return _report_text({'formats': {Path(args['video']).name: items}, **check.summarise(items)})
    raise KeyError(name)


def handle(message: dict) -> dict | None:
    method, mid = message.get('method'), message.get('id')
    if mid is None:
        return None  # уведомление, ответ не нужен

    def result(payload):
        return {'jsonrpc': '2.0', 'id': mid, 'result': payload}

    if method == 'initialize':
        asked = (message.get('params') or {}).get('protocolVersion')
        return result({'protocolVersion': asked if asked in PROTOCOLS else PROTOCOLS[0],
                       'capabilities': {'tools': {}},
                       'serverInfo': {'name': 'zastavka', 'version': __version__}})
    if method == 'ping':
        return result({})
    if method == 'tools/list':
        return result({'tools': TOOLS})
    if method == 'tools/call':
        params = message.get('params') or {}
        try:
            text, failed = call(params.get('name', ''), params.get('arguments') or {}), False
        except KeyError:
            return {'jsonrpc': '2.0', 'id': mid, 'error': {'code': -32602, 'message': 'Неизвестный инструмент'}}
        except Exception as error:  # ошибка инструмента возвращается агенту текстом
            text, failed = f'Ошибка: {error}', True
        return result({'content': [{'type': 'text', 'text': text}], 'isError': failed})
    return {'jsonrpc': '2.0', 'id': mid, 'error': {'code': -32601, 'message': f'Метод {method} не поддерживается'}}


def main() -> None:
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            reply = handle(json.loads(line))
        except json.JSONDecodeError:
            reply = {'jsonrpc': '2.0', 'id': None, 'error': {'code': -32700, 'message': 'Некорректный JSON'}}
        if reply is not None:
            sys.stdout.write(json.dumps(reply, ensure_ascii=False) + '\n')
            sys.stdout.flush()


if __name__ == '__main__':
    main()
