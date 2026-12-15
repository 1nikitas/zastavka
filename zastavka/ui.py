"""Локальный веб-интерфейс «Заставки»: бриф в форме, предпросмотр обложки, сборка пакета.

Запуск: python3 zastavka.py ui. Сервер слушает только этот компьютер (127.0.0.1) и ничего не отправляет наружу.
"""
from __future__ import annotations

import base64
import binascii
import hashlib
import io
import json
import re
import shutil
import threading
import time
import uuid
import zipfile
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlparse

import numpy as np
from PIL import Image

from . import atlas, check, color, engine, pipeline, titles

PACKS = engine.ROOT / 'packs'
WORK = engine.ROOT / '.work'
UPLOADS = WORK / 'uploads'
PRESETS = engine.ROOT / 'presets'
JOBS: dict[str, dict] = {}
BUILD = threading.Lock()   # одна сборка за раз: рендер занимает все ядра
_GRADES: dict = {}
_WEB_FIELDS = ('title', 'subtitle', 'kicker', 'palette', 'style', 'formats', 'quality', 'norms')
_TYPES = {'.html': 'text/html; charset=utf-8', '.json': 'application/json; charset=utf-8', '.png': 'image/png',
          '.jpg': 'image/jpeg', '.gif': 'image/gif', '.mp4': 'video/mp4', '.md': 'text/markdown; charset=utf-8',
          '.cube': 'text/plain; charset=utf-8', '.webp': 'image/webp', '.js': 'text/javascript; charset=utf-8',
          '.css': 'text/css; charset=utf-8', '.svg': 'image/svg+xml', '.zip': 'application/zip',
          '.txt': 'text/plain; charset=utf-8'}


def _brief(data: dict, **extra) -> dict:
    """Бриф из формы. Пути к файлам (логотип, шрифты) из браузера не принимаются."""
    clean = {k: data[k] for k in _WEB_FIELDS if k in data}
    clean.update(extra)
    logo = data.get('logo_id')  # логотип передаётся номером загруженного файла, а не путём
    if isinstance(logo, str) and re.fullmatch(r'[0-9a-f]{16}', logo) and (UPLOADS / f'{logo}.png').is_file():
        clean['logo'] = str(UPLOADS / f'{logo}.png')
    return pipeline.load_brief(clean)


def logo_colours(image: Image.Image, limit: int = 3) -> list[str]:
    """Фирменные цвета из логотипа: самые насыщенные и частые тона, без белого, чёрного и серого."""
    small = image.copy()
    small.thumbnail((160, 160))
    px = np.asarray(small.convert('RGBA'), dtype=np.float64).reshape(-1, 4)
    px = px[px[:, 3] > 128][:, :3] / 255.0
    if len(px) < 20:
        return []
    lab = color.rgb_to_oklab(px)
    chroma, hue = color.chroma(lab), color.hue(lab)
    keep = np.where(chroma > 0.05)[0]
    if len(keep) < 10:
        return []
    bins = (hue[keep] // 15).astype(int) % 24
    weight = np.bincount(bins, weights=chroma[keep], minlength=24)
    found: list[tuple[float, str]] = []
    for b in np.argsort(-weight):
        if len(found) >= limit or weight[b] < 0.04 * weight.sum():
            break
        members = keep[bins == b]
        vivid = members[chroma[members] >= np.quantile(chroma[members], 0.5)]
        centre = lab[vivid].mean(axis=0)
        tone = float(color.hue(centre))
        if any(float(color.hue_distance(tone, t)) < 25 for t, _ in found):
            continue
        found.append((tone, color.to_hex(color.oklab_to_rgb(centre) * 255)))
    return [hx for _, hx in found]


def save_logo(data: dict) -> dict:
    """Принять логотип из браузера: проверить, что это картинка, обрезать поля и сохранить как PNG."""
    try:
        raw = base64.b64decode(str(data.get('data') or ''), validate=True)
    except (binascii.Error, ValueError):
        raise pipeline.BriefError('Файл логотипа повреждён при передаче. Попробуйте ещё раз.')
    if not raw or len(raw) > 3_000_000:
        raise pipeline.BriefError('Логотип: PNG, JPG или WebP размером до 3 МБ.')
    try:
        image = Image.open(io.BytesIO(raw))
        if image.format not in ('PNG', 'JPEG', 'WEBP') or image.width * image.height > 40_000_000:
            raise ValueError(image.format)
        image = image.convert('RGBA')
    except Exception:
        raise pipeline.BriefError('Не удалось прочитать картинку. Нужен PNG, JPG или WebP.')
    image.thumbnail((1200, 1200), Image.LANCZOS)
    box = image.getchannel('A').getbbox()
    if not box:
        raise pipeline.BriefError('Картинка полностью прозрачная.')
    image = image.crop(box)
    key = hashlib.sha256(raw).hexdigest()[:16]
    UPLOADS.mkdir(parents=True, exist_ok=True)
    temp = UPLOADS / f'.{key}-{uuid.uuid4().hex[:8]}.tmp'  # пишем через временный файл: сборка может читать логотип
    image.save(temp, 'PNG')
    temp.replace(UPLOADS / f'{key}.png')
    return {'id': key, 'colours': logo_colours(image), 'width': image.width, 'height': image.height}


def list_presets() -> list[dict]:
    """Пресеты бренда: цвета, логотип и нормы проверки, сохранённые под именем."""
    rows = []
    if PRESETS.is_dir():
        for path in sorted(PRESETS.glob('*.json')):
            try:
                d = json.loads(path.read_text(encoding='utf-8'))
            except (OSError, ValueError):
                continue
            if not isinstance(d, dict):
                continue
            logo_id, kept = d.get('logo_id'), PRESETS / f'{path.stem}.png'
            if isinstance(logo_id, str) and re.fullmatch(r'[0-9a-f]{16}', logo_id) and kept.is_file() \
                    and not (UPLOADS / f'{logo_id}.png').is_file():  # логотип пресета переживает очистку рабочей папки
                UPLOADS.mkdir(parents=True, exist_ok=True)
                temp = UPLOADS / f'.{logo_id}-{uuid.uuid4().hex[:8]}.tmp'
                shutil.copyfile(kept, temp)
                temp.replace(UPLOADS / f'{logo_id}.png')
            rows.append({'id': path.stem, 'name': str(d.get('name') or path.stem), 'palette': d.get('palette') or [],
                         'logo_id': d.get('logo_id'), 'norms': d.get('norms') or {}, 'kicker': d.get('kicker') or '',
                         'quality': d.get('quality') or 'draft', 'file': f'presets/{path.name}'})
    return sorted(rows, key=lambda r: r['name'].lower())


def save_preset(data: dict) -> str:
    """Сохранить пресет как профиль бренда: тот же файл годится для брифа в командной строке и у агента."""
    name = ' '.join(str(data.get('name') or '').split())[:60]
    if not name:
        raise pipeline.BriefError('Дайте пресету название.')
    brief = _brief({**data, 'title': 'пресет', 'style': 1})  # та же проверка цветов и норм, что при сборке
    key = hashlib.sha256(name.lower().encode('utf-8')).hexdigest()[:12]
    PRESETS.mkdir(parents=True, exist_ok=True)
    profile = {'name': name, 'palette': brief['palette'], 'norms': brief['norms'], 'kicker': brief['kicker'],
               'quality': brief['quality']}
    if brief['logo']:
        shutil.copyfile(brief['logo'], PRESETS / f'{key}.png')
        profile.update(logo=f'{key}.png', logo_id=Path(brief['logo']).stem)
    else:
        (PRESETS / f'{key}.png').unlink(missing_ok=True)
    (PRESETS / f'{key}.json').write_text(json.dumps(profile, ensure_ascii=False, indent=2), encoding='utf-8')
    return key


def delete_preset(key) -> None:
    if not isinstance(key, str) or not re.fullmatch(r'[0-9a-f]{12}', key):
        raise pipeline.BriefError('Пресет не найден.')
    for suffix in ('.json', '.png'):
        (PRESETS / f'{key}{suffix}').unlink(missing_ok=True)


def pack_zip(name: str) -> bytes | None:
    """Готовый пакет одним архивом: ролики, обложки, страница и отчёт."""
    folder = PACKS / name
    if not re.fullmatch(r'[A-Za-z0-9._-]+', name) or name in ('.', '..') or not (folder / 'manifest.json').is_file():
        return None
    out = io.BytesIO()
    with zipfile.ZipFile(out, 'w', zipfile.ZIP_STORED) as archive:
        for path in sorted(folder.rglob('*')):
            rel = path.relative_to(folder)
            if path.is_file() and rel.parts[0] != 'assets' and not rel.parts[0].startswith('.'):
                archive.write(path, f'{name}/{rel.as_posix()}')
    return out.getvalue()


def preview(data: dict, fmt: str) -> bytes:
    """Обложка одного формата без кодирования видео: один кадр, перекраска и титры. JPEG."""
    if fmt not in pipeline.FORMATS:
        raise pipeline.BriefError('Неизвестный формат кадра.')
    brief = _brief(data, quality='draft', name='preview')
    study = engine.prepare(brief['style'], WORK)
    grade = None
    if brief['palette']:
        key = (study.number, tuple(brief['palette']), brief['depth'])
        if key not in _GRADES:
            base = pipeline._samples(study, '16x9', brief, [0, 29, 58, 86, 115, 143])
            _GRADES[key] = color.build_grade(base.reshape(-1, 3), brief['palette'], depth=brief['depth'])
        grade = _GRADES[key]
    size, render_size, crop = pipeline._geometry(fmt, brief, 'native')
    try:
        raw = study.frames(render_size[0], render_size[1], study.poster, 1)
    except engine.EngineError:  # стиль не рендерится в этом кадре: вырез из 16:9, как при сборке
        size, render_size, crop = pipeline._geometry(fmt, brief, 'crop')
        raw = study.frames(render_size[0], render_size[1], study.poster, 1)
    frame = np.frombuffer(raw, dtype=np.uint8).reshape(render_size[1], render_size[0], 3).astype(np.float64) / 255.0
    if crop:
        cw, ch, x, y = crop
        frame = frame[y:y + ch, x:x + cw]
    if grade is not None:
        frame = grade.apply(frame)
    image = Image.fromarray((np.clip(frame, 0, 1) * 255 + 0.5).astype(np.uint8)).resize(size, Image.LANCZOS)
    if brief['title']:
        lay = titles.layout(fmt, size[0], size[1], brief['title'], brief['subtitle'], brief['kicker'])
        x0, y0, x1, y1 = lay.bbox
        region = np.asarray(image, dtype=np.float64)[y0:y1, x0:x1].reshape(-1, 3) / 255.0
        target = check.merge_norms(brief['norms'])['contrast_pass'] + 0.5
        text_rgb, scrim, _ = pipeline._pick_text(region, target=target)
        accent = color.parse_hex(brief['palette'][0]) if brief['palette'] else pipeline.WHITE
        layer, _ = titles.render(lay, text_rgb, accent, scrim, brief['logo'])
        image = Image.alpha_composite(image.convert('RGBA'), layer).convert('RGB')
    elif brief['logo']:
        layer, _ = titles.render(titles.Layout(fmt, size), pipeline.WHITE, pipeline.WHITE, None, brief['logo'])
        image = Image.alpha_composite(image.convert('RGBA'), layer).convert('RGB')
    out = io.BytesIO()
    image.save(out, 'JPEG', quality=88)
    return out.getvalue()


_CATALOG: list | None = None
_SPRITE_LOCK = threading.Lock()
SPRITE_COLS, THUMB = 30, (128, 72)


def catalog() -> list[dict]:
    """Все стили каталога: номер, название, преобладающий цвет и настроение."""
    global _CATALOG
    if _CATALOG is None:
        rows = []
        for number in range(1, 631):
            try:
                info = engine.recipe(number)
            except engine.EngineError:
                continue
            if not engine.still(number).is_file():
                continue
            rows.append({'n': number, 'name': info.get('style', ''),
                         'colour': (info.get('visual') or {}).get('colour', ''),
                         'mood': (info.get('recipe') or {}).get('mood', '')})
        _CATALOG = rows
    return _CATALOG


def sprite() -> Path:
    """Один лист с уменьшенными превью всех стилей: глобус грузит одну картинку вместо шестисот."""
    path = WORK / 'catalog-sprite.jpg'
    with _SPRITE_LOCK:
        if not path.is_file():
            rows = catalog()
            sheet = Image.new('RGB', (SPRITE_COLS * THUMB[0], -(-len(rows) // SPRITE_COLS) * THUMB[1]))
            for i, row in enumerate(rows):
                with Image.open(engine.still(row['n'])) as im:
                    tile = im.convert('RGB').resize(THUMB, Image.LANCZOS)
                sheet.paste(tile, ((i % SPRITE_COLS) * THUMB[0], (i // SPRITE_COLS) * THUMB[1]))
            WORK.mkdir(parents=True, exist_ok=True)
            temp = path.with_name('catalog-sprite.tmp.jpg')
            sheet.save(temp, 'JPEG', quality=82)
            temp.replace(path)
    return path


def start_job(data: dict) -> str:
    brief = _brief(data, name='pack')
    job = uuid.uuid4().hex[:12]
    out = PACKS / f'pack-{time.strftime("%Y%m%d-%H%M%S")}-{job[:4]}'
    JOBS[job] = {'state': 'queued', 'log': [], 'pack': None}

    def run():
        try:
            with BUILD:
                JOBS[job]['state'] = 'running'
                pipeline.make_pack(brief, out, work=WORK,
                                   log=lambda *a: JOBS[job]['log'].append(' '.join(str(x) for x in a)))
            report = json.loads((out / 'report.json').read_text(encoding='utf-8'))
            JOBS[job].update(state='done', pack=f'/packs/{out.name}/index.html', zip=f'/api/zip/{out.name}',
                             ok=report['ok'], counts=report['counts'])
        except Exception as error:  # ошибку показываем человеку в интерфейсе
            JOBS[job].update(state='error', error=str(error))

    threading.Thread(target=run, daemon=True).start()
    return job


def recent_packs(limit: int = 8) -> list[dict]:
    rows = []
    if PACKS.is_dir():
        for folder in sorted(PACKS.iterdir(), key=lambda p: p.stat().st_mtime, reverse=True):
            try:  # один старый или битый пакет не должен ломать весь список
                manifest = json.loads((folder / 'manifest.json').read_text(encoding='utf-8'))
                report = json.loads((folder / 'report.json').read_text(encoding='utf-8'))
                first = next(iter(manifest['outputs'].values()))
                row = {'title': manifest['brief']['title'] or manifest['brief']['name'], 'ok': report['ok'],
                       'page': f'/packs/{folder.name}/index.html', 'zip': f'/api/zip/{folder.name}',
                       'poster': f'/packs/{folder.name}/{first["poster"]}', 'style': manifest['style']['number']}
            except (OSError, ValueError, KeyError, TypeError, AttributeError, StopIteration):
                continue
            rows.append(row)
            if len(rows) >= limit:
                break
    return rows


class Handler(BaseHTTPRequestHandler):
    server_version = 'zastavka'

    def log_message(self, *args):  # тишина в терминале
        pass

    def _send(self, code: int, body: bytes, ctype: str, extra: dict | None = None):
        self.send_response(code)
        self.send_header('Content-Type', ctype)
        self.send_header('Content-Length', str(len(body)))
        self.send_header('Cache-Control', 'no-store')
        for key, value in (extra or {}).items():
            self.send_header(key, value)
        self.end_headers()
        if self.command != 'HEAD':
            self.wfile.write(body)

    def _json(self, payload, code: int = 200):
        self._send(code, json.dumps(payload, ensure_ascii=False).encode('utf-8'), 'application/json; charset=utf-8')

    def _local(self) -> bool:
        """Отсекаем обращения не к этому компьютеру (подмена адреса через DNS)."""
        host = (self.headers.get('Host') or '').rsplit(':', 1)[0]
        return host in ('127.0.0.1', 'localhost')

    def _file(self, path: Path):
        ctype = _TYPES.get(path.suffix.lower(), 'application/octet-stream')
        size = path.stat().st_size
        rng = re.fullmatch(r'bytes=(\d*)-(\d*)', self.headers.get('Range') or '')
        if rng and (rng.group(1) or rng.group(2)):  # видео в Safari запрашивается кусками
            start = int(rng.group(1)) if rng.group(1) else max(0, size - int(rng.group(2)))
            end = min(size - 1, int(rng.group(2))) if rng.group(1) and rng.group(2) else size - 1
            if start > end or start >= size:
                return self._send(416, b'', ctype, {'Content-Range': f'bytes */{size}'})
            with path.open('rb') as f:
                f.seek(start)
                body = f.read(end - start + 1)
            return self._send(206, body, ctype, {'Content-Range': f'bytes {start}-{end}/{size}',
                                                 'Accept-Ranges': 'bytes'})
        self._send(200, path.read_bytes(), ctype, {'Accept-Ranges': 'bytes'})

    def do_HEAD(self):
        self.do_GET()

    def do_GET(self):
        if not self._local():
            return self._json({'error': 'Интерфейс доступен только с этого компьютера.'}, 403)
        url = urlparse(self.path)
        path = unquote(url.path)
        try:
            release = atlas.release_root()
            if (path == '/' and release) or path == '/atlas':  # полный каталог установлен: он и есть главный экран
                self.send_response(302)
                self.send_header('Location', '/atlas/')
                self.send_header('Content-Length', '0')
                self.end_headers()
                return None
            if path in ('/', '/studio'):
                return self._send(200, PAGE.encode('utf-8'), 'text/html; charset=utf-8')
            if path == '/bridge.js':
                return self._send(200, atlas.BRIDGE_JS.encode('utf-8'), 'text/javascript; charset=utf-8')
            if path == '/bridge.css':
                return self._send(200, atlas.BRIDGE_CSS.encode('utf-8'), 'text/css; charset=utf-8')
            if path.startswith('/atlas/') and release:
                if path in ('/atlas/', '/atlas/index.html'):
                    return self._send(200, atlas.page(release), 'text/html; charset=utf-8')
                target = (release / path[len('/atlas/'):]).resolve()
                if release in target.parents and target.is_file():
                    return self._file(target)
            if path == '/api/styles':
                params = parse_qs(url.query)
                if params.get('n'):  # один стиль по номеру из полного каталога
                    if not re.fullmatch(r'\d{1,3}', params['n'][0]) or not 1 <= int(params['n'][0]) <= 630:
                        raise pipeline.BriefError('Номер стиля: от 1 до 630.')
                    info = engine.recipe(int(params['n'][0]))
                    return self._json({'styles': [{'n': info['number'], 'name': info.get('style', ''),
                                                   'note': info.get('recipe', {}).get('signature', '')}], 'missed': []})
                query = (params.get('q') or [''])[0].strip()
                if query:
                    text, missed = engine.translate(query)
                    rows = engine.find(text, limit=8) if text else []
                    return self._json({'styles': [{'n': r['n'], 'name': r['name'], 'note': r['signature']}
                                                  for r in rows], 'missed': missed})
                return self._json({'styles': [{'n': n, 'name': engine.recipe(n).get('style', ''), 'note': note}
                                              for n, note in engine.CURATED.items()], 'missed': []})
            if path == '/api/catalog':
                return self._json({'styles': catalog(), 'cols': SPRITE_COLS})
            if path == '/sprite.jpg':
                return self._file(sprite())
            if path == '/api/packs':
                return self._json({'packs': recent_packs()})
            if path == '/api/presets':
                return self._json({'presets': list_presets(), 'defaults': check.merge_norms()})
            match = re.fullmatch(r'/api/zip/([A-Za-z0-9._-]+)', path)
            if match:
                body = pack_zip(match.group(1))
                if body is not None:
                    return self._send(200, body, 'application/zip',
                                      {'Content-Disposition': f'attachment; filename="{match.group(1)}.zip"'})
            match = re.fullmatch(r'/logo/([0-9a-f]{16})\.png', path)
            if match and (UPLOADS / f'{match.group(1)}.png').is_file():
                return self._file(UPLOADS / f'{match.group(1)}.png')
            match = re.fullmatch(r'/api/job/([0-9a-f]{12})', path)
            if match:
                job = JOBS.get(match.group(1))
                return self._json(job, 200) if job else self._json({'error': 'Сборка не найдена.'}, 404)
            match = re.fullmatch(r'/still/(\d{1,3})\.webp', path)
            if match and engine.still(int(match.group(1))).is_file():
                return self._file(engine.still(int(match.group(1))))
            if path.startswith('/packs/'):
                target = (PACKS / path[len('/packs/'):]).resolve()
                if PACKS.resolve() in target.parents and target.is_file():
                    return self._file(target)
            self._json({'error': 'Не найдено.'}, 404)
        except (pipeline.BriefError, engine.EngineError) as error:
            self._json({'error': str(error)}, 400)
        except (BrokenPipeError, ConnectionResetError):
            pass
        except Exception as error:  # последняя сетка: понятный ответ вместо обрыва соединения
            self._json({'error': f'Внутренняя ошибка: {type(error).__name__}. Проверьте данные и повторите.'}, 500)

    def do_POST(self):
        # Только JSON с этого же адреса: чужая страница в браузере не сможет запустить сборку.
        ctype = (self.headers.get('Content-Type') or '').split(';')[0].strip().lower()
        origin = self.headers.get('Origin')
        if (not self._local() or ctype != 'application/json'
                or (origin and urlparse(origin).hostname not in ('127.0.0.1', 'localhost'))):
            return self._json({'error': 'Запрос отклонён.'}, 403)
        url = urlparse(self.path)
        try:
            length = int(self.headers.get('Content-Length') or 0)
            if not 0 < length <= (4_200_000 if url.path == '/api/logo' else 65536):
                return self._json({'error': 'Пустой или слишком большой запрос.'}, 400)
            data = json.loads(self.rfile.read(length).decode('utf-8'))
            if not isinstance(data, dict):
                raise ValueError('ожидался объект')
            if url.path == '/api/preview':
                fmt = (parse_qs(url.query).get('fmt') or ['16x9'])[0]
                return self._send(200, preview(data, fmt), 'image/jpeg')
            if url.path == '/api/make':
                return self._json({'job': start_job(data)})
            if url.path == '/api/logo':
                return self._json(save_logo(data))
            if url.path == '/api/presets':
                return self._json({'id': save_preset(data), 'presets': list_presets()})
            if url.path == '/api/presets/delete':
                delete_preset(data.get('id'))
                return self._json({'presets': list_presets()})
            self._json({'error': 'Не найдено.'}, 404)
        except (pipeline.BriefError, engine.EngineError) as error:
            self._json({'error': str(error)}, 400)
        except (ValueError, UnicodeDecodeError):
            self._json({'error': 'Некорректный запрос.'}, 400)
        except (BrokenPipeError, ConnectionResetError):
            pass
        except Exception as error:  # последняя сетка: понятный ответ вместо обрыва соединения
            self._json({'error': f'Внутренняя ошибка: {type(error).__name__}. Проверьте данные и повторите.'}, 500)


def serve(port: int = 8765, open_browser: bool = True) -> None:
    engine.require_engine()
    server = ThreadingHTTPServer(('127.0.0.1', port), Handler)
    address = f'http://127.0.0.1:{server.server_address[1]}/'
    mode = ('полный каталог стилей с панелью «Заставки»' if atlas.release_root()
            else 'встроенный интерфейс; полный каталог ставится командой ./setup.sh --atlas')
    print(f'Интерфейс «Заставки»: {address} ({mode})\nОстановить: Ctrl+C')
    if open_browser:
        import webbrowser
        threading.Timer(0.4, lambda: webbrowser.open(address)).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print('\nОстановлено.')
    finally:
        server.server_close()


PAGE = r"""<!doctype html>
<html lang="ru"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Заставка</title>
<style>
:root{--bg:#f4f5f7;--card:#fff;--ink:#12161b;--mute:#616b7a;--line:#dfe3e8;--accent:#12161b;--on:#fff;
--ok:#1f8a4c;--bad:#c0362c;--field:#fff}
@media (prefers-color-scheme:dark){:root{--bg:#0e1114;--card:#171b20;--ink:#eef1f4;--mute:#98a2b0;--line:#2a3038;
--accent:#eef1f4;--on:#12161b;--ok:#4cc38a;--bad:#ff7b6e;--field:#0f1317}}
*{box-sizing:border-box}html,body{margin:0}
body{background:var(--bg);color:var(--ink);font:15px/1.5 -apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,Arial,sans-serif}
main{max-width:1320px;margin:0 auto;padding:28px 16px 64px}
header{display:flex;align-items:baseline;gap:14px;flex-wrap:wrap;margin-bottom:22px}
h1{font-size:26px;margin:0;letter-spacing:-.01em}header p{margin:0;color:var(--mute)}
h2{font-size:13px;font-weight:600;letter-spacing:.06em;text-transform:uppercase;color:var(--mute);margin:0 0 10px}
.cols{display:grid;grid-template-columns:minmax(300px,390px) minmax(0,1fr);gap:20px;align-items:start}
@media (max-width:900px){.cols{grid-template-columns:minmax(0,1fr)}}
.card{background:var(--card);border:1px solid var(--line);border-radius:16px;padding:18px}
.card+.card{margin-top:16px}
label{display:block;font-size:13px;color:var(--mute);margin:12px 0 5px}label:first-of-type{margin-top:0}
input[type=text]{width:100%;padding:10px 12px;border:1px solid var(--line);border-radius:10px;background:var(--field);
color:var(--ink);font:inherit}
input[type=text]:focus-visible,button:focus-visible{outline:2px solid var(--accent);outline-offset:2px}
.colours{display:flex;flex-direction:column;gap:8px}
.colour{display:flex;align-items:center;gap:8px}
.colour input[type=color]{width:42px;height:38px;padding:0;border:1px solid var(--line);border-radius:10px;
background:var(--field);cursor:pointer}
.colour input[type=text]{font-family:ui-monospace,Menlo,monospace;text-transform:uppercase}
.ghost{border:1px solid var(--line);background:transparent;color:var(--ink);border-radius:10px;padding:8px 12px;
font:inherit;cursor:pointer;white-space:nowrap}.ghost:hover{border-color:var(--mute)}
.x{width:38px;height:38px;padding:0;flex:none}
.picked{display:flex;align-items:center;gap:12px;margin-bottom:10px}
.picked img{width:112px;aspect-ratio:16/9;object-fit:cover;border-radius:10px;border:1px solid var(--line);flex:none}
.picked b{display:block}.picked span{color:var(--mute);font-size:13px}
.tiles{display:grid;grid-template-columns:repeat(auto-fill,minmax(64px,1fr));gap:6px}
.tile{position:relative;border:2px solid transparent;border-radius:9px;padding:0;background:none;cursor:pointer;
overflow:hidden;aspect-ratio:16/9;display:block}
.tile img{width:100%;height:100%;object-fit:cover;display:block}
.tile[aria-pressed=true]{border-color:var(--accent)}
.search{display:flex;gap:8px;margin-top:10px}
.pills{display:flex;gap:8px;flex-wrap:wrap}
.pills label{margin:0;display:flex;align-items:center;gap:6px;border:1px solid var(--line);border-radius:999px;
padding:6px 12px;color:var(--ink);cursor:pointer;font-size:14px}
.pills input{accent-color:var(--accent)}
.go{width:100%;margin-top:18px;padding:13px 16px;border:0;border-radius:12px;background:var(--accent);color:var(--on);
font-family:inherit;font-size:16px;font-weight:600;line-height:1.2;cursor:pointer}.go[disabled]{opacity:.55;cursor:progress}
.hint{font-size:13px;color:var(--mute);margin:8px 0 0}
.err{color:var(--bad);font-size:13px;margin:8px 0 0;min-height:1.2em}
/* Глобус каталога: тёмная сцена в обеих темах, как витрина */
.atlas{padding:0;overflow:hidden;background:#07090b;border-color:#1c2127;color:#eef1f4}
.atlas .bar{display:flex;align-items:center;gap:10px;flex-wrap:wrap;padding:14px 16px 0}
.atlas h2{margin:0;color:#aab3bf}.atlas .count{color:#6f7985;font-size:13px}
.chips{display:flex;gap:6px;flex-wrap:wrap;margin-left:auto}
.chip{border:1px solid #2a3038;background:transparent;color:#c9d0d8;border-radius:999px;padding:4px 10px;
font:inherit;font-size:13px;cursor:pointer}.chip:hover{border-color:#6f7985}
.chip[aria-pressed=true]{background:#eef1f4;color:#12161b;border-color:#eef1f4}
.stage{position:relative;height:min(70vh,640px);min-height:400px;cursor:grab;touch-action:pan-y;user-select:none;
-webkit-user-select:none;background:radial-gradient(circle at 50% 46%,#1a2027 0,#0b0e11 46%,#07090b 72%)}
.stage.grab{cursor:grabbing}
.stage::after{content:"";position:absolute;inset:0;pointer-events:none;
background:radial-gradient(circle at 50% 50%,transparent 56%,rgba(7,9,11,.82) 88%)}
.globe{position:absolute;left:50%;top:50%;width:0;height:0;transform-style:preserve-3d}
.gcard{position:absolute;left:0;top:0;width:var(--cw);height:var(--ch);margin:calc(var(--ch)/-2) 0 0 calc(var(--cw)/-2);
border-radius:5px;background-image:url(/sprite.jpg);background-repeat:no-repeat;
background-size:calc(var(--cw)*var(--cols)) auto;
background-position:calc(var(--bx)*var(--cw)*-1) calc(var(--by)*var(--ch)*-1);
transform:rotateY(var(--lon)) rotateX(var(--a)) translateZ(var(--r));backface-visibility:hidden;
-webkit-backface-visibility:hidden;cursor:pointer;transition:opacity .25s}
.gcard:hover{transform:rotateY(var(--lon)) rotateX(var(--a)) translateZ(calc(var(--r) + 26px)) scale(1.9)}
.gcard.sel{transform:rotateY(var(--lon)) rotateX(var(--a)) translateZ(calc(var(--r) + 34px)) scale(2.5);
outline:1.5px solid #fff;outline-offset:1px;box-shadow:0 6px 18px rgba(0,0,0,.6)}
.gcard.dim{opacity:.08;pointer-events:none}
.tip{position:absolute;left:16px;bottom:14px;z-index:2;font-size:13px;color:#c9d0d8;pointer-events:none;
background:rgba(7,9,11,.6);padding:4px 10px;border-radius:999px}
.atlas .foot{margin:0;padding:10px 16px 14px;font-size:13px;color:#8b95a2}.atlas a{color:#c9d0d8}
.row{display:flex;gap:14px;align-items:flex-start}
.shot{flex:var(--ar) 1 0;min-width:0}
.shot .frame{position:relative;border-radius:10px;overflow:hidden;background:var(--line);aspect-ratio:var(--ar)}
.shot img{display:block;width:100%;height:100%;object-fit:cover;transition:opacity .2s}
.shot.busy img{opacity:.45}.shot p{margin:6px 0 0;font-size:13px;color:var(--mute)}
@media (max-width:640px){.row{flex-direction:column}.shot{flex:none;width:100%}.shot.tall{max-width:300px}}
.log{font:13px/1.5 ui-monospace,Menlo,monospace;color:var(--mute);white-space:pre-wrap;margin:10px 0 0}
.verdict{display:inline-block;padding:6px 12px;border-radius:999px;font-weight:600;border:1px solid currentColor}
.verdict.ok{color:var(--ok)}.verdict.bad{color:var(--bad)}
iframe{width:100%;height:1500px;border:1px solid var(--line);border-radius:14px;background:var(--card);margin-top:14px}
.recent{display:grid;grid-template-columns:repeat(auto-fill,minmax(150px,1fr));gap:10px}
.recent a{display:block;text-decoration:none;color:inherit;font-size:13px}
.recent img{display:block;width:100%;aspect-ratio:16/9;object-fit:cover;border-radius:8px;border:1px solid var(--line)}
a{color:inherit}
@media (prefers-reduced-motion:reduce){.gcard,.shot img{transition:none}}
</style></head><body><main>
<header><h1>Заставка</h1><p>Бриф → брендированная 3D-заставка в трёх форматах, проверенная по брендбуку</p></header>
<div class="cols">
<form id="form" class="card" autocomplete="off">
  <h2>Текст</h2>
  <label for="title">Заголовок</label><input type="text" id="title" maxlength="120" value="Итоги хакатона агентной разработки">
  <label for="subtitle">Подзаголовок</label><input type="text" id="subtitle" maxlength="160" value="Церемония награждения · декабрь 2026">
  <label for="kicker">Рубрика</label><input type="text" id="kicker" maxlength="60" value="Демо-день">
  <h2 style="margin-top:20px">Цвета бренда</h2>
  <div class="colours" id="colours"></div>
  <button type="button" class="ghost" id="add" style="margin-top:8px">Добавить цвет</button>
  <h2 style="margin-top:20px">Стиль</h2>
  <div class="picked" id="picked"></div>
  <div class="tiles" id="tiles"></div>
  <p class="hint" id="found"></p>
  <div class="search"><input type="text" id="q" placeholder="Опишите картинку: стекло, неон, бумага" aria-label="Описание картинки">
  <button type="button" class="ghost" id="find">Найти</button></div>
  <div class="search"><input type="text" id="num" inputmode="numeric" maxlength="3" placeholder="Номер стиля, 1–630" aria-label="Номер стиля из каталога">
  <button type="button" class="ghost" id="take">Взять</button></div>
  <h2 style="margin-top:20px">Форматы и качество</h2>
  <div class="pills" id="formats">
    <label><input type="checkbox" value="16x9" checked>Слайд 16:9</label>
    <label><input type="checkbox" value="9x16" checked>Сторис 9:16</label>
    <label><input type="checkbox" value="1x1" checked>Пост 1:1</label></div>
  <div class="pills" style="margin-top:8px">
    <label><input type="radio" name="quality" value="draft" checked>Черновик, секунды</label>
    <label><input type="radio" name="quality" value="hd">Full HD, около минуты</label></div>
  <button class="go" id="go" type="submit">Собрать пакет</button>
  <p class="err" id="err" role="alert"></p>
</form>
<div>
  <section class="card atlas">
    <div class="bar"><h2>Каталог стилей</h2><span class="count" id="count"></span><div class="chips" id="chips"></div></div>
    <div class="stage" id="stage" role="group" aria-label="Каталог стилей. Перетащите, чтобы вращать. Нажмите на карточку, чтобы выбрать стиль. С клавиатуры стиль выбирается поиском или по номеру в форме слева.">
      <div class="globe" id="globe"></div><div class="tip" id="tip">Перетащите, чтобы вращать · нажмите на карточку, чтобы примерить стиль</div></div>
    <p class="foot">Нажмите на любую карточку: ниже появится обложка в ваших цветах и с вашим заголовком. Стили и их превью взяты из открытого проекта
    <a href="https://github.com/petergpt/cpp-3d-styles" target="_blank" rel="noopener">cpp-3d-styles</a> (MIT); его
    <a href="https://cpp-3d-styles.petergostev.chatgpt.site/" target="_blank" rel="noopener">полный каталог с роликами</a> открывается отдельно.</p>
  </section>
  <section class="card"><h2>Предпросмотр обложек</h2>
    <div class="row" id="shots"></div>
    <p class="hint">Предпросмотр показывает один кадр. При сборке контраст заголовка проверяется по всему ролику.</p></section>
  <section class="card" id="result" hidden><h2>Сборка</h2><div id="status"></div><div class="log" id="log"></div>
    <div id="pack"></div></section>
  <section class="card" id="recentBox" hidden><h2>Недавние пакеты</h2><div class="recent" id="recent"></div></section>
</div></div></main>
<script>
const $ = id => document.getElementById(id);
const FORMATS = {'16x9': ['Слайд 16:9', 16 / 9], '9x16': ['Сторис 9:16', 9 / 16], '1x1': ['Пост 1:1', 1]};
const TINTS = {Blue: 'Синие', Teal: 'Бирюзовые', Green: 'Зелёные', Gold: 'Золотые', Orange: 'Оранжевые', Red: 'Красные',
  Pink: 'Розовые', Violet: 'Фиолетовые', Neutral: 'Нейтральные'};
const HINT = 'Перетащите, чтобы вращать · нажмите на карточку, чтобы примерить стиль';
const calm = matchMedia('(prefers-reduced-motion: reduce)').matches;
let style = 539, timer = null, seq = 0, shown = [];
let cat = [], byN = new Map(), cards = new Map(), found = null, tint = '';
let rot = {x: 12, y: 0}, vel = {x: 0, y: 0}, target = null, drag = null, over = false;
const colours = ['#21A038', '#0B8A6F', '#C8F169'];
const clamp = v => Math.max(-72, Math.min(72, v));
const wrap = d => ((d + 180) % 360 + 360) % 360 - 180;

function drawColours() {
  $('colours').replaceChildren(...colours.map((value, i) => {
    const row = document.createElement('div'); row.className = 'colour';
    const pick = Object.assign(document.createElement('input'), {type: 'color', value, ariaLabel: 'Цвет ' + (i + 1)});
    const text = Object.assign(document.createElement('input'), {type: 'text', value, maxLength: 7, ariaLabel: 'HEX цвета ' + (i + 1)});
    pick.oninput = () => { colours[i] = text.value = pick.value.toUpperCase(); schedule(); };
    text.oninput = () => { colours[i] = text.value.trim(); if (/^#[0-9a-f]{6}$/i.test(colours[i])) pick.value = colours[i]; schedule(); };
    const del = Object.assign(document.createElement('button'), {type: 'button', className: 'ghost x', textContent: '×', ariaLabel: 'Убрать цвет ' + (i + 1)});
    del.onclick = () => { colours.splice(i, 1); drawColours(); schedule(); };
    row.append(pick, text, del); return row;
  }));
  $('add').hidden = colours.length >= 3;
}
$('add').onclick = () => { colours.push('#2F5BFF'); drawColours(); schedule(); };

function select(n, spin, name) {
  style = n;
  cards.forEach((el, k) => el.classList.toggle('sel', k === n));
  document.querySelectorAll('.tile').forEach(t => t.setAttribute('aria-pressed', +t.dataset.n === n));
  const s = byN.get(n), title = (s && s.name) || name || '';
  const img = Object.assign(document.createElement('img'), {src: '/still/' + n + '.webp', alt: ''});
  const text = document.createElement('div'), b = document.createElement('b'), span = document.createElement('span');
  b.textContent = 'Стиль №' + n; span.textContent = title; text.append(b, span);
  $('picked').replaceChildren(img, text);
  if (spin && s) target = {x: clamp(-s.a), y: -s.lon};
  schedule(0);
}
function drawTiles(list) {
  shown = list;
  $('tiles').replaceChildren(...list.map(s => {
    const b = Object.assign(document.createElement('button'), {type: 'button', className: 'tile', title: '№' + s.n + ' ' + s.name + '. ' + s.note});
    b.dataset.n = s.n; b.setAttribute('aria-pressed', s.n === style); b.setAttribute('aria-label', 'Стиль №' + s.n + ' ' + s.name);
    b.append(Object.assign(document.createElement('img'), {src: '/still/' + s.n + '.webp', alt: '', loading: 'lazy'}));
    b.onclick = () => select(s.n, true, s.name);
    return b;
  }));
}
async function loadStyles(q) {
  const r = await fetch('/api/styles' + (q ? '?q=' + encodeURIComponent(q) : '')); const d = await r.json();
  if (!r.ok) { $('found').textContent = d.error; return null; }
  if (q && !d.styles.length) { $('found').textContent = 'Ничего не нашлось. Попробуйте другие слова: материал, свет, движение.'; return null; }
  $('found').textContent = q ? 'Найдено по описанию и подсвечено на глобусе.' + (d.missed.length ? ' Не поняты слова: ' + d.missed.join(', ') + '.' : '')
    : 'Быстрый выбор: пять стилей, проверенных как фирменные фоны.';
  drawTiles(d.styles); return d.styles;
}
$('find').onclick = async () => {
  const q = $('q').value.trim(), list = await loadStyles(q);
  found = q && list ? new Set(list.map(s => s.n)) : null; dim();
  if (q && list) select(list[0].n, true, list[0].name);
};
$('q').onkeydown = e => { if (e.key === 'Enter') { e.preventDefault(); $('find').click(); } };
$('take').onclick = async () => {
  const r = await fetch('/api/styles?n=' + encodeURIComponent($('num').value.trim())); const d = await r.json();
  if (!r.ok) { $('found').textContent = d.error; return; }
  $('found').textContent = 'Стиль №' + d.styles[0].n + ' взят из каталога. Посмотрите предпросмотр во всех форматах.';
  select(d.styles[0].n, true, d.styles[0].name);
};
$('num').onkeydown = e => { if (e.key === 'Enter') { e.preventDefault(); $('take').click(); } };

// ---- глобус каталога
function dim() { cat.forEach(s => cards.get(s.n).classList.toggle('dim', Boolean((tint && s.colour !== tint) || (found && !found.has(s.n))))); }
function drawChips() {
  const have = new Set(cat.map(s => s.colour)), list = [['', 'Все']].concat(Object.entries(TINTS).filter(([k]) => have.has(k)));
  $('chips').replaceChildren(...list.map(([key, label]) => {
    const b = Object.assign(document.createElement('button'), {type: 'button', className: 'chip', textContent: label});
    b.setAttribute('aria-pressed', key === tint);
    b.onclick = () => { tint = key; drawChips(); dim(); };
    return b;
  }));
}
async function buildGlobe() {
  const d = await (await fetch('/api/catalog')).json(); cat = d.styles;
  const stage = $('stage'), golden = Math.PI * (3 - Math.sqrt(5)), frag = document.createDocumentFragment();
  stage.style.setProperty('--cols', d.cols);
  cat.forEach((s, i) => {
    const y = 1 - (i + 0.5) * 2 / cat.length;
    s.a = Math.asin(y) * 180 / Math.PI; s.lon = wrap(i * golden * 180 / Math.PI); byN.set(s.n, s);
    const el = document.createElement('div'); el.className = 'gcard'; el.dataset.n = s.n;
    el.style.cssText = `--lon:${s.lon.toFixed(2)}deg;--a:${s.a.toFixed(2)}deg;--bx:${i % d.cols};--by:${Math.floor(i / d.cols)}`;
    cards.set(s.n, el); frag.append(el);
  });
  $('globe').append(frag); $('count').textContent = cat.length + ' стилей'; drawChips();
  const s = byN.get(style); if (s) { rot = {x: clamp(-s.a), y: -s.lon}; cards.get(style).classList.add('sel'); select(style, false); }
}
function size() {
  const stage = $('stage'), r = Math.min(stage.clientWidth, stage.clientHeight) * 0.455;
  stage.style.setProperty('--r', r + 'px'); stage.style.setProperty('--cw', r * 0.142 + 'px');
  stage.style.setProperty('--ch', r * 0.142 * 0.5625 + 'px'); stage.style.perspective = r * 4.2 + 'px';
}
function frame() {
  if (target) {
    const dy = wrap(target.y - rot.y), dx = target.x - rot.x;
    rot.y += dy * 0.12; rot.x += dx * 0.12; if (Math.abs(dy) < 0.15 && Math.abs(dx) < 0.15) target = null;
  } else if (!drag) {
    rot.y += vel.y; rot.x = clamp(rot.x + vel.x); vel.x *= 0.93;
    vel.y = (over || calm) ? vel.y * 0.93 : vel.y + (0.05 - vel.y) * 0.05;
  }
  $('globe').style.transform = `rotateX(${rot.x.toFixed(2)}deg) rotateY(${rot.y.toFixed(2)}deg)`;
  requestAnimationFrame(frame);
}
(() => {
  const stage = $('stage');
  stage.addEventListener('pointerdown', e => {
    drag = {x: e.clientX, y: e.clientY, moved: 0, n: e.target.dataset ? e.target.dataset.n : null}; target = null;
    stage.setPointerCapture(e.pointerId); stage.classList.add('grab');
  });
  stage.addEventListener('pointermove', e => {
    if (!drag) {
      const n = e.target.dataset ? +e.target.dataset.n : 0, s = byN.get(n);
      $('tip').textContent = s ? '№' + s.n + ' · ' + s.name : HINT; return;
    }
    const dx = e.clientX - drag.x, dy = e.clientY - drag.y; drag.x = e.clientX; drag.y = e.clientY;
    drag.moved += Math.abs(dx) + Math.abs(dy);
    rot.y += dx * 0.28; rot.x = clamp(rot.x - dy * 0.28); vel = {x: -dy * 0.28, y: dx * 0.28};
  });
  const drop = e => {
    if (drag && drag.moved < 6 && drag.n && e.type === 'pointerup') { vel = {x: 0, y: 0}; select(+drag.n, false); }
    drag = null; stage.classList.remove('grab');
  };
  stage.addEventListener('pointerup', drop); stage.addEventListener('pointercancel', drop);
  stage.addEventListener('pointerenter', () => { over = true; });
  stage.addEventListener('pointerleave', () => { over = false; $('tip').textContent = HINT; });
  new ResizeObserver(size).observe(stage); size();
})();

// ---- предпросмотр и сборка
function formats() { return [...document.querySelectorAll('#formats input:checked')].map(i => i.value); }
function brief() {
  return {title: $('title').value, subtitle: $('subtitle').value, kicker: $('kicker').value, palette: colours.filter(Boolean),
    style, formats: formats(), quality: document.querySelector('input[name=quality]:checked').value};
}
function drawShots() {
  $('shots').replaceChildren(...formats().map(f => {
    const d = document.createElement('div'); d.className = 'shot busy' + (f === '9x16' ? ' tall' : ''); d.id = 'shot-' + f;
    d.style.setProperty('--ar', FORMATS[f][1]);
    d.innerHTML = `<div class="frame"><img alt="Предпросмотр: ${FORMATS[f][0]}"></div><p>${FORMATS[f][0]}</p>`; return d;
  }));
}
function schedule(delay = 450) { clearTimeout(timer); timer = setTimeout(refresh, delay); }
async function refresh() {
  const mine = ++seq, body = JSON.stringify(brief());
  if (!document.querySelector('.shot')) drawShots();
  $('err').textContent = formats().length ? '' : 'Выберите хотя бы один формат.';
  for (const f of formats()) {
    const box = $('shot-' + f); if (!box) continue; box.classList.add('busy');
    try {
      const r = await fetch('/api/preview?fmt=' + f, {method: 'POST', headers: {'Content-Type': 'application/json'}, body});
      if (mine !== seq) return;
      if (!r.ok) { $('err').textContent = (await r.json()).error; return; }
      const img = box.querySelector('img'), old = img.src; img.src = URL.createObjectURL(await r.blob());
      if (old.startsWith('blob:')) URL.revokeObjectURL(old); box.classList.remove('busy');
    } catch (e) { $('err').textContent = 'Нет связи с программой. Она запущена?'; return; }
  }
}
$('form').addEventListener('input', e => { if (e.target.closest('#formats')) drawShots(); if (!['q', 'num'].includes(e.target.id)) schedule(); });

$('form').onsubmit = async e => {
  e.preventDefault(); $('err').textContent = '';
  const r = await fetch('/api/make', {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(brief())});
  const d = await r.json(); if (!r.ok) { $('err').textContent = d.error; return; }
  $('go').disabled = true; $('go').textContent = 'Собираю…'; $('result').hidden = false; $('pack').replaceChildren();
  $('status').textContent = 'Рендер и кодирование роликов'; $('log').textContent = '';
  $('result').scrollIntoView({behavior: calm ? 'auto' : 'smooth', block: 'start'});
  const poll = setInterval(async () => {
    const j = await (await fetch('/api/job/' + d.job)).json(); $('log').textContent = (j.log || []).join('\n');
    if (j.state === 'queued') $('status').textContent = 'В очереди: идёт другая сборка';
    if (j.state !== 'done' && j.state !== 'error') return;
    clearInterval(poll); $('go').disabled = false; $('go').textContent = 'Собрать пакет';
    if (j.state === 'error') { $('status').innerHTML = '<span class="verdict bad">Сборка не удалась</span>'; $('log').textContent += '\n' + j.error; return; }
    $('status').innerHTML = j.ok ? '<span class="verdict ok">Проверка пройдена</span>' : '<span class="verdict bad">Есть замечания: пакет нельзя публиковать</span>';
    $('pack').innerHTML = `<p class="hint"><a href="${j.pack}" target="_blank" rel="noopener">Открыть страницу пакета в новой вкладке</a></p><iframe src="${j.pack}" title="Страница пакета"></iframe>`;
    loadRecent();
  }, 700);
};
async function loadRecent() {
  const d = await (await fetch('/api/packs')).json(); $('recentBox').hidden = !d.packs.length;
  $('recent').replaceChildren(...d.packs.map(p => {
    const a = Object.assign(document.createElement('a'), {href: p.page, target: '_blank', rel: 'noopener'});
    const img = Object.assign(document.createElement('img'), {src: p.poster, alt: '', loading: 'lazy'});
    const t = document.createElement('span'); t.textContent = (p.ok ? '' : 'С замечаниями · ') + p.title; a.append(img, t); return a;
  }));
}
drawColours(); drawShots(); select(style, false, 'Mesh gradient abstraction'); loadStyles(''); loadRecent(); buildGlobe(); requestAnimationFrame(frame);
</script></body></html>
"""
