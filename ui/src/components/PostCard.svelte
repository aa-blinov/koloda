<script>
  /**
   * One post. The text comes from the server already cleaned: the links and the
   * marks are allowed, nothing else.
   */
  import { createEventDispatcher } from 'svelte';
  import { get } from 'svelte/store';
  import { AttachmentCard, Avatar, Card, Icon, IconButton, Button, Link, copyText, toast } from '@monos/ui';

  import { api } from '../lib/api.js';
  import { when, viewsText, postKey, postLink } from '../lib/format.js';
  import { markRead, markUnread, renewAvatar } from '../lib/stores.js';
  import { lang, t } from '../lib/i18n.js';

  export let post;
  export let read = false;
  export let title = '';
  export let avatar = '';
  export let saved = false;
  // Сдвиг верхней карточки колоды и её полёт: их ведёт kit SwipeDeck,
  // карточка только штампует слово стороны. В обычной ленте — 0 и false.
  export let offset = 0;
  export let flying = false;
  // Подпись штампа при жесте влево: в ленте «Сохранить», в сохранённом — убрать.
  export let leftLabel = t('post.save');

  const dispatch = createEventDispatcher();

  let media = post.media || [];
  let loading = false;
  let fresh = false; // the addresses were asked for once already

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
      .map((m) =>
        m.k === 'v'
          ? { src: m.u, kind: 'video', poster: m.p || undefined, alt: t('lightbox.video') }
          : { src: m.u, alt: t('lightbox.frameAlt') }
      )
      .filter((m) => m.src);
    dispatch('lightbox', { items, index });
  }

  // Ссылка уходит в буфер, читатель видит подтверждение. Без него кнопка
  // выглядит мёртвой: копирование уже происходило, но молча.
  async function share() {
    const url = postLink(post);
    // copyText кита: сначала clipboard API, затем запасной путь через поле;
    // возвращает false, только если не сработало и то и другое.
    if (await copyText(url)) {
      toast(t('post.copied'));
    } else {
      window.prompt(t('post.promptLink'), url);
    }
  }

  // Штамп виден, пока карточку тянут, и только до полёта: сбоку, который
  // остаётся на виду, — уезжающая карточка унесла бы надпись за край.
  $: swiping = !flying && (offset > 8 || offset < -8);

  function toggleSave() {
    dispatch('toggleSave', { post, saved });
  }

  function toggleRead() {
    if (read) markUnread(postKey(post));
    else markRead(postKey(post));
  }
</script>

<article class="post" class:read data-post={postKey(post)}>
  {#if swiping && offset > 8}
    <span class="stamp stamp-left" style:opacity={Math.min(1, offset / 100)}>{t('post.stampRead')}</span>
  {:else if swiping && offset < -8}
    <span class="stamp stamp-right" style:opacity={Math.min(1, -offset / 100)}>{leftLabel}</span>
  {/if}
  <div class="meta">
    <!-- Непрочитанность стоит рядом с кнопкой, а не внутри неё: иначе
         скринридер читает «Не прочитано Pavel Zloi» вместо названия канала. -->
    {#if !read}
      <span class="dot" aria-hidden="true"></span>
      <span class="sr-only">{t('post.unread')}</span>
    {/if}
    <Button variant="quiet" class="who px-0 justify-start" title={t('post.channelTip')} on:click={openChannel}>
      <Avatar
        src={avatar}
        alt=""
        name={channelLabel()}
        size="sm"
        class="!h-9 !w-9"
        on:error={(event) => renewAvatar(post.channel, event.detail)}
      />
      <!-- Название — отдельным элементом: многоточие действует на текст внутри
           блока, а не на анонимный флекс-элемент кнопки. -->
      <span class="who-name">{channelLabel()}</span>
    </Button>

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
          <Link href={post.fwd.url} tone="soft" underline="hover" external externalLabel={t('common.opensNewTab')}
            >{post.fwd.name || 'Telegram'}</Link
          >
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
            <IconButton
              bare
              label={t('post.frameAlt')}
              tooltipText=""
              class="gal-frame"
              on:click={() => openLightbox(index)}
            >
              <img alt={t('post.frameAlt')} loading="lazy" data-src={item.u} on:error={reload} use:lazy />
            </IconButton>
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
    <AttachmentCard
      class="doc"
      name={post.doc.title || t('post.file')}
      meta={post.doc.meta || ''}
      href={post.doc.url}
      downloadLabel={t('post.downloadFile')}
      on:open={() => window.open(post.doc.url, '_blank', 'noopener')}
    />
  {/if}

  {#if post.preview}
    <Card as="a" href={post.preview.url} target="_blank" rel="noopener" interactive padding="sm" class="preview">
      {#if post.preview.image}
        <img loading="lazy" src={post.preview.image} alt="" on:error={reload} />
      {/if}
      <span>
        {#if post.preview.site}<span class="pv-site">{post.preview.site}</span>{/if}
        {#if post.preview.title}<span class="pv-title">{post.preview.title}</span>{/if}
        {#if post.preview.desc}<span class="pv-desc">{post.preview.desc}</span>{/if}
      </span>
    </Card>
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
