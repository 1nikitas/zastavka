"""Доступ к движку стилей: поиск, извлечение, сборка и рендер кадров.

Движок — открытый проект cpp-3d-styles (MIT), подключается отдельной папкой и не изменяется.
Каждый стиль — небольшой рендерер на C++, который пишет сырые RGB-кадры в stdout.
"""
from __future__ import annotations

import json
import os
import re
import subprocess as sp
import sys
import threading
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ENGINE = Path(os.environ.get('ZASTAVKA_ENGINE', ROOT / 'engine')).resolve()
LIBRARY = ENGINE / 'skills' / 'code-to-video-cpp' / 'library'
FPS = 24
STUDY_FRAMES = 144

# Стили, проверенные рендером в трёх форматах кадра как фирменные фоны.
CURATED = {
    539: 'плавная лента с переливом цвета на светлом фоне',
    630: 'мягкая «жидкая» форма на светлом фоне',
    554: 'светящиеся линии аттрактора на тёмном фоне',
    601: 'низкополигональный пейзаж с отражением',
    459: 'супрематическая композиция из простых фигур',
}

# Базовый словарь для запросов на русском: каталог стилей проиндексирован по-английски.
GLOSSARY = {
    'градиент': 'gradient', 'перелив': 'gradient', 'стекло': 'glass', 'стеклянный': 'glass', 'матовое': 'frosted',
    'неон': 'neon', 'ночь': 'night', 'ночной': 'night', 'дождь': 'rain', 'вода': 'water', 'волна': 'wave',
    'волны': 'waves', 'жидкость': 'liquid', 'жидкий': 'liquid', 'металл': 'metal', 'хром': 'chrome',
    'бумага': 'paper', 'оригами': 'origami', 'ткань': 'fabric', 'лента': 'ribbon', 'шёлк': 'silk', 'шелк': 'silk',
    'свет': 'light', 'лучи': 'light rays', 'тень': 'shadow', 'дым': 'smoke', 'туман': 'fog', 'облака': 'clouds',
    'космос': 'space', 'звёзды': 'stars', 'звезды': 'stars', 'город': 'city', 'улица': 'street',
    'горы': 'mountains', 'пейзаж': 'landscape', 'море': 'sea', 'лес': 'forest', 'природа': 'nature',
    'геометрия': 'geometric', 'фигуры': 'shapes', 'линии': 'lines', 'сетка': 'grid', 'частицы': 'particles',
    'абстракция': 'abstraction', 'абстрактный': 'abstract', 'минимализм': 'minimal', 'минималистичный': 'minimal',
    'спокойный': 'calm', 'спокойно': 'calm', 'мягкий': 'soft', 'мягко': 'soft', 'динамика': 'kinetic motion',
    'динамичный': 'kinetic', 'технологии': 'technology', 'технологичный': 'technology', 'данные': 'data',
    'график': 'chart', 'наука': 'science', 'кристалл': 'crystal', 'лёд': 'ice', 'лед': 'ice', 'огонь': 'fire',
    'золото': 'gold', 'мрамор': 'marble', 'дерево': 'wood', 'керамика': 'ceramic', 'пластик': 'plastic',
    'объём': 'volume', 'объем': 'volume', 'шар': 'sphere', 'сфера': 'sphere', 'куб': 'cube', 'поток': 'flow',
    'рост': 'growth', 'сборка': 'assembly', 'праздник': 'celebration', 'подарок': 'gift', 'зима': 'winter',
    'снег': 'snow', 'весна': 'spring', 'цветы': 'flowers', 'акварель': 'watercolour', 'чернила': 'ink',
}


class EngineError(RuntimeError):
    pass


def require_engine() -> None:
    if not (ENGINE / 'styles.py').is_file():
        raise EngineError(
            f'Не найден движок стилей в {ENGINE}. Запустите ./setup.sh или задайте ZASTAVKA_ENGINE.')


def engine_commit() -> str:
    try:
        return sp.check_output(['git', '-C', str(ENGINE), 'rev-parse', '--short', 'HEAD'],
                               text=True, stderr=sp.DEVNULL).strip()
    except Exception:
        return 'unknown'


def translate(query: str) -> tuple[str, list[str]]:
    """Перевести русские слова запроса по словарю. Возвращает запрос и непереведённые слова."""
    out, missed = [], []
    for token in re.findall(r'[A-Za-zА-Яа-яЁё0-9\-]+', query):
        token = token.strip('-')  # ведущий дефис превратил бы слово в параметр команды поиска
        if not token:
            continue
        low = token.lower()
        if re.search(r'[а-яё]', low):
            if low in GLOSSARY:
                out.append(GLOSSARY[low])
            else:
                missed.append(token)
        else:
            out.append(token)
    return ' '.join(out), missed


def find(query: str, limit: int = 3, simple: bool = False, filters: dict | None = None) -> list[dict]:
    require_engine()
    cmd = [sys.executable, '-I', str(ENGINE / 'styles.py'), 'find', '--json', '--limit', str(limit)]
    if simple:
        cmd.append('--simple')
    for key, value in (filters or {}).items():
        if value:
            cmd += [f'--{key}', str(value)]
    cmd += [word for word in query.split() if not word.startswith('-')]
    run = sp.run(cmd, capture_output=True, text=True)
    if run.returncode:
        raise EngineError(run.stderr.strip() or 'Поиск по каталогу стилей завершился с ошибкой.')
    return json.loads(run.stdout or '[]')


def recipe(number: int) -> dict:
    require_engine()
    path = LIBRARY / 'recipes' / f'{int(number)}.json'
    if not path.is_file():
        raise EngineError(f'Стиля №{number} нет в каталоге (доступны 1…630).')
    return json.loads(path.read_text(encoding='utf-8'))


def still(number: int) -> Path:
    return LIBRARY / 'stills' / f'{int(number)}.webp'


@dataclass
class Study:
    number: int
    code: str
    name: str
    poster: int
    folder: Path
    letter: str

    def command(self, width: int, height: int, start: int, count: int) -> list[str]:
        return [str(self.folder / 'render'), self.letter, str(width), str(height), str(start), str(count)]

    def frames(self, width: int, height: int, start: int, count: int = 1) -> bytes:
        run = sp.run(self.command(width, height, start, count), cwd=self.folder, capture_output=True)
        data = run.stdout
        if run.returncode or len(data) != width * height * 3 * count:
            raise EngineError(f'Стиль №{self.number} не отрисовал кадр {width}×{height}.')
        return data


_PREPARE = threading.Lock()


def prepare(number: int, work: Path) -> Study:
    """Извлечь и собрать стиль. Под блокировкой: два одновременных предпросмотра не собирают один стиль дважды."""
    with _PREPARE:
        return _prepare(number, work)


def _prepare(number: int, work: Path) -> Study:
    """Извлечь исходники стиля в рабочую папку и собрать рендерер (один раз)."""
    require_engine()
    info = recipe(number)
    code = info['id']
    dest = work / 'studies' / str(int(number))
    if not (dest / 'recipe.json').is_file():
        dest.parent.mkdir(parents=True, exist_ok=True)
        run = sp.run([sys.executable, '-I', str(ENGINE / 'styles.py'), 'extract', str(int(number)), str(dest)],
                     capture_output=True, text=True)
        if run.returncode:
            raise EngineError(run.stderr.strip() or f'Не удалось извлечь стиль №{number}.')
    folder = dest / 'src' / code[:-1]
    if not (folder / 'render').is_file():
        run = sp.run(['bash', 'build.sh'], cwd=folder, capture_output=True, text=True)
        if run.returncode:
            raise EngineError(f'Стиль №{number} не собрался:\n{run.stderr.strip()[-1500:]}')
    return Study(int(number), code, info.get('style') or info.get('title', ''), int(info.get('poster', 72)),
                 folder, code[-1])
