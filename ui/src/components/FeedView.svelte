<script>
  /**
   * The feed: the column of posts, the marks, the next page and the search.
   * The saved screen is the same column with another source.
   */
  import { onMount, onDestroy, tick } from 'svelte';
  import { createEventDispatcher } from 'svelte';
  import { get } from 'svelte/store';
  import { fly } from 'svelte/transition';
  import { Icon, Button, Chip, EmptyState, IconButton, Notice, PullToRefresh, Skeleton, SwipeDeck, copyText, toast } from '@monos/ui';

  import PostCard from './PostCard.svelte';
  import { api } from '../lib/api.js';
  import { dayLabel, postKey, postLink } from '../lib/format.js';
  import { comesBefore, insertByTime } from '../lib/order.js';
  import {
    subs,
    reads,
    titles,
    avatars,
    markRead,
    markUnread,
    queueSaved,
    pendingSavedOverlay,
    expireSession,
    loadAvatars,
    showUndo,
    setSubscription,
    setShowRead,
    showRead,
    immersive,
    setImmersive,
    stateReady,
  } from '../lib/stores.js';
  import { feedChannels } from '../lib/feed.js';
  import { lang, t } from '../lib/i18n.js';

  export let feedMode = 'feed';
  // Ключ экрана: оболочка по нему понимает, что место прокрутки можно вернуть.
  export let screenKey = '';
  // Колода: на телефоне лента показывается по одной карточке, без вертикальной
  // прокрутки. На широком экране остаётся обычный список.
  export let deck = false;
  // Запрос, с которым открылся раздел: чтобы лента не грузилась дважды.
  export let initialQuery = '';
  // Коллекция, по которой отфильтрована лента. Пусто — показываем все подписки.
  export let collection = null;

  const dispatch = createEventDispatcher();

  let posts = [];
  let errors = [];
  // Каналы, которых в кэше сервера ещё не было, догружаются в фоне. Ленту спрашиваем ещё раз,
  // пока они не придут (не больше LOADING_RETRIES подряд), иначе их посты ждут следующего открытия.
  const LOADING_RETRIES = 3;
  let loadingRetries = 0;
  let loadingTimer = null;
  onDestroy(() => {
    clearTimeout(loadingTimer);
    clearInterval(checkTimer);
  });

  // Новые публикации: лента сама спрашивает первую страницу раз в минуту и считает посты, которые
  // новее верхнего и ещё не прочитаны. Экран не трогает: новые приходят кнопкой, чтобы не сбить чтение.
  const CHECK_MS = 60000;
  let freshCount = 0;
  let checkTimer = null;
  let refreshingChannels = [];
  // Поколение загрузок: проверка «нового» не должна считать по постам, которые
  // за время её полёта уже заменил ручной refresh.
  let loadGeneration = 0;

  async function checkNew() {
    if (document.hidden || loading || !started || feedMode !== 'feed') return;
    if (query.trim().length >= 2) return;
    const list = feedChannels(tab, collection, $subs);
    if (!list.length) return;
    const params = new URLSearchParams({ channels: list.join(','), q: '' });
    if (!$showRead) params.set('hide_read', '1');
    const generation = loadGeneration;
    try {
      const answer = await api.feed(params);
      if (generation !== loadGeneration) return;
      const top = posts[0];
      const have = new Set(posts.map(postKey));
      freshCount = (answer.posts || []).filter(
        (p) => !have.has(postKey(p)) && !$reads.has(postKey(p)) && (!top || comesBefore(p, top))
      ).length;
    } catch (err) {
      // Фоновая проверка молчит: лента на экране остаётся как есть.
    }
  }

  function applyFresh() {
    freshCount = 0;
    window.scrollTo({ top: 0, behavior: 'smooth' });
    load(false);
  }
  let hasMore = false;
  let cursor = null;
  let loading = false;
  let failed = false;
  let query = initialQuery;
  // Фильтр по каналу внутри ленты живёт в оболочке: на широком экране он
  // стоит в шапке под поиском, на телефоне — над лентой.
  export let tab = '';
  let savedPosts = new Set();
  let focusIndex = -1;
  let requestId = 0;
  let controller = null;
  let searchHint = '';

  // The day separator: a post of another day starts a new group.
  $: groups = groupByDay(posts);

  // Имя действующего фильтра: коллекция или канал (у приватного — его название,
  // если сервер его уже отдавал, а не служебный ключ).
  $: filterName = collection
    ? collection.name
    : $titles[tab] || (tab.startsWith('private:') ? t('post.privateChannel') : tab);
  $: collectionHasChannels =
    Boolean(collection && (collection.channels || []).some((channel) => $subs.includes(channel)));

  function groupByDay(items) {
    const out = [];
    let day = null;
    for (const post of items) {
      const label = dayLabel(post.ts, get(lang));
      if (label !== day) {
        day = label;
        out.push({ day: label, posts: [] });
      }
      out[out.length - 1].posts.push(post);
    }
    return out;
  }

  async function load(append = false, forceRefresh = false) {
    // Новый запрос отменяет предыдущий, а не ждёт его: клик по фильтру во время
    // загрузки иначе терялся, и лента оставалась прежней.
    failed = false;
    loadGeneration += 1;
    if (!append) freshCount = 0;
    const id = ++requestId;
    if (controller) controller.abort();
    controller = new AbortController();
    const signal = controller.signal;
    loading = true;
    // One letter matches almost everything: the feed gave back 57 posts out of
    // 60 and the reader lost their place. Below two letters we search nothing.
    const typed = query.trim();
    const effectiveQuery = typed.length >= 2 ? typed : '';
    try {
      let answer;
      if (feedMode === 'saved') {
        const params = new URLSearchParams();
        if (effectiveQuery) params.set('q', effectiveQuery);
        if (append && savedCursor) {
          params.set('before_saved', savedCursor.saved_at);
          params.set('before_channel', savedCursor.channel);
          params.set('before_id', savedCursor.msg_id);
        }
        answer = await api.saved(params, { signal });
      } else {
        // Список каналов считаем здесь, а не в реактивной переменной: реактивная
        // строка обновилась бы только после выхода из функции, и запрос ушёл бы
        // со старым списком — фильтр не сработал бы.
        const list = feedChannels(tab, collection, $subs);
        const params = new URLSearchParams({ channels: list.join(','), q: effectiveQuery });
        if (forceRefresh) params.set('refresh', '1');
        if (append && cursor) {
          params.set('before_ts', cursor.ts);
          params.set('before_channel', cursor.channel);
          params.set('before_id', cursor.msg_id);
        }
        if (!$showRead) params.set('hide_read', '1');
        answer = await api.feed(params, { signal });
      }
      if (id !== requestId) return;
      // Курсор ставит только актуальный запрос: поздний ответ отменённого
      // иначе перезаписывал его, и следующая страница пропускала посты.
      if (feedMode === 'saved') savedCursor = answer.next || null;
      else cursor = answer.next || null;
      posts = append ? posts.concat(answer.posts || []) : answer.posts || [];
      syncSaved(answer.posts || [], !append);
      hasMore = Boolean(answer.has_more);
      errors = answer.errors || [];
      refreshingChannels = answer.refreshing || [];
      if (append || !answer.loading || !answer.loading.length) {
        loadingRetries = 0;
      } else if (loadingRetries < LOADING_RETRIES) {
        loadingRetries += 1;
        clearTimeout(loadingTimer);
        loadingTimer = setTimeout(() => load(false), 4000);
      }
      if (answer.titles) titles.set(answer.titles);
      // Один знак ничего не ищет: лента показана без отбора, и об этом сказано.
      searchHint = effectiveQuery
        ? t('feed.searchHintResults', { q: effectiveQuery, n: answer.posts ? answer.posts.length : 0 })
        : typed.length === 1
          ? t('feed.searchHintShort')
          : '';
      loadAvatars(posts.map((p) => p.channel));
      await tick();
      dispatch('ready', { key: screenKey });
    } catch (err) {
      if (expireSession(err)) return;
      // Отменённый запрос — это не ошибка: его заменил следующий. Таймаут сети
      // сюда же не относится: AbortError приходит только от нашего сигнала.
      if (id !== requestId || (err && err.name === 'AbortError')) return;
      failed = true;
      if (!append) posts = [];
    } finally {
      if (id === requestId) loading = false;
    }
  }

  let savedCursor = null;

  // Флажок «сохранено» приходит с каждым постом. Без него после перезагрузки
  // сохранённые посты показывали «Сохранить», и снять сохранение было нельзя.
  function syncSaved(list, replace) {
    const keys = list.filter((post) => post.saved).map((post) => postKey(post));
    const next = new Set(replace ? keys : [...savedPosts, ...keys]);
    // Офлайн-сохранения из очереди ещё не знает сервер: накладываем поверх.
    pendingSavedOverlay().forEach((on, key) => (on ? next.add(key) : next.delete(key)));
    savedPosts = next;
  }

  // Сохранение идёт той же очередью, что отметки и подписки: офлайн не теряется,
  // а ошибка не глотается молча.
  function setServerSaved(post, on) {
    queueSaved(post.channel, post.msg_id, on);
    const key = postKey(post);
    if (on) savedPosts.add(key);
    else savedPosts.delete(key);
    savedPosts = new Set(savedPosts);
  }

  function insertAt(list, index, post) {
    const key = postKey(post);
    const rest = list.filter((item) => postKey(item) !== key);
    const at = index < 0 ? 0 : Math.min(index, rest.length);
    return [...rest.slice(0, at), post, ...rest.slice(at)];
  }

  function more() {
    if (loading || !hasMore) return;
    load(true);
  }

  // --- колода: по одной карточке, без вертикальной прокрутки ---

  // Жест и подъём следующей карточки ведёт kit SwipeDeck; здесь вступают
  // только после полёта: карточку убирают и меняют
  // отметки. «Вернуть» отменяет отметки и ставит карточку первой в колоде.
  // Подсказка жестов колоды: сами свайпы новичку не видно до первого драга,
  // поэтому показываем строку один раз, до первого свайпа или по крестику.
  let deckHintSeen = false;
  try {
    deckHintSeen = localStorage.getItem('koloda.deckHintSeen') === '1';
  } catch (err) {
    deckHintSeen = false;
  }
  $: showDeckHint = deck && posts.length > 0 && !deckHintSeen;

  function dismissDeckHint() {
    deckHintSeen = true;
    try {
      localStorage.setItem('koloda.deckHintSeen', '1');
    } catch (err) {
      // Частное окно: подсказка вернётся в следующий раз, и вреда от этого нет.
    }
  }

  function onDeckAction(event) {
    if (!deckHintSeen) dismissDeckHint();
    const { direction, item: post } = event.detail;
    const key = postKey(post);
    const was = { read: $reads.has(key), saved: savedPosts.has(key) };
    const index = posts.findIndex((item) => postKey(item) === key);
    posts = posts.filter((item) => postKey(item) !== key);
    // Колода скоро кончится: заранее берём следующую страницу.
    if (posts.length <= 3 && hasMore && !loading) load(true);

    // Жест влево в ленте сохраняет, в сохранённом убирает из сохранённого.
    // Любой жест отмечает пост прочитанным: он уже был на экране.
    const wantSaved = direction === 'left' ? !inSaved : was.saved;
    const readChanged = !was.read;
    const saveChanged = wantSaved !== was.saved;
    if (!readChanged && !saveChanged) return;
    if (readChanged) markRead(key);
    if (saveChanged) setServerSaved(post, wantSaved);
    const text =
      direction === 'right'
        ? t('feed.undoRead')
        : wantSaved
          ? t('feed.undoSaved')
          : t('feed.undoUnsaved');
    showUndo(text, () => {
      if (readChanged) markUnread(key);
      if (saveChanged) setServerSaved(post, was.saved);
      if (inSaved) {
        // Сохранённый список упорядочен по времени сохранения, а не публикации:
        // возвращаем пост на прежний индекс, а не по дате поста.
        posts = insertAt(posts, index, post);
      } else {
        // На место по времени, а не наверх: за время отмены лента могла обновиться.
        posts = insertByTime(posts, post);
      }
    });
  }

  // Кнопки под колодой: влево и вправо улетают верхнюю карточку через
  // SwipeDeck.act(), «Поделиться» копирует ссылку верхней карточки, сама
  // карточка остаётся на месте.
  let deckBox;
  async function shareFront() {
    const post = posts[0];
    if (!post) return;
    const url = postLink(post);
    if (await copyText(url)) {
      toast(t('post.copied'));
    } else {
      window.prompt(t('post.promptLink'), url);
    }
  }
  function deckButton(direction) {
    if (direction === 'share') {
      void shareFront();
      return;
    }
    deckBox?.act(direction);
  }

  $: currentDay = posts.length ? dayLabel(posts[0].ts, $lang) : '';
  // В сохранённом жест влево убирает пост из сохранённого, в ленте — сохраняет.
  $: inSaved = feedMode === 'saved';
  $: leftLabel = inSaved ? t('feed.unsave') : t('post.save');
  // Пустая колода: то ли всё прочитано, то ли искать нечего.
  // В сохранённом пусто не оттого, что нет каналов: там сохраняют кнопкой.
  $: deckEmptyTitle = query
    ? t('feed.emptyNothing')
    : feedMode === 'saved'
      ? t('feed.emptySaved')
      : collection && !collectionHasChannels
        ? t('feed.emptyCollection')
        : collectionHasChannels || $subs.length
        ? t('feed.emptyAllRead')
        : t('feed.emptyNone');
  $: deckEmptyText = query
    ? t('feed.emptyNothingDesc')
    : feedMode === 'saved'
      ? t('feed.emptySavedDesc')
      : collection && !collectionHasChannels
        ? t('feed.emptyCollectionDescDeck')
      : $subs.length
        ? t('feed.emptyAllReadDesc')
        : t('feed.emptyNoneDesc');

  // The next page arrives when the reader comes close to the end of the column.
  let loadMoreSeen = false;
  function onScroll() {
    if (loading || !hasMore) return;
    const near = window.innerHeight + window.scrollY > document.body.offsetHeight - 900;
    if (near && !loadMoreSeen) {
      loadMoreSeen = true;
      more();
      setTimeout(() => (loadMoreSeen = false), 400);
    }
  }

  // Прокрутка только листает. Прочитанным пост становится по кнопке «Отметить прочитанным»,
  // по жесту вправо в колоде или по клавише u: отметка по прокрутке убрана.

  // Обновление ленты по событию: так же обновляет жест «потянуть вниз».
  function onRefresh() {
    pullRefresh();
  }

  function onSearch(event) {
    query = event.detail || '';
    load(false);
  }

  function onKey(event) {
    // В колоде смонтированы только две карточки: j/k/u по всему списку отмечали
    // и двигали невидимые посты. Колодой управляют жест и кнопки.
    if (deck) return;
    const key = event.detail;
    if (key === 'j') step(1);
    if (key === 'k') step(-1);
    if (key === 'n') jumpUnread();
    if (key === 'u') markFocused();
  }

  function step(delta) {
    if (!posts.length) return;
    const next = Math.min(Math.max(focusIndex + delta, 0), posts.length - 1);
    focusIndex = next;
    const node = document.querySelector(`.post[data-post="${cssEscape(posts[next])}"]`);
    if (node) node.scrollIntoView({ block: 'center' });
  }

  function jumpUnread() {
    const index = posts.findIndex((post) => !$reads.has(postKey(post)));
    if (index < 0) return;
    focusIndex = index;
    const node = document.querySelector(`.post[data-post="${cssEscape(posts[index])}"]`);
    if (node) node.scrollIntoView({ block: 'center' });
  }

  function markFocused() {
    if (focusIndex < 0 || !posts[focusIndex]) return;
    const key = postKey(posts[focusIndex]);
    if ($reads.has(key)) markUnread(key); // u снимает отметку
    else markRead(key);
  }

  // Ключ поста для селектора: сюда приходит сам пост, а не строка.
  function cssEscape(post) {
    return postKey(post).replace(/"/g, '\\"');
  }

  // Кнопка «Сохранено» у поста. В сохранённом снятие убирает пост из списка,
  // а «Вернуть» ставит его на прежнее место.
  function toggleSave(event) {
    const { post, saved } = event.detail;
    if (!saved) {
      setServerSaved(post, true);
      return;
    }
    const key = postKey(post);
    const index = posts.findIndex((item) => postKey(item) === key);
    const inSavedList = feedMode === 'saved';
    setServerSaved(post, false);
    if (inSavedList) posts = posts.filter((item) => postKey(item) !== key);
    showUndo(t('feed.undoUnsaved'), () => {
      setServerSaved(post, true);
      if (inSavedList) posts = insertAt(posts, index, post);
    });
  }

  function toggleReadAll() {
    setShowRead(!$showRead);
  }

  // Клик по имени канала в посте — это фильтр ленты, а не переход на страницу
  // канала: второй клик снимает фильтр. Страница канала открывается из каталога.
  function pickChannel(channel) {
    dispatch('tab', channel);
  }

  // Фильтр по каналу и «скрыть прочитанные» приходят из оболочки: нажали там
  // — лента перечиталась здесь.
  let lastTab = tab;
  $: if (tab !== lastTab) {
    lastTab = tab;
    load(false);
  }

  let lastShowRead = $showRead;
  $: if ($showRead !== lastShowRead) {
    lastShowRead = $showRead;
    load(false);
  }

  // Смена коллекции — тоже смена состава ленты: без перезапроса посты остались
  // бы прежними, а подпись обещала коллекцию.
  let lastCollectionKey = '';
  // Ключ — с составом: изменили каналы коллекции, и лента должна перечитаться.
  $: collectionKey = collection
    ? String(collection.id) + ':' + ((collection.channels || []).join(','))
    : '';
  $: if (collectionKey !== lastCollectionKey) {
    lastCollectionKey = collectionKey;
    load(false);
  }

  // Жест «потянуть вниз» рисует kit PullToRefresh в оконном режиме: страница
  // прокручивается окном, а компонент перехватывает тягу у её верха. В колоде
  // обновления жестом нет — там кнопка: вертикальная протяжка — прокрутка
  // карточки. Пока идёт обновление, refreshing держит индикатор кита.
  let refreshing = false;

  function pullRefresh() {
    refreshing = true;
    load(false, true).finally(() => (refreshing = false));
  }

  // Лента ждёт подписок: без них запрос ушёл бы без каналов, а сервер отдал
  // бы весь кэш — на экране мелькнули бы чужие каналы.
  let started = false;
  let lastSubscriptionKey = null;
  $: if ($stateReady) {
    const subscriptionKey = $subs.slice().sort().join(',');
    if (!started) {
      started = true;
      lastSubscriptionKey = subscriptionKey;
      load(false);
    } else if (subscriptionKey !== lastSubscriptionKey) {
      lastSubscriptionKey = subscriptionKey;
      // Если подписку сняли с текущего канала, сначала убираем фильтр. Иначе
      // экран оставался бы пустым под именем уже отписанного канала.
      if (tab && !$subs.includes(tab)) dispatch('tab', tab);
      else if (feedMode === 'feed') load(false);
    }
  }

  onMount(() => {
    window.addEventListener('scroll', onScroll, { passive: true });
    window.addEventListener('koloda:search', onSearch);
    window.addEventListener('koloda:refresh', onRefresh);
    window.addEventListener('koloda:key', onKey);
    window.addEventListener('koloda:check', checkNew);
    checkTimer = setInterval(checkNew, CHECK_MS);
    return () => {
      clearInterval(checkTimer);
      window.removeEventListener('koloda:check', checkNew);
      window.removeEventListener('scroll', onScroll);
      window.removeEventListener('koloda:search', onSearch);
      window.removeEventListener('koloda:refresh', onRefresh);
      window.removeEventListener('koloda:key', onKey);
      if (controller) controller.abort();
    };
  });

  // Смена режима (лента ↔ сохранённое) перечитывает список. При первом
  // показе загрузку делает onMount: иначе запрос уходил бы дважды.
  let lastFeedMode = feedMode;
  $: if (feedMode !== lastFeedMode) {
    lastFeedMode = feedMode;
    load(false);
  }
</script>

{#if deck}
  <!-- Колода: одна карточка, без вертикальной прокрутки. Вправо прочитано,
       влево сохранить. -->
  <div class="deck" id="deck">
    <div class="deck-top">
      <span class="deck-date">{currentDay}</span>
      <div class="deck-tools">
        {#if filterName}
          <Chip tone="accent" removable removeLabel={t('app.removeFilter')} on:remove={() => dispatch('tab', '')}>
            {filterName}
          </Chip>
        {/if}
        {#if freshCount}
          <Button variant="secondary" size="sm" on:click={applyFresh}>{t('feed.freshNew', { n: freshCount })}</Button>
        {/if}
        {#if feedMode === 'feed'}
          <span id="readToggleDeck" class="read-toggle">
            <Button variant="quiet" size="sm" on:click={toggleReadAll}>
              {$showRead ? t('app.hideRead') : t('app.showRead')}
            </Button>
          </span>
        {/if}
        {#if feedMode === 'feed'}
          <Button variant="quiet" size="sm" on:click={pullRefresh}>
            <Icon name="refresh" size={18} />{refreshing ? t('feed.deckRefreshing') : t('common.refresh')}
          </Button>
        {/if}
        <!-- Полный экран: шапка и разделы уходят, карточка занимает экран. Выход — этой же кнопкой. -->
        <Button variant="quiet" size="sm" on:click={() => setImmersive(!$immersive)}>
          <Icon name={$immersive ? 'collapse' : 'expand'} size={18} />{$immersive ? t('feed.deckCollapse') : t('feed.deckFull')}
        </Button>
      </div>
      {#if searchHint}
        <p class="deck-hint" role="status">{searchHint}</p>
      {/if}
      {#if refreshingChannels.length}
        <p class="deck-hint" role="status">
          {t('feed.refreshingDeck', { list: refreshingChannels.join(', ') })}
        </p>
      {/if}
    </div>

    {#if showDeckHint}
      <p class="deck-gesture-hint" role="status">
        <span>{t('feed.deckHint')}</span>
        <IconButton label={t('feed.deckHintClose')} variant="ghost" size="sm" on:click={dismissDeckHint}>
          <Icon name="close" size={14} />
        </IconButton>
      </p>
    {/if}

    <div class="deck-stack">
      {#if (loading || !started) && !posts.length}
        <div class="skeletons">
          <Skeleton height="8rem" />
          <Skeleton height="8rem" />
        </div>
      {:else if failed && !posts.length}
        <EmptyState title={t('feed.failedTitle')} description={t('feed.failedDesc')}>
          <svelte:fragment slot="actions">
              <Button on:click={pullRefresh}>{t('common.retry')}</Button>
          </svelte:fragment>
        </EmptyState>
      {:else if !posts.length}
        <EmptyState title={deckEmptyTitle} description={deckEmptyText}>
          <svelte:fragment slot="actions">
            {#if !query && feedMode === 'feed'}
              {#if collection && !collectionHasChannels}
                <Button on:click={() => dispatch('openChannels')}>{t('feed.addChannels')}</Button>
              {:else if !collection && !$subs.length}
                <Button on:click={() => dispatch('openCatalog')}>{t('feed.openCatalog')}</Button>
              {:else}
                <Button on:click={pullRefresh}>{t('feed.checkNew')}</Button>
              {/if}
            {/if}
          </svelte:fragment>
        </EmptyState>
      {:else}
        <SwipeDeck bind:this={deckBox} items={posts} label={t('app.feed')} class="h-full w-full" on:action={onDeckAction}>
          <svelte:fragment slot="card" let:item let:offset let:front let:flying>
            <div class="deck-slot" class:behind={!front}>
              <PostCard
                post={item}
                {offset}
                {flying}
                {leftLabel}
                read={$reads.has(postKey(item))}
                title={$titles[item.channel]}
                avatar={$avatars.get(item.channel) || ''}
                saved={savedPosts.has(postKey(item))}
                on:openChannel={(event) => pickChannel(event.detail)}
                on:lightbox={(event) => dispatch('lightbox', event.detail)}
                on:toggleSave={toggleSave}
              />
            </div>
          </svelte:fragment>
        </SwipeDeck>
      {/if}
    </div>

    {#if posts.length}
      <!-- Действия появляются вместе с карточкой, чтобы не занимать место в пустой колоде. -->
      <div class="deck-actions">
        <div class="deck-act">
          <IconButton
            round
            size="xl"
            variant="outline"
            label={leftLabel}
            tooltipText=""
            class="deck-ringbtn bg-surface shadow-[var(--ui-shadow-rest)] transition-transform duration-[var(--ui-duration-fast)] active:scale-[0.92] motion-reduce:transition-none motion-reduce:active:scale-100"
            style="color: var(--ui-accent-text)"
            on:click={() => deckButton('left')}
          >
            <Icon name={inSaved ? 'close' : 'bookmark'} size={24} />
          </IconButton>
          <span class="deck-label">{leftLabel}</span>
        </div>
        <div class="deck-act">
          <IconButton
            round
            size="xl"
            variant="outline"
            label={t('feed.share')}
            tooltipText=""
            class="deck-ringbtn bg-surface shadow-[var(--ui-shadow-rest)] transition-transform duration-[var(--ui-duration-fast)] active:scale-[0.92] motion-reduce:transition-none motion-reduce:active:scale-100"
            style="color: var(--ui-ink)"
            on:click={() => deckButton('share')}
          >
            <Icon name="share" size={22} />
          </IconButton>
          <span class="deck-label">{t('feed.share')}</span>
        </div>
        <div class="deck-act">
          <IconButton
            round
            size="xl"
            variant="outline"
            label={t('feed.deckReadBtn')}
            tooltipText=""
            class="deck-ringbtn bg-surface shadow-[var(--ui-shadow-rest)] transition-transform duration-[var(--ui-duration-fast)] active:scale-[0.92] motion-reduce:transition-none motion-reduce:active:scale-100"
            style="color: var(--ui-success-text)"
            on:click={() => deckButton('right')}
          >
            <Icon name="check" size={26} />
          </IconButton>
          <span class="deck-label">{t('feed.deckReadBtn')}</span>
        </div>
      </div>
    {/if}
  </div>
{:else}
<PullToRefresh
  windowScroll
  bind:refreshing
  label={t('app.feed')}
  pullLabel={t('feed.pullHint')}
  releaseLabel={t('feed.pullRelease')}
  refreshingLabel={t('feed.pulling')}
  doneLabel={t('feed.pullDone')}
  on:refresh={pullRefresh}
>
<p class="pull-hint">{t('feed.pullHint')}</p>

<div class="column" id="feed">
  {#if feedMode === 'saved'}
    <h1 class="feed-title">{t('feed.savedTitle')}</h1>
    <p class="fresh">{t('feed.savedLead')}</p>
  {/if}

  {#if feedMode === 'feed'}
    <div class="feed-bar phone-only">
      <!-- Выбор канала и коллекции делается через папку: отдельного списка
           «Все каналы» не нужно, действие у них одно. Здесь только то, чем
           фильтр снять, и переключатель прочитанного. -->
      {#if filterName}
        <Chip tone="accent" removable removeLabel={t('app.removeFilter')} on:remove={() => dispatch('tab', '')}>
          {filterName}
        </Chip>
      {/if}
      <span id="readToggle" class="read-toggle">
        <Button variant="text" size="sm" on:click={toggleReadAll}>
          {$showRead ? t('app.hideRead') : t('app.showRead')}
        </Button>
      </span>
    </div>
  {/if}

  {#if searchHint}
    <p class="fresh" role="status">{searchHint}</p>
  {/if}

  {#if errors.length}
    <Notice tone="warning" title={t('feed.errorsTitle')}>
      {errors.map((e) => e.channel).join(', ')}
    </Notice>
  {/if}
  {#if refreshingChannels.length}
    <Notice tone="info" title={t('feed.refreshingTitle')}>
      {t('feed.refreshingColumn', { list: refreshingChannels.join(', ') })}
    </Notice>
  {/if}

  <div id="postList">
  {#if (loading || !started) && !posts.length}
    <div class="skeletons">
      <Skeleton height="8rem" />
      <Skeleton height="8rem" />
      <Skeleton height="8rem" />
    </div>
  {:else if failed && !posts.length}
    <EmptyState title={t('feed.failedTitle')} description={t('feed.failedDesc')}>
      <svelte:fragment slot="actions">
        <Button on:click={() => load(false)}>{t('common.retry')}</Button>
      </svelte:fragment>
    </EmptyState>
  {:else if !posts.length}
    <EmptyState title={deckEmptyTitle} description={deckEmptyText}>
      <svelte:fragment slot="actions">
        {#if query}
          <!-- Поле поиска в шапке общее с лентой: сбрасываем его там, а не только здесь. -->
          <Button on:click={() => dispatch('clearSearch')}>{t('feed.resetSearch')}</Button>
        {:else if feedMode === 'feed' && collection && !collectionHasChannels}
          <Button on:click={() => dispatch('openChannels')}>{t('feed.addChannels')}</Button>
        {:else if feedMode === 'feed' && !collection && !$subs.length}
          <Button on:click={() => dispatch('openCatalog')}>{t('feed.openCatalog')}</Button>
        {:else if feedMode === 'feed'}
          <Button on:click={pullRefresh}>{t('feed.checkNew')}</Button>
        {/if}
      </svelte:fragment>
    </EmptyState>
  {:else}
    {#if failed}
      <Notice tone="warning" title={t('feed.failedMoreTitle')}>
        {t('feed.failedMoreText')} <Button variant="text" size="sm" on:click={() => load(true)}>{t('common.retry')}</Button>
      </Notice>
    {/if}
    {#if freshCount}
      <div class="fresh-new">
        <Button variant="secondary" size="sm" on:click={applyFresh}>{t('feed.freshNew', { n: freshCount })}</Button>
      </div>
    {/if}
    {#each groups as group (group.day)}
      <p class="day-sep">{group.day}</p>
      {#each group.posts as post (postKey(post))}
        <PostCard
          {post}
          read={$reads.has(postKey(post))}
          title={$titles[post.channel]}
          avatar={$avatars.get(post.channel) || ''}
          saved={savedPosts.has(postKey(post))}
          on:openChannel={(event) => pickChannel(event.detail)}
          on:lightbox={(event) => dispatch('lightbox', event.detail)}
          on:toggleSave={toggleSave}
        />
      {/each}
    {/each}

    {#if hasMore}
      <Button class="load-more" variant="text" on:click={more} loading={loading}>
        {loading ? t('feed.loadingMore') : t('feed.loadMore')}
      </Button>
    {:else if posts.length}
      <p class="feed-empty-more">
        {feedMode === 'saved' ? t('feed.endSaved') : t('feed.endAll')}
      </p>
    {/if}
  {/if}
  </div>
</div>
</PullToRefresh>
{/if}

<style>
  .fresh-new {
    display: flex;
    justify-content: center;
    padding: var(--ui-space-base) 0;
  }

  /* --- колода: одна карточка, без вертикальной прокрутки --- */

  .deck {
    display: flex;
    flex-direction: column;
    gap: var(--ui-space-snug);
    height: 100%;
    padding: var(--ui-space-snug) var(--ui-space-comfortable) var(--ui-space-base);
  }

  .deck-top {
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: var(--ui-space-snug);
    flex-wrap: wrap;
  }

  .deck-date {
    color: var(--ui-ink-faint);
    font-size: 12px;
    font-weight: 600;
  }

  /* Строка управления колодой — одна линия: переключатель, обновить и полный экран. */
  .deck-tools {
    display: flex;
    align-items: center;
    gap: var(--ui-space-snug);
    flex-wrap: nowrap;
    min-width: 0;
  }

  .deck-stack {
    position: relative;
    flex: 1 1 auto;
    min-height: 0;
    width: 100%;
    max-width: 460px;
    margin: 0 auto;
  }

  /* Обёртка карточки внутри kit SwipeDeck: стопку, подъём и полёт ведёт
     кит, здесь только высота и содержимое следующей карточки. */
  .deck-slot {
    height: 100%;
  }

  /* Телефон в лежачем положении: высоты мало, и кнопки под колодой съели бы
     карточку (была 108 px). Кнопки уходят в правую колонку, карточка получает
     всю высоту под шапкой колоды. */
  @media (max-height: 500px) {
    .deck {
      display: grid;
      grid-template-columns: minmax(0, 1fr) auto;
      grid-template-rows: auto minmax(0, 1fr);
    }

    .deck-top {
      grid-column: 1 / -1;
    }

    .deck-stack {
      grid-column: 1;
      grid-row: 2;
      width: auto;
      max-width: none;
      margin: 0;
    }

    .deck-actions {
      grid-column: 2;
      grid-row: 2;
      flex-direction: column;
      align-items: center;
      justify-content: center;
      gap: var(--ui-space-base);
      padding-left: var(--ui-space-base);
    }
  }

  /* Кто просит меньше движения, тот не видит подъёма и полёта: карточка
     меняется сразу. Полёт остаётся, только без перехода. */
  @media (prefers-reduced-motion: reduce) {
    .deck-slot,
    .deck-slot :global(.post),
    .deck-slot.behind :global(.post > *) {
      transition: none;
    }
  }

  /* Следующая карточка в покое — пустая рамка: её текст проступал бы в полоске
     под верхней. Текст проявляется по мере протяжки (--lift ставит SwipeDeck)
     и идёт за пальцем сразу, без перехода. */
  .deck-slot.behind :global(.post > *) {
    opacity: var(--lift);
  }

  /* Фото — лицо карточки: первый кадр занимает всё, что осталось между текстом
     и действиями. Остальные кадры скрыты, счётчик в углу говорит, что они есть. */
  .deck-slot :global(.galw) {
    display: flex;
    flex: 1 0 auto;
    min-height: 240px;
    margin: var(--ui-space-base) 0 0;
  }

  .deck-slot :global(.gal) {
    flex: 1 1 auto;
    min-height: 0;
  }

  .deck-slot :global(.galw .gal > *:not(:first-child)) {
    display: none;
  }

  .deck-slot :global(.galw .gal > *) {
    flex: 1 1 auto;
    width: 100%;
    max-width: none;
    height: 100%;
    max-height: none;
    margin: 0;
  }

  .deck-slot :global(.galw .gal-frame > img) {
    height: 100%;
    max-height: none;
    aspect-ratio: auto;
    object-fit: cover;
    margin: 0;
  }

  /* Сама карточка — это пост: поверхность, скругление и тень. Прокручивается
     внутри себя, и прокрутка не уходит в страницу. Скругление — четыре радиуса
     кита, чтобы оно оставалось на его шкале. */
  .deck-slot :global(.post) {
    display: flex;
    flex-direction: column;
    height: 100%;
    margin: 0;
    padding: var(--ui-space-comfortable);
    overflow-y: auto;
    overscroll-behavior: contain;
    -webkit-overflow-scrolling: touch;
    border: 0;
    border-radius: calc(var(--ui-radius) * 4);
    background: var(--ui-surface);
    box-shadow: var(--ui-shadow-lift);
    content-visibility: visible;
  }

  /* Текстовый пост в ленте ограничен по ширине (34em), в колоде карточка
     занимает всю стопку: иначе на широком экране телефона следующая карточка
     выглядывала бы справа. */
  .deck-slot :global(article.post) {
    max-width: none;
  }

  .deck-slot :global(.txt) {
    font-size: 16px;
    line-height: 1.6;
  }

  /* На телефоне действия поста — круглые кнопки под колодой, а не строка внутри карточки:
     сохранить, поделиться и прочитано там же. Строка в карточке скрыта. */
  .deck-slot :global(.post-actions) {
    display: none;
  }

  .deck-slot :global(.act-save) {
    display: none;
  }

  .deck-actions {
    display: flex;
    justify-content: center;
    gap: var(--ui-space-section);
  }

  /* Подпись кнопки может стать длинной («Убрать из сохранённого»): переносится. */
  .deck-label {
    max-width: 8em;
    text-align: center;
    line-height: 1.25;
  }

  .deck-hint {
    flex: 1 0 100%;
    margin: 0;
    color: var(--ui-ink-soft);
    font-size: 12.5px;
  }

  .deck-gesture-hint {
    display: flex;
    align-items: center;
    justify-content: center;
    gap: var(--ui-space-snug);
    margin: 0;
    color: var(--ui-ink-soft);
    font-size: 12.5px;
    text-align: center;
  }



  .deck-act {
    display: flex;
    flex-direction: column;
    align-items: center;
    gap: var(--ui-space-hair);
    font-size: 12px;
    color: var(--ui-ink-soft);
  }

  .feed-title {
    font-size: 20px;
    line-height: 1.25;
    font-weight: 700;
    letter-spacing: -0.02em;
    margin: var(--ui-space-base) 0 0;
  }

  .feed-bar {
    display: flex;
    align-items: center;
    gap: var(--ui-space-snug);
    flex-wrap: wrap;
    padding: 0 0 var(--ui-space-snug);
  }

  .skeletons {
    display: flex;
    flex-direction: column;
    gap: var(--ui-space-base);
  }

  .feed-empty-more {
    color: var(--ui-ink-faint);
    font-size: 12px;
    text-align: center;
    padding: var(--ui-space-comfortable) 0 var(--ui-space-roomy);
  }

  /* На широком экране фильтры стоят в шапке под поиском: там глаз идёт от
     поля к постам, а здесь они оторваны от поиска. */
  @media (min-width: 901px) and (pointer: fine) {
    .phone-only {
      display: none;
    }
  }
</style>
