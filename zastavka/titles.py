"""Титры: раскладка заголовка в безопасной зоне и слой поверх видео.

Раскладка считается отдельно для каждого формата кадра, поэтому заголовок не обрезается
в вертикальном видео и не попадает под элементы интерфейса сторис.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter, ImageFont

BOLD_FONTS = [
    '/System/Library/Fonts/Supplemental/Arial Bold.ttf',
    '/Library/Fonts/Arial Bold.ttf',
    '/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf',
    '/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf',
    'C:/Windows/Fonts/arialbd.ttf',
]
REGULAR_FONTS = [
    '/System/Library/Fonts/Supplemental/Arial.ttf',
    '/Library/Fonts/Arial.ttf',
    '/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf',
    '/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf',
    'C:/Windows/Fonts/arial.ttf',
]

# Поля безопасной зоны в долях ширины (left/right) и высоты (top/bottom) кадра.
SAFE = {
    '16x9': dict(left=0.06, right=0.06, top=0.08, bottom=0.09),
    '9x16': dict(left=0.075, right=0.075, top=0.14, bottom=0.16),  # сверху и снизу интерфейс сторис
    '1x1': dict(left=0.07, right=0.07, top=0.07, bottom=0.08),
}
TITLE_SIZE = {'16x9': 0.105, '9x16': 0.092, '1x1': 0.084}  # доля меньшей стороны кадра
TEXT_WIDTH = {'16x9': 0.58, '9x16': 0.98, '1x1': 0.92}     # доля ширины безопасной зоны


def find_font(custom: str | None, bold: bool) -> str:
    if custom:
        if not Path(custom).is_file():
            raise FileNotFoundError(f'Не найден файл шрифта: {custom}')
        return custom
    for path in (BOLD_FONTS if bold else REGULAR_FONTS):
        if Path(path).is_file():
            return path
    raise FileNotFoundError('Не найден системный шрифт с кириллицей. Укажите файл шрифта в поле font брифа.')


def safe_box(fmt: str, width: int, height: int) -> tuple[int, int, int, int]:
    s = SAFE[fmt]
    return (round(width * s['left']), round(height * s['top']),
            round(width * (1 - s['right'])), round(height * (1 - s['bottom'])))


@dataclass
class Layout:
    fmt: str
    size: tuple[int, int]
    items: list = field(default_factory=list)   # (роль, текст, путь к шрифту, кегль, x, y)
    bar: tuple[int, int, int, int] | None = None
    bbox: tuple[int, int, int, int] = (0, 0, 0, 0)
    title_px: int = 0


def _wrap(text: str, font: ImageFont.FreeTypeFont, max_width: float) -> list[str]:
    lines = []
    for part in text.split('\n'):
        current = ''
        for word in part.split():
            while len(word) > 1 and font.getlength(word) > max_width:  # слово шире строки: режем по буквам
                cut = len(word) - 1
                while cut > 1 and font.getlength(word[:cut]) > max_width:
                    cut -= 1
                if current:
                    lines.append(current)
                    current = ''
                lines.append(word[:cut])
                word = word[cut:]
            trial = (current + ' ' + word).strip()
            if current and font.getlength(trial) > max_width:
                lines.append(current)
                current = word
            else:
                current = trial
        lines.append(current)
    return [line for line in lines if line]


def layout(fmt: str, width: int, height: int, title: str, subtitle: str = '', kicker: str = '',
           font: str | None = None, font_regular: str | None = None) -> Layout:
    bold, regular = find_font(font, True), find_font(font_regular, False)
    x0, y0, x1, y1 = safe_box(fmt, width, height)
    max_width = (x1 - x0) * TEXT_WIDTH[fmt]
    side = min(width, height)
    size = side * TITLE_SIZE[fmt]
    floor = side * 0.045
    while True:
        tfont = ImageFont.truetype(bold, round(size))
        lines = _wrap(title, tfont, max_width)
        broken = any(tfont.getlength(word) > max_width for word in title.split())
        if (len(lines) <= 3 and not broken) or size <= floor:
            break
        size *= 0.94
    if len(lines) > 3:  # даже мелким кеглем не помещается: обрезаем с многоточием
        last = lines[2]
        while last and tfont.getlength(last + '…') > max_width:
            last = last[:-1]
        lines = lines[:2] + [last.rstrip() + '…']
    title_px = round(size)
    sub_px = max(round(side * 0.03), round(title_px * 0.40))
    kick_px = max(round(side * 0.024), round(title_px * 0.26))
    sfont, kfont = ImageFont.truetype(regular, sub_px), ImageFont.truetype(bold, kick_px)
    sub_lines = _wrap(subtitle, sfont, max_width)[:3] if subtitle else []
    bar_h, bar_w = max(4, round(side * 0.007)), round(title_px * 0.9)

    rows = []  # (роль, текст, шрифт, кегль, высота строки)
    for line in (_wrap(kicker.upper(), kfont, max_width)[:2] if kicker else []):
        rows.append(('kicker', line, bold, kick_px, round(kick_px * 1.9)))
    rows.append(('bar', '', '', 0, round(bar_h + title_px * 0.32)))
    rows += [('title', line, bold, title_px, round(title_px * 1.1)) for line in lines]
    if sub_lines:
        rows.append(('gap', '', '', 0, round(title_px * 0.22)))
        rows += [('subtitle', line, regular, sub_px, round(sub_px * 1.3)) for line in sub_lines]
    total = sum(r[4] for r in rows)
    y = y1 - total
    result = Layout(fmt, (width, height), title_px=title_px)
    right = x0
    for role, text, path, px, row_h in rows:
        if role == 'bar':
            result.bar = (x0, y, x0 + bar_w, y + bar_h)
            right = max(right, x0 + bar_w)
        elif role != 'gap':
            f = ImageFont.truetype(path, px)
            result.items.append((role, text, path, px, x0, y))
            right = max(right, x0 + round(f.getlength(text)))
        y += row_h
    # Границы блока берём по реальному начертанию букв: выносные элементы шире расчётной строки.
    probe = Image.new('L', (width, height), 0)
    pdraw = ImageDraw.Draw(probe)
    for _, text, path, px, x, y in result.items:
        pdraw.text((x, y), text, font=ImageFont.truetype(path, px), fill=255)
    ink = probe.getbbox() or (x0, y1 - total, right, y1)
    dx, dy = max(0, x0 - ink[0]), min(0, y1 - ink[3])
    if dx or dy:
        result.items = [(role, text, path, px, x + dx, y + dy) for role, text, path, px, x, y in result.items]
        if result.bar:
            bx0, by0, bx1, by1 = result.bar
            result.bar = (bx0 + dx, by0 + dy, bx1 + dx, by1 + dy)
        ink = (ink[0] + dx, ink[1] + dy, ink[2] + dx, ink[3] + dy)
    boxes = [ink] + ([result.bar] if result.bar else [])
    result.bbox = (max(0, min(b[0] for b in boxes)), max(0, min(b[1] for b in boxes)),
                   min(width, max(b[2] for b in boxes)), min(height, max(b[3] for b in boxes)))
    return result


def render(lay: Layout, text_rgb, accent_rgb, scrim: tuple[float, tuple] | None = None,
           logo: str | None = None) -> tuple[Image.Image, Image.Image]:
    """Вернуть слой RGBA для наложения и маску текста (L) для проверки контраста."""
    width, height = lay.size
    layer = Image.new('RGBA', (width, height), (0, 0, 0, 0))
    if scrim:
        alpha, colour = scrim
        pad = round(lay.title_px * 0.9)
        plate = Image.new('L', (width, height), 0)
        bx0, by0, bx1, by1 = lay.bbox
        ImageDraw.Draw(plate).rectangle((bx0 - pad, by0 - pad, bx1 + pad, by1 + pad), fill=round(alpha * 255))
        plate = plate.filter(ImageFilter.GaussianBlur(pad * 0.6))
        layer = Image.merge('RGBA', (*Image.new('RGB', (width, height), tuple(colour)).split(), plate))
    draw = ImageDraw.Draw(layer)
    mask = Image.new('L', (width, height), 0)
    mdraw = ImageDraw.Draw(mask)
    if lay.bar:
        draw.rectangle(lay.bar, fill=(*accent_rgb, 255))
        mdraw.rectangle(lay.bar, fill=255)  # полоска не фон: в замер контраста текста она не входит
    for role, text, path, px, x, y in lay.items:
        f = ImageFont.truetype(path, px)
        draw.text((x, y), text, font=f, fill=(*text_rgb, 255))
        mdraw.text((x, y), text, font=f, fill=255)
    if logo:
        mark = Image.open(logo).convert('RGBA')
        x0, y0, _, _ = safe_box(lay.fmt, width, height)
        target_h = round(min(width, height) * 0.075)
        mark = mark.resize((max(1, round(mark.width * target_h / mark.height)), target_h), Image.LANCZOS)
        layer.alpha_composite(mark, (x0, y0))
    return layer, mask
