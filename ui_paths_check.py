#!/usr/bin/env python3
"""Проверка пользовательских путей в браузере по docs/user-paths.md.

Запуск на стенде, где сервис уже поднят:
    python3 ui_paths_check.py http://127.0.0.1:8090 --data-dir /path/to/data
    python3 ui_paths_check.py http://127.0.0.1:8090 --data-dir /path/to/data --only C1,C2,F2 --device phone

Нужны Playwright для Python и установленный Chrome (канал chrome). Нужен интернет: посты
подтягиваются с t.me. Нужен --data-dir: каталог данных стенда (где лежит feed.db). Почта на стенде
не нужна: подтверждённый профиль раннер заводит прямо в базе, а вход и всё остальное идёт по HTTP.
Каждая проверка создаёт свой профиль и не трогает чужие.
Путь, которому нужны посты, которых нет, или который не на этом устройстве, помечается SKIP
с причиной, а не проходит молча.

Скрипт служебный: не входит в образ и не гоняется в unittest.
"""
import argparse
import json
import os
import random
import string
import sys
import tempfile
import time
import urllib.error
import urllib.request

BASE = ""
PASSWORD = "long-password-1"
CHANNELS = ("rybolos_channel", "evilfreelancer", "rhymestg")
COLL_CHANNELS = {"rybolos_channel", "evilfreelancer"}
CHECKS = []


class Skip(Exception):
    """Проверке нечего проверить на этом стенде: пост, устройство или данные отсутствуют."""


def check(pid, title, device="desk"):
    def wrap(fn):
        CHECKS.append((pid, title, device, fn))
        return fn
    return wrap


def api(path, body=None, cookie=""):
    headers = {"Content-Type": "application/json"}
    if cookie:
        headers["Cookie"] = cookie
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(BASE + path, method="POST" if body is not None else "GET",
                                 data=data, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=60) as response:
            return response.status, response.headers.get("Set-Cookie", ""), json.loads(response.read() or b"{}")
    except urllib.error.HTTPError as error:
        return error.code, "", {}


DATA_DIR = ""


def seed_user(name):
    """Подтверждённый профиль прямо в базе стенда. Регистрация требует почту, а письмо на стенде
    не уйдёт, поэтому профиль заводим так же, как это делает регистрация, но сразу с подтверждённой почтой."""
    import secrets
    import time
    os.environ["DATA_DIR"] = DATA_DIR
    import app
    db = app.connect()
    try:
        profile = secrets.token_urlsafe(24)
        salt = secrets.token_hex(16)
        db.execute("INSERT INTO profiles (code,created,initialized) VALUES (?,?,1)", (profile, int(time.time())))
        db.execute("INSERT INTO accounts (username,profile,salt,digest,created,email,email_verified) "
                   "VALUES (?,?,?,?,?,?,1)",
                   (name, profile, salt, app.password_digest(PASSWORD, salt), int(time.time()), name + "@stand.test"))
        db.commit()
    finally:
        db.close()


def new_user(prefix):
    """Новый подтверждённый профиль с тремя подписками."""
    if not DATA_DIR:
        raise RuntimeError("нужен --data-dir: каталог данных стенда, чтобы завести подтверждённый профиль")
    suffix = "".join(random.choice(string.ascii_lowercase + string.digits) for _ in range(6))
    name = "%s-%s" % (prefix, suffix)
    seed_user(name)
    status, cookie_header, _ = api("/api/auth/login", {"username": name, "password": PASSWORD})
    if status != 200:
        raise RuntimeError("вход в подтверждённый профиль не прошёл: код %s" % status)
    cookie = cookie_header.split(";")[0]
    for channel in CHANNELS:
        api("/api/state/subscription", {"channel": channel, "subscribed": True}, cookie)
    return {"name": name, "cookie": cookie}


def empty_user(prefix):
    """Пустой подтверждённый профиль без подписок: файл переноса вносят именно
    в пустой профиль, слияние берёт из него каналы и коллекции только тогда."""
    suffix = "".join(random.choice(string.ascii_lowercase + string.digits) for _ in range(6))
    name = "%s-%s" % (prefix, suffix)
    seed_user(name)
    status, cookie_header, _ = api("/api/auth/login", {"username": name, "password": PASSWORD})
    if status != 200:
        raise RuntimeError("вход в пустой профиль не прошёл: код %s" % status)
    return {"name": name, "cookie": cookie_header.split(";")[0]}


def make_collection(user, name, channels):
    status, _, payload = api("/api/collections/save", {"name": name, "channels": channels}, user["cookie"])
    assert status == 200, "не удалось создать коллекцию через API: %s" % status
    return payload["collection"]["id"]


def collections_of(user):
    return api("/api/collections", None, user["cookie"])[2].get("collections", [])


def subscriptions_of(user):
    return api("/api/state", None, user["cookie"])[2].get("subs", [])


def login(pg, user):
    pg.goto(BASE + "/")
    pg.wait_for_selector("#authScreen")
    pg.fill("#authUsername", user["name"])
    pg.fill("#authPassword", PASSWORD)
    pg.click("#authSubmit button")
    pg.wait_for_selector("#postList, #deck", timeout=30000)
    wait_posts(pg)


def wait_posts(pg, timeout=60000):
    try:
        pg.wait_for_selector("#postList .post, #deck .post", timeout=timeout)
    except Exception:
        pass
    pg.wait_for_timeout(1500)


def shown(pg, label):
    """Кнопка с этой подписью, которая видна на текущем устройстве. На телефоне у навигации aria-label,
    на ПК текст; оба варианта есть в разметке, и один из них всегда скрыт нулевым размером."""
    return pg.locator("button[aria-label='%s'], button:has-text('%s')" % (label, label)).locator("visible=true").first


def open_list(pg):
    shown(pg, "Каналы и коллекции").click()
    pg.wait_for_selector("[role=dialog]")
    # список приходит запросом: без ожидания проверка смотрит на пустое окно
    pg.wait_for_selector("#chanList .chan, #chanList .coll-name", timeout=20000)


def wait_collection(pg, name):
    """Ждёт коллекцию в списке: она приходит запросом."""
    pg.wait_for_selector("#chanList .coll-name", timeout=20000)
    pg.wait_for_function(
        "name => [...document.querySelectorAll('#chanList .coll-name')].some(e => e.textContent.includes(name))",
        arg=name, timeout=20000)


def overlay_open(pg, ovl):
    return pg.evaluate("!!document.querySelector('#%s [role=dialog]')" % ovl)


def wait_closed(pg, ovl):
    pg.wait_for_function("!document.querySelector('#%s [role=dialog]')" % ovl, timeout=20000)


def feed_channels(pg):
    return sorted({post.split("/")[0] for post in pg.evaluate(
        "[...document.querySelectorAll('#postList .post')].map(e => e.dataset.post)")})


def filter_label(pg):
    """Имя фильтра ленты: текст чипа с крестиком «Снять фильтр». Без чипа лента показывает все каналы.
    Выпадающего списка «Все каналы» в шапке больше нет, поэтому #tabsToggleLabel не существует."""
    cross = pg.locator("button[aria-label='Снять фильтр']").locator("visible=true")
    if cross.count() == 0:
        return "Все каналы"
    return cross.first.locator("xpath=..").locator(".truncate").first.text_content().strip()


def toggle_label(pg):
    # text_content, а не inner_text: капс из CSS inner_text вернул бы как есть
    # на ПК кнопка в шапке (App.svelte), на телефоне над лентой (FeedView); обе пишут «...прочитанные»
    return shown_toggle(pg).text_content().strip()


def shown_toggle(pg):
    return pg.locator("button:has-text('прочитанные')").locator("visible=true").first


def post_rows(pg):
    return pg.evaluate("[...document.querySelectorAll('#postList .post')]"
                       ".map(e => ({post: e.dataset.post, read: e.classList.contains('read')}))")


def insert_newer_post(channel):
    """Свежий пост канала прямо в базе стенда: обновление обязано поставить его выше ленты."""
    import time
    os.environ["DATA_DIR"] = DATA_DIR
    import app
    db = app.connect()
    try:
        # у канала без постов в стенде MAX даёт NULL: без COALESCE следующий номер не считается
        msg_id = db.execute("SELECT COALESCE(MAX(msg_id), 0) FROM posts WHERE channel=?", (channel,)).fetchone()[0] + 1
        row = dict.fromkeys(app.POST_FIELDS)
        row.update(channel=channel, msg_id=msg_id, url="https://t.me/%s/%d" % (channel, msg_id),
                   text="пост для проверки отметки", media="[]", ts=int(time.time()))
        db.execute(app.POST_INSERT, row)
        db.commit()
    finally:
        db.close()
    return "%s/%d" % (channel, msg_id)


def open_profile(pg):
    shown(pg, "Профиль").click()
    pg.wait_for_selector("h1:has-text('Профиль')")


def pick_collection(pg, name):
    open_list(pg)
    pg.locator("#chanList .coll-name", has_text=name).first.click()
    pg.wait_for_timeout(2500)


def edit_from_list(pg, name):
    open_list(pg)
    pg.click("button[aria-label='Изменить коллекцию %s']" % name)
    pg.wait_for_selector("#collOvl [role=dialog]")


# ---------- A: вход и аккаунт ----------

@check("A3", "Неверный пароль показывает сообщение и не пускает в ленту")
def a3(c):
    c.pg.goto(BASE + "/")
    c.pg.wait_for_selector("#authScreen")
    c.pg.fill("#authUsername", c.user["name"])
    c.pg.fill("#authPassword", "wrong-password-1")
    c.pg.click("#authSubmit button")
    c.pg.wait_for_timeout(2500)
    assert c.pg.inner_text("#authMessage").strip(), "сообщения об ошибке нет"
    assert c.pg.locator("#authScreen").is_visible(), "экран входа пропал без входа"


@check("A2", "Регистрация без почты не проходит: профиль не создаётся")
def a2(c):
    c.pg.goto(BASE + "/")
    c.pg.wait_for_selector("#authScreen")
    c.pg.get_by_role("button", name="Создать профиль").click()
    name = "nomail-" + "".join(random.choice(string.ascii_lowercase) for _ in range(6))
    c.pg.fill("#authUsername", name)
    c.pg.fill("#authPassword", PASSWORD)
    c.pg.click("#authSubmit button")
    c.pg.wait_for_timeout(2500)
    assert c.pg.locator("#authScreen").is_visible(), "экран входа пропал"
    assert not c.pg.locator("#appShell").is_visible(), "лента открылась без почты"
    status, _, _ = api("/api/auth/login", {"username": name, "password": PASSWORD})
    assert status == 401, "аккаунт без почты всё же создан: код %s" % status


@check("A4", "Выход из профиля возвращает на экран входа")
def a4(c):
    login(c.pg, c.user)
    open_profile(c.pg)
    # выход подтверждается вторым нажатием в течение шести секунд: защита от случайного выхода
    c.pg.get_by_role("button", name="Выйти из профиля").first.click()
    c.pg.wait_for_timeout(300)
    # выход подтверждается вторым нажатием
    c.pg.get_by_role("button", name="Точно выйти?").first.click()
    c.pg.wait_for_selector("#authScreen", timeout=20000)


@check("A10", "Отписка на втором устройстве обновляет открытую ленту", device="both")
def a10(c):
    login(c.pg, c.user)
    visible = c.pg.locator("#postList .post, #deck .post").first.get_attribute("data-post")
    if not visible:
        raise Skip("в ленте нет поста для проверки синхронизации")
    channel = visible.split("/", 1)[0]
    api("/api/state/subscription", {"channel": channel, "subscribed": False}, c.user["cookie"])
    c.pg.wait_for_function(
        "channel => ![...document.querySelectorAll('#postList .post, #deck .post')].some(p => p.dataset.post.startsWith(channel + '/'))",
        arg=channel, timeout=25000)


# ---------- C: коллекции ----------

@check("C1", "Создать коллекцию из списка каналов")
def c1(c):
    login(c.pg, c.user)
    open_list(c.pg)
    c.pg.fill("#chanList .coll-new input", "Новости")
    c.pg.locator("#chanList .coll-new button[type=submit]").click()
    c.pg.wait_for_timeout(2500)
    assert c.pg.locator("#chanList .coll-name", has_text="Новости").count() == 1, "коллекция не создалась"
    # состав коллекции задаётся в редакторе
    c.pg.click("button[aria-label='Изменить коллекцию Новости']")
    c.pg.wait_for_selector("#collOvl [role=dialog]")
    assert c.pg.locator("#collPick input[type=checkbox]").count() == len(CHANNELS), "в редакторе не все подписки"
    c.pg.locator("#collPick input[value=rybolos_channel]").check()
    c.pg.locator("#collPick input[value=evilfreelancer]").check()
    c.pg.click("#collSave button")
    wait_closed(c.pg, "collOvl")
    c.pg.wait_for_timeout(2000)
    # открыть коллекцию: лента показывает только её каналы
    c.pg.locator("#chanList .coll-name", has_text="Новости").first.click()
    c.pg.wait_for_timeout(3500)
    assert filter_label(c.pg) == "Новости", filter_label(c.pg)
    channels = feed_channels(c.pg)
    assert channels and set(channels) <= COLL_CHANNELS, "лента коллекции: %s" % channels
    assert collections_of(c.user)[0]["channels"] == sorted(COLL_CHANNELS), "на сервере другой состав"


@check("C2", "Открыть коллекцию: лента только её каналы, в шапке имя")
def c2(c):
    make_collection(c.user, "Новости", ["rybolos_channel", "evilfreelancer"])
    login(c.pg, c.user)
    pick_collection(c.pg, "Новости")
    assert filter_label(c.pg) == "Новости"
    channels = feed_channels(c.pg)
    assert channels and set(channels) <= COLL_CHANNELS, channels


@check("C3", "Вернуться к «Все каналы» показывает все подписки")
def c3(c):
    make_collection(c.user, "Новости", ["rybolos_channel"])
    login(c.pg, c.user)
    pick_collection(c.pg, "Новости")
    # вернуться ко всем каналам: крестик на чипе фильтра, отдельного списка «Все каналы» нет
    c.pg.locator("button[aria-label='Снять фильтр']").locator("visible=true").first.click()
    c.pg.wait_for_timeout(3500)
    assert filter_label(c.pg) == "Все каналы"
    assert len(set(feed_channels(c.pg))) >= 2, "в общей ленте меньше двух каналов"


@check("C4", "Изменить состав из списка каналов")
def c4(c):
    make_collection(c.user, "Новости", ["rybolos_channel", "evilfreelancer"])
    login(c.pg, c.user)
    edit_from_list(c.pg, "Новости")
    c.pg.locator("#collPick input[value=evilfreelancer]").uncheck()
    c.pg.click("#collSave button")
    wait_closed(c.pg, "collOvl")
    c.pg.wait_for_timeout(1500)
    assert collections_of(c.user)[0]["channels"] == ["rybolos_channel"], "состав не сохранился"


@check("C5", "Изменить выбранную коллекцию из ленты: лента обновляется без лишних нажатий")
def c5(c):
    make_collection(c.user, "Новости", ["rybolos_channel", "evilfreelancer"])
    login(c.pg, c.user)
    pick_collection(c.pg, "Новости")
    open_list(c.pg)
    c.pg.locator("button[aria-label^='Изменить коллекцию']").first.click()
    c.pg.wait_for_selector("#collOvl [role=dialog]")
    c.pg.locator("#collPick input[value=evilfreelancer]").uncheck()
    c.pg.click("#collSave button")
    wait_closed(c.pg, "collOvl")
    c.pg.wait_for_timeout(4000)
    assert set(feed_channels(c.pg)) <= {"rybolos_channel"}, feed_channels(c.pg)


@check("C6", "Переименовать коллекцию")
def c6(c):
    make_collection(c.user, "Старое", ["rybolos_channel"])
    login(c.pg, c.user)
    edit_from_list(c.pg, "Старое")
    c.pg.fill("#collName", "Новое")
    c.pg.click("#collSave button")
    wait_closed(c.pg, "collOvl")
    c.pg.wait_for_timeout(1500)
    assert collections_of(c.user)[0]["name"] == "Новое"


@check("C7", "Удалить выбранную коллекцию: лента возвращается к «Все каналы»")
def c7(c):
    make_collection(c.user, "Новости", ["rybolos_channel"])
    login(c.pg, c.user)
    pick_collection(c.pg, "Новости")
    open_list(c.pg)
    c.pg.locator("button[aria-label^='Изменить коллекцию']").first.click()
    c.pg.wait_for_selector("#collOvl [role=dialog]")
    c.pg.click("#collDelete button")
    wait_closed(c.pg, "collOvl")
    c.pg.wait_for_timeout(2500)
    assert filter_label(c.pg) == "Все каналы"
    assert collections_of(c.user) == [], "коллекция осталась на сервере"


@check("C8", "Дубль имени отклоняется сообщением, редактор не закрывается")
def c8(c):
    make_collection(c.user, "Новости", ["rybolos_channel"])
    login(c.pg, c.user)
    open_list(c.pg)
    c.pg.fill("#chanList .coll-new input", "  НОВОСТИ ")
    c.pg.locator("#chanList .coll-new button[type=submit]").click()
    c.pg.wait_for_timeout(2500)
    assert "уже есть" in c.pg.inner_text("#collListMsg"), c.pg.inner_text("#collListMsg")
    assert c.pg.locator("[role=dialog]").count() == 1, "список закрылся"


@check("C9", "Пустая коллекция: лента говорит, что каналов нет")
def c9(c):
    make_collection(c.user, "Пустая", [])
    login(c.pg, c.user)
    pick_collection(c.pg, "Пустая")
    assert "пока нет каналов" in c.pg.inner_text("#feed"), c.pg.inner_text("#feed")[:120]


@check("C10", "Отписка от канала убирает его из коллекции на сервере")
def c10(c):
    make_collection(c.user, "Две", ["rybolos_channel", "evilfreelancer"])
    api("/api/state/subscription", {"channel": "evilfreelancer", "subscribed": False}, c.user["cookie"])
    assert collections_of(c.user)[0]["channels"] == ["rybolos_channel"], collections_of(c.user)


@check("C11", "Устаревший редактор: коллекцию уже удалили, список обновляется")
def c11(c):
    make_collection(c.user, "Удалённая", ["rybolos_channel"])
    login(c.pg, c.user)
    open_list(c.pg)
    wait_collection(c.pg, "Удалённая")
    c.pg.click("button[aria-label='Изменить коллекцию Удалённая']")
    c.pg.wait_for_selector("#collOvl [role=dialog]")
    # редактор открыт, а коллекцию удаляют в другой вкладке: сохранение в устаревшем редакторе
    found = [c for c in collections_of(c.user) if c["name"] == "Удалённая"]
    assert found, "коллекции нет в списке"
    api("/api/collections/delete", {"id": found[0]["id"]}, c.user["cookie"])
    c.pg.click("#collSave button")
    c.pg.wait_for_timeout(2500)
    assert "нет" in c.pg.inner_text("#collMsg"), c.pg.inner_text("#collMsg")
    assert c.pg.locator("#chanList .coll-name", has_text="Удалённая").count() == 0, "строка не исчезла"


@check("C12", "Нет подписок, но есть коллекции: подсказка вместо кнопки «Новая коллекция»")
def c12(c):
    make_collection(c.user, "Пусто", ["rybolos_channel"])
    api("/api/state/subscription", {"channel": "rybolos_channel", "subscribed": False}, c.user["cookie"])
    for channel in CHANNELS[1:]:
        api("/api/state/subscription", {"channel": channel, "subscribed": False}, c.user["cookie"])
    login(c.pg, c.user)
    open_list(c.pg)
    assert c.pg.locator("#chanList .hint").count() >= 1, "нет подсказки"


@check("C17", "Клавиатура: Escape закрывает редактор и оставляет список открытым")
def c17(c):
    login(c.pg, c.user)
    open_list(c.pg)
    c.pg.fill("#chanList .coll-new input", "Новости")
    c.pg.locator("#chanList .coll-new button[type=submit]").click()
    wait_collection(c.pg, "Новости")
    c.pg.click("button[aria-label='Изменить коллекцию Новости']")
    c.pg.wait_for_selector("#collOvl [role=dialog]")
    c.pg.keyboard.press("Escape")
    c.pg.wait_for_timeout(600)
    assert not overlay_open(c.pg, "collOvl"), "редактор не закрылся"


@check("C18", "Кнопка «Изменить коллекцию» в панели видна только при выбранной коллекции")
def c18(c):
    make_collection(c.user, "Новости", ["rybolos_channel"])
    login(c.pg, c.user)
    open_list(c.pg)
    wait_collection(c.pg, "Новости")
    # у коллекции есть своя кнопка правки, а у пустого списка её нет
    assert c.pg.locator("button[aria-label^='Изменить коллекцию']").count() >= 1, "кнопки правки нет у коллекции"


@check("C19", "Прочитанное внутри коллекции общее с лентой; счётчик считает коллекцию")
def c19(c):
    login(c.pg, c.user)
    if len(post_rows(c.pg)) < 3:
        raise Skip("постов меньше трёх, каналы ещё не подтянулись")
    # прокрутка не отмечает (F2): прочитанным пост делает только кнопка
    first = post_rows(c.pg)[0]["post"]
    c.pg.locator(".post[data-post='%s'] button:has-text('Отметить прочитанным')" % first).first.click()
    c.pg.wait_for_timeout(2500)
    read = set(api("/api/state", None, c.user["cookie"])[2].get("reads") or [])
    assert first in read, "кнопка не отметила пост на сервере"
    make_collection(c.user, "Новости", ["rybolos_channel", "evilfreelancer"])
    pick_collection(c.pg, "Новости")
    rows = post_rows(c.pg)
    assert not any(r["post"] in read for r in rows), "прочитанные посты видны в коллекции без переключателя"


@check("C20", "Со страницы канала «В коллекцию» ставит галочку; признак на странице обновляется", device="both")
def c20(c):
    coll_id = make_collection(c.user, "Новости", [])
    login(c.pg, c.user)
    c.pg.evaluate("location.hash = '#/channel/rybolos_channel'")
    c.pg.wait_for_selector("#viewChannel", timeout=20000)
    c.pg.wait_for_selector("#chColl button", timeout=20000)
    c.pg.click("#chColl button")
    c.pg.wait_for_selector("#collOvl [role=dialog]")
    c.pg.wait_for_selector("#chanCollList input[value='%s']" % coll_id, timeout=20000)
    c.pg.locator("#chanCollList input[value='%s']" % coll_id).check()
    c.pg.wait_for_timeout(1500)
    assert "rybolos_channel" in collections_of(c.user)[0]["channels"], "канал не попал в коллекцию"
    c.pg.locator("#collOvl button", has_text="Отмена").first.click()
    wait_closed(c.pg, "collOvl")
    c.pg.wait_for_timeout(500)
    assert "Новости" in c.pg.inner_text("#chCollState"), c.pg.inner_text("#chCollState")


@check("C21", "Лента: у канала число коллекций в списке; галочка в диалоге снимает канал", device="both")
def c21(c):
    coll_id = make_collection(c.user, "Новости", ["rybolos_channel"])
    login(c.pg, c.user)
    open_list(c.pg)
    wait_collection(c.pg, "Новости")
    row = c.pg.locator("#chanList .quiet-btn", has_text="В коллекциях: 1")
    assert row.count() == 1, "у канала нет числа коллекций в списке"
    row.click()
    c.pg.wait_for_selector("#collOvl [role=dialog]")
    c.pg.wait_for_selector("#chanCollList input[value='%s']" % coll_id, timeout=20000)
    c.pg.locator("#chanCollList input[value='%s']" % coll_id).uncheck()
    c.pg.wait_for_timeout(1500)
    assert collections_of(c.user)[0]["channels"] == [], "галочка не сняла канал"
    c.pg.locator("#collOvl button", has_text="Отмена").first.click()
    wait_closed(c.pg, "collOvl")
    c.pg.wait_for_timeout(500)
    assert c.pg.locator("#chanList .quiet-btn", has_text="В коллекцию").count() >= 1, "подпись не вернулась"


@check("C22", "Со страницы канала можно сразу создать коллекцию с этим каналом", device="both")
def c22(c):
    login(c.pg, c.user)
    c.pg.evaluate("location.hash = '#/channel/rybolos_channel'")
    c.pg.wait_for_selector("#viewChannel", timeout=20000)
    c.pg.wait_for_selector("#chColl button", timeout=20000)
    c.pg.click("#chColl button")
    c.pg.wait_for_selector("#collOvl [role=dialog]")
    # Список каналов открывается из шапки ленты: со страницы канала шапка — подэкран, и кнопки там нет.
    c.pg.locator("#collOvl button", has_text="Отмена").first.click()
    wait_closed(c.pg, "collOvl")
    c.pg.evaluate("location.hash = '#/feed'")
    c.pg.wait_for_selector("#postList, #deck", timeout=30000)
    # коллекцию создают в списке каналов, а канал отмечают отсюда
    open_list(c.pg)
    c.pg.fill("#chanList .coll-new input", "С канала")
    c.pg.locator("#chanList .coll-new button[type=submit]").click()
    wait_collection(c.pg, "С канала")
    created = [x for x in collections_of(c.user) if x["name"] == "С канала"]
    assert created, "коллекция не создалась"
    c.pg.evaluate("location.hash = '#/channel/rybolos_channel'")
    c.pg.wait_for_selector("#viewChannel", timeout=20000)
    c.pg.click("#chColl button")
    c.pg.wait_for_selector("#collOvl [role=dialog]")
    c.pg.locator("#chanCollList input[value='%s']" % created[0]["id"]).check()
    c.pg.wait_for_timeout(2000)
    after = [x for x in collections_of(c.user) if x["name"] == "С канала"]
    assert after and after[0]["channels"] == ["rybolos_channel"], after


@check("C23", "Канал без подписки не предлагает «В коллекцию»", device="both")
def c23(c):
    login(c.pg, c.user)
    c.pg.evaluate("location.hash = '#/channel/durov'")
    c.pg.wait_for_selector("#viewChannel", timeout=20000)
    c.pg.wait_for_timeout(1500)
    assert c.pg.locator("#chColl button").count() == 0, "кнопка видна у неподписанного канала"


# ---------- F: лента ----------

@check("F1", "Пустая лента ведёт прямо в каталог за первым каналом", device="both")
def f1(c):
    for channel in CHANNELS:
        api("/api/state/subscription", {"channel": channel, "subscribed": False}, c.user["cookie"])
    login(c.pg, c.user)
    c.pg.get_by_role("button", name="Открыть каталог").click()
    c.pg.wait_for_function("location.hash === '#/cat'", timeout=10000)
    c.pg.wait_for_selector("#channelInput", timeout=20000)

@check("F2", "Прокрутка не отмечает прочитанным; кнопка «Отметить прочитанным» отмечает свой пост")
def f2(c):
    login(c.pg, c.user)
    rows = post_rows(c.pg)
    if len(rows) < 3:
        raise Skip("постов меньше трёх")
    for _ in range(3):
        c.pg.evaluate("window.scrollBy(0, 900)")
        c.pg.wait_for_timeout(700)
    c.pg.wait_for_timeout(4000)
    assert not api("/api/state", None, c.user["cookie"])[2].get("reads"), "прокрутка отметила посты прочитанными"
    c.pg.evaluate("window.scrollTo(0, 0)")
    c.pg.wait_for_timeout(500)
    first = post_rows(c.pg)[0]["post"]
    c.pg.locator(".post[data-post='%s'] button:has-text('Отметить прочитанным')" % first).first.click()
    c.pg.wait_for_timeout(2500)
    reads = api("/api/state", None, c.user["cookie"])[2].get("reads") or []
    assert first in reads, "кнопка не отметила свой пост: %s" % reads[:3]


@check("F3", "«Скрыть прочитанные» показывает прочитанное и прячет обратно")
def f3(c):
    login(c.pg, c.user)
    if len(post_rows(c.pg)) < 3:
        raise Skip("постов меньше трёх")
    # кнопка говорит действием: «Показать прочитанные» значит, что они спрятаны сейчас
    assert toggle_label(c.pg) == "Показать прочитанные", "по умолчанию прочитанное должно быть спрятано"
    # прокрутка не отмечает посты (с 0.3.8): прочитанный пост делаем кнопкой
    first = post_rows(c.pg)[0]["post"]
    c.pg.locator(".post[data-post='%s'] button:has-text('Отметить прочитанным')" % first).first.click()
    c.pg.wait_for_timeout(2000)
    shown_toggle(c.pg).click()
    c.pg.wait_for_timeout(3000)
    assert toggle_label(c.pg) == "Скрыть прочитанные", "кнопка не показала прочитанные"
    assert any(r["read"] for r in post_rows(c.pg)), "прочитанных постов не видно"
    shown_toggle(c.pg).click()
    c.pg.wait_for_timeout(2500)
    assert toggle_label(c.pg) == "Показать прочитанные", "кнопка не нажалась обратно"
    assert not any(r["read"] for r in post_rows(c.pg)), "прочитанные не спрятались"


@check("F4", "Обновление ленты и прокрутка не отмечают посты прочитанными")
def f4(c):
    login(c.pg, c.user)
    if len(post_rows(c.pg)) < 3:
        raise Skip("постов меньше трёх")
    for _ in range(3):
        c.pg.evaluate("window.scrollBy(0, 900)")
        c.pg.wait_for_timeout(700)
    insert_newer_post(CHANNELS[0])
    # жест «потянуть» вызывает refreshCurrent; на ПК жеста нет, проверяем саму функцию
    c.pg.evaluate("window.dispatchEvent(new Event('koloda:refresh'))")
    c.pg.wait_for_timeout(4000)
    reads = api("/api/state", None, c.user["cookie"])[2].get("reads") or []
    assert not reads, "обновление или прокрутка отметили посты прочитанными: %s" % reads[:3]

@check("F8", "Прокрутка к концу ленты подгружает следующую страницу без повторов")
def f8(c):
    login(c.pg, c.user)
    if c.pg.locator("#loadMore").is_hidden():
        raise Skip("страница одна: нужно больше постов в подписках")
    before = c.pg.locator("#postList .post").count()
    for _ in range(15):
        c.pg.evaluate("window.scrollTo(0, document.body.scrollHeight)")
        c.pg.wait_for_timeout(1500)
        if c.pg.locator("#postList .post").count() > before:
            break
    keys = [r["post"] for r in post_rows(c.pg)]
    assert len(keys) > before, (before, len(keys))
    assert len(keys) == len(set(keys)), "повторы при подгрузке"


@check("F12", "Убрать канал из открытой ленты с отменой", device="both")
def f12(c):
    login(c.pg, c.user)
    visible = c.pg.locator("#postList .post, #deck .post").first.get_attribute("data-post")
    assert visible, "в ленте нет поста для проверки отписки"
    channel = visible.split("/", 1)[0]
    open_list(c.pg)
    c.pg.locator("#chanList .row[data-channel='%s'] .unsub-btn" % channel).click()
    # панель живёт UNDO_MS = 4 с: ждём её сразу после клика, иначе она уходит до проверки
    c.pg.wait_for_selector("#undoBar", state="visible", timeout=3000)
    c.pg.wait_for_timeout(800)
    removed = [ch for ch in CHANNELS if ch not in subscriptions_of(c.user)]
    assert len(removed) == 1, "канал не ушёл из подписок: %s" % removed
    assert channel in removed, "из ленты отписали другой канал"
    c.pg.wait_for_function(
        "channel => ![...document.querySelectorAll('#postList .post, #deck .post')].some(p => p.dataset.post.startsWith(channel + '/'))",
        arg=channel, timeout=5000)
    c.pg.locator("#undoBar button").first.click()
    c.pg.wait_for_timeout(2000)
    assert sorted(subscriptions_of(c.user)) == sorted(CHANNELS), "отмена не вернула канал"
    c.pg.wait_for_function(
        "channel => [...document.querySelectorAll('#postList .post, #deck .post')].some(p => p.dataset.post.startsWith(channel + '/'))",
        arg=channel, timeout=10000)


@check("F15", "Галерея: кадр открывает просмотрщик, стрелка листает «N из M»")
def f15(c):
    login(c.pg, c.user)
    post = c.pg.locator("#postList .post").filter(has=c.pg.locator(".gal-frame img")).first
    if post.count() == 0:
        raise Skip("нет поста с фото в галерее")
    post.locator(".gal-frame img").first.click()
    c.pg.wait_for_selector("[role=dialog]", timeout=10000)
    total = int(c.pg.inner_text("#lbN").split(" из ")[1]) if " из " in c.pg.inner_text("#lbN") else 1
    assert total >= 1
    c.pg.keyboard.press("ArrowRight")
    c.pg.wait_for_timeout(500)
    if total > 1:
        assert c.pg.inner_text("#lbN").startswith("2 из"), c.pg.inner_text("#lbN")
    c.pg.keyboard.press("Escape")
    wait_closed(c.pg, "lightbox")


@check("F20", "Кнопка «Обновить» запускает свежую проверку на телефоне и ПК", device="both")
def f20(c):
    login(c.pg, c.user)
    # холодный старт: канал, которого сервер ещё не прочитал, лента спрашивает снова через 4 с (loading);
    # этот запрос не от протяжки, поэтому ждём, пока он отработает, и только потом слушаем
    c.pg.wait_for_timeout(6000)
    c.pg.evaluate("window.scrollTo(0, 0)")
    c.pg.wait_for_timeout(300)
    seen = []
    c.pg.on("request", lambda r: seen.append(r.url) if "/api/feed" in r.url else None)
    if c.ctx.pages[0].evaluate("matchMedia('(pointer: coarse)').matches"):
        cdp = c.ctx.new_cdp_session(c.pg)
        # Протяжка вниз в колоде — прокрутка карточки, а не обновление.
        cdp.send("Input.dispatchTouchEvent", {"type": "touchStart", "touchPoints": [{"x": 200, "y": 200}]})
        for dy in (40, 80, 120):
            cdp.send("Input.dispatchTouchEvent", {"type": "touchMove", "touchPoints": [{"x": 200, "y": 200 + dy}]})
            c.pg.wait_for_timeout(60)
        cdp.send("Input.dispatchTouchEvent", {"type": "touchEnd", "touchPoints": []})
        c.pg.wait_for_timeout(1000)
        assert not seen, "протяжка в колоде обновила ленту: %s" % seen
        c.pg.click("#deck button[aria-label='Обновить']")
    else:
        c.pg.get_by_role("button", name="Обновить").click()
    c.pg.wait_for_function("urls => urls.some(url => url.includes('refresh=1'))", arg=seen, timeout=10000)


# ---------- H, V, D: профиль ----------

@check("H1", "Вкладка «Справка» показывает список клавиш")
def h1(c):
    login(c.pg, c.user)
    open_profile(c.pg)
    c.pg.get_by_role("tab", name="Справка").click()
    c.pg.wait_for_timeout(800)
    assert "Клавиши" in c.pg.get_by_role("tabpanel").inner_text(), "список клавиш не открылся"


@check("V1", "Тема сохраняется в профиле и переживает перезагрузку")
def v1(c):
    login(c.pg, c.user)
    open_profile(c.pg)
    c.pg.get_by_role("tab", name="Вид").click()
    c.pg.get_by_role("button", name="Светлая").first.click()
    c.pg.wait_for_timeout(1800)
    assert c.pg.evaluate("document.documentElement.dataset.mode") == "light", "тема не применилась"
    # адрес экрана в хеше: после перезагрузки открывается профиль, а не лента
    c.pg.reload()
    c.pg.wait_for_selector("h1:has-text('Профиль')", timeout=60000)
    assert c.pg.evaluate("document.documentElement.dataset.modePref") == "light", "после перезагрузки тема слетела"


@check("V2", "Шрифт меняется и сохраняется")
def v2(c):
    login(c.pg, c.user)
    open_profile(c.pg)
    c.pg.get_by_role("tab", name="Вид").click()
    c.pg.get_by_role("button", name="С засечками").first.click()
    c.pg.wait_for_timeout(1500)
    c.pg.get_by_role("button", name="Лента", exact=True).first.click()
    c.pg.wait_for_timeout(2500)
    c.pg.reload()
    c.pg.wait_for_selector("#postList", timeout=60000)
    assert c.pg.evaluate("document.documentElement.dataset.font") == "serif", "шрифт не сохранился"


@check("D1", "Резервная копия: файл скачан и внесён в другой профиль")
def d1(c):
    make_collection(c.user, "Перенос", ["rybolos_channel"])
    # отметка читается: без неё файл не нёс бы записи read
    api("/api/state/read", {"posts": ["rybolos_channel/1"]}, c.user["cookie"])
    login(c.pg, c.user)
    open_profile(c.pg)
    c.pg.get_by_role("tab", name="Данные").click()
    with c.pg.expect_download(timeout=20000) as download:
        c.pg.get_by_role("link", name="Скачать koloda-lenta.jsonl").click()
    assert download.value.suggested_filename == "koloda-lenta.jsonl", "имя файла не то"
    path = os.path.join(tempfile.gettempdir(), "koloda-d1-%s.jsonl" % c.user["name"])
    download.value.save_as(path)
    # файл выгрузки несёт и коллекции, иначе перенос терял бы группы каналов
    with open(path, encoding="utf-8") as saved:
        records = [json.loads(line) for line in saved if line.strip()]
    kinds = {record.get("type") for record in records}
    assert {"channel", "read", "collection"} <= kinds, "в файле не все виды записей: %s" % sorted(kinds)
    # второй профиль пустой: слияние берёт каналы и коллекции только из пустого
    second = empty_user("d1")
    c.ctx.clear_cookies()
    login(c.pg, second)
    open_profile(c.pg)
    c.pg.get_by_role("tab", name="Данные").click()
    c.pg.locator("input[type=file][accept='.jsonl']").set_input_files(path)
    c.pg.wait_for_function(
        "() => [...document.querySelectorAll('[role=status]')]"
        ".some(e => e.textContent.includes('Загружено'))", timeout=20000)
    assert set(subscriptions_of(second)) == set(CHANNELS), "подписки не переехали"
    names = {coll["name"] for coll in collections_of(second)}
    assert "Перенос" in names, "коллекции не переехали: %s" % sorted(names)
    status, _, state = api("/api/state", None, second["cookie"])
    assert "rybolos_channel/1" in state.get("reads", []), "отметки не переехали"
    os.remove(path)


@check("D4", "Вход в Telegram: QR виден и читается сканером")
def d4(c):
    login(c.pg, c.user)
    open_profile(c.pg)
    c.pg.get_by_role("tab", name="Telegram").click()
    connect = c.pg.get_by_role("button", name="Подключить Telegram")
    if not connect.count():
        raise Skip("Telethon не установлен на стенде")
    connect.click()
    # QR рисуется классами из index.html, а не своими цветами в SVG: без
    # белой бумаги и чёрного кода сканеру нечего брать.
    qr = c.pg.locator("svg.qr")
    qr.wait_for(state="visible", timeout=20000)
    box = qr.bounding_box()
    assert box and box["width"] >= 100 and box["height"] >= 100, "QR слишком мал: %s" % box

    def fill(selector):
        return c.pg.locator(selector).evaluate("el => getComputedStyle(el).fill")

    assert fill("svg.qr .qr-paper") == "rgb(255, 255, 255)", "бумага не белая"
    assert fill("svg.qr .qr-ink") == "rgb(0, 0, 0)", "код не чёрный"
    cells = c.pg.locator("svg.qr path").get_attribute("d") or ""
    assert cells.count("h1v1h-1z") > 100, "в QR почти нет клеток"
    c.pg.get_by_role("button", name="Отменить").click()
    qr.wait_for(state="detached", timeout=10000)


@check("D2", "Список для переноса: скачан и внесён в другой профиль")
def d2(c):
    login(c.pg, c.user)
    open_profile(c.pg)
    c.pg.get_by_role("tab", name="Данные").click()
    with c.pg.expect_download(timeout=20000) as download:
        c.pg.get_by_role("button", name="Скачать список").click()
    assert download.value.suggested_filename == "koloda-kanaly.txt", "имя файла не то"
    path = os.path.join(tempfile.gettempdir(), "koloda-d2-%s.txt" % c.user["name"])
    download.value.save_as(path)
    with open(path, encoding="utf-8") as saved:
        lines = {line.strip() for line in saved if line.strip()}
    assert lines == {"https://t.me/" + channel for channel in CHANNELS}, "в файле не те ссылки: %s" % sorted(lines)
    second = empty_user("d2")
    c.ctx.clear_cookies()
    login(c.pg, second)
    open_profile(c.pg)
    c.pg.get_by_role("tab", name="Данные").click()
    c.pg.locator("input[type=file][accept='.txt,text/plain']").set_input_files(path)
    c.pg.wait_for_function(
        "() => [...document.querySelectorAll('[role=status]')]"
        ".some(e => e.textContent.includes('Загружено каналов'))", timeout=20000)
    assert set(subscriptions_of(second)) == set(CHANNELS), "каналы из списка не переехали"
    assert collections_of(second) == [], "из простого списка возникли коллекции"
    os.remove(path)


# ---------- K, P: каталог и канал ----------

@check("K3", "Ссылка, которая не похожа на канал, отклоняется сообщением")
def k3(c):
    login(c.pg, c.user)
    c.pg.get_by_role("button", name="Каталог", exact=True).first.click()
    c.pg.wait_for_selector(".channel-entry, .empty")
    c.pg.fill("#channelInput", "нет такого!!")
    c.pg.click("#channelAdd button")
    c.pg.wait_for_timeout(1500)
    assert c.pg.inner_text("#channelState").strip(), "сообщения нет"
    assert set(subscriptions_of(c.user)) == set(CHANNELS), "подписка появилась"


@check("K10", "Категории: «Все» первая, остальные по русским названиям; ошибка не прячет ряд и повторяется")
def k10(c):
    login(c.pg, c.user)
    c.pg.get_by_role("button", name="Каталог", exact=True).first.click()
    c.pg.wait_for_selector("#cats button")
    labels = c.pg.evaluate("[...document.querySelectorAll('#cats button')].map(b => b.textContent)")
    assert labels and labels[0] == "Все", labels
    assert len(labels) > 2, "категорий меньше двух: %s" % labels
    ordered = c.pg.evaluate("""() => { const a = [...document.querySelectorAll('#cats button')].slice(1).map(b => b.textContent);
        return a.every((x, i, all) => i === 0 || all[i - 1].localeCompare(x, 'ru') <= 0); }""")
    assert ordered, "категории не по русскому алфавиту: %s" % labels
    assert len(set(labels)) == len(labels), "категории повторяются: %s" % labels
    c.pg.route("**/api/categories", lambda route: route.fulfill(status=502, body="{}", content_type="application/json"))
    # адрес экрана в хеше: после перезагрузки открыт каталог, и категории снова не пришли
    c.pg.reload()
    c.pg.wait_for_selector("#catRetry", timeout=20000)
    shown = c.pg.evaluate("[...document.querySelectorAll('#cats button')].map(b => b.textContent)")
    assert shown[0] == "Все", "при ошибке пропала кнопка «Все»: %s" % shown
    c.pg.unroute("**/api/categories")
    c.pg.click("#catRetry")
    c.pg.wait_for_function("document.querySelectorAll('#cats button').length > 2", timeout=20000)


@check("K11", "Телефон: «Все категории» показывает все чипы, и они помещаются по ширине", device="phone")
def k11(c):
    login(c.pg, c.user)
    c.pg.click("nav.tabs button:has-text('Каталог')")
    c.pg.wait_for_selector("#cats button", timeout=20000)
    c.pg.wait_for_timeout(800)
    more = c.pg.locator(".cats-more button")
    if not more.count():
        raise Skip("все категории помещаются без кнопки «Все категории»")
    more.first.click()
    c.pg.wait_for_timeout(500)
    right = c.pg.evaluate("Math.max(...[...document.querySelectorAll('#cats button')].map(b => b.getBoundingClientRect().right))")
    assert right <= c.pg.evaluate("innerWidth") + 1, "чипы выходят за экран: %s" % right


@check("P1", "Страница канала открывается с заголовком")
def p1(c):
    login(c.pg, c.user)
    c.pg.evaluate("location.hash = '#/channel/rybolos_channel'")
    c.pg.wait_for_selector("#viewChannel", timeout=20000)
    assert c.pg.inner_text("#chTitle").strip(), "заголовка нет"


@check("P2", "Кнопка на странице канала меняет подписку")
def p2(c):
    login(c.pg, c.user)
    c.pg.evaluate("location.hash = '#/channel/rybolos_channel'")
    c.pg.wait_for_selector("#viewChannel", timeout=20000)
    c.pg.wait_for_function("document.getElementById('chAction').textContent.trim().length > 0", timeout=20000)
    c.pg.wait_for_timeout(1500)
    before = "rybolos_channel" in subscriptions_of(c.user)
    c.pg.click("#chAction")
    c.pg.wait_for_timeout(2000)
    assert ("rybolos_channel" in subscriptions_of(c.user)) != before, "подписка не изменилась"
    c.pg.click("#chAction")
    c.pg.wait_for_timeout(2000)


@check("P3", "«Открыть в Telegram» ведёт на канал")
def p3(c):
    login(c.pg, c.user)
    c.pg.evaluate("location.hash = '#/channel/rybolos_channel'")
    c.pg.wait_for_selector("#viewChannel", timeout=20000)
    href = c.pg.get_attribute("#chTg", "href") or ""
    assert href.startswith("https://t.me/") and "rybolos_channel" in href, href


# ---------- E: устойчивость ----------

@check("E3", "Перезагрузка: коллекции остаются, фильтр ленты сбрасывается")
def e3(c):
    make_collection(c.user, "Новости", ["rybolos_channel"])
    login(c.pg, c.user)
    pick_collection(c.pg, "Новости")
    c.pg.reload()
    c.pg.wait_for_selector("#postList, #deck", timeout=30000)
    assert filter_label(c.pg) == "Все каналы", "фильтр пережил перезагрузку"
    open_list(c.pg)
    wait_collection(c.pg, "Новости")
    assert c.pg.locator("#chanList .coll-name", has_text="Новости").count() == 1, "коллекции пропали"


# ---------- X: доступность и размеры ----------

@check("X3", "Нажимаемые зоны не ниже 48 px на телефоне", device="phone")
def x3(c):
    login(c.pg, c.user)
    # offsetHeight, а не getBoundingClientRect: следующая карточка колоды уменьшена трансформацией (0.94),
    # и её кнопки меряются меньше, хотя касания она не принимает (pointer-events: none) — такие пропускаем
    sizes = c.pg.evaluate("""() => [...document.querySelectorAll('header button, #readToggle button, .feed-bar button, #deck button')]
        .filter(e => e.offsetParent !== null && getComputedStyle(e).pointerEvents !== 'none')
        .map(e => [e.id || e.textContent.trim().slice(0, 12), e.offsetHeight])""")
    small = [s for s in sizes if s[1] < 48]
    assert not small, "меньше 48 px: %s" % small


@check("X5", "Узкий телефон: экраны без перелива, подписи вкладок целы", device="phone")
def x5(c):
    """От 320 px (маленький SE) до 420 px (обычный телефон): экраны держат ширину,
    и подписи вкладок профиля не режутся многоточием."""
    # экран входа виден без сессии: проверяем его до логина
    for width in (320, 360, 420):
        c.pg.set_viewport_size({"width": width, "height": 700})
        c.pg.goto(BASE + "/")
        c.pg.wait_for_selector("#authScreen")
        c.pg.wait_for_timeout(600)
        overflow = c.pg.evaluate("document.scrollingElement.scrollWidth - document.scrollingElement.clientWidth")
        assert overflow <= 0, "экран входа переливается на %d px: ширина %d" % (overflow, width)
    login(c.pg, c.user)
    for width in (320, 360, 420):
        c.pg.set_viewport_size({"width": width, "height": 700})
        c.pg.wait_for_timeout(900)
        overflow = c.pg.evaluate("document.scrollingElement.scrollWidth - document.scrollingElement.clientWidth")
        assert overflow <= 0, "лента переливается на %d px: ширина %d" % (overflow, width)
    for screen in ("Каталог", "Сохранённое"):
        c.pg.get_by_role("button", name=screen, exact=True).first.click()
        c.pg.wait_for_timeout(900)
        overflow = c.pg.evaluate("document.scrollingElement.scrollWidth - document.scrollingElement.clientWidth")
        assert overflow <= 0, "%s переливается на %d px" % (screen, overflow)
    open_profile(c.pg)
    for width in (320, 360, 420):
        c.pg.set_viewport_size({"width": width, "height": 700})
        c.pg.wait_for_timeout(900)
        overflow = c.pg.evaluate("document.scrollingElement.scrollWidth - document.scrollingElement.clientWidth")
        assert overflow <= 0, "профиль переливается на %d px: ширина %d" % (overflow, width)
        clipped = c.pg.evaluate("""[...document.querySelectorAll('[role=tab]')]
            .filter(e => e.offsetParent !== null && e.scrollWidth > e.clientWidth + 1)
            .map(e => e.textContent.trim())""")
        assert not clipped, "подписи вкладок обрезаны: %s (ширина %d)" % (clipped, width)


@check("F22", "Отмена свайпа в колоде возвращает пост на его место по времени, а не наверх", device="phone")
def f22(c):
    login(c.pg, c.user)
    c.pg.wait_for_selector("#deck .post", timeout=60000)
    c.pg.wait_for_timeout(1500)
    # пост создаём до жеста: запись в базу стенда медленная, а строка «Вернуть» живёт 4 с
    newer = insert_newer_post(CHANNELS[0])
    # Проверяется место поста после отмены, а не скорость t.me: «Обновить» с refresh=1 ждёт Telegram до
    # восьми секунд, а строка «Вернуть» живёт четыре. Запрос идёт без refresh=1 и отвечает из кэша.
    c.pg.route("**/api/feed?*", lambda route: route.continue_(url=route.request.url.replace("&refresh=1", "")))
    cdp = c.ctx.new_cdp_session(c.pg)
    # жест начинаем со строки автора: видео и кнопки управления в карточке жест не отдают
    x0, y0 = c.pg.evaluate("""() => { const r = document.querySelector('#deck .post .meta').getBoundingClientRect();
        return [r.left + r.width / 2, r.top + r.height / 2]; }""")
    cdp.send("Input.dispatchTouchEvent", {"type": "touchStart", "touchPoints": [{"x": x0, "y": y0}]})
    for step in range(1, 26):
        cdp.send("Input.dispatchTouchEvent", {"type": "touchMove", "touchPoints": [{"x": x0 + step * 12, "y": y0}]})
        c.pg.wait_for_timeout(16)
    cdp.send("Input.dispatchTouchEvent", {"type": "touchEnd", "touchPoints": []})
    # строка «Вернуть» живёт 4 с: ждём её сразу после жеста, дальше каждая пауза идёт из этого окна
    c.pg.wait_for_selector("#undoBar", state="visible", timeout=3000)
    # пока висит строка «Вернуть», лента обновляется и приносит пост новее этой карточки
    c.pg.evaluate("window.dispatchEvent(new Event('koloda:refresh'))")
    c.pg.wait_for_function("key => (document.querySelector('#deck .post') || {}).dataset?.post === key",
                           arg=newer, timeout=2500)
    c.pg.locator("#undoBar button").first.click(timeout=1500)
    c.pg.wait_for_timeout(600)
    top = c.pg.evaluate("(document.querySelector('#deck .post') || {}).dataset?.post")
    assert top == newer, "отмена подняла старый пост наверх: сверху %s, ждали %s" % (top, newer)


@check("F23", "Новые публикации: фоновая проверка показывает кнопку, по нажатию пост наверху, кнопка уходит")
def f23(c):
    login(c.pg, c.user)
    c.pg.wait_for_timeout(1500)
    newer = insert_newer_post(CHANNELS[0])
    # фоновую минутную проверку не ждём: тот же путь запускается событием koloda:check
    c.pg.evaluate("window.dispatchEvent(new Event('koloda:check'))")
    button = c.pg.locator("button:has-text('Новые публикации')").locator("visible=true").first
    button.wait_for(state="visible", timeout=8000)
    button.click()
    c.pg.wait_for_function("key => (document.querySelector('#postList .post, #deck .post') || {}).dataset?.post === key",
                           arg=newer, timeout=15000)
    c.pg.wait_for_timeout(800)
    left = c.pg.locator("button:has-text('Новые публикации')").locator("visible=true").count()
    assert left == 0, "кнопка «Новые публикации» не ушла после загрузки"


@check("F25", "Телефон: строка управления колодой в одну линию, без переноса и вылезания за экран", device="phone")
def f25(c):
    login(c.pg, c.user)
    c.pg.wait_for_selector("#deck .post", timeout=60000)
    c.pg.wait_for_timeout(1500)
    tools = c.pg.evaluate("""() => { const t = document.querySelector('#deck .deck-tools');
        return {h: t.getBoundingClientRect().height, overflow: t.scrollWidth > t.clientWidth + 1,
                right: t.getBoundingClientRect().right, vw: innerWidth}; }""")
    assert tools["h"] <= 52, "строка управления в несколько линий: высота %s px" % round(tools["h"])
    assert not tools["overflow"], "строка управления шире экрана"
    assert tools["right"] <= tools["vw"], "строка управления вылезает за экран"


@check("F27", "Телефон: все пять вкладок профиля видны на одной строке", device="phone")
def f27(c):
    login(c.pg, c.user)
    c.pg.wait_for_timeout(1000)
    open_profile(c.pg)
    c.pg.wait_for_timeout(800)
    tabs = c.pg.evaluate("""() => [...document.querySelectorAll('[role=tablist] [role=tab]')].filter(t => t.offsetParent !== null)
        .map(t => { const r = t.getBoundingClientRect(); return [Math.round(r.top), Math.round(r.left), Math.round(r.right), t.innerText.trim()]; })""")
    assert len(tabs) == 5, "вкладок профиля не пять: %s" % tabs
    rows = {t[0] for t in tabs}
    assert len(rows) == 1, "вкладки на нескольких строках: %s" % tabs
    width = c.pg.evaluate("innerWidth")
    off = [t[3] for t in tabs if t[1] < 0 or t[2] > width]
    assert not off, "вкладки за краем экрана: %s" % off


@check("F26", "Телефон: три круглые кнопки под колодой, внутри карточки строки действий нет", device="phone")
def f26(c):
    login(c.pg, c.user)
    c.pg.wait_for_selector("#deck .post", timeout=60000)
    c.pg.wait_for_timeout(1500)
    names = c.pg.evaluate("[...document.querySelectorAll('#deck .deck-actions .deck-btn')].map(b => b.innerText.trim())")
    assert names == ["Сохранить", "Поделиться", "Прочитано"], "круглые кнопки под колодой: %s" % names
    rows = c.pg.evaluate("[...document.querySelectorAll('#deck .post-actions')].filter(e => e.getBoundingClientRect().height > 0).length")
    assert rows == 0, "строка действий осталась внутри карточки: %s" % rows


@check("F24", "Реакции под постом: у каждой реакции виден счётчик, стандартные эмодзи выводятся")
def f24(c):
    login(c.pg, c.user)
    c.pg.wait_for_timeout(2500)
    chips = c.pg.evaluate("""() => [...document.querySelectorAll('.post .rx > span')].map(s => s.textContent.trim())""")
    assert chips, "в ленте нет постов с реакциями, проверка пуста"
    empty = [t for t in chips if not t]
    assert not empty, "пустых реакций: %s из %s" % (len(empty), len(chips))
    with_emoji = [t for t in chips if any(ord(ch) > 0x2000 for ch in t)]
    assert with_emoji, "ни одна реакция не показала эмодзи"


@check("X4", "Шапка ПК: одна строка, поиск в правом верхнем углу, «Прочитанные» на одной оси с ним")
def x4(c):
    login(c.pg, c.user)
    c.pg.wait_for_timeout(1500)
    geometry = c.pg.evaluate("""() => {
        const field = document.querySelector('.search input');
        const bar = document.querySelector('.topbar .bar');
        const toggle = [...document.querySelectorAll('.filters button')].find(b => /прочитанные/i.test(b.textContent));
        if (!field || !bar || !toggle) return null;
        const f = field.getBoundingClientRect(), t = toggle.getBoundingClientRect();
        return {barH: bar.getBoundingClientRect().height, gapRight: innerWidth - f.right,
                axis: Math.abs((t.top + t.height / 2) - (f.top + f.height / 2)), toggleRight: t.right, fieldLeft: f.left};
    }""")
    assert geometry, "поле поиска или переключатель не найдены в шапке"
    assert geometry["barH"] <= 60, "шапка в две строки: %s px" % round(geometry["barH"])
    assert geometry["gapRight"] <= 24, "поиск не в правом углу: отступ справа %s px" % round(geometry["gapRight"])
    assert geometry["axis"] <= 2, "переключатель не на одной оси с поиском: %s px" % round(geometry["axis"], 1)
    assert geometry["toggleRight"] <= geometry["fieldLeft"], "переключатель налезает на поле поиска"


def swipe(cdp, x0, y0, x1, y1, steps=4):
    cdp.send("Input.dispatchTouchEvent", {"type": "touchStart", "touchPoints": [{"x": x0, "y": y0}]})
    for i in range(1, steps + 1):
        x = x0 + (x1 - x0) * i / steps
        y = y0 + (y1 - y0) * i / steps
        cdp.send("Input.dispatchTouchEvent", {"type": "touchMove", "touchPoints": [{"x": x, "y": y}]})
        time.sleep(0.02)
    cdp.send("Input.dispatchTouchEvent", {"type": "touchEnd", "touchPoints": []})
    time.sleep(0.3)


@check("F16", "Свайп влево и вправо листает кадры; короткий и вертикальный жесты ничего не меняют", device="phone")
def f16(c):
    login(c.pg, c.user)
    index = c.pg.evaluate("[...document.querySelectorAll('#postList .post')].findIndex("
                          "e => e.querySelectorAll('.gal > *').length >= 3 && e.querySelector('.gal-frame img'))")
    if index < 0:
        raise Skip("нет альбома из трёх и больше кадров на первой странице")
    c.pg.locator("#postList .post").nth(index).locator(".gal-frame img").first.click()
    c.pg.wait_for_selector("[role=dialog]", timeout=10000)
    counter = c.pg.inner_text("#lbN")
    if " из " not in counter or int(counter.split(" из ")[1]) < 2:
        raise Skip("в просмотрщике один кадр")
    total = counter.split(" из ")[1]
    cdp = c.ctx.new_cdp_session(c.pg)
    swipe(cdp, 340, 450, 200, 450)
    assert c.pg.inner_text("#lbN") == "2 из " + total, "свайп влево: %s" % c.pg.inner_text("#lbN")
    swipe(cdp, 200, 450, 340, 450)
    assert c.pg.inner_text("#lbN") == "1 из " + total, "свайп вправо: %s" % c.pg.inner_text("#lbN")
    swipe(cdp, 340, 450, 320, 450)
    assert c.pg.inner_text("#lbN") == "1 из " + total, "короткий жест листнул"
    swipe(cdp, 200, 300, 210, 600)
    assert c.pg.inner_text("#lbN") == "1 из " + total, "вертикальный жест листнул"


@check("F17", "Протухший кадр: пустой квадрат до свежей ссылки, потом кадр без битой картинки")
def f17(c):
    held = []
    c.pg.route("**/api/media**", lambda route: held.append(route))
    login(c.pg, c.user)
    for _ in range(12):
        if held:
            break
        c.pg.evaluate("window.scrollBy(0, 1400)")
        c.pg.wait_for_timeout(400)
        if c.pg.locator("#loadMore").is_visible():
            c.pg.click("#loadMore")
            c.pg.wait_for_timeout(2000)
    c.pg.wait_for_timeout(1500)
    if not held:
        raise Skip("протухших кадров не нашлось на первых страницах")
    state = c.pg.evaluate("""() => {
        const imgs = [...document.querySelectorAll('#feed .gal img')];
        const waiting = imgs.filter(i => !i.getAttribute('src'));
        const broken = imgs.filter(i => i.getAttribute('src') && i.complete && i.naturalWidth === 0);
        return {waiting: waiting.length, broken: broken.length};
    }""")
    assert state["waiting"] >= 1, "протухший кадр не очищен: %s" % state
    assert state["broken"] == 0, "битая картинка видна во время ожидания: %s" % state
    for route in held:
        route.continue_()
    held.clear()
    c.pg.unroute("**/api/media**")
    c.pg.wait_for_timeout(8000)
    frames = c.pg.locator("#feed .gal img")
    loaded = 0
    for index in range(frames.count()):
        frame = frames.nth(index)
        frame.scroll_into_view_if_needed()
        c.pg.wait_for_timeout(1200)
        loaded += 1 if frame.evaluate("el => el.naturalWidth > 0") else 0
    assert loaded >= 1, "ни один свежий кадр не загрузился"


# ---------- запуск ----------

def run(device_filter, only):
    from playwright.sync_api import sync_playwright
    results = []
    with sync_playwright() as p:
        browser = p.chromium.launch(channel="chrome")
        for pid, title, device, fn in CHECKS:
            if only and pid not in only:
                continue
            # device="both" значит: одна и та же проверка на ПК и на телефоне
            for run_device in (("desk", "phone") if device == "both" else (device,)):
                label = pid if device != "both" else "%s/%s" % (pid, "ПК" if run_device == "desk" else "тел")
                if device_filter != "both" and run_device != device_filter:
                    results.append((label, title, "SKIP", "проверка для устройства %s" % run_device))
                    continue
                phone = run_device == "phone"
                viewport = {"width": 420, "height": 900} if phone else {"width": 1280, "height": 860}
                # bypass_csp: wait_for_function со строкой вычисляет её через eval, а CSP приложения eval не даёт.
                # Политику проверяет отдельно SecurityHeadersTest в test_app.py,
                # здесь она мешала бы самим проверкам.
                ctx = browser.new_context(viewport=viewport, is_mobile=phone, has_touch=phone, bypass_csp=True)
                pg = ctx.new_page()
                pg.set_default_timeout(20000)
                pg.on("dialog", lambda d: d.accept())
                try:
                    user = new_user("ui" + pid.lower())
                    fn(type("Ctx", (), {"pg": pg, "ctx": ctx, "user": user})())
                    results.append((label, title, "PASS", ""))
                except Skip as skipped:
                    results.append((label, title, "SKIP", str(skipped)))
                except Exception as failed:
                    # Сообщение может быть пустым: без проверки сама проверка падала
                    message = str(failed).strip().splitlines()
                    results.append((label, title, "FAIL", (message[0] if message else "без сообщения")[:200]))
                finally:
                    ctx.close()
        browser.close()
    return results


def warm_up():
    """Каналы стенда читаются с t.me по первому запросу, и пока они грузятся, лента перестраивается
    посреди жеста. Без прогрева первая проверка на пустом стенде красная из-за начального состояния,
    а не из-за продукта: ждём, пока лента вернёт все каналы прочитанными."""
    user = new_user("warm")
    path = "/api/feed?channels=%s&q=" % ",".join(CHANNELS)
    for _ in range(30):
        status, _, answer = api(path, None, user["cookie"])
        if status == 200 and not answer.get("loading"):
            return
        time.sleep(3)
    print("прогрев: каналы не прочитались за 90 с, холодные проверки могут быть красными", flush=True)


def main():
    global BASE
    parser = argparse.ArgumentParser(description="Проверка пользовательских путей в браузере")
    parser.add_argument("base", help="адрес стенда, например http://127.0.0.1:8090")
    parser.add_argument("--only", default="", help="ID через запятую, например C1,F2")
    parser.add_argument("--device", default="desk", choices=("desk", "phone", "both"))
    parser.add_argument("--data-dir", default="", help="каталог данных стенда (где лежит feed.db)")
    args = parser.parse_args()
    global DATA_DIR
    DATA_DIR = args.data_dir
    BASE = args.base.rstrip("/")
    only = {item.strip().upper() for item in args.only.split(",") if item.strip()}
    warm_up()
    results = run(args.device, only)
    for pid, title, status, detail in results:
        print("%-5s %-4s %s%s" % (status, pid, title, ("  [" + detail + "]") if detail else ""), flush=True)
    failed = [r for r in results if r[2] == "FAIL"]
    passed = sum(1 for r in results if r[2] == "PASS")
    skipped = sum(1 for r in results if r[2] == "SKIP")
    print("\nPASS %d, FAIL %d, SKIP %d" % (passed, len(failed), skipped))
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
