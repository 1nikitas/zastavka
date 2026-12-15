"""Цвет: OKLab, перенос палитры бренда на кадр через 3D-LUT, контраст по WCAG.

Перекраска не трогает геометрию и свет сцены: меняется только тон и насыщенность,
светлота почти сохраняется. Нейтральные пиксели (белый фон, чёрные тени) остаются нейтральными.
"""
from __future__ import annotations

import re

import numpy as np

CHROMA_MIN = 0.03  # ниже этого пиксель считается нейтральным
WIDE_ARC = 60.0    # градусов тона: дальше этого цвета бренда считаются разными, а не оттенками одного

_M1 = np.array([[0.4122214708, 0.5363325363, 0.0514459929],
                [0.2119034982, 0.6806995451, 0.1073969566],
                [0.0883024619, 0.2817188376, 0.6299787005]])
_M2 = np.array([[0.2104542553, 0.7936177850, -0.0040720468],
                [1.9779984951, -2.4285922050, 0.4505937099],
                [0.0259040371, 0.7827717662, -0.8086757660]])
_M1I, _M2I = np.linalg.inv(_M1), np.linalg.inv(_M2)


def parse_hex(value: str) -> tuple[int, int, int]:
    v = str(value).strip()
    if not re.fullmatch(r'#?(?:[0-9A-Fa-f]{3}|[0-9A-Fa-f]{6})', v):
        raise ValueError(f'Цвет «{value}» не похож на HEX вида #21A038')
    v = v.lstrip('#')
    if len(v) == 3:
        v = ''.join(ch * 2 for ch in v)
    return tuple(int(v[i:i + 2], 16) for i in (0, 2, 4))


def to_hex(rgb) -> str:
    return '#' + ''.join(f'{int(round(float(c))):02X}' for c in rgb)


def srgb_to_linear(c):
    c = np.asarray(c, dtype=np.float64)
    return np.where(c <= 0.04045, c / 12.92, ((c + 0.055) / 1.055) ** 2.4)


def linear_to_srgb(c):
    c = np.clip(c, 0.0, 1.0)
    return np.where(c <= 0.0031308, c * 12.92, 1.055 * c ** (1 / 2.4) - 0.055)


def rgb_to_oklab(rgb):
    """rgb: float 0..1, форма (..., 3)."""
    lms = srgb_to_linear(rgb) @ _M1.T
    return np.cbrt(lms) @ _M2.T


def oklab_to_linear(lab):
    return ((lab @ _M2I.T) ** 3) @ _M1I.T


def oklab_to_rgb(lab):
    """Обратно в sRGB. Цвета вне охвата возвращаются снижением насыщенности, тон и светлота сохраняются."""
    lab = np.asarray(lab, dtype=np.float64)
    L = np.clip(lab[..., :1], 0.0, 1.0)
    ab = lab[..., 1:]
    lo, hi = np.zeros(L.shape), np.ones(L.shape)

    def inside(scale):
        lin = oklab_to_linear(np.concatenate([L, ab * scale], -1))
        return ((lin >= -1e-4) & (lin <= 1 + 1e-4)).all(-1, keepdims=True)

    full = inside(hi)
    for _ in range(12):
        mid = (lo + hi) / 2
        ok = inside(mid)
        lo, hi = np.where(ok, mid, lo), np.where(ok, hi, mid)
    scale = np.where(full, 1.0, lo)
    return linear_to_srgb(np.clip(oklab_to_linear(np.concatenate([L, ab * scale], -1)), 0, 1))


def chroma(lab):
    return np.hypot(lab[..., 1], lab[..., 2])


def hue(lab):
    return np.degrees(np.arctan2(lab[..., 2], lab[..., 1])) % 360.0


def luminance(rgb):
    """Относительная яркость WCAG 2.x, rgb float 0..1."""
    lin = srgb_to_linear(rgb)
    return lin[..., 0] * 0.2126 + lin[..., 1] * 0.7152 + lin[..., 2] * 0.0722


def contrast(l1: float, l2: float) -> float:
    a, b = max(l1, l2), min(l1, l2)
    return (a + 0.05) / (b + 0.05)


def hue_distance(a, b):
    return np.abs((np.asarray(a) - b + 180.0) % 360.0 - 180.0)


def _hue_order(hues: list[float]) -> tuple[list[int], list[float]]:
    """Порядок обхода тонов по кругу, при котором самый большой разрыв остаётся снаружи.

    Возвращает индексы в этом порядке и возрастающие (развёрнутые) значения тона.
    """
    n = len(hues)
    idx = sorted(range(n), key=lambda i: hues[i] % 360.0)
    if n == 1:
        return idx, [hues[0] % 360.0]
    hs = [hues[i] % 360.0 for i in idx]
    gaps = [(hs[(i + 1) % n] - hs[i]) % 360.0 for i in range(n)]
    start = (int(np.argmax(gaps)) + 1) % n
    order = [idx[(start + i) % n] for i in range(n)]
    values, prev = [], None
    for i in order:
        h = hues[i] % 360.0
        if prev is not None and h < prev:
            h += 360.0
        values.append(h)
        prev = h
    return order, values


class Grade:
    """Монотонное отображение тонов исходной сцены на тона палитры бренда."""

    def __init__(self, cut, x, hue_y, chroma_scale, light_y, depth, brand_hex):
        self.cut, self.x, self.hue_y = cut, np.asarray(x), np.asarray(hue_y)
        self.chroma_scale, self.light_y = np.asarray(chroma_scale), np.asarray(light_y)
        self.depth, self.brand_hex = depth, brand_hex

    def apply(self, rgb):
        """rgb float 0..1 (..., 3) → перекрашенный rgb float 0..1."""
        lab = rgb_to_oklab(rgb)
        L, C, H = lab[..., 0], chroma(lab), hue(lab)
        u = (H - self.cut) % 360.0
        u = np.where(u < self.x[0], u + 360.0, u)
        target = np.interp(u, self.x, self.hue_y)
        scale = np.interp(u, self.x, self.chroma_scale)
        light = np.interp(u, self.x, self.light_y)
        w = np.clip(C / CHROMA_MIN, 0.0, 1.0)
        w = w * w * (3 - 2 * w)
        c2 = C * (1 + (scale - 1) * w)
        l2 = L + self.depth * (light - L) * np.clip(C / 0.12, 0.0, 1.0)
        rad = np.radians(target)
        return oklab_to_rgb(np.stack([l2, c2 * np.cos(rad), c2 * np.sin(rad)], -1))

    def cube(self, size: int = 33) -> str:
        """Текст LUT в формате .cube (красный канал меняется быстрее всех)."""
        g = np.linspace(0.0, 1.0, size)
        b, gg, r = np.meshgrid(g, g, g, indexing='ij')
        out = self.apply(np.stack([r, gg, b], -1).reshape(-1, 3))
        lines = ['TITLE "zastavka brand grade"', f'LUT_3D_SIZE {size}']
        lines += [f'{p[0]:.6f} {p[1]:.6f} {p[2]:.6f}' for p in out]
        return '\n'.join(lines) + '\n'


def build_grade(pixels, palette_hex: list[str], depth: float = 0.35, spread: float = 18.0):
    """pixels: float rgb (N, 3) из нескольких кадров исходной сцены.

    Возвращает Grade или None, если сцена ахроматическая либо в палитре нет цветных оттенков.
    """
    brand = np.array([parse_hex(h) for h in palette_hex], dtype=np.float64) / 255.0
    blab = rgb_to_oklab(brand)
    keep = chroma(blab) >= CHROMA_MIN
    if not keep.any():
        return None
    blab = blab[keep]
    brand_hex = [h for h, k in zip(palette_hex, keep) if k]

    lab = rgb_to_oklab(pixels)
    C, H = chroma(lab), hue(lab)
    m = C > CHROMA_MIN
    if m.sum() < max(50, 0.002 * len(C)):
        return None
    hist = np.bincount(H[m].astype(int) % 360, weights=C[m], minlength=360)
    window = np.convolve(np.concatenate([hist, hist[:29]]), np.ones(30), 'valid')[:360]
    cut = float((int(np.argmin(window)) + 15) % 360)
    u = (H[m] - cut) % 360.0
    order = np.argsort(u)
    us, ws = u[order], C[m][order]
    ls, cs = lab[m][:, 0][order], C[m][order]
    cum = np.cumsum(ws)
    cum /= cum[-1]

    def quantile(p):
        return float(np.interp(p, cum, us))

    k = len(blab)
    u_lo, u_hi = quantile(0.02), quantile(0.98)
    anchors = [quantile((i + 0.5) / k) for i in range(k)]
    src_l, src_c = [], []
    for i in range(k):
        a, b = quantile(i / k), quantile((i + 1) / k)
        band = (us >= a) & (us <= b) if b > a else np.ones_like(us, dtype=bool)
        if not band.any():  # вся масса полосы сидит в одном пикселе
            band = np.zeros_like(us, dtype=bool)
            band[min(int(np.searchsorted(cum, (i + 0.5) / k)), len(us) - 1)] = True
        src_l.append(float(np.average(ls[band], weights=ws[band])))
        src_c.append(float(np.quantile(cs[band], 0.75)))

    seq, t = _hue_order([float(h) for h in hue(blab)])
    bl, bc = [float(blab[i, 0]) for i in seq], [float(chroma(blab[i])) for i in seq]

    # направление обхода: светлые участки сцены ведём к светлым цветам бренда
    forward = sum(abs(a - b) for a, b in zip(src_l, bl))
    backward = sum(abs(a - b) for a, b in zip(src_l, bl[::-1]))
    sign = 1.0
    if k > 1 and backward < forward:
        t, bl, bc, sign = t[::-1], bl[::-1], bc[::-1], -1.0

    edge = min(spread, max(4.0, (u_hi - u_lo) / 2)) if k == 1 else 8.0
    scales = [float(np.clip(b / max(s, 1e-3), 0.6, 1.8)) for b, s in zip(bc, src_c)]
    xs, ys, sc, ly = [u_lo], [t[0] - sign * edge], [scales[0]], [bl[0]]
    for i in range(k):
        xs.append(anchors[i]); ys.append(t[i]); sc.append(scales[i]); ly.append(bl[i])
        if i + 1 < k and abs(t[i + 1] - t[i]) > WIDE_ARC:
            # Цвета бренда далеко друг от друга: плавный переход дал бы чужие промежуточные тона.
            # Держим сцену у фирменных цветов, а переход делаем коротким и приглушённым.
            mid, half = (anchors[i] + anchors[i + 1]) / 2, 0.08 * (anchors[i + 1] - anchors[i])
            step = float(np.sign(t[i + 1] - t[i])) * 12.0
            xs += [mid - half, mid + half]
            ys += [t[i] + step, t[i + 1] - step]
            sc += [scales[i] * 0.5, scales[i + 1] * 0.5]
            ly += [bl[i], bl[i + 1]]
    xs += [u_hi, u_lo + 360.0]
    ys += [t[-1] + sign * edge, t[0] - sign * edge + sign * 360.0]
    sc += [scales[-1], scales[0]]
    ly += [bl[-1], bl[0]]
    # Узлы должны строго возрастать, а период оставаться ровно 360°, иначе на стыке круга будет разрыв тона.
    arr = np.maximum.accumulate(np.array(xs, dtype=np.float64))
    arr[-1] = arr[0] + 360.0
    for i in range(1, len(arr) - 1):
        arr[i] = min(max(arr[i], arr[i - 1] + 1e-3), arr[-1] - (len(arr) - 1 - i) * 1e-3)
    return Grade(cut, list(arr), ys, sc, ly, depth, brand_hex)


def palette_report(pixels, palette_hex: list[str], tolerance: float = 25.0) -> dict:
    """Доля цветных пикселей, попадающих в гамму бренда. pixels: float rgb (N, 3)."""
    brand = np.array([parse_hex(h) for h in palette_hex], dtype=np.float64) / 255.0
    blab = rgb_to_oklab(brand)
    bkeep = chroma(blab) >= CHROMA_MIN
    lab = rgb_to_oklab(pixels)
    C, H = chroma(lab), hue(lab)
    m = C > 0.04
    coloured = int(m.sum())
    result = {'coloured_share': coloured / max(1, len(C)), 'tolerance_deg': tolerance,
              'near_brand': None, 'between_brand': None, 'in_gamut': None, 'presence': {}}
    if not bkeep.any() or coloured < 50:
        return result
    bh = hue(blab[bkeep])
    hh = H[m]
    near = np.zeros(len(hh), dtype=bool)
    for h in bh:
        near |= hue_distance(hh, h) <= tolerance
    # «Между» считаем только для соседних, близких по тону цветов бренда: переход между ними
    # остаётся в фирменной гамме. Дуга между далёкими цветами проходит через чужие тона.
    between = np.zeros(len(hh), dtype=bool)
    _, unwrapped = _hue_order([float(h) for h in bh])
    for a, b in zip(unwrapped, unwrapped[1:]):
        if 0 < b - a <= WIDE_ARC:
            between |= ((hh - a) % 360.0) <= (b - a)
    between &= ~near
    result.update(near_brand=float(near.mean()), between_brand=float(between.mean()),
                  in_gamut=float((near | between).mean()))
    for hx, lab_b in zip(palette_hex, blab):
        d = np.sqrt(((lab - lab_b) ** 2).sum(-1))
        result['presence'][hx.upper()] = float((d < 0.10).mean())
    return result
