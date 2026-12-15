"""Проверка готовых роликов по брендбуку и техническим требованиям.

Проверка работает по итоговым файлам, а не по настройкам сборки, поэтому годится
и для роликов, сделанных где угодно: `zastavka check --video ролик.mp4 --palette ...`.
"""
from __future__ import annotations

import json
import subprocess as sp
from pathlib import Path

import numpy as np
from PIL import Image, ImageFilter

from . import color, titles

NORMS = {
    'gamut_pass': 0.85,     # доля цветных пикселей в гамме бренда
    'gamut_warn': 0.60,
    'hue_tolerance': 25.0,  # допуск по тону вокруг фирменного цвета, градусы
    'contrast_pass': 4.5,   # WCAG AA для обычного текста
    'contrast_warn': 3.0,   # WCAG AA для крупного текста
    'max_mb': 25.0,
    'flat_std': 0.01,
}
# Нормы, которые бренд задаёт под себя (в брифе, профиле бренда или пресете), и их допустимые границы.
NORM_LIMITS = {'gamut_pass': (0.3, 1.0), 'hue_tolerance': (10.0, 60.0), 'contrast_pass': (2.0, 12.0),
               'max_mb': (0.5, 500.0)}
NORM_NAMES = {'gamut_pass': 'доля фирменной гаммы', 'hue_tolerance': 'допуск по тону',
              'contrast_pass': 'контраст текста', 'max_mb': 'вес ролика'}


def merge_norms(custom: dict | None = None) -> dict:
    """Нормы по умолчанию с поправками бренда. Неверные значения отклоняются с понятным сообщением."""
    norms = dict(NORMS)
    for key, value in (custom or {}).items():
        if key not in NORM_LIMITS:
            raise ValueError(f'Неизвестная норма проверки: {key}. Доступны: {", ".join(NORM_LIMITS)}.')
        try:
            if isinstance(value, bool):
                raise TypeError
            value = float(value.replace(',', '.') if isinstance(value, str) else value)
        except (TypeError, ValueError, OverflowError):
            raise ValueError(f'Норма «{NORM_NAMES[key]}» должна быть числом.')
        low, high = NORM_LIMITS[key]
        if not low <= value <= high:
            raise ValueError(f'Норма «{NORM_NAMES[key]}»: от {low:g} до {high:g}.')
        norms[key] = value
    norms['gamut_warn'] = max(0.0, norms['gamut_pass'] - 0.25)
    norms['contrast_warn'] = min(3.0, norms['contrast_pass'])
    return norms
PASS, WARN, FAIL, SKIP, INFO = 'pass', 'warn', 'fail', 'skip', 'info'


def probe(path: Path) -> dict:
    raw = sp.check_output(['ffprobe', '-v', 'error', '-select_streams', 'v:0', '-count_frames', '-show_streams',
                           '-of', 'json', str(Path(path).resolve())])
    s = json.loads(raw)['streams'][0]
    num, den = s['r_frame_rate'].split('/')
    return {'width': s['width'], 'height': s['height'], 'fps': round(int(num) / int(den), 3),
            'frames': int(s.get('nb_read_frames') or s.get('nb_frames') or 0), 'codec': s['codec_name'],
            'pix_fmt': s['pix_fmt']}


def grab(path: Path, indexes: list[int], size: tuple[int, int], crop=None) -> np.ndarray:
    """Кадры с номерами indexes как float rgb (n, h, w, 3). size — размер после выреза и масштаба."""
    select = '+'.join(f'eq(n\\,{i})' for i in indexes)
    vf = f"select='{select}'"
    if crop:
        vf += ',crop={}:{}:{}:{}'.format(*crop)
    vf += f',scale={size[0]}:{size[1]}:flags=area'
    raw = sp.check_output(['ffmpeg', '-v', 'error', '-i', str(Path(path).resolve()), '-vf', vf, '-fps_mode', 'passthrough',
                           '-f', 'rawvideo', '-pix_fmt', 'rgb24', '-'])
    n = len(raw) // (size[0] * size[1] * 3)
    return np.frombuffer(raw, dtype=np.uint8)[:n * size[0] * size[1] * 3].reshape(n, size[1], size[0], 3) / 255.0


def _item(cid, title, status, value, norm, note=''):
    return {'id': cid, 'title': title, 'status': status, 'value': value, 'norm': norm, 'note': note}


def _sample_indexes(frames: int) -> list[int]:
    return sorted({min(frames - 1, round(i * (frames - 1) / 5)) for i in range(6)})


def check_palette(frames: np.ndarray, palette: list[str], cid: str, norms: dict = NORMS) -> dict:
    if not palette:
        return _item(cid, 'Палитра бренда', SKIP, None, None, 'палитра не задана')
    rep = color.palette_report(frames.reshape(-1, 3), palette, norms['hue_tolerance'])
    if rep['in_gamut'] is None:
        return _item(cid, 'Палитра бренда', SKIP, None, None, 'в кадре или палитре нет цветных оттенков')
    share = rep['in_gamut']
    status = PASS if share >= norms['gamut_pass'] else WARN if share >= norms['gamut_warn'] else FAIL
    note = (f'у фирменных цветов (±{rep["tolerance_deg"]:.0f}° по тону) {rep["near_brand"]:.0%}, '
            f'на переходах между ними {rep["between_brand"]:.0%}; цветных пикселей в кадре '
            f'{rep["coloured_share"]:.0%}')
    return _item(cid, 'Палитра бренда', status, round(share, 3), f'≥ {norms["gamut_pass"]:.0%}', note)


def check_flat(frames: np.ndarray, cid: str) -> dict:
    stds = [float(color.luminance(f).std()) for f in frames]
    worst = min(stds) if stds else 0.0
    status = PASS if worst > NORMS['flat_std'] else FAIL
    return _item(cid, 'Нет пустых кадров', status, f'разброс яркости {worst:.2f}', f'больше {NORMS["flat_std"]}',
                 '' if status == PASS else 'найден одноцветный кадр: сцена не отрисовалась')


def check_seam(path: Path, frames: int, cid: str) -> dict:
    if frames < 3:
        return _item(cid, 'Шов при зацикливании', SKIP, None, None, 'слишком мало кадров')
    f = grab(path, [0, 1, frames - 1], (160, 160))
    step = float(np.abs(f[1] - f[0]).mean())
    seam = float(np.abs(f[2] - f[0]).mean())
    seamless = seam <= max(3 * step, 0.005)
    note = ('ролик зацикливается без заметного шва' if seamless else
            'последний кадр не совпадает с первым; для фона на слайде берите loop-версию')
    return _item(cid, 'Шов при зацикливании', INFO, f'{seam:.1%} отличия первого и последнего кадра', 'справочно', note)


def check_contrast(path: Path, frames: int, bbox, mask_path: Path, text_hex: str, cid: str,
                   norms: dict = NORMS) -> dict:
    # Маску слегка расширяем: ореол сжатия вокруг букв не должен считаться фоном.
    full = np.asarray(Image.open(mask_path).convert('L').filter(ImageFilter.MaxFilter(5)), dtype=np.float64) / 255.0
    mh, mw = full.shape
    # Блок обрезаем по кадру и выравниваем по чётным координатам: так режет и ffmpeg для yuv420p.
    x0, y0 = max(0, min(mw, bbox[0])) // 2 * 2, max(0, min(mh, bbox[1])) // 2 * 2
    w, h = (max(0, min(mw, bbox[2])) - x0) // 2 * 2, (max(0, min(mh, bbox[3])) - y0) // 2 * 2
    if w < 4 or h < 4:
        return _item(cid, 'Контраст текста', SKIP, None, None, 'текстовый блок пуст')
    region = grab(path, _sample_indexes(frames), (w, h), crop=(w, h, x0, y0))
    mask = full[y0:y0 + h, x0:x0 + w]
    background = region[:, mask < 0.02]
    if background.size == 0:
        return _item(cid, 'Контраст текста', SKIP, None, None, 'под текстом нет свободного фона')
    lum = color.luminance(background.reshape(-1, 3))
    text = float(color.luminance(np.array(color.parse_hex(text_hex)) / 255.0))
    edge = float(np.quantile(lum, 0.98)) if text > 0.5 else float(np.quantile(lum, 0.02))
    ratio = color.contrast(text, edge)
    status = (PASS if ratio >= norms['contrast_pass'] else WARN if ratio >= norms['contrast_warn'] else FAIL)
    return _item(cid, 'Контраст текста', status, round(ratio, 2), f'≥ {norms["contrast_pass"]:g}:1' + (' (WCAG AA)' if norms['contrast_pass'] == 4.5 else ''),
                 f'худший случай по {len(region)} кадрам, текст {text_hex}')


def check_safe(fmt: str, size, bbox, cid: str) -> dict:
    sx0, sy0, sx1, sy1 = titles.safe_box(fmt, size[0], size[1])
    x0, y0, x1, y1 = bbox
    inside = x0 >= sx0 and y0 >= sy0 and x1 <= sx1 and y1 <= sy1
    return _item(cid, 'Текст в безопасной зоне', PASS if inside else FAIL, list(bbox),
                 f'внутри {sx0},{sy0}…{sx1},{sy1}', '' if inside else 'заголовок выходит за поля')


def check_video(path: Path, palette: list[str], fmt: str = 'video', expect: dict | None = None,
                text: dict | None = None, mask_path: Path | None = None, norms: dict | None = None) -> list[dict]:
    """Проверить один ролик. expect — ожидаемые ширина, высота и число кадров; text — данные о титрах."""
    norms = merge_norms(norms)
    path = Path(path)
    info = probe(path)
    items = []
    problems = []
    if expect:
        if (info['width'], info['height']) != (expect['width'], expect['height']):
            problems.append(f'размер {info["width"]}×{info["height"]} вместо {expect["width"]}×{expect["height"]}')
        if info['frames'] != expect['frames']:
            problems.append(f'{info["frames"]} кадров вместо {expect["frames"]}')
        if abs(info['fps'] - 24) > 0.01:
            problems.append(f'{info["fps"]} кадров/с вместо 24')
    if info['codec'] != 'h264' or info['pix_fmt'] != 'yuv420p':
        problems.append(f'кодек {info["codec"]}/{info["pix_fmt"]}: возможны проблемы в PowerPoint и мессенджерах')
    summary = f'{info["width"]}×{info["height"]}, {info["fps"]:g} к/с, {info["frames"]} кадров, {info["codec"]}'
    items.append(_item(f'tech_{fmt}', 'Формат файла', FAIL if problems else PASS, summary,
                       'H.264, yuv420p' + (', размер и длительность по брифу' if expect else ''), '; '.join(problems)))
    mb = path.stat().st_size / 1e6
    items.append(_item(f'size_{fmt}', 'Вес файла', PASS if mb <= norms['max_mb'] else WARN, f'{mb:.1f} МБ',
                       f'≤ {norms["max_mb"]:g} МБ', '' if mb <= norms['max_mb'] else 'тяжелее нормы бренда'))
    scale = 240 / max(info['width'], info['height'])
    small = (max(2, round(info['width'] * scale)), max(2, round(info['height'] * scale)))
    frames = grab(path, _sample_indexes(info['frames']), small)
    items.append(check_flat(frames, f'flat_{fmt}'))
    items.append(check_palette(frames, palette, f'palette_{fmt}', norms))
    if text and mask_path and Path(mask_path).is_file():
        items.append(check_contrast(path, info['frames'], text['bbox'], Path(mask_path), text['text'],
                                    f'contrast_{fmt}', norms))
        if fmt in titles.SAFE:
            items.append(check_safe(fmt, (info['width'], info['height']), text['bbox'], f'safe_{fmt}'))
    items.append(check_seam(path, info['frames'], f'seam_{fmt}'))
    return items


def summarise(items: list[dict]) -> dict:
    counts = {s: sum(1 for i in items if i['status'] == s) for s in (PASS, WARN, FAIL, SKIP, INFO)}
    return {'ok': counts[FAIL] == 0, 'counts': counts}


def check_pack(out: Path) -> dict:
    out = Path(out)
    manifest = json.loads((out / 'manifest.json').read_text(encoding='utf-8'))
    palette = manifest['brief'].get('palette') or []
    custom = manifest['brief'].get('norms') or {}
    groups = {}
    for fmt, o in manifest['outputs'].items():
        groups[fmt] = check_video(out / o['video'], palette, fmt, expect=o, text=manifest.get('text', {}).get(fmt),
                                  mask_path=out / 'assets' / f'mask_{fmt}.png', norms=custom)
        if o.get('reframe') == 'crop' and fmt != '16x9':
            groups[fmt].append(_item(f'reframe_{fmt}', 'Кадрирование', WARN, 'вырез из 16:9', 'сцена пересчитана под кадр',
                                     'стиль не рендерится в этом формате; посмотрите обложку: объект может быть обрезан'))
    flat = [i for items in groups.values() for i in items]
    report = {'norms': merge_norms(custom), 'formats': groups, **summarise(flat)}
    (out / 'report.json').write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding='utf-8')
    return report
