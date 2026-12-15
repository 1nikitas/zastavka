# Сторонние компоненты

## cpp-3d-styles

- Источник: https://github.com/petergpt/cpp-3d-styles
- Версия: коммит `839fc73`
- Лицензия: MIT

Как используется: каталог стилей, поиск по нему и рендереры сцен на C++. Проект скачивается скриптом `setup.sh` в папку `engine/` и не изменяется. По команде `./setup.sh --atlas` дополнительно скачивается полный релиз `v1.0.0` в папку `atlas/`: его веб-каталог (глобус, поиск, экран стиля с роликами) служит главным экраном интерфейса «Заставки» и показывается без изменений, а панель «Заставки» добавляется в страницу при выдаче. Ролики и кадры в папках `examples/` и `docs/` отрисованы сценами этого проекта с переносом палитры и титрами «Заставки».

```text
MIT License

Copyright (c) 2026 petergpt and contributors

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
```

## Инструменты, которые вызываются как отдельные программы

- FFmpeg и ffprobe: кодирование и чтение видео. В репозиторий не включены, лицензия зависит от сборки.
- NumPy (BSD-3-Clause) и Pillow (MIT-CMU): расчёт цвета и отрисовка титров. Устанавливаются через `pip`.
