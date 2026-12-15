"""Тесты «Заставки». Запуск из корня репозитория: python3 -m unittest discover -s tests -v

Тесты цвета, раскладки и брифа не требуют движка. Сквозной тест рендерит короткий ролик
и пропускается, если движок стилей не установлен (./setup.sh).
"""
import json
import sys
import tempfile
import unittest
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from zastavka import check, color, engine, pipeline, titles  # noqa: E402

GREEN = ['#21A038', '#0B8A6F', '#C8F169']


def scene(seed=1):
    """Синтетическая сцена: белый фон, серые тени и перелив от фиолетового к оранжевому."""
    rng = np.random.default_rng(seed)
    t = rng.random((6000, 1))
    purple, orange = np.array([0.45, 0.25, 0.95]), np.array([1.0, 0.55, 0.25])
    gradient = purple * (1 - t) + orange * t
    white = np.ones((3000, 3)) * rng.uniform(0.96, 1.0, (3000, 1))
    grey = np.ones((1000, 3)) * rng.uniform(0.1, 0.6, (1000, 1))
    return np.concatenate([gradient, white, grey])


class ColorTest(unittest.TestCase):
    def test_oklab_roundtrip(self):
        rgb = np.random.default_rng(0).random((500, 3))
        back = color.oklab_to_rgb(color.rgb_to_oklab(rgb))
        self.assertLess(np.abs(back - rgb).max(), 1e-3)

    def test_wcag_contrast_reference_values(self):
        white = float(color.luminance(np.array([1.0, 1.0, 1.0])))
        black = float(color.luminance(np.array([0.0, 0.0, 0.0])))
        self.assertAlmostEqual(color.contrast(white, black), 21.0, places=3)
        self.assertAlmostEqual(color.contrast(white, white), 1.0, places=6)

    def test_hex_parsing(self):
        self.assertEqual(color.parse_hex('#21A038'), (33, 160, 56))
        self.assertEqual(color.parse_hex('fff'), (255, 255, 255))
        for bad in ('#12345', '-1-1-1', '# 1 2 3', '###21A038', 'зелёный'):
            with self.assertRaises(ValueError, msg=bad):
                color.parse_hex(bad)

    def test_far_apart_brand_colours_stay_near_brand(self):
        px = scene()
        for palette in (['#E53935', '#00ACC1'], ['#FF5A1F', '#0055FF'], ['#6C2BD9', '#F2B705', '#0E7C86']):
            rep = color.palette_report(color.build_grade(px, palette).apply(px), palette)
            self.assertGreater(rep['in_gamut'], 0.85, palette)

    def test_off_brand_clip_fails_even_for_triad_palette(self):
        yellow = color.oklab_to_rgb(np.tile([0.8, 0.0, 0.15], (500, 1)))
        rep = color.palette_report(yellow, ['#E53935', '#21A038', '#1E88E5'])
        self.assertLess(rep['in_gamut'], 0.1)

    def test_grade_survives_single_dominant_pixel(self):
        muted = color.oklab_to_rgb(np.array([[0.6, 0.0301 * np.cos(a), 0.0301 * np.sin(a)]
                                             for a in np.radians([200] * 25 + [300] * 25)]))
        px = np.concatenate([np.tile(muted, (4, 1)), [[0.0, 0.0, 1.0]]])
        palette = ['#E53935', '#F2B705', '#21A038', '#00ACC1', '#1E88E5', '#6C2BD9', '#D4145A']
        self.assertIsNotNone(color.build_grade(px, palette))

    def test_hue_map_is_continuous_across_the_cut(self):
        hues = np.radians(np.arange(0, 360, 0.5))
        px = color.oklab_to_rgb(np.stack([np.full_like(hues, 0.7), 0.1 * np.cos(hues), 0.1 * np.sin(hues)], -1))
        grade = color.build_grade(px, GREEN)
        self.assertAlmostEqual(grade.x[-1] - grade.x[0], 360.0, places=6)
        self.assertTrue((np.diff(grade.x) > 0).all())

    def test_grade_moves_scene_into_brand_gamut(self):
        px = scene()
        before = color.palette_report(px, GREEN)['in_gamut']
        grade = color.build_grade(px, GREEN)
        after = color.palette_report(grade.apply(px), GREEN)['in_gamut']
        self.assertLess(before, 0.2)
        self.assertGreater(after, 0.9)

    def test_grade_keeps_neutrals_neutral(self):
        grade = color.build_grade(scene(), GREEN)
        greys = np.linspace(0, 1, 11)[:, None] * np.ones((1, 3))
        out = grade.apply(greys)
        self.assertLess(np.abs(out - greys).max(), 0.02)

    def test_single_colour_palette(self):
        px = scene()
        grade = color.build_grade(px, ['#FF5A1F'])
        self.assertGreater(color.palette_report(grade.apply(px), ['#FF5A1F'])['in_gamut'], 0.9)

    def test_no_grade_without_colour(self):
        self.assertIsNone(color.build_grade(scene(), ['#FFFFFF', '#101010']))
        greys = np.ones((500, 3)) * np.linspace(0, 1, 500)[:, None]
        self.assertIsNone(color.build_grade(greys, GREEN))

    def test_cube_file_shape(self):
        text = color.build_grade(scene(), GREEN).cube(size=9)
        lines = text.strip().split('\n')
        self.assertEqual(lines[1], 'LUT_3D_SIZE 9')
        self.assertEqual(len(lines), 2 + 9 ** 3)
        values = np.array([[float(v) for v in line.split()] for line in lines[2:]])
        self.assertTrue(((values >= 0) & (values <= 1)).all())


class NormsTest(unittest.TestCase):
    def test_brand_norms_change_the_verdict(self):
        px = scene()
        graded = color.build_grade(px, GREEN).apply(px)
        mixed = np.concatenate([graded[:4200], px[:1800]])  # около 70 % цветных пикселей в гамме бренда
        self.assertEqual(check.check_palette(mixed, GREEN, 'p')['status'], 'warn')
        self.assertEqual(check.check_palette(mixed, GREEN, 'p', check.merge_norms({'gamut_pass': 0.6}))['status'], 'pass')
        strict = check.check_palette(mixed, GREEN, 'p', check.merge_norms({'gamut_pass': 0.99}))
        self.assertEqual((strict['status'], strict['norm']), ('fail', '≥ 99%'))

    def test_norms_are_validated(self):
        self.assertEqual(check.merge_norms()['contrast_pass'], 4.5)
        self.assertEqual(check.merge_norms({'contrast_pass': 7})['contrast_pass'], 7.0)
        for bad in ({'gamut_pass': 2}, {'contrast_pass': 'высокий'}, {'max_mb': None}, {'чужая': 1}):
            with self.assertRaises(ValueError, msg=str(bad)):
                check.merge_norms(bad)
        with self.assertRaises(pipeline.BriefError):
            pipeline.load_brief({'title': 'x', 'style': 1, 'norms': {'contrast_pass': 99}})
        brief = pipeline.load_brief({'title': 'x', 'style': 1, 'norms': {'max_mb': '8'}})
        self.assertEqual(brief['norms'], {'max_mb': 8.0})

    def test_brand_profile_carries_norms(self):
        with tempfile.TemporaryDirectory() as temp:
            (Path(temp) / 'brand.json').write_text(json.dumps({'palette': GREEN, 'norms': {'contrast_pass': 6}}), encoding='utf-8')
            (Path(temp) / 'a.json').write_text(json.dumps({'title': 'x', 'style': 1, 'brand': 'brand.json'}), encoding='utf-8')
            self.assertEqual(pipeline.load_brief(Path(temp) / 'a.json')['norms'], {'contrast_pass': 6.0})


class TitlesTest(unittest.TestCase):
    LONG = 'Запускаем новую программу поддержки малого и среднего бизнеса в регионах'

    def test_text_stays_in_safe_zone_in_every_format(self):
        for fmt, spec in pipeline.FORMATS.items():
            for quality in ('hd', 'draft'):
                w, h = spec[quality][0]
                for title in ('Итоги', self.LONG):
                    lay = titles.layout(fmt, w, h, title, 'Подзаголовок на одну строку', 'Рубрика')
                    item = check.check_safe(fmt, (w, h), lay.bbox, 'safe')
                    self.assertEqual(item['status'], 'pass', (fmt, quality, title, lay.bbox))
                    self.assertLessEqual(sum(1 for i in lay.items if i[0] == 'title'), 3)

    def test_long_words_and_labels_stay_in_frame(self):
        cases = [dict(title='Супермегаавтоматизациябизнеспроцессов2026'),
                 dict(title='Итоги', kicker='Очень длинная рубрика, которая никак не помещается в одну строку кадра'),
                 dict(title='Итоги', subtitle='https://example.org/ochen/dlinnaya/ssylka/na/stranicu/registracii/uchastnikov'),
                 dict(title=' '.join(['Очень длинный заголовок'] * 12))]
        for fmt, spec in pipeline.FORMATS.items():
            w, h = spec['hd'][0]
            for case in cases:
                lay = titles.layout(fmt, w, h, **case)
                self.assertEqual(check.check_safe(fmt, (w, h), lay.bbox, 'safe')['status'], 'pass', (fmt, case))

    def test_accent_bar_is_not_background(self):
        lay = titles.layout('9x16', 1080, 1920, 'Итоги')
        _, mask = titles.render(lay, (255, 255, 255), (255, 255, 255))
        bx0, by0, bx1, by1 = lay.bar
        self.assertEqual(int(np.asarray(mask)[by0:by1, bx0:bx1].min()), 255)

    def test_overlay_and_mask(self):
        lay = titles.layout('16x9', 960, 540, 'Демо-день', 'Подзаголовок')
        layer, mask = titles.render(lay, (255, 255, 255), (33, 160, 56), scrim=(0.5, (11, 15, 20)))
        self.assertEqual(layer.size, (960, 540))
        self.assertEqual(layer.mode, 'RGBA')
        self.assertGreater(np.asarray(mask).max(), 200)
        x0, y0, x1, y1 = lay.bbox
        outside = np.asarray(mask).copy()
        outside[y0:y1, x0:x1] = 0
        self.assertEqual(int(outside.max()), 0, 'текст выходит за рассчитанный блок')


    def test_logo_is_placed_in_safe_zone(self):
        from PIL import Image
        with tempfile.TemporaryDirectory() as temp:
            logo = Path(temp) / 'logo.png'
            Image.new('RGBA', (200, 100), (200, 30, 30, 255)).save(logo)
            lay = titles.layout('9x16', 540, 960, 'Заголовок')
            layer, _ = titles.render(lay, (255, 255, 255), (33, 160, 56), logo=str(logo))
            x0, y0, _, _ = titles.safe_box('9x16', 540, 960)
            self.assertEqual(layer.getpixel((x0 + 5, y0 + 5)), (200, 30, 30, 255))
            self.assertEqual(layer.getpixel((x0 - 3, y0 + 5))[3], 0)


class BriefTest(unittest.TestCase):
    def test_defaults(self):
        b = pipeline.load_brief({'title': 'Тест', 'style': 539})
        self.assertEqual(b['formats'], ['16x9', '9x16', '1x1'])
        self.assertEqual(b['quality'], 'hd')

    def test_rejects_bad_input(self):
        for bad in ({'title': 'x'}, {'style': 1, 'palette': ['зелёный']}, {'style': 1, 'formats': ['4x3']},
                    {'style': 1, 'quality': '8k'}, {'style': 1, 'frames': 0}, {'style': 1, 'reframe': 'zoom'},
                    {'style': 'abc'}, {'style': 1, 'depth': 3}, {'style': 1, 'palette': ['-1-1-1']}):
            with self.assertRaises(pipeline.BriefError, msg=str(bad)):
                pipeline.load_brief(bad)

    def test_brief_is_normalised(self):
        b = pipeline.load_brief({'subtitle': 'Только подзаголовок', 'style': '539', 'palette': ['21a038', 'fff'],
                                 'focus': None, 'depth': None})
        self.assertEqual(b['title'], 'Только подзаголовок')
        self.assertEqual(b['subtitle'], '')
        self.assertEqual(b['style'], 539)
        self.assertEqual(b['palette'], ['#21A038', '#FFFFFF'])
        self.assertEqual((b['focus'], b['depth']), (0.5, 0.35))

    def test_query_cannot_inject_options(self):
        self.assertEqual(engine.translate('glass --mood dark -x')[0], 'glass mood dark x')

    def test_brand_profile_fills_palette(self):
        with tempfile.TemporaryDirectory() as temp:
            (Path(temp) / 'brand.json').write_text(json.dumps({'palette': GREEN}), encoding='utf-8')
            (Path(temp) / 'a.json').write_text(json.dumps({'title': 'x', 'style': 1, 'brand': 'brand.json'}),
                                               encoding='utf-8')
            (Path(temp) / 'b.json').write_text(json.dumps({'title': 'x', 'style': 1, 'brand': 'brand.json',
                                                           'palette': ['#FF5A1F']}), encoding='utf-8')
            (Path(temp) / 'c.json').write_text(json.dumps({'title': 'x', 'style': 1, 'brand': 'нет.json'}),
                                               encoding='utf-8')
            self.assertEqual(pipeline.load_brief(Path(temp) / 'a.json')['palette'], GREEN)
            self.assertEqual(pipeline.load_brief(Path(temp) / 'b.json')['palette'], ['#FF5A1F'])
            with self.assertRaises(pipeline.BriefError):
                pipeline.load_brief(Path(temp) / 'c.json')

    def test_russian_query_is_translated(self):
        query, missed = engine.translate('мягкий градиент, абракадабра')
        self.assertEqual(query, 'soft gradient')
        self.assertEqual(missed, ['абракадабра'])

    def test_text_colour_choice(self):
        dark = np.ones((100, 3)) * 0.05
        light = np.ones((100, 3)) * 0.95
        self.assertEqual(pipeline._pick_text(dark)[0], pipeline.WHITE)
        self.assertEqual(pipeline._pick_text(light)[0], pipeline.INK)
        mixed = np.concatenate([dark, light, light, light])
        text, scrim, ratio = pipeline._pick_text(mixed)
        self.assertEqual(text, pipeline.INK)
        self.assertIsNotNone(scrim)
        self.assertGreaterEqual(ratio, 4.5)


@unittest.skipUnless((engine.ENGINE / 'styles.py').is_file(), 'движок стилей не установлен: ./setup.sh')
class EndToEndTest(unittest.TestCase):
    def test_pack_from_brief(self):
        with tempfile.TemporaryDirectory() as temp:
            out = Path(temp) / 'pack'
            brief = {'name': 'smoke', 'title': 'Проверка сборки', 'subtitle': 'Сквозной тест', 'palette': GREEN,
                     'style': 539, 'formats': ['16x9', '9x16'], 'quality': 'draft', 'frames': 24}
            manifest = pipeline.make_pack(brief, out, log=lambda *_: None)
            report = json.loads((out / 'report.json').read_text(encoding='utf-8'))
            self.assertTrue(report['ok'], report)
            self.assertTrue(manifest['graded'])
            for name in ('index.html', 'report.md', 'manifest.json', 'brief.json', 'video/16x9.mp4',
                         'video/9x16.mp4', 'posters/16x9.png', 'video/loop_16x9.mp4', 'video/preview.gif'):
                self.assertTrue((out / name).is_file(), name)
            self.assertEqual(check.probe(out / 'video/9x16.mp4')['frames'], 24)
            # проверка должна отклонять тот же ролик, если палитра другая
            items = check.check_video(out / 'video/16x9.mp4', ['#D4145A'])
            self.assertEqual(next(i for i in items if i['id'].startswith('palette'))['status'], 'fail')

    def test_refuses_to_overwrite(self):
        with tempfile.TemporaryDirectory() as temp:
            (Path(temp) / 'file').write_text('x')
            with self.assertRaises(pipeline.BriefError):
                pipeline.make_pack({'title': 'x', 'style': 539}, Path(temp), log=lambda *_: None)


class McpServerTest(unittest.TestCase):
    def talk(self, *messages):
        import subprocess
        root = Path(__file__).resolve().parents[1]
        payload = ''.join(json.dumps(m, ensure_ascii=False) + '\n' for m in messages)
        run = subprocess.run([sys.executable, str(root / 'mcp_server.py')], input=payload, capture_output=True,
                             text=True, timeout=120)
        return [json.loads(line) for line in run.stdout.splitlines() if line.strip()]

    def test_handshake_and_tool_list(self):
        replies = self.talk(
            {'jsonrpc': '2.0', 'id': 1, 'method': 'initialize',
             'params': {'protocolVersion': '2025-06-18', 'capabilities': {}, 'clientInfo': {'name': 't', 'version': '0'}}},
            {'jsonrpc': '2.0', 'method': 'notifications/initialized'},
            {'jsonrpc': '2.0', 'id': 2, 'method': 'tools/list'},
            {'jsonrpc': '2.0', 'id': 3, 'method': 'nope'})
        self.assertEqual([r['id'] for r in replies], [1, 2, 3], 'уведомление не должно получать ответ')
        self.assertEqual(replies[0]['result']['protocolVersion'], '2025-06-18')
        self.assertIn('tools', replies[0]['result']['capabilities'])
        names = {t['name'] for t in replies[1]['result']['tools']}
        self.assertEqual(names, {'zastavka_styles', 'zastavka_make', 'zastavka_check_video'})
        self.assertEqual(replies[2]['error']['code'], -32601)

    def test_tool_error_is_returned_as_text(self):
        replies = self.talk({'jsonrpc': '2.0', 'id': 7, 'method': 'tools/call',
                             'params': {'name': 'zastavka_make', 'arguments': {'title': 'x', 'palette': ['зелёный']}}})
        self.assertTrue(replies[0]['result']['isError'])
        self.assertIn('HEX', replies[0]['result']['content'][0]['text'])

    @unittest.skipUnless((engine.ENGINE / 'styles.py').is_file(), 'движок стилей не установлен: ./setup.sh')
    def test_styles_tool(self):
        replies = self.talk({'jsonrpc': '2.0', 'id': 1, 'method': 'tools/call',
                             'params': {'name': 'zastavka_styles', 'arguments': {'curated': True}}})
        self.assertFalse(replies[0]['result']['isError'])
        self.assertIn('№539', replies[0]['result']['content'][0]['text'])


@unittest.skipUnless((engine.ENGINE / 'styles.py').is_file(), 'движок стилей не установлен: ./setup.sh')
class WebUiTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import threading
        from http.server import ThreadingHTTPServer
        from zastavka import ui
        cls.server = ThreadingHTTPServer(('127.0.0.1', 0), ui.Handler)
        cls.base = f'http://127.0.0.1:{cls.server.server_address[1]}'
        threading.Thread(target=cls.server.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()

    def call(self, path, body=None, headers=None):
        import urllib.error
        import urllib.request
        data = json.dumps(body).encode('utf-8') if body is not None else None
        request = urllib.request.Request(self.base + path, data=data, headers=headers
                                         if headers is not None else {'Content-Type': 'application/json'})
        try:
            with urllib.request.urlopen(request, timeout=60) as reply:
                return reply.status, reply.headers.get('Content-Type', ''), reply.read()
        except urllib.error.HTTPError as error:
            return error.code, error.headers.get('Content-Type', ''), error.read()

    def test_page_and_style_list(self):
        status, ctype, body = self.call('/studio')
        self.assertEqual(status, 200)
        self.assertIn('Собрать пакет', body.decode('utf-8'))
        status, _, body = self.call('/api/styles')
        self.assertEqual([s['n'] for s in json.loads(body)['styles']], list(engine.CURATED))

    def test_catalog_and_sprite_for_the_globe(self):
        status, _, body = self.call('/api/catalog')
        data = json.loads(body)
        self.assertEqual((status, len(data['styles'])), (200, 630))
        self.assertEqual(data['styles'][538]['n'], 539)
        status, ctype, body = self.call('/sprite.jpg')
        self.assertEqual((status, ctype, body[:2]), (200, 'image/jpeg', b'\xff\xd8'))
        self.assertEqual(self.call('/api/styles?n=900')[0], 400)
        self.assertEqual(json.loads(self.call('/api/styles?n=503')[2])['styles'][0]['n'], 503)

    def test_atlas_page_gets_the_panel(self):
        from zastavka import atlas
        release = atlas.release_root()
        if not release:
            self.assertEqual(self.call('/')[0], 200)
            self.assertEqual(self.call('/atlas/')[0], 404)
            self.skipTest('полный каталог не установлен: ./setup.sh --atlas')
        status, ctype, body = self.call('/atlas/')
        page = body.decode('utf-8')
        self.assertEqual(status, 200)
        self.assertIn('/bridge.js', page)
        self.assertIn('id="manifest"', page)
        self.assertNotIn('bridge.js', (release / 'index.html').read_text(encoding='utf-8'), 'файлы каталога не меняются')
        self.assertIn('zs-panel', self.call('/bridge.js')[2].decode('utf-8'))
        self.assertEqual(self.call('/bridge.css')[0], 200)
        self.assertEqual(self.call('/atlas/%2e%2e/%2e%2e/README.md')[0], 404)
        self.assertEqual(self.call('/studio')[0], 200)

    def test_own_logo_upload_gives_brand_colours(self):
        import base64
        import io
        from PIL import Image, ImageDraw
        logo = Image.new('RGBA', (320, 120), (0, 0, 0, 0))
        draw = ImageDraw.Draw(logo)
        draw.ellipse((10, 10, 110, 110), fill=(30, 91, 255, 255))
        draw.rectangle((130, 40, 310, 80), fill=(255, 122, 0, 255))
        buf = io.BytesIO()
        logo.save(buf, 'PNG')
        status, _, body = self.call('/api/logo', {'data': base64.b64encode(buf.getvalue()).decode()})
        data = json.loads(body)
        self.assertEqual(status, 200, data)
        self.assertEqual(len(data['colours']), 2)
        hues = sorted(float(color.hue(color.rgb_to_oklab(np.array(color.parse_hex(c)) / 255.0))) for c in data['colours'])
        self.assertTrue(30 < hues[0] < 80 and 240 < hues[1] < 290, hues)  # оранжевый и синий
        self.assertEqual(self.call(f'/logo/{data["id"]}.png')[1], 'image/png')
        brief = {'title': 'С логотипом', 'palette': data['colours'], 'style': 539, 'logo_id': data['id']}
        self.assertEqual(self.call('/api/preview?fmt=1x1', brief)[:2], (200, 'image/jpeg'))
        self.assertEqual(self.call('/api/preview?fmt=1x1', {**brief, 'title': ''})[0], 200)
        self.assertEqual(self.call('/api/logo', {'data': base64.b64encode(b'not an image').decode()})[0], 400)
        self.assertEqual(self.call('/api/logo', {'data': '%%%'})[0], 400)
        self.assertEqual(self.call('/api/zip/..')[0], 404)

    def test_presets_are_saved_as_brand_profiles(self):
        from zastavka import ui
        name = 'Автотест пресета 7f3a'
        status, _, body = self.call('/api/presets', {'name': name, 'palette': ['#1e5bff', '#FF7A00'], 'kicker': 'Розница',
                                                     'quality': 'hd', 'norms': {'contrast_pass': 6, 'max_mb': 8}})
        data = json.loads(body)
        self.assertEqual(status, 200, data)
        try:
            row = next(p for p in json.loads(self.call('/api/presets')[2])['presets'] if p['id'] == data['id'])
            self.assertEqual((row['name'], row['palette'], row['norms']),
                             (name, ['#1E5BFF', '#FF7A00'], {'contrast_pass': 6.0, 'max_mb': 8.0}))
            with tempfile.TemporaryDirectory() as temp:  # тот же файл работает как профиль бренда в брифе
                (Path(temp) / 'b.json').write_text(json.dumps({'title': 'x', 'style': 1, 'brand': str(ui.PRESETS / f'{data["id"]}.json')}),
                                                   encoding='utf-8')
                brief = pipeline.load_brief(Path(temp) / 'b.json')
            self.assertEqual((brief['palette'], brief['norms']['contrast_pass']), (['#1E5BFF', '#FF7A00'], 6.0))
            self.assertEqual(self.call('/api/presets', {'name': '  ', 'palette': GREEN})[0], 400)
            self.assertEqual(self.call('/api/presets', {'name': 'x', 'palette': GREEN, 'norms': {'gamut_pass': 5}})[0], 400)
        finally:
            self.assertEqual(self.call('/api/presets/delete', {'id': data['id']})[0], 200)
        self.assertFalse(any(p['id'] == data['id'] for p in json.loads(self.call('/api/presets')[2])['presets']))
        self.assertEqual(self.call('/api/presets/delete', {'id': '../x'})[0], 400)

    def test_preview_returns_image_and_rejects_bad_brief(self):
        brief = {'title': 'Проверка', 'palette': GREEN, 'style': 539}
        status, ctype, body = self.call('/api/preview?fmt=9x16', brief)
        self.assertEqual((status, ctype), (200, 'image/jpeg'))
        self.assertEqual(body[:2], b'\xff\xd8')
        status, _, body = self.call('/api/preview?fmt=16x9', {**brief, 'palette': ['зелёный']})
        self.assertEqual(status, 400)
        self.assertIn('HEX', json.loads(body)['error'])

    def test_bad_input_gets_a_clear_answer_not_a_dropped_connection(self):
        base = {'title': 'x', 'style': 539}
        for bad in ({'palette': 5}, {'formats': 5}, {'formats': [1]}, {'formats': [[]]}, {'title': 'я' * 300},
                    {'palette': ['#21A038'] * 20}, {'norms': {'max_mb': True}}, {'norms': {'max_mb': 10 ** 400}}):
            status, _, body = self.call('/api/preview?fmt=16x9', {**base, **bad})
            self.assertEqual(status, 400, (bad, body[:120]))
        with self.assertRaises(pipeline.BriefError):  # поле frames есть только в брифе командной строки
            pipeline.load_brief({**base, 'frames': 'abc'})
        self.assertEqual(pipeline.load_brief({**base, 'norms': {'gamut_pass': '0,9'}})['norms'], {'gamut_pass': 0.9})
        self.assertEqual(pipeline.load_brief({**base, 'formats': ['1x1', '1x1']})['formats'], ['1x1'])
        json_type = {'Content-Type': 'text/plain;application/json'}
        self.assertEqual(self.call('/api/presets/delete', {'id': '0' * 12}, headers=json_type)[0], 403)
        foreign = {'Content-Type': 'application/json', 'Origin': 'https://evil.example'}
        self.assertEqual(self.call('/api/presets/delete', {'id': '0' * 12}, headers=foreign)[0], 403)
        self.assertEqual(self.call('/packs/%00')[0], 500)

    def test_refuses_foreign_and_unsafe_requests(self):
        self.assertEqual(self.call('/api/make', {'title': 'x', 'style': 539}, headers={})[0], 403)
        self.assertEqual(self.call('/', headers={'Host': 'evil.example'})[0], 403)
        self.assertEqual(self.call('/packs/%2e%2e/README.md')[0], 404)
        self.assertEqual(self.call('/api/job/000000000000')[0], 404)


if __name__ == '__main__':
    unittest.main()
