<script>
  /**
   * The profile: the account, the data, the look and the help. The Telegram
   * panel lives here too — it is the way to the private channels.
   */
  import { onDestroy, onMount } from 'svelte';
  import { get } from 'svelte/store';
  import { Button, DescriptionList, Notice, PasswordField, SegmentedControl, Select, Separator, Tabs, TextField } from '@monos/ui';

  import Icon from './Icon.svelte';
  import { api } from '../lib/api.js';
  import { buildChannelList, parseBackup, parseChannelList } from '../lib/backup.js';
  import {
    session, settings, saveSettings, THEMES, MODES, FONTS, setSubscription,
    subs, reads, collections, applyState, refreshCollections, pullState, clearBrowserState,
  } from '../lib/stores.js';
  import { lang, setLang, t } from '../lib/i18n.js';

  // У палитр кита есть имена: «gruvbox» в списке выглядит как служебный код.
  const THEME_NAMES = {
    gruvbox: 'Gruvbox',
    github: 'GitHub',
    dracula: 'Dracula',
    nord: 'Nord',
    solarized: 'Solarized',
    catppuccin: 'Catppuccin',
  };
  const themeOptions = THEMES.map((name) => ({ value: name, label: THEME_NAMES[name] || name }));
  $: modeOptions = [
    { value: 'dark', label: t('profile.modeDark') },
    { value: 'light', label: t('profile.modeLight') },
    { value: 'auto', label: t('profile.modeAuto') },
  ];
  $: fontOptions = [
    { value: 'mono', label: t('profile.fontMono') },
    { value: 'sans', label: t('profile.fontSans') },
    { value: 'pixel', label: t('profile.fontPixel') },
  ];
  const langOptions = [
    { value: 'ru', label: 'Русский' },
    { value: 'en', label: 'English' },
  ];

  $: keys = [
    { key: 'j', what: t('profile.keyNext') },
    { key: 'k', what: t('profile.keyPrev') },
    { key: 'n', what: t('profile.keyUnread') },
    { key: 'u', what: t('profile.keyToggleRead') },
    { key: '/', what: t('profile.keySearch') },
    { key: '?', what: t('profile.keyHelp') },
  ];

  let tab = 'account';
  let email = '';
  let password = '';
  let emailMessage = '';
  let emailProblem = '';
  let busy = false;

  let tgInstalled = false;
  let tgLinked = false;
  let tgTitle = '';
  let tgPhone = '';
  let tgChannels = [];
  let tgToken = '';
  let tgQr = '';
  let tgState = '';
  let tgProblem = '';

  $: if ($session && !$session.email && !email) email = '';

  let pollTimer = null;
  let pollAlive = true;

  onMount(() => {
    loadTelegram();
    const onHelp = () => (tab = 'help');
    window.addEventListener('koloda:help', onHelp);
    return () => window.removeEventListener('koloda:help', onHelp);
  });

  onDestroy(() => {
    pollAlive = false;
    if (pollTimer) clearTimeout(pollTimer);
  });

  async function loadTelegram() {
    try {
      const status = await api.tgStatus();
      tgInstalled = Boolean(status.installed);
      tgLinked = Boolean(status.linked);
      tgTitle = status.title || '';
      tgPhone = status.phone || '';
      if (tgLinked) {
        const answer = await api.tgChannels();
        tgChannels = answer.channels || [];
      }
    } catch (err) {
      tgInstalled = false;
    }
  }

  async function saveEmail(event) {
    event.preventDefault();
    emailProblem = '';
    emailMessage = '';
    busy = true;
    try {
      await api.setEmail(password, email.trim());
      emailMessage = t('profile.emailSaved');
      password = '';
      // Сессия в сторе иначе показывала старую почту до перезагрузки.
      try {
        const me = await api.me();
        if (me && me.account) session.set(me.account);
      } catch (err) {
        // Подсказки обновит следующий вход: сохранение уже прошло.
      }
    } catch (err) {
      emailProblem = err && err.message ? err.message : t('profile.emailSaveFail');
    } finally {
      busy = false;
    }
  }

  let logoutArmed = false;
  let logoutTimer = null;

  // Выход просит подтверждения: одно нажатие не должно выкидывать из профиля.
  function askLogout() {
    if (logoutArmed) {
      clearTimeout(logoutTimer);
      doLogout();
      return;
    }
    logoutArmed = true;
    logoutTimer = setTimeout(() => (logoutArmed = false), 6000);
  }

  async function doLogout() {
    try {
      await api.logout();
    } catch (err) {
      // The session is gone anyway: the server will not accept the old cookie.
    }
    clearBrowserState();
    location.reload();
  }

  let tgStarting = false;

  async function tgStart() {
    if (tgStarting || tgToken) return;
    tgStarting = true;
    tgProblem = '';
    tgState = t('profile.tgWaiting');
    try {
      const answer = await api.tgLinkStart();
      if (answer.state === 'done') {
        tgState = t('profile.tgAlready');
        await loadTelegram();
        return;
      }
      tgToken = answer.token || '';
      tgQr = answer.qr || '';
      tgState = t('profile.tgPrompt');
      poll();
    } catch (err) {
      tgProblem = err && err.message ? err.message : t('profile.tgStartFail');
      tgState = '';
    } finally {
      tgStarting = false;
    }
  }

  async function poll() {
    if (!pollAlive || !tgToken) return;
    try {
      const answer = await api.tgLinkPoll(tgToken);
      if (answer.state === 'done') {
        tgToken = '';
        tgQr = '';
        tgState = t('profile.tgDone');
        await loadTelegram();
        return;
      }
      if (answer.state === 'expired') {
        tgToken = '';
        tgQr = '';
        tgState = answer.error || t('profile.tgExpired');
        return;
      }
      if (answer.qr) tgQr = answer.qr;
      if (pollAlive) pollTimer = setTimeout(poll, 1500);
    } catch (err) {
      tgProblem = err && err.message ? err.message : t('profile.tgPollFail');
      tgState = '';
    }
  }

  async function tgCancel() {
    if (pollTimer) clearTimeout(pollTimer);
    if (tgToken) {
      try {
        await api.tgLinkCancel(tgToken);
      } catch (err) {
        // The token is dead anyway: the link expires on its own.
      }
    }
    tgToken = '';
    tgQr = '';
    tgState = '';
  }

  async function tgAction(action) {
    tgProblem = '';
    try {
      if (action === 'sync') {
        const answer = await api.tgSync();
        const saved = answer && typeof answer.saved === 'number' ? answer.saved : 0;
        const failedCount = answer && Array.isArray(answer.errors) ? answer.errors.length : 0;
        tgState = saved
          ? t('profile.tgSyncSaved', { n: saved }) + (failedCount ? t('profile.tgSyncFailedPart', { n: failedCount }) : '')
          : failedCount
            ? t('profile.tgSyncAllFailed', { n: failedCount })
            : t('profile.tgSyncNone');
      } else if (action === 'discover') {
        const answer = await api.tgDiscover();
        tgState = t('profile.tgFound', { n: answer.found });
      } else if (action === 'unlink') {
        await api.tgUnlink();
        tgState = t('profile.tgUnlinked');
        tgToken = '';
        tgQr = '';
        await loadTelegram();
        return;
      }
      await loadTelegram();
    } catch (err) {
      tgProblem = err && err.message ? err.message : t('profile.tgFail');
    }
  }

  // --- перенос: файл ленты и список каналов ---

  let backupInput;
  let listInput;
  let dataBusy = false;
  let backupMessage = '';
  let backupProblem = '';
  let listMessage = '';
  let listProblem = '';

  // Файл ленты: каналы, коллекции и отметки одним слиянием. Разбор идёт в
  // браузере, а проверка — на сервере, как у всякого входа из браузера.
  async function importBackup(event) {
    const file = event.target.files[0];
    event.target.value = '';
    if (!file) return;
    backupMessage = '';
    backupProblem = '';
    dataBusy = true;
    try {
      const beforeSubs = get(subs).length;
      const beforeReads = get(reads).size;
      const beforeCollections = get(collections).length;
      const parsed = parseBackup(await file.text());
      const answer = await api.mergeState({
        subs: parsed.subs,
        reads: parsed.reads,
        collections: parsed.collections,
      });
      applyState(answer);
      await refreshCollections();
      // Сервер мог не взять подписки (профиль не пустой) или часть имён: считаем
      // фактический прирост, а не размер файла.
      const parts = [
        t('profile.partChannels', { n: Math.max(0, (answer.subs || []).length - beforeSubs) }),
        t('profile.partReads', { n: Math.max(0, (answer.reads || []).length - beforeReads) }),
      ];
      const addedCollections = Math.max(0, get(collections).length - beforeCollections);
      if (addedCollections) parts.push(t('profile.partCollections', { n: addedCollections }));
      backupMessage = t('profile.backupLoaded', { parts: parts.join(', ') });
    } catch (err) {
      backupProblem = err && err.message ? err.message : t('profile.backupFail');
    } finally {
      dataBusy = false;
    }
  }

  // Список каналов: только имена, без отметок. Он дополняет подписки, но
  // работает по тем же правилам слияния: пустой профиль забирает всё.
  async function importChannelList(event) {
    const file = event.target.files[0];
    event.target.value = '';
    if (!file) return;
    listMessage = '';
    listProblem = '';
    dataBusy = true;
    try {
      const beforeSubs = get(subs).length;
      const names = parseChannelList(await file.text());
      if (!names.length) throw new Error(t('profile.listNoLinks'));
      const answer = await api.mergeState({ subs: names, reads: [], collections: [] });
      applyState(answer);
      listMessage = t('profile.listAdded', { n: Math.max(0, (answer.subs || []).length - beforeSubs) });
    } catch (err) {
      listProblem = err && err.message ? err.message : t('profile.listFail');
    } finally {
      dataBusy = false;
    }
  }

  function downloadChannelList() {
    const text = buildChannelList(get(subs));
    const count = text.split('\n').filter(Boolean).length;
    listMessage = '';
    listProblem = '';
    if (!count) {
      listProblem = t('profile.listEmpty');
      return;
    }
    const url = URL.createObjectURL(new Blob([text], { type: 'text/plain' }));
    const link = document.createElement('a');
    link.href = url;
    link.download = 'koloda-kanaly.txt';
    document.body.append(link);
    link.click();
    link.remove();
    // Отзыв — в следующем тике: синхронный revoke в части браузеров рвёт старт загрузки.
    setTimeout(() => URL.revokeObjectURL(url), 0);
    listMessage = t('profile.listDownloaded', { n: count });
  }
</script>

<div class="column profile">
  <h1 class="phone-hidden-title">{t('profile.title')}</h1>

  <Tabs
    items={[
      { id: 'account', label: t('profile.account') },
      { id: 'telegram', label: 'Telegram' },
      { id: 'data', label: t('profile.data') },
      { id: 'view', label: t('profile.view') },
      { id: 'help', label: t('profile.help') },
    ]}
    bind:value={tab}
    label={t('profile.tabsLabel')}
  >
    <svelte:fragment slot="panel" let:active>
      {#if active === 'account'}
        <section class="panel">
          <p class="account-name">@{($session && $session.username) || ''}</p>
          <p class="hint">
            {$session && $session.email
              ? $session.email_verified
                ? t('profile.hintVerified')
                : t('profile.hintUnverified')
              : t('profile.hintNoEmail')}
          </p>

          {#if $session && $session.email}
            <!-- Адрес пишем текстом: пустое поле с примером в плейсхолдере
                 выглядело заполненным. -->
            <p class="email-now">
              <span class="email-now-label">{t('profile.emailNow')}</span>
              {$session.email}
            </p>
          {/if}

          <form class="email-form" on:submit|preventDefault={saveEmail}>
            <TextField variant="boxed"
              type="email"
              label={$session && $session.email ? t('profile.newEmail') : t('profile.email')}
              bind:value={email}
              placeholder={t('profile.emailPh')}
              class="form-field"
            />
            <PasswordField variant="boxed"
              label={t('profile.password')}
              bind:value={password}
              autocomplete="current-password"
              showLabel={t('auth.showPassword')}
              class="form-field"
            />
            <Button class="cta" type="submit" size="lg" loading={busy}>{t('profile.saveEmail')}</Button>
          </form>

          {#if emailMessage}
            <Notice tone="success" title={t('catalog.doneTitle')}>{emailMessage}</Notice>
          {/if}
          {#if emailProblem}
            <Notice tone="danger" title={t('common.somethingWrong')}>{emailProblem}</Notice>
          {/if}

          <Separator />

          <h2>{t('profile.privateTitle')}</h2>
          <p class="hint">{t('profile.privateHint')}</p>
          <Button variant="text" size="lg" class="px-0" on:click={() => (tab = 'telegram')}>{t('profile.toTelegram')}</Button>

          <Separator />

          <Button variant="danger" size="lg" on:click={askLogout}>
            {logoutArmed ? t('profile.logoutConfirm') : t('profile.logout')}
          </Button>
        </section>
      {:else if active === 'telegram'}
        <section class="panel">
          <h2>{t('profile.privateTitle')}</h2>
          {#if !tgInstalled}
            <p class="hint">{t('profile.tgNotInstalled')}</p>
          {:else if !tgLinked}
            <p class="hint">{t('profile.tgNotLinkedHint')}</p>
            <Button on:click={tgStart}>{t('profile.tgConnect')}</Button>
          {:else}
            <p class="hint">
              {t('profile.tgLinked')}{tgTitle ? ': ' + tgTitle : ''}{tgPhone ? ' (' + tgPhone + ')' : ''}.
            </p>
            <div class="tg-actions">
              <Button variant="text" size="sm" on:click={() => tgAction('sync')}>{t('profile.tgSync')}</Button>
              <Button variant="text" size="sm" on:click={() => tgAction('discover')}>{t('profile.tgDiscover')}</Button>
              <Button variant="text" size="sm" on:click={() => tgAction('unlink')}>{t('profile.tgUnlink')}</Button>
            </div>
            {#if tgChannels.length}
              <ul class="tg-list">
                {#each tgChannels as channel (channel.channel)}
                  <li>
                    <span>{channel.title || channel.channel}</span>
                    <Button
                      variant="text"
                      size="sm"
                      on:click={async () => {
                        tgProblem = '';
                        try {
                          await api.tgSubscribe(channel.channel, !channel.subscribed);
                          await pullState();
                          await loadTelegram();
                        } catch (err) {
                          tgProblem = err && err.message ? err.message : t('profile.tgSubscribeFail');
                        }
                      }}
                    >
                      {channel.subscribed ? t('channel.removeFromFeed') : t('channel.addToFeed')}
                    </Button>
                  </li>
                {/each}
              </ul>
            {/if}
          {/if}

          {#if tgState}
            <p class="hint" role="status">{tgState}</p>
          {/if}
          {#if tgProblem}
            <Notice tone="danger" title={t('common.somethingWrong')}>{tgProblem}</Notice>
          {/if}
          {#if tgQr}
            <div class="qr">
              {@html tgQr}
              <Button variant="text" size="sm" on:click={tgCancel}>{t('profile.tgCancel')}</Button>
            </div>
          {/if}

        </section>
      {:else if active === 'data'}
        <section class="panel">
          <h2>{t('profile.backupTitle')}</h2>
          <p class="hint">{t('profile.backupHint')}</p>
          <div class="data-actions">
            <a class="export" href="/api/state/export" download="koloda-lenta.jsonl">
              <Icon name="download" size={14} />
              {t('profile.downloadBackup')}
            </a>
            <Button on:click={() => backupInput.click()} loading={dataBusy}>{t('profile.uploadBackup')}</Button>
          </div>
          <input type="file" accept=".jsonl" hidden bind:this={backupInput} on:change={importBackup} />
          {#if backupMessage}
            <p class="hint" role="status">{backupMessage}</p>
          {/if}
          {#if backupProblem}
            <Notice tone="danger" title={t('common.somethingWrong')}>{backupProblem}</Notice>
          {/if}

          <Separator />

          <h2>{t('profile.listTitle')}</h2>
          <p class="hint">{t('profile.listHint')}</p>
          <div class="data-actions">
            <Button variant="text" on:click={downloadChannelList}>{t('profile.downloadList')}</Button>
            <Button variant="text" on:click={() => listInput.click()}>{t('profile.uploadList')}</Button>
          </div>
          <input type="file" accept=".txt,text/plain" hidden bind:this={listInput} on:change={importChannelList} />
          {#if listMessage}
            <p class="hint" role="status">{listMessage}</p>
          {/if}
          {#if listProblem}
            <Notice tone="danger" title={t('common.somethingWrong')}>{listProblem}</Notice>
          {/if}
        </section>
      {:else if active === 'view'}
        <section class="panel">
          <div class="view-row">
            <Select
              options={themeOptions}
              value={$settings.theme}
              label={t('profile.palette')}
              on:change={(event) => saveSettings({ theme: event.detail.value })}
            />
          </div>

          <h2>{t('profile.modeTitle')}</h2>
          <SegmentedControl
            options={modeOptions}
            value={$settings.mode}
            label={t('profile.modeTitle')}
            on:change={(event) => saveSettings({ mode: event.detail.value })}
          />

          <h2>{t('profile.fontTitle')}</h2>
          <SegmentedControl
            options={fontOptions}
            value={$settings.font}
            label={t('profile.fontTitle')}
            on:change={(event) => saveSettings({ font: event.detail.value })}
          />

          <h2>{t('profile.langTitle')}</h2>
          <SegmentedControl
            options={langOptions}
            value={$lang}
            label={t('profile.langTitle')}
            on:change={(event) => setLang(event.detail.value)}
          />
        </section>
      {:else if active === 'help'}
        <section class="panel">
          <h2>{t('profile.keysTitle')}</h2>
          <p class="hint">{t('profile.keysHint')}</p>
          <DescriptionList
            items={keys.map((item) => ({ term: item.key, description: item.what }))}
            layout="inline"
          />
          <h2>{t('profile.whereTitle')}</h2>
          <DescriptionList
            items={[
              { term: t('app.feed'), description: t('profile.whereFeed') },
              { term: t('app.catalog'), description: t('profile.whereCatalog') },
              { term: t('app.saved'), description: t('profile.whereSaved') },
              { term: t('app.profile'), description: t('profile.whereProfile') },
            ]}
            layout="inline"
          />
        </section>
      {/if}
    </svelte:fragment>
  </Tabs>
</div>

<style>
  .profile {
    padding-top: var(--ui-space-roomy);
  }

  h1 {
    font-size: 24px;
    line-height: 1.25;
    font-weight: 700;
    letter-spacing: -0.025em;
    margin: 0 0 var(--ui-space-comfortable);
  }

  h2 {
    font-size: 14px;
    font-weight: 700;
    margin: var(--ui-space-roomy) 0 var(--ui-space-snug);
  }

  .panel {
    padding-top: var(--ui-space-base);
  }

  .account-name {
    font-size: 18px;
    font-weight: 700;
  }

  .hint {
    color: var(--ui-ink-soft);
    font-size: 13px;
    margin: 0 0 var(--ui-space-base);
    max-width: 60ch;
  }

  .email-now {
    margin: 0 0 var(--ui-space-base);
    color: var(--ui-ink);
    font-size: 14px;
    overflow-wrap: anywhere;
  }

  .email-now-label {
    display: block;
    margin-bottom: var(--ui-space-hair);
    color: var(--ui-ink-soft);
    font-size: 12px;
    letter-spacing: 0.1em;
    text-transform: uppercase;
  }

  /* Вкладки кита держат строку в одну линию и прокручивают её: на 320–390 px
     «Справка» оставалась за краем без признака. Переносим, все пять видны. */
  .profile :global([role='tablist']) {
    display: grid;
    grid-template-columns: repeat(5, minmax(0, 1fr));
    overflow: visible;
    gap: 0;
  }

  .profile :global([role='tablist'] > *) {
    min-width: 0;
    justify-content: center;
    text-align: center;
    padding-inline: 2px;
    letter-spacing: 0;
    overflow: hidden;
    text-overflow: ellipsis;
  }

  /* Размер подписи вкладок — в app.css: класс кита на кнопке перебивает
     унаследованный размер, и заданный здесь 11 px не применялся. */

  .email-form {
    display: flex;
    flex-direction: column;
    gap: var(--ui-space-base);
    align-items: flex-start;
    margin-bottom: var(--ui-space-base);
  }

  /* Класс идёт через проп TextField: корневой div кита без класса, и прежнее
     правило на .field ни в один элемент не попадало. */
  .email-form :global(.form-field) {
    width: 100%;
    max-width: 420px;
  }

  .export {
    display: inline-flex;
    align-items: center;
    gap: var(--ui-space-field);
    min-height: 44px;
    color: var(--ui-ink);
    text-decoration: none;
    font-size: 12px;
    font-weight: 700;
    letter-spacing: 0.08em;
    text-transform: uppercase;
  }

  /* Палец: ссылка не ниже 48 px. Здесь, а не в app.css: высота задана
     в этом блоке, и общее правило его не перебивает. */
  @media (pointer: coarse) {
    .export {
      min-height: 48px;
    }
  }

  @media (hover: hover) {
    .export:hover {
      color: var(--ui-accent-text);
    }
  }

  .tg-actions {
    display: flex;
    gap: var(--ui-space-base);
    flex-wrap: wrap;
    margin-bottom: var(--ui-space-snug);
  }

  /* Ряд «скачать — загрузить»: действия переноса стоят рядом, а не друг
     под другом, и на телефоне не сужают друг друга. */
  .data-actions {
    display: flex;
    align-items: center;
    gap: var(--ui-space-base);
    flex-wrap: wrap;
    margin-bottom: var(--ui-space-snug);
  }

  .tg-list {
    list-style: none;
    padding: 0;
    margin: 0 0 var(--ui-space-base);
  }

  .tg-list li {
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: var(--ui-space-base);
    padding: var(--ui-space-snug) 0;
    border-bottom: 1px solid var(--ui-line);
  }

  .qr {
    display: flex;
    align-items: center;
    gap: var(--ui-space-comfortable);
    margin: var(--ui-space-base) 0;
  }

  .qr :global(svg) {
    width: 180px;
    height: 180px;
    background: var(--ui-bg);
    border: 1px solid var(--ui-line);
    border-radius: var(--ui-radius);
    padding: var(--ui-space-snug);
  }

  .view-row {
    max-width: 320px;
  }
</style>
