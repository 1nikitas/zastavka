"""Сборка пакета заставок: бриф → стиль → перекраска → титры → три формата → проверка."""
from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess as sp
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np

from . import __version__, check, color, engine, pack, titles

# формат: подпись, (выходной размер, размер рендера) для чистового и чернового качества, размер проб
FORMATS = {
    '16x9': dict(label='Слайд, 16:9', hd=((1920, 1080), (1920, 1080)), draft=((960, 540), (960, 540)),
                 sample=(384, 216)),
    '9x16': dict(label='Сторис, 9:16', hd=((1080, 1920), (1152, 2048)),
                 draft=((540, 960), (576, 1024)), sample=(288, 512)),
    '1x1': dict(label='Пост, 1:1', hd=((1080, 1080), (1088, 1088)), draft=((540, 540), (544, 544)),
                sample=(320, 320)),
}
INK, WHITE = (11, 15, 20), (255, 255, 255)
TARGET_CONTRAST = 5.0  # целимся с запасом, норма проверки 4.5


class BriefError(ValueError):
    pass


def read_brief(path) -> dict:
    """Прочитать бриф и подставить профиль бренда: палитру, шрифты и логотип задают один раз."""
    path = Path(path)
    data = json.loads(path.read_text(encoding='utf-8'))
    brand = data.pop('brand', None)
    if brand:
        found = next((c for c in (Path(brand), path.parent / brand, engine.ROOT / brand) if c.is_file()), None)
        if not found:
            raise BriefError(f'Не найден профиль бренда: {brand}')
        profile = json.loads(found.read_text(encoding='utf-8'))
        for key in ('palette', 'font', 'font_regular', 'logo', 'norms'):
            if profile.get(key) and not data.get(key):
                value = profile[key]
                if key not in ('palette', 'norms') and not Path(value).is_absolute():
                    value = str(found.parent / value)
                data[key] = value
        if isinstance(profile.get('norms'), dict) and isinstance(data.get('norms'), dict):
            data['norms'] = {**profile['norms'], **data['norms']}  # нормы брифа уточняют нормы бренда по ключам
    return data


def load_brief(source) -> dict:
    data = dict(source) if isinstance(source, dict) else read_brief(source)

    def listing(key):
        value = data.get(key)
        if value is None or value == '':
            return []
        if not isinstance(value, (list, tuple)):
            raise BriefError(f'Поле {key}: список значений.')
        return list(value)

    brief = {
        'name': str(data.get('name') or 'zastavka').strip(),
        'title': str(data.get('title') or '').strip(),
        'subtitle': str(data.get('subtitle') or '').strip(),
        'kicker': str(data.get('kicker') or '').strip(),
        'palette': listing('palette'),
        'style': data.get('style'),
        'query': str(data.get('query') or '').strip(),
        'formats': listing('formats') or list(FORMATS),
        'quality': data.get('quality') or 'hd',
        'frames': data.get('frames'),
        'reframe': data.get('reframe') or 'native',
        'focus': data.get('focus'),
        'depth': data.get('depth'),
        'logo': data.get('logo'),
        'font': data.get('font'),
        'font_regular': data.get('font_regular'),
        'norms': data.get('norms') or {},
    }
    for key, limit in (('title', 200), ('subtitle', 400), ('kicker', 100)):
        if len(brief[key]) > limit:
            raise BriefError(f'Поле {key}: не длиннее {limit} символов.')
    if len(brief['palette']) > 12:
        raise BriefError('Палитра: не больше 12 цветов.')
    try:  # нормы проверки бренд задаёт под себя; здесь остаются только отличия от умолчаний
        if not isinstance(brief['norms'], dict):
            raise ValueError('Поле norms: объект с нормами проверки.')
        effective = check.merge_norms(brief['norms'])
        brief['norms'] = {key: effective[key] for key in check.NORM_LIMITS if key in brief['norms']}
    except ValueError as e:
        raise BriefError(str(e))
    try:  # палитру приводим к виду #RRGGBB: так она попадает в отчёт и на страницу пакета
        brief['palette'] = [color.to_hex(color.parse_hex(c)) for c in brief['palette']]
    except (ValueError, TypeError) as e:
        raise BriefError(str(e))
    try:
        brief['frames'] = engine.STUDY_FRAMES if brief['frames'] is None else int(brief['frames'])
        brief['focus'] = 0.5 if brief['focus'] is None else float(brief['focus'])
        brief['depth'] = 0.35 if brief['depth'] is None else float(brief['depth'])
        if brief['style'] is not None and brief['style'] != '':
            brief['style'] = int(brief['style'])
        else:
            brief['style'] = None
    except (ValueError, TypeError, OverflowError):
        raise BriefError('Поля style, frames, focus и depth должны быть числами.')
    if not 0 <= brief['depth'] <= 1:
        raise BriefError('Поле depth: от 0 (светлота сцены не меняется) до 1.')
    if not brief['title']:  # заголовка нет: главным текстом становится подзаголовок или рубрика
        brief['title'], brief['subtitle'] = brief['subtitle'], ''
    if not brief['title']:
        brief['title'], brief['kicker'] = brief['kicker'], ''
    unknown = [str(f) for f in brief['formats'] if not isinstance(f, str) or f not in FORMATS]
    brief['formats'] = [f for f in dict.fromkeys(f for f in brief['formats'] if isinstance(f, str))]  # без дублей
    if unknown:
        raise BriefError(f'Неизвестные форматы: {", ".join(unknown)}. Доступны: {", ".join(FORMATS)}.')
    if brief['quality'] not in ('hd', 'draft'):
        raise BriefError('Поле quality: hd или draft.')
    if brief['reframe'] not in ('native', 'crop'):
        raise BriefError('Поле reframe: native (сцена пересчитывается под кадр) или crop (вырез из 16:9).')
    if not 1 <= brief['frames'] <= engine.STUDY_FRAMES:
        raise BriefError(f'Поле frames: от 1 до {engine.STUDY_FRAMES}.')
    if not 0 <= brief['focus'] <= 1:
        raise BriefError('Поле focus: от 0 (левый край) до 1 (правый край).')
    if brief['style'] is None and not brief['query']:
        raise BriefError('Укажите номер стиля в поле style или описание картинки в поле query.')
    if brief['logo'] and not Path(brief['logo']).is_file():
        raise BriefError(f'Не найден файл логотипа: {brief["logo"]}')
    return brief


def choose_style(brief: dict, log) -> tuple[int, list[dict]]:
    if brief['style'] is not None:
        return int(brief['style']), []
    query, missed = engine.translate(brief['query'])
    if missed:
        log(f'  слова вне словаря пропущены: {", ".join(missed)}')
    if not query:
        raise BriefError('В запросе не осталось слов для поиска. Опишите картинку проще или укажите номер стиля.')
    found = engine.find(query, limit=3, simple=True) or engine.find(query, limit=3)
    if not found:
        raise BriefError(f'По запросу «{brief["query"]}» стили не найдены.')
    return int(found[0]['n']), found


def _geometry(fmt: str, brief: dict, mode: str):
    """Размер выхода, размер рендера и вырез (для режима crop)."""
    out, native = FORMATS[fmt][brief['quality']]
    if mode == 'native' or fmt == '16x9':
        return out, native, None
    rw = -(-(out[1] * 16 // 9) // 32) * 32
    rh = rw * 9 // 16
    cw = int(rh * out[0] / out[1]) // 2 * 2
    x = int((rw - cw) * brief['focus']) // 2 * 2
    return out, (rw, rh), (cw, rh, x, 0)


def _sample_size(fmt: str, brief: dict, mode: str):
    if mode == 'native' or fmt == '16x9':
        return FORMATS[fmt]['sample'], None
    out = FORMATS[fmt][brief['quality']][0]
    rw, rh = 512, 288
    cw = int(rh * out[0] / out[1]) // 2 * 2
    x = int((rw - cw) * brief['focus']) // 2 * 2
    return (rw, rh), (cw, rh, x, 0)


def _samples(study, fmt: str, brief: dict, indexes: list[int], mode: str = 'native') -> np.ndarray:
    (w, h), crop = _sample_size(fmt, brief, mode)
    with ThreadPoolExecutor(max_workers=len(indexes)) as pool:
        raw = list(pool.map(lambda i: study.frames(w, h, i, 1), indexes))
    arr = np.frombuffer(b''.join(raw), dtype=np.uint8).reshape(len(indexes), h, w, 3).astype(np.float64) / 255.0
    if crop:
        cw, ch, x, y = crop
        arr = arr[:, y:y + ch, x:x + cw]
    return arr


def _pick_text(pixels: np.ndarray, boost: float = 0.0, target: float = TARGET_CONTRAST):
    """Выбрать цвет текста и при необходимости подложку. pixels: фон под текстом, float rgb (N, 3).

    boost > 0 означает, что готовый ролик не прошёл проверку контраста: подложка обязательна и плотнее.
    Пробы мельче итогового кадра и сглаживают тонкие тёмные детали, поэтому край берём строже, чем в проверке.
    """
    def worst(text_rgb, px):
        lum = color.luminance(px)
        t = float(color.luminance(np.array(text_rgb) / 255.0))
        edge = float(np.quantile(lum, 0.995)) if t > 0.5 else float(np.quantile(lum, 0.005))
        return color.contrast(t, edge)

    options = [(worst(WHITE, pixels), WHITE), (worst(INK, pixels), INK)]
    ratio, text = max(options, key=lambda o: o[0])
    if ratio >= target and not boost:
        return text, None, ratio
    # Фон пёстрый, ни один цвет не читается сам. Текст выбираем по преобладающему тону фона,
    # подложку берём в тон фона: так она сливается с кадром, а не ложится плашкой.
    text = INK if float(np.median(color.luminance(pixels))) > 0.18 else WHITE
    plate = INK if text == WHITE else WHITE
    base = np.array(plate) / 255.0
    for alpha in np.arange(0.25, 0.951, 0.05):
        ratio = worst(text, pixels * (1 - alpha) + base * alpha)
        if ratio >= target:
            break
    alpha = min(0.95, float(alpha) + boost)
    return text, (round(alpha, 2), plate), worst(text, pixels * (1 - alpha) + base * alpha)


def _graph(lut: bool, crop, out, overlay: bool, final: str) -> str:
    chain = []
    if lut:
        chain.append('lut3d=file=grade.cube:interp=tetrahedral')
    if crop:
        chain.append('crop={}:{}:{}:{}'.format(*crop))
    chain.append(f'scale={out[0]}:{out[1]}:flags=lanczos')
    graph = f'[0:v]{",".join(chain)}[bg];'
    graph += '[bg][1:v]overlay=0:0:format=rgb[cmp];[cmp]' if overlay else '[bg]'
    return graph + final + '[v]'


_YUV = 'scale=out_color_matrix=bt709:out_range=tv,format=yuv420p'
_TAGS = ['-colorspace', 'bt709', '-color_trc', 'bt709', '-color_primaries', 'bt709']


def _ffmpeg(args, cwd=None, stdin=None):
    run = sp.run(['ffmpeg', '-hide_banner', '-nostdin', '-loglevel', 'error', '-y'] + args,
                 cwd=cwd, stdin=stdin, capture_output=True)
    if run.returncode:
        raise RuntimeError('FFmpeg: ' + run.stderr.decode(errors='replace').strip()[-800:])


def _render_piece(study, render_size, start, count, tmp: Path, graph: str, overlay: bool, target: list[str]):
    rw, rh = render_size
    args = ['-f', 'rawvideo', '-pix_fmt', 'rgb24', '-s', f'{rw}x{rh}', '-framerate', str(engine.FPS), '-i', 'pipe:0']
    if overlay:
        args += ['-i', 'overlay.png']
    args += ['-filter_complex', graph, '-map', '[v]', '-an'] + target
    with sp.Popen(study.command(rw, rh, start, count), stdout=sp.PIPE, cwd=study.folder) as renderer:
        try:
            run = sp.run(['ffmpeg', '-hide_banner', '-loglevel', 'error', '-y'] + args, cwd=tmp,
                         stdin=renderer.stdout, capture_output=True)
        finally:
            renderer.stdout.close()
        code = renderer.wait()
    if code or run.returncode:
        raise RuntimeError(f'Рендер кадров {start}…{start + count - 1} не удался: '
                           + run.stderr.decode(errors='replace').strip()[-600:])


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def make_pack(source, out: Path, work: Path | None = None, jobs: int | None = None, log=print) -> dict:
    """Собрать пакет. Возвращает манифест; отчёт проверки лежит в out/report.json."""
    started = time.time()
    brief = load_brief(source)
    out = Path(out)
    if out.exists() and (not out.is_dir() or any(out.iterdir())):
        raise BriefError(f'Папка {out} уже существует и не пуста. Укажите новую папку.')
    work = Path(work or engine.ROOT / '.work')
    jobs = jobs or min(os.cpu_count() or 4, 12)
    timings = {}
    norms = check.merge_norms(brief['norms'])  # генератор целится в нормы бренда, а не в умолчания

    t0 = time.time()
    number, candidates = choose_style(brief, log)
    study = engine.prepare(number, work)
    timings['style_s'] = round(time.time() - t0, 2)
    log(f'Стиль №{study.number} «{study.name}» готов к рендеру')

    for sub in ('video', 'posters', 'assets'):
        (out / sub).mkdir(parents=True, exist_ok=True)

    frames = brief['frames']
    idx = sorted({min(frames - 1, round(i * (frames - 1) / 5)) for i in range(6)})
    t0 = time.time()
    grade = None
    if brief['palette']:
        base = _samples(study, '16x9', brief, idx)
        grade = color.build_grade(base.reshape(-1, 3), brief['palette'], depth=brief['depth'])
        if grade is None:
            log('  перекраска пропущена: в сцене или палитре нет цветных оттенков')
        else:
            (out / 'assets' / 'grade.cube').write_text(grade.cube(), encoding='ascii')
    accent = color.parse_hex(brief['palette'][0]) if brief['palette'] else WHITE
    timings['grade_s'] = round(time.time() - t0, 2)

    outputs, text_info = {}, {}
    poster_frame = min(study.poster, frames - 1)

    def build(fmt: str, mode: str, boost: float = 0.0) -> None:
        t0 = time.time()
        size, render_size, crop = _geometry(fmt, brief, mode)
        study.frames(render_size[0], render_size[1], poster_frame, 1)  # стиль держит этот кадр?
        overlay = bool(brief['title'] or brief['logo'])
        info = None
        if overlay and not brief['title']:  # только логотип: текста и подложки нет, проверять контраст нечего
            layer, _ = titles.render(titles.Layout(fmt, size), WHITE, accent, None, brief['logo'])
            layer.save(out / 'assets' / f'overlay_{fmt}.png')
        elif overlay:
            lay = titles.layout(fmt, size[0], size[1], brief['title'], brief['subtitle'], brief['kicker'],
                                brief['font'], brief['font_regular'])
            probe = _samples(study, fmt, brief, idx, mode)
            if grade is not None:
                probe = grade.apply(probe)
            sh, sw = probe.shape[1:3]
            bx0, by0, bx1, by1 = lay.bbox
            region = probe[:, max(0, int(by0 * sh / size[1])):max(1, int(np.ceil(by1 * sh / size[1]))),
                           max(0, int(bx0 * sw / size[0])):max(1, int(np.ceil(bx1 * sw / size[0])))]
            text_rgb, scrim, _ = _pick_text(region.reshape(-1, 3), boost, norms['contrast_pass'] + 0.5)
            layer, mask = titles.render(lay, text_rgb, accent, scrim, brief['logo'])
            layer.save(out / 'assets' / f'overlay_{fmt}.png')
            mask.save(out / 'assets' / f'mask_{fmt}.png')
            info = {'bbox': list(lay.bbox), 'text': color.to_hex(text_rgb), 'title_px': lay.title_px,
                    'scrim': {'alpha': scrim[0], 'colour': color.to_hex(scrim[1])} if scrim else None}

        with tempfile.TemporaryDirectory(dir=out, prefix='.render-') as temp:
            tmp = Path(temp)
            if grade is not None:
                shutil.copy(out / 'assets' / 'grade.cube', tmp / 'grade.cube')
            if overlay:
                shutil.copy(out / 'assets' / f'overlay_{fmt}.png', tmp / 'overlay.png')
            lut = grade is not None
            crf, preset = ('17', 'medium') if brief['quality'] == 'hd' else ('21', 'veryfast')
            step = max(1, -(-frames // jobs))
            pieces = [(s, min(step, frames - s)) for s in range(0, frames, step)]
            video_graph = _graph(lut, crop, size, overlay, _YUV)

            def piece(args):
                n, (start, count) = args
                _render_piece(study, render_size, start, count, tmp, video_graph, overlay,
                              ['-c:v', 'libx264', '-preset', preset, '-crf', crf, '-g', str(engine.FPS),
                               '-threads', '2'] + _TAGS + [f'part_{n:03}.mp4'])

            with ThreadPoolExecutor(max_workers=jobs) as pool:
                list(pool.map(piece, enumerate(pieces)))
            (tmp / 'parts.txt').write_text(''.join(f"file 'part_{n:03}.mp4'\n" for n in range(len(pieces))))
            video = out / 'video' / f'{fmt}.mp4'
            _ffmpeg(['-f', 'concat', '-safe', '0', '-i', 'parts.txt', '-c', 'copy', '-movflags', '+faststart',
                     '-metadata', f'title={brief["title"] or brief["name"]}', str(video.resolve())], cwd=tmp)
            poster = out / 'posters' / f'{fmt}.png'
            _render_piece(study, render_size, poster_frame, 1, tmp, _graph(lut, crop, size, overlay, 'format=rgb24'),
                          overlay, ['-frames:v', '1', str(poster.resolve())])
        if info:
            text_info[fmt] = info
        outputs[fmt] = {'label': FORMATS[fmt]['label'], 'video': f'video/{fmt}.mp4', 'poster': f'posters/{fmt}.png',
                        'width': size[0], 'height': size[1], 'frames': frames, 'reframe': mode,
                        'render_s': round(time.time() - t0, 2), 'bytes': video.stat().st_size,
                        'sha256': _sha256(video)}
        log(f'  {fmt}: {size[0]}×{size[1]}, {outputs[fmt]["render_s"]} с'
            + (' (вырез из 16:9)' if mode == 'crop' and fmt != '16x9' else ''))

    def readable(fmt: str) -> bool:
        """Проверить контраст текста по готовому ролику, а не по пробам."""
        if fmt not in text_info:
            return True
        item = check.check_contrast(out / 'video' / f'{fmt}.mp4', frames, text_info[fmt]['bbox'],
                                    out / 'assets' / f'mask_{fmt}.png', text_info[fmt]['text'], 'contrast', norms)
        return item['status'] in (check.PASS, check.SKIP)

    for fmt in brief['formats']:
        mode = 'native' if fmt == '16x9' else brief['reframe']
        try:
            build(fmt, mode)
        except (RuntimeError, sp.CalledProcessError) as error:
            if mode != 'native' or fmt == '16x9':
                raise
            # Часть стилей рассчитана только на горизонтальный кадр: берём вырез из 16:9.
            log(f'  {fmt}: стиль не рендерится в этом кадре ({type(error).__name__}), беру вырез из 16:9')
            mode = 'crop'
            build(fmt, mode)
        for boost in (0.2, 0.4):
            if readable(fmt):
                break
            log(f'  {fmt}: текст читается плохо, усиливаю подложку и собираю заново')
            build(fmt, mode, boost)
            outputs[fmt]['contrast_retries'] = outputs[fmt].get('contrast_retries', 0) + (1 if boost == 0.2 else 2)

    t0 = time.time()
    extras = {}
    lead = '16x9' if '16x9' in outputs else brief['formats'][0]
    src = str((out / outputs[lead]['video']).resolve())
    if frames >= 24:
        loop = out / 'video' / f'loop_{lead}.mp4'
        _ffmpeg(['-i', src, '-filter_complex', '[0:v]split[a][b];[b]reverse[r];[a][r]concat=n=2:v=1:a=0[v]',
                 '-map', '[v]', '-an', '-c:v', 'libx264', '-preset', 'medium', '-crf', '18', '-pix_fmt', 'yuv420p',
                 '-g', str(engine.FPS)] + _TAGS + ['-movflags', '+faststart', str(loop.resolve())])
        extras['loop'] = f'video/loop_{lead}.mp4'
        gif = out / 'video' / 'preview.gif'
        _ffmpeg(['-i', src, '-filter_complex',
                 '[0:v]fps=12,scale=480:-2:flags=lanczos,split[a][b];[a]palettegen=max_colors=128[p];'
                 '[b][p]paletteuse=dither=bayer:bayer_scale=4[v]', '-map', '[v]', str(gif.resolve())])
        extras['gif'] = 'video/preview.gif'
    timings['extras_s'] = round(time.time() - t0, 2)

    manifest = {
        'tool': {'name': 'zastavka', 'version': __version__},
        'engine': {'project': 'cpp-3d-styles', 'license': 'MIT', 'commit': engine.engine_commit()},
        'created': time.strftime('%Y-%m-%dT%H:%M:%S%z'),
        'brief': brief,
        'style': {'number': study.number, 'code': study.code, 'name': study.name, 'poster_frame': poster_frame,
                  'candidates': candidates},
        'graded': grade is not None,
        'outputs': outputs, 'extras': extras, 'text': text_info,
        'timings': timings,
    }
    (out / 'brief.json').write_text(json.dumps(brief, ensure_ascii=False, indent=2), encoding='utf-8')
    (out / 'manifest.json').write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding='utf-8')

    t0 = time.time()
    report = check.check_pack(out)
    manifest['timings']['check_s'] = round(time.time() - t0, 2)
    manifest['timings']['total_s'] = round(time.time() - started, 2)
    (out / 'manifest.json').write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding='utf-8')
    pack.write(out, manifest, report)
    log(f'Пакет готов за {manifest["timings"]["total_s"]} с: {out / "index.html"}')
    return manifest
