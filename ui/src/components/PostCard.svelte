<script>
  /**
   * One post. The text comes from the server already cleaned: the links and the
   * marks are allowed, nothing else.
   */
  import { createEventDispatcher } from 'svelte';
  import { get } from 'svelte/store';
  import { Button, toast } from '@monos/ui';

  import Icon from './Icon.svelte';
  import { api } from '../lib/api.js';
  import { when, viewsText, postKey, postLink } from '../lib/format.js';
  import { markRead, markUnread, renewAvatar } from '../lib/stores.js';
  import { lang, t } from '../lib/i18n.js';

  export let post;
  export let read = false;
  export let title = '';
  export let avatar = '';
  export let saved = false;
  // Верхняя карточка колоды: только она принимает жест и команды кнопок.
  export let front = false;
  // Подпись штампа при жесте влево: в ленте «Сохранить», в сохранённом — убрать.
  export let leftLabel = t('post.save');

  const dispatch = createEventDispatcher();

  let media = post.media || [];
  let loading = false;
  let fresh = false; // the addresses were asked for once already
  let failedAvatar = ''; // the address of the photo that did not open: the letter stands in until a new one comes

  // Медиа обновляем только при смене самого объекта поста: иначе перерисовка
  // родителя (например, отметка прочитанного) возвращала протухшие адреса
  // вместо уже полученных свежих.
  let trackedPost = post;
  $: if (post !== trackedPost) {
    trackedPost = post;
    media = post.media || [];
    fresh = false;
  }
  // Кастомные реакции (Premium) без символа не показываем: в старых записях кэша они ещё есть.
  $: reactions = (post.reactions || []).filter((r) => r.emoji);

  $: letter = (String(title || post.channel).trim()[0] || '?').toUpperCase();

  function channelLabel() {
    if (title) return title;
    if (post.channel.startsWith('private:-100')) return t('post.privateChannel');
    return post.channel;
  }

  function openChannel() {
    dispatch('openChannel', post.channel);
  }

  // The frames of an album are loaded when they come near the screen: a long
  // feed with ten frames in every post would pull tens of megabytes at once.
  function lazy(node) {
    const observer = new IntersectionObserver(
      (entries) => {
        for (const entry of entries) {
          if (!entry.isIntersecting) continue;
          const src = node.dataset.src;
          if (src) {
            node.src = src;
            node.classList.add('got');
          }
          observer.disconnect();
        }
      },
      { rootMargin: '400px 0px' }
    );
    observer.observe(node);
    return { destroy: () => observer.disconnect() };
  }

  // A frame that did not open: Telegram changes the addresses of the files.
  // The service gives fresh ones, once per post.
  async function reload(event) {
    if (fresh || loading) return;
    fresh = true;
    loading = true;
    // Битый кадр убираем сразу: пока он в разметке, браузер рисует заглушку
    // сломанной картинки, и она мигает до прихода свежей ссылки.
    if (event && event.target) event.target.removeAttribute('src');
    try {
      const answer = await api.media(postKey(post));
      if (answer && answer.media) {
        media = answer.media;
        post = {
          ...post,
          media: answer.media,
          preview: answer.preview ?? post.preview,
          sticker: answer.sticker ?? post.sticker,
        };
      }
    } catch (err) {
      // The frame stays broken: the link below it opens the post in Telegram.
    } finally {
      loading = false;
    }
  }

  function openLightbox(index) {
    const items = media
      .map((m) => (m.k === 'v' ? { type: 'video', url: m.u } : { type: 'image', url: m.u }))
      .filter((m) => m.url);
    dispatch('lightbox', { items, index });
  }

  // Ссылка уходит в буфер, читатель видит подтверждение. Без него кнопка
  // выглядит мёртвой: копирование уже происходило, но молча.
  async function share() {
    const url = postLink(post);
    try {
      if (navigator.clipboard && navigator.clipboard.writeText) {
        await navigator.clipboard.writeText(url);
      } else {
        throw new Error('no clipboard');
      }
      toast(t('post.copied'));
    } catch (err) {
      try {
        const area = document.createElement('textarea');
        area.value = url;
        area.style.position = 'fixed';
        area.style.opacity = '0';
        document.body.appendChild(area);
        area.select();
        // execCommand возвращает false без исключения, когда копирование не сработало.
        const copied = document.execCommand('copy');
        document.body.removeChild(area);
        if (!copied) throw new Error('copy failed');
        toast(t('post.copied'));
      } catch (fallbackErr) {
        window.prompt(t('post.promptLink'), url);
      }
    }
  }

  // --- жест по карточке, как в приложениях для знакомств ---
  //
  // Вправо — отметить прочитанным, влево — сохранить. Вертикаль остаётся
  // прокрутке ленты: жест признаётся горизонтальным только когда он явно
  // горизонтальный, иначе лента едет мимо.
  let swipeX = 0;
  let swiping = false;
  let flying = false;
  let startX = 0;
  let startY = 0;

  const SWIPE_START = 14; // с какого смещения жест считается горизонтальным
  const SWIPE_TRIGGER = 92; // с какого смещения действие срабатывает
  const FLY = 600; // куда уезжает карточка: за край экрана
  const FLY_MS = 220; // сколько ждём, пока карточка уедет, и только потом убираем

  function onTouchStart(event) {
    if (!front || event.touches.length !== 1) return;
    startX = event.touches[0].clientX;
    startY = event.touches[0].clientY;
    swipeX = 0;
    swiping = false;
  }

  function onTouchMove(event) {
    if (!front || event.touches.length !== 1) return;
    const dx = event.touches[0].clientX - startX;
    const dy = event.touches[0].clientY - startY;
    if (!swiping) {
      if (Math.abs(dx) < SWIPE_START) return;
      if (Math.abs(dx) < Math.abs(dy) * 1.5) return;
      swiping = true;
    }
    swipeX = dx;
    dispatch('lift', Math.min(1, Math.abs(dx) / SWIPE_TRIGGER));
  }

  function onTouchEnd() {
    if (!front) return;
    if (!swiping) {
      swipeX = 0;
      return;
    }
    swiping = false;
    if (swipeX >= SWIPE_TRIGGER) commit('right');
    else if (swipeX <= -SWIPE_TRIGGER) commit('left');
    else {
      swipeX = 0;
      dispatch('lift', 0);
    }
  }

  // Жест и кнопки под колодой идут одним путём: карточка уезжает за край, и
  // только потом колода её убирает. Повторное нажатие во время полёта ничего
  // не делает. Следующая карточка поднимается до полного размера.
  // Отметки и сохранение меняет колода, а не карточка: она же знает, как
  // вернуть пост в начало, если читатель нажмёт «Вернуть». Сюда уходит состояние
  // до жеста — оно нужно для отмены.
  function commit(direction) {
    if (flying) return;
    flying = true;
    swiping = false;
    dispatch('lift', 1);
    swipeX = direction === 'right' ? FLY : -FLY;
    const was = { read, saved };
    setTimeout(() => dispatch('swipe', { direction, post, was }), FLY_MS);
  }

  // Кнопки под колодой шлют команду сюда: её принимает только верхняя карточка.
  // «Поделиться» — кнопка под колодой, не жест: ссылка уходит, карточка остаётся на месте.
  function onDeckAction(event) {
    if (!front) return;
    if (event.detail === 'share') share();
    else commit(event.detail);
  }

  $: tilt = Math.max(-14, Math.min(14, swipeX / 18));

  function toggleSave() {
    dispatch('toggleSave', { post, saved });
  }

  function toggleRead() {
    if (read) markUnread(postKey(post));
    else markRead(postKey(post));
  }
</script>

<article
  class="post"
  class:read
  class:swiping
  class:flying
  data-post={postKey(post)}
  style="--swipe: {swipeX}px; --tilt: {tilt}deg"
  on:touchstart={onTouchStart}
  on:touchmove|passive={onTouchMove}
  on:touchend={onTouchEnd}
  on:touchcancel={onTouchEnd}
  on:deckaction={onDeckAction}
>
  <!-- Штамп с той стороны, которая остаётся на виду: карточка уезжает
       в другую, и надпись была бы за краем экрана. -->
  {#if swiping && swipeX > 8}
    <span class="stamp stamp-left" style:opacity={Math.min(1, swipeX / 100)}>{t('post.stampRead')}</span>
  {:else if swiping && swipeX < -8}
    <span class="stamp stamp-right" style:opacity={Math.min(1, -swipeX / 100)}>{leftLabel}</span>
  {/if}
  <div class="meta">
    <!-- Непрочитанность стоит рядом с кнопкой, а не внутри неё: иначе
         скринридер читает «Не прочитано Pavel Zloi» вместо названия канала. -->
    {#if !read}
      <span class="dot" aria-hidden="true"></span>
      <span class="sr-only">{t('post.unread')}</span>
    {/if}
    <button type="button" class="who" title={t('post.channelTip')} on:click={openChannel}>
      <span class="chan-dot" aria-hidden="true">
        {#if avatar && avatar !== failedAvatar}
          <img src={avatar} alt="" loading="lazy" referrerpolicy="no-referrer"
               on:error={() => {
                 failedAvatar = avatar;
                 renewAvatar(post.channel, avatar);
               }} />
        {:else}
          {letter}
        {/if}
      </span>
      <!-- Название — отдельным элементом: многоточие действует на текст внутри
           блока, а не на анонимный флекс-элемент кнопки. -->
      <span class="who-name">{channelLabel()}</span>
    </button>

    <span class="meta-end">
      {#if post.views}
        <span class="stat">
          <Icon name="eye" size={14} />
          {viewsText(post.views, get(lang))}
        </span>
      {/if}
      <time datetime={new Date(post.ts * 1000).toISOString()}>{when(post.ts, get(lang))}</time>
    </span>
  </div>

  {#if post.fwd}
    <p class="orig">
      <Icon name="send" size={14} />
      <span>
        {t('post.forwardedFrom')}
        {#if post.fwd.url}
          <a href={post.fwd.url} target="_blank" rel="noopener">{post.fwd.name || 'Telegram'}</a>
        {:else}
          {post.fwd.name || 'Telegram'}
        {/if}
      </span>
    </p>
  {/if}

  {#if post.quote}
    <div class="quote">
      {#if post.quote.author}
        <span class="who">{post.quote.author}</span>
      {/if}
      {#if post.quote.text}
        <div class="line">{post.quote.text}</div>
      {/if}
    </div>
  {/if}

  {#if post.text}
    <div class="txt">{@html post.text}</div>
  {/if}

  {#if media.length}
    <div class="galw">
      <div class="gal" class:one={media.length === 1}>
        {#each media as item, index (item.u)}
          {#if item.k === 'v'}
            <!-- svelte-ignore a11y-media-has-caption -->
            <video
              controls
              preload="none"
              playsinline
              src={item.u}
              on:error={reload}
              poster={item.p || ''}
              style="--ar: {item.ar || '1/1'}"
            ></video>
          {:else}
            <button type="button" class="gal-frame" on:click={() => openLightbox(index)}>
              <img
                alt={t('post.frameAlt')}
                loading="lazy"
                data-src={item.u}
                on:error={reload}
                use:lazy
              />
            </button>
          {/if}
        {/each}
      </div>
      {#if media.length > 1}
        <span class="gal-n">{media.length}</span>
      {/if}
    </div>
  {/if}

  {#if post.sticker}
    <img class="sticker" loading="lazy" src={post.sticker} alt={t('post.stickerAlt')} on:error={reload} />
  {/if}

  {#if post.doc}
    <a class="doc" href={post.doc.url} target="_blank" rel="noopener">
      <Icon name="file" size={20} />
      <span>
        <span class="nm">{post.doc.title || t('post.file')}</span>
        {#if post.doc.meta}<span class="mt">{post.doc.meta}</span>{/if}
      </span>
    </a>
  {/if}

  {#if post.preview}
    <a class="preview" href={post.preview.url} target="_blank" rel="noopener">
      {#if post.preview.image}
        <img loading="lazy" src={post.preview.image} alt="" on:error={reload} />
      {/if}
      <span>
        {#if post.preview.site}<span class="pv-site">{post.preview.site}</span>{/if}
        {#if post.preview.title}<span class="pv-title">{post.preview.title}</span>{/if}
        {#if post.preview.desc}<span class="pv-desc">{post.preview.desc}</span>{/if}
      </span>
    </a>
  {/if}

  {#if reactions.length}
    <div class="rx">
      {#each reactions as reaction}
        <span>
          {#if reaction.emoji}<span>{reaction.emoji}</span>{/if}
          {viewsText(reaction.count, get(lang))}
        </span>
      {/each}
    </div>
  {/if}

  <div class="post-actions">
    <Button class="act-save" variant="text" size="sm" on:click={toggleSave} aria-pressed={saved}>
      {saved ? t('post.saved') : t('post.save')}
    </Button>
    <Button variant="text" size="sm" on:click={share}>{t('feed.share')}</Button>
    <Button variant="text" size="sm" on:click={toggleRead}>
      {read ? t('post.markUnread') : t('post.markRead')}
    </Button>
  </div>
</article>

<style>
  .post-actions {
    display: flex;
    flex-wrap: wrap;
    gap: var(--ui-space-snug);
    margin-top: var(--ui-space-base);
  }

  .sticker {
    width: auto !important;
    max-width: 160px !important;
    margin: var(--ui-space-tight) 0 0 !important;
    background: none !important;
    border: 0 !important;
  }
</style>
