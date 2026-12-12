#!/usr/bin/env python3
"""Проверка целостности интерфейса без браузера.

Интерфейс теперь собирается: исходники в ui/src, готовые файлы в ui/dist.
Проверка ловит то, что не видно до первого запроса в браузере: несуществующий
компонент, иконку без пути, цвет вне токенов, отступ вне шкалы, ссылку на
внешний скрипт.

    python3 check_ui.py

Ни одного аргумента: файлы читаются рядом с собой.
"""
import os
import re
import sys

BASE = os.path.dirname(os.path.abspath(__file__))
UI = os.path.join(BASE, "ui")
SRC = os.path.join(UI, "src")
DIST = os.path.join(UI, "dist")

problems = []


def fail(message):
    problems.append(message)


def read(path):
    with open(path, encoding="utf-8") as handle:
        return handle.read()


def svelte_files():
    found = []
    for root, _dirs, files in os.walk(SRC):
        for name in sorted(files):
            if name.endswith(".svelte") or name.endswith(".js"):
                found.append(os.path.join(root, name))
    return sorted(found)


# --- исходники на месте ---

for needed in ("package.json", "vite.config.js", "tailwind.config.js", "index.html"):
    if not os.path.exists(os.path.join(UI, needed)):
        fail("НЕТ ФАЙЛА: ui/%s" % needed)
for needed in ("main.js", "App.svelte", "app.css"):
    if not os.path.exists(os.path.join(SRC, needed)):
        fail("НЕТ ФАЙЛА: ui/src/%s" % needed)

if problems:
    for line in problems:
        print(line)
    sys.exit(1)

files = svelte_files()
sources = {path: read(path) for path in files}

# --- каждый импорт с относительным путём ведёт в существующий файл ---

IMPORT = re.compile(r"""(?:from|import)\s+['"](\.[^'"]+)['"]""")
for path, text in sources.items():
    for target in IMPORT.findall(text):
        if target.endswith(".css"):
            continue
        resolved = os.path.normpath(os.path.join(os.path.dirname(path), target))
        if not any(resolved == other or resolved + ".svelte" == other
                   or resolved + ".js" == other for other in sources):
            fail("НЕТ ФАЙЛА: %s импортирует %s" % (os.path.relpath(path, BASE), target))

# --- каждая иконка нарисована ---

# Иконки теперь рисует кит: пути берём из его Icon, а не из своего файла.
icon_path = os.path.join(UI, "node_modules", "@monos", "ui", "src", "components", "Icon.svelte")
icon_source = read(icon_path) if os.path.exists(icon_path) else ""
icon_names = set(re.findall(r"^\s{4}([a-z]+):\s*'", icon_source, re.M))
if not icon_names:
    fail("ИКОНКИ: в Icon кита нет ни одной иконки")
used = set()
for path, text in sources.items():
    if path.endswith("Icon.svelte"):
        continue
    used.update(re.findall(r'<Icon\s+name="([a-z]+)"', text))
    used.update(re.findall(r"icon:\s*'([a-z]+)'", text))
for name in sorted(used - icon_names):
    fail("ИКОНКА БЕЗ ПУТИ: %s" % name)
print("иконок нарисовано: %d, использовано: %d" % (len(icon_names), len(used)))

# --- знаки навигации не путаются ---

# Один и тот же знак у раздела и у кнопки рядом: список каналов и каталог
# выглядели одинаково, и знак ничего не говорил.
app_source = sources.get(os.path.join(SRC, "App.svelte"), "")
main_icons = re.findall(r"icon:\s*'([a-z]+)'", app_source)
if len(main_icons) != len(set(main_icons)):
    fail("ЗНАКИ РАЗДЕЛОВ ПОВТОРЯЮТСЯ: %s" % ", ".join(main_icons))
plain_icons = set(re.findall(r'<Icon\s+name="([a-z]+)"', app_source))
clash = sorted(set(main_icons) & plain_icons)
if clash:
    fail("ЗНАК РАЗДЕЛА И ЗНАК КНОПКИ СОВПАДАЮТ: %s" % ", ".join(clash))
print("знаки навигации разные: %s" % ", ".join(sorted(set(main_icons) | plain_icons)))

# --- цвет приходит из токенов кита, а не из своего ---

# Свой цвет в разметке ломает тему: палитра перестаёт переключаться.
HEX = re.compile(r"#[0-9a-fA-F]{3,8}\b")
for path, text in sources.items():
    if path.endswith(("Icon.svelte",)):
        continue
    for line in text.splitlines():
        code = line.split("//")[0]
        if HEX.search(code):
            fail("СВОЙ ЦВЕТ: %s: %s" % (os.path.relpath(path, BASE), line.strip()[:90]))
print("своих цветов нет: цвета только из токенов кита")

# --- отступы на шкале кита ---

SCALE = {2, 4, 6, 8, 10, 12, 16, 20, 24, 32}
SPACING = re.compile(r"(?<![\w-])(?:padding|margin|gap)(?:-(?:top|right|bottom|left))?\s*:\s*([^;{}]*)")
for path, text in sources.items():
    for value in SPACING.findall(text):
        for px in re.findall(r"(?<![\w.-])(\d+)px", value):
            if int(px) not in SCALE:
                fail("ОТСТУП ВНЕ ШКАЛЫ: %s: %spx" % (os.path.relpath(path, BASE), px))
print("отступы на шкале кита")

# --- токены кита существуют ---

# Несуществующий токен не выдаёт ошибку: браузер молча рисует прозрачный фон
# или цвет по умолчанию. Нижняя панель разделов так осталась без подложки.
KIT_DIR = os.path.join(UI, "node_modules", "@monos", "ui", "src", "styles")
kit_tokens = set()
for name in ("tokens.css", "themes.css", "base.css"):
    kit_path = os.path.join(KIT_DIR, name)
    if not os.path.exists(kit_path):
        continue
    kit_tokens |= set(re.findall(r"(--ui-[a-z0-9-]+)\s*:", read(kit_path)))
used_tokens = {}
for path, text in sources.items():
    for token in re.findall(r"var\((--ui-[a-z0-9-]+)", text):
        used_tokens.setdefault(token, os.path.relpath(path, BASE))
for token in sorted(set(used_tokens) - kit_tokens):
    fail("НЕТ ТОКЕНА: %s: %s" % (token, used_tokens[token]))
print("токены кита на месте: %d" % len(used_tokens))

# --- стили кита подключены ---

kit_styles = any("@monos/ui/styles.css" in text for text in sources.values())
if not kit_styles:
    fail("НЕТ СТИЛЕЙ КИТА: ни один файл не подключает @monos/ui/styles.css")
print("стили кита подключены")

# --- внешних скриптов нет ---

entry = read(os.path.join(UI, "index.html"))
if re.search(r"<script[^>]+src=[\"']https?://", entry):
    fail("ВНЕШНИЙ СКРИПТ: сборка не нужна, а скрипт подключается извне")
if re.search(r"<link[^>]+href=[\"']https?://", entry):
    fail("ВНЕШНИЙ СКРИПТ: внешняя таблица стилей")
if "cdn" in entry:
    fail("ВНЕШНИЙ СКРИПТ: ссылка на cdn")
print("внешних скриптов нет")

# --- палитра выбирается атрибутом, как это делает ки�� ---

if "data-theme" not in entry or "data-mode" not in entry:
    fail("НЕТ ТЕМЫ: в разметке нет data-theme и data-mode")
print("тема и светлота выбираются атрибутом")

# --- мобильные правила: вырез, цель касания, поле ввода, hover только с мышью ---

def hover_unwrapped(text):
    """Строки с :hover { без @media (hover: hover) на строке выше."""
    lines = text.splitlines()
    bad = []
    for index, line in enumerate(lines):
        if not re.search(r":hover\s*\{", line):
            continue
        previous = next((lines[i] for i in range(index - 1, -1, -1) if lines[i].strip()), "")
        if "@media (hover: hover)" not in previous:
            bad.append(index + 1)
    return bad


index_html = read(os.path.join(UI, "index.html"))
if "viewport-fit=cover" not in index_html:
    fail("ВЫРЕЗ: в meta viewport нет viewport-fit=cover, отступы env() не работают")

def media_block(css, query):
    """Весь блок @media целиком, по парным скобкам: внутри него есть вложенные правила."""
    start = css.find(query)
    if start < 0:
        return ""
    depth = 0
    for index in range(css.index("{", start), len(css)):
        if css[index] == "{":
            depth += 1
        elif css[index] == "}":
            depth -= 1
            if depth == 0:
                return css[start:index + 1]
    return ""


app_css = read(os.path.join(SRC, "app.css"))
coarse = media_block(app_css, "@media (pointer: coarse)")
if "min-height: 48px" not in coarse:
    fail("ЦЕЛЬ КАСАНИЯ: в app.css нет правила min-height: 48px для пальца")
if "font-size: 16px" not in coarse:
    fail("ПОЛЕ: в app.css нет шрифта 16 px для полей на пальце (iOS увеличит страницу)")

for path in [os.path.join(SRC, "app.css"), os.path.join(SRC, "App.svelte")] + svelte_files():
    if not path.endswith((".css", ".svelte")):
        continue
    bad = hover_unwrapped(read(path))
    if bad:
        fail("HOVER: без @media (hover: hover) на касании залипает: %s, строки %s"
             % (os.path.relpath(path, BASE), ", ".join(map(str, bad))))
print("мобильные правила на месте")

# --- шрифты: только кит, и только со своего адреса ---

if os.path.isdir(DIST):
    built_css = [os.path.join(root, name) for root, _d, names in os.walk(os.path.join(DIST, "assets"))
                 for name in names if name.endswith(".css")]
    css_text = "\n".join(read(path) for path in built_css)
    if re.search(r"url\(\s*['\"]?https?:", css_text):
        fail("ШРИФТ: в собранном css есть внешний адрес, шрифт должен идти с нашего адреса")
    if "Medeo Mono" not in css_text:
        fail("ШРИФТ: в собранном css нет шрифта кита Medeo Mono")
    built_fonts = [n for _r, _d, names in os.walk(os.path.join(DIST, "assets")) for n in names if n.endswith(".woff2")]
    if not built_fonts:
        fail("ШРИФТ: в сборке нет woff2 кита")
    print("шрифты кита со своего адреса: %d файлов" % len(built_fonts))

# --- собранный вывод ---

if os.path.isdir(DIST):
    built_index = os.path.join(DIST, "index.html")
    if not os.path.exists(built_index):
        fail("СБОРКА: в ui/dist нет index.html")
    else:
        page = read(built_index)
        assets = re.findall(r'(?:src|href)="(/assets/[^"]+)"', page)
        if not assets:
            fail("СБОРКА: собранный index.html не ссылается на файлы сборки")
        for asset in assets:
            if not os.path.exists(os.path.join(DIST, asset.lstrip("/"))):
                fail("СБОРКА: нет файла %s" % asset)
        if "<script>" in page and "type=\"module\"" not in page:
            fail("СБОРКА: в собранной странице есть обычный скрипт")
        print("сборка на месте: %d файлов в assets" % len(assets))
else:
    # Без сборки проверки шрифтов и страницы молча пропускаются и дают ложное
    # «всё в порядке»: отсутствие сборки — это провал проверки, а не пропуск.
    fail("СБОРКА: нет ui/dist — сначала npm run build в ui/")

# --- служебные скрипты должны быть хотя бы синтаксически целы ---
# Они не входят в тесты, и опечатка в них всплыла бы только на стенде.
import py_compile
import tempfile

for script in ("ui_paths_check.py", "audit_media.py", "app.py", "tg.py"):
    path = os.path.join(BASE, script)
    if not os.path.exists(path):
        continue
    try:
        py_compile.compile(path, doraise=True,
                           cfile=os.path.join(tempfile.gettempdir(), script + "c"))
    except py_compile.PyCompileError as error:
        fail("СИНТАКСИС: %s: %s" % (script, str(error).splitlines()[-1][:120]))
print("служебные скрипты собираются")

if problems:
    print()
    for line in problems:
        print(line)
    sys.exit(1)

print("\nвсё в порядке")
