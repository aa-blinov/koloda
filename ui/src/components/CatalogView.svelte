<script>
  /**
   * The catalog of the public channels: the search, the categories, the sort
   * and the list itself. The list comes from the open catalog of TGMania.
   */
  import { onMount, tick } from 'svelte';
  import { createEventDispatcher } from 'svelte';
  import { get } from 'svelte/store';
  import { Button, EmptyState, Notice, SegmentedControl, Skeleton, TextField } from '@monos/ui';

  import Icon from './Icon.svelte';
  import { api } from '../lib/api.js';
  import { searchValue } from '../lib/search.js';
  import { catRu, kfmt } from '../lib/format.js';
  import { lang, t } from '../lib/i18n.js';
  import { subs, avatars, titles, setSubscription, showUndo, loadAvatars, renewAvatar, expireSession } from '../lib/stores.js';

  const dispatch = createEventDispatcher();

  // Ключ экрана: по нему оболочка понимает, что список готов и место
  // прокрутки можно вернуть.
  export let screenKey = '';
  // Запрос, с которым открылся каталог: чтобы список не грузился дважды.
  export let initialQuery = '';

  $: sorts = [
    { value: 'subs', label: t('catalog.sortSubs') },
    { value: 'fresh', label: t('catalog.sortFresh') },
    { value: 'name', label: t('catalog.sortName') },
  ];

  let query = initialQuery;
  let category = 'all';
  let categories = [];
  let sort = 'subs';
  let channels = [];
  let names = new Map();
  let offset = 0;
  let hasMore = false;
  let loading = false;
  let failed = false;
  let requestId = 0;
  let queryKey = '';
  let link = '';
  let linkState = '';
  let linkError = '';
  let allCategories = false;
  // Фото канала лежит в кэше сервера неделю, а адрес на CDN Telegram к тому
  // времени умирает. На месте мёртвой картинки встаёт буква названия.
  let brokenAvatars = new Set();

  $: queryKey = query.trim() + '|' + category;
  // Категории по алфавиту: список читают глазами, а не ищут.
  $: sortedCategories = [...categories].sort((a, b) =>
    catRu(a.name, $lang).localeCompare(catRu(b.name, $lang), $lang === 'en' ? 'en' : 'ru'));

  const compare = {
    subs: (a, b) => (b.subs - a.subs) || a.username.localeCompare(b.username),
    fresh: (a, b) => (b.last_ts - a.last_ts) || (b.subs - a.subs),
    name: (a, b) => a.name.localeCompare(b.name, 'ru'),
  };

  let controller = null;

  async function load(append = false) {
    loading = true;
    failed = false;
    // Первая страница собирается с нуля: retry после упавшей догрузки иначе
    // прибавлял её длину к старому offset, и следующая страница пропускалась.
    if (!append) {
      channels = [];
      offset = 0;
    }
    const id = ++requestId;
    if (controller) controller.abort();
    controller = new AbortController();
    try {
      const answer = await api.catalog(
        { q: query.trim(), category, offset: append ? offset : 0, sort },
        { signal: controller.signal }
      );
      if (id !== requestId) return;
      const found = answer.channels || [];
      for (const channel of found) names.set(channel.username, channel);
      names = new Map(names);
      // Названия каталога служат кэшем: страница канала, открытая по ссылке в
      // этой же сессии, покажет название, а не логин.
      titles.update((known) => ({
        ...known,
        ...Object.fromEntries(found.filter((c) => c.name).map((c) => [c.username, c.name])),
      }));
      // The list is built from everything that was loaded: a sort that changes
      // the order of one page only would leave the rest as it was.
      const merged = new Map(channels.map((c) => [c.username, c]));
      for (const channel of found) merged.set(channel.username, channel);
      channels = [...merged.values()].sort(compare[sort] || compare.subs);
      offset += found.length;
      hasMore = Boolean(answer.has_more);
      loadAvatars(channels.map((c) => c.username));
      dispatch('ready', { key: screenKey });
    } catch (err) {
      if (expireSession(err)) return;
      if (id !== requestId || (err && err.name === 'AbortError')) return;
      failed = true;
    } finally {
      if (id === requestId) loading = false;
    }
  }

  let categoriesFailed = false;

  async function loadCategories() {
    try {
      const answer = await api.categories();
      categories = answer.categories || [];
      categoriesFailed = false;
    } catch (err) {
      // Категории не пришли: ряд остаётся на месте, чтобы можно было повторить.
      categoriesFailed = true;
    }
  }

  function pickCategory(slug) {
    // Загрузку запускает watcher по queryKey: ручной вызов здесь давал второй
    // одинаковый запрос подряд.
    category = slug;
    channels = [];
    offset = 0;
  }

  function pickSort(value) {
    // Порядок задаёт сервер по выборке из нескольких страниц: пересортировка
    // уже загруженного списка показывала свежих только среди показанных.
    sort = value;
    channels = [];
    offset = 0;
    load(false);
  }

  // Ряд категорий прокручивается вбок: край, за которым ещё чипы, помечаем
  // затуханием, иначе обрезанные чипы выглядят как конец списка.
  let filtersEl;
  let canMore = false;
  function checkMore() {
    if (!filtersEl) return;
    canMore = filtersEl.scrollLeft + filtersEl.clientWidth < filtersEl.scrollWidth - 2;
  }
  $: {
    sortedCategories;
    allCategories;
    tick().then(checkMore);
  }

  $: if (queryKey !== undefined) {
    // A new query or a new category: the list is built from scratch.
  }

  let lastQueryKey = '';
  $: if (queryKey !== lastQueryKey) {
    lastQueryKey = queryKey;
    channels = [];
    offset = 0;
    load(false);
  }

  let adding = false;

  async function addByLink(event) {
    event.preventDefault();
    if (adding) return;
    linkError = '';
    linkState = t('catalog.checking');
    const name = link.trim().replace(/^https?:\/\/(www\.)?t\.me\/(s\/)?/, '').replace(/^@/, '').split('/')[0];
    if (!name) {
      linkError = t('catalog.linkEmpty');
      linkState = '';
      return;
    }
    if (!/^[A-Za-z0-9_]{3,32}$/.test(name)) {
      linkError = t('catalog.linkBadName');
      linkState = '';
      return;
    }
    adding = true;
    try {
      const answer = await api.check(name);
      setSubscription(name, true);
      linkState = t('catalog.added', { name: answer.title || name });
      link = '';
      load(false);
    } catch (err) {
      linkError = err && err.message ? err.message : t('catalog.notFound');
      linkState = '';
    } finally {
      adding = false;
    }
  }

  function toggle(channel) {
    const on = !$subs.includes(channel.username);
    setSubscription(channel.username, on);
    // Отмена возвращает прежнее состояние: после подписки — отписка, и наоборот.
    if (on) {
      showUndo(t('channel.undoAdded', { ch: channel.username }), () => {
        setSubscription(channel.username, false);
      });
    } else {
      showUndo(t('channel.undoRemoved', { ch: channel.username }), () => {
        setSubscription(channel.username, true);
      });
    }
  }

  onMount(() => {
    loadCategories();
    // Первую страницу грузит watcher по queryKey при инициализации; второй
    // вызов здесь дублировал запрос.
    const onSearch = (event) => {
      query = searchValue(event);
    };
    window.addEventListener('koloda:search', onSearch);
    return () => {
      window.removeEventListener('koloda:search', onSearch);
      if (controller) controller.abort();
    };
  });
</script>

<svelte:window on:resize={checkMore} />

<div class="column catalog">
  <h1 class="phone-hidden-title">{t('catalog.title')}</h1>
  <p class="catalog-lead">{t('catalog.lead')}</p>

  <form class="channel-form" on:submit|preventDefault={addByLink}>
    <TextField variant="boxed"
      id="channelInput"
      label={t('catalog.linkLabel')}
      bind:value={link}
      placeholder={t('catalog.linkPh')}
      autocomplete="off"
      class="channel-field"
    />
    <span id="channelAdd">
      <Button class="cta" type="submit">{t('catalog.addByLink')}</Button>
    </span>
  </form>

  <div id="channelState" role="status">
  {#if linkState}
    <Notice tone="success" title={t('catalog.doneTitle')}>{linkState}</Notice>
  {/if}
  {#if linkError}
    <Notice tone="danger" title={t('common.somethingWrong')}>{linkError}</Notice>
  {/if}
  </div>

  {#if categoriesFailed}
    <div class="cats-error">
      <span>{t('catalog.catsFailed')}</span>
      <span id="catRetry">
        <Button variant="text" size="sm" on:click={loadCategories}>{t('app.retrySync')}</Button>
      </span>
    </div>
  {/if}

  {#if categories.length || categoriesFailed}
    <div class="cats-row">
      <div
        class="filters"
        class:wrap={allCategories}
        class:more={canMore}
        id="cats"
        role="group"
        aria-label={t('catalog.catsLabel')}
        bind:this={filtersEl}
        on:scroll={checkMore}
      >
        <button
          type="button"
          class="chip"
          aria-pressed={category === 'all'}
          on:click={() => pickCategory('all')}>{t('catalog.all')}</button>
        {#each sortedCategories as item (item.slug)}
          <button
            type="button"
            class="chip"
            aria-pressed={category === item.slug}
            on:click={() => pickCategory(item.slug)}
          >
            {catRu(item.name, $lang)}
          </button>
        {/each}
      </div>
      {#if categories.length > 12}
        <div class="cats-more">
          <button type="button" class="chip" aria-pressed={allCategories} on:click={() => (allCategories = !allCategories)}>
            {allCategories ? t('catalog.collapseCats') : t('catalog.moreCats')}
          </button>
        </div>
      {/if}
    </div>
  {/if}

  <div class="sort-row">
    <SegmentedControl options={sorts} value={sort} label={t('catalog.sortLabel')} on:change={(e) => pickSort(e.detail.value)} />
  </div>

  {#if loading && !channels.length}
    <div class="skeletons">
      <Skeleton height="5rem" />
      <Skeleton height="5rem" />
      <Skeleton height="5rem" />
    </div>
  {:else if failed && !channels.length}
    <EmptyState title={t('catalog.failedTitle')} description={t('catalog.failedDesc')}>
      <svelte:fragment slot="actions">
        <Button on:click={() => load(false)}>{t('common.retry')}</Button>
      </svelte:fragment>
    </EmptyState>
  {:else if !channels.length}
    <EmptyState title={t('catalog.emptyTitle')} description={t('catalog.emptyDesc')} />
  {:else}
    {#if failed}
      <Notice tone="warning" title={t('catalog.failedMore')}>{t('catalog.failedMoreText')}</Notice>
    {/if}
    {#each channels as channel (channel.username)}
      <article class="channel-entry">
        <button
          type="button"
          class="channel-open"
          on:click={() => dispatch('openChannel', { channel: channel.username, title: channel.name })}
        >
          <span class="channel-mark" aria-hidden="true">
            {#if $avatars.get(channel.username) && !brokenAvatars.has($avatars.get(channel.username))}
              <img
                src={$avatars.get(channel.username)}
                alt=""
                loading="lazy"
                referrerpolicy="no-referrer"
                on:error={() => {
                  brokenAvatars = new Set(brokenAvatars).add($avatars.get(channel.username));
                  renewAvatar(channel.username, $avatars.get(channel.username));
                }}
              />
            {:else}
              {(channel.name || channel.username).trim()[0].toUpperCase()}
            {/if}
          </span>
          <span class="channel-copy">
            <span class="channel-name">{channel.name || channel.username}</span>
            <span class="channel-meta">@{channel.username}{channel.cat ? ' · ' + catRu(channel.cat, $lang) : ''}</span>
            {#if channel.desc}<span class="channel-desc">{channel.desc}</span>{/if}
          </span>
        </button>
        {#if channel.subs}
          <span class="channel-count">
            {kfmt(channel.subs, $lang)}
            <small>{t('catalog.subscribers')}</small>
          </span>
        {/if}
        <button
          type="button"
          class="channel-action"
          class:is-on={$subs.includes(channel.username)}
          aria-pressed={$subs.includes(channel.username)}
          on:click={() => toggle(channel)}
        >
          <Icon name={$subs.includes(channel.username) ? 'check' : 'plus'} size={14} />
          {$subs.includes(channel.username) ? t('catalog.remove') : t('catalog.add')}
        </button>
      </article>
    {/each}

    {#if hasMore}
      <Button class="load-more" variant="text" on:click={() => load(true)} loading={loading}>
        {loading ? t('feed.loadingMore') : t('catalog.loadMore')}
      </Button>
    {/if}
  {/if}
</div>

<style>
  .catalog {
    padding-top: var(--ui-space-roomy);
  }

  h1 {
    font-size: 24px;
    line-height: 1.25;
    font-weight: 700;
    letter-spacing: -0.025em;
    margin: 0 0 var(--ui-space-snug);
  }

  @media (max-width: 900px), (pointer: coarse) {
    .catalog-lead {
      display: none;
    }

    .channel-form {
      flex-wrap: nowrap;
    }

    .channel-form :global(.channel-field) {
      flex: 1 1 auto;
      min-width: 0;
    }
  }

  .catalog-lead {
    color: var(--ui-ink-soft);
    font-size: 14px;
    margin: 0 0 var(--ui-space-roomy);
    max-width: 60ch;
  }


  .channel-form {
    display: flex;
    align-items: flex-end;
    gap: var(--ui-space-base);
    margin-bottom: var(--ui-space-comfortable);
    flex-wrap: wrap;
  }

  /* Поле ссылки тянется по строке. Класс идёт через проп TextField: корневой
     div кита без класса, и правило на .field не попадало ни в один элемент. */
  .channel-form :global(.channel-field) {
    flex: 1 1 220px;
    min-width: 0;
  }

  /* Категории и «Все категории» стоят в одной строке. На ПК ряд переносится
     в несколько строк — места хватает, прокрутка вбок не нужна. На телефоне
     ряд прокручивается вбок, а кнопка раскрывает его под рядом. */
  .cats-row {
    display: block;
  }

  .filters {
    display: flex;
    gap: var(--ui-space-snug);
    overflow-x: auto;
    padding-bottom: var(--ui-space-snug);
    margin-bottom: var(--ui-space-base);
    scrollbar-width: thin;
  }

  /* Край ряда, за которым есть чипы, затухает: признак прокрутки. */
  .filters.more {
    -webkit-mask-image: linear-gradient(to right, black calc(100% - 40px), transparent);
    mask-image: linear-gradient(to right, black calc(100% - 40px), transparent);
  }

  @media (min-width: 901px) and (pointer: fine) {
    .cats-row .filters {
      flex-wrap: wrap;
      overflow-x: visible;
      margin-bottom: var(--ui-space-base);
    }

    /* Затухание края — признак прокрутки, а её здесь нет. */
    .cats-row .filters.more {
      -webkit-mask-image: none;
      mask-image: none;
    }

    .cats-row .cats-more {
      display: none;
    }
  }

  /* «Все категории» разворачивает ряд: чипы переносятся, и все видны без
     прокрутки вбок. Без этого кнопка меняла только надпись. */
  .filters.wrap {
    flex-wrap: wrap;
    overflow-x: visible;
  }

  .chip {
    flex: 0 0 auto;
    min-height: 44px;
    padding: 0 var(--ui-space-base);
    border: 1px solid var(--ui-line);
    border-radius: 999px;
    background: var(--ui-surface);
    color: var(--ui-ink-soft);
    font: inherit;
    font-size: 12.5px;
    font-weight: 600;
    cursor: pointer;
    white-space: nowrap;
    transition:
      background-color var(--ui-duration-fast),
      border-color var(--ui-duration-fast),
      color var(--ui-duration-fast);
  }

  .chip[aria-pressed='true'] {
    background: var(--ui-ink);
    border-color: var(--ui-ink);
    color: var(--ui-bg);
  }

  @media (hover: hover) {
    .chip:not([aria-pressed='true']):hover {
      background: var(--ui-surface-2);
      border-color: var(--ui-ink-faint);
      color: var(--ui-ink);
    }
  }

  .chip:focus-visible {
    outline: 2px solid var(--ui-focus);
    outline-offset: 2px;
  }

  /* Палец: чип не ниже 48 px. На мыши остаётся компактным. */
  @media (pointer: coarse) {
    .chip {
      min-height: 48px;
    }
  }

  .sort-row {
    margin-bottom: var(--ui-space-base);
  }

  /* Телефон: ряд сортировки занимает колонку, а подписи ужимаются внутри
     сегментов. Кит держит их в одну строку шириной по содержимому: сегменты
     занимали 380 px и выталкивали всю страницу вбок на 320–390 px. */
  @media (max-width: 900px), (pointer: coarse) {
    .sort-row :global([role='group']) {
      display: flex;
      width: 100%;
      height: auto;
    }

    .sort-row :global([role='group'] > button) {
      flex: 1 1 0;
      min-width: 0;
      padding-left: var(--ui-space-tight);
      padding-right: var(--ui-space-tight);
      letter-spacing: 0.04em;
      white-space: normal;
      line-height: 1.25;
    }

    /* Сегменты теснее, без границ они сливаются в одну фразу. */
    .sort-row :global([role='group'] > button + button) {
      border-left: 1px solid var(--ui-line);
    }
  }

  .skeletons {
    display: flex;
    flex-direction: column;
    gap: var(--ui-space-base);
  }
</style>
