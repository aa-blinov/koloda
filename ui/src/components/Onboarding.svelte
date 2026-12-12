<script>
  /**
   * Первый запуск без подписок: приветствие, подборка каналов из каталога
   * и три главные возможности. Пропустить можно на любом шаге; оболочка
   * больше не показывает мастер этому устройству.
   */
  import { createEventDispatcher } from 'svelte';
  import { get } from 'svelte/store';
  import { Button, Modal, Notice, Skeleton } from '@monos/ui';

  import Icon from './Icon.svelte';
  import { api } from '../lib/api.js';
  import { lang, t } from '../lib/i18n.js';
  import { kfmt } from '../lib/format.js';
  import { avatars, loadAvatars, setSubscription } from '../lib/stores.js';

  export let open = false;

  const dispatch = createEventDispatcher();

  let step = 1;
  let suggestions = [];
  let loading = false;
  let failed = false;
  let picked = new Set();

  async function loadSuggestions() {
    loading = true;
    failed = false;
    try {
      const answer = await api.catalog({ q: '', category: 'all', offset: 0, sort: 'subs' });
      suggestions = (answer.channels || []).slice(0, 8);
      loadAvatars(suggestions.map((c) => c.username));
    } catch (err) {
      failed = true;
    } finally {
      loading = false;
    }
  }

  function toggle(username) {
    const next = new Set(picked);
    if (next.has(username)) next.delete(username);
    else next.add(username);
    picked = next;
  }

  function next() {
    if (step === 1) {
      step = 2;
      loadSuggestions();
    } else if (step === 2) {
      picked.forEach((username) => setSubscription(username, true));
      step = 3;
    }
  }

  function finish() {
    dispatch('done');
  }

  function skip() {
    dispatch('skip');
  }
</script>

<Modal {open} title={t('onboarding.title')} size="lg" closeLabel={t('common.close')} on:close={skip}>
  {#if step === 1}
    <div class="welcome">
      <Icon name="deck" size={56} />
      <h2>{t('onboarding.welcomeTitle')}</h2>
      <p>{t('onboarding.welcomeText')}</p>
    </div>
  {:else if step === 2}
    <h2 class="step-title">{t('onboarding.pickTitle')}</h2>
    <p class="step-sub">{t('onboarding.pickSub')}</p>
    {#if loading}
      <p class="hint" role="status">{t('onboarding.pickLoading')}</p>
      <div class="skeletons">
        <Skeleton height="3.5rem" />
        <Skeleton height="3.5rem" />
        <Skeleton height="3.5rem" />
      </div>
    {:else if failed}
      <Notice tone="warning" title={t('onboarding.pickError')}>
        <Button variant="text" size="sm" on:click={loadSuggestions}>{t('common.retry')}</Button>
      </Notice>
    {:else}
      <div class="suggests">
        {#each suggestions as channel (channel.username)}
          <button
            type="button"
            class="suggest"
            class:is-on={picked.has(channel.username)}
            aria-pressed={picked.has(channel.username)}
            on:click={() => toggle(channel.username)}
          >
            <span class="mark" aria-hidden="true">
              {#if $avatars.get(channel.username)}
                <img src={$avatars.get(channel.username)} alt="" loading="lazy" referrerpolicy="no-referrer" />
              {:else}
                {(channel.name || channel.username).trim()[0].toUpperCase()}
              {/if}
            </span>
            <span class="copy">
              <span class="name">{channel.name || channel.username}</span>
              <span class="meta">@{channel.username}{channel.subs ? ' · ' + kfmt(channel.subs, $lang) + ' ' + t('catalog.subscribers') : ''}</span>
            </span>
            {#if picked.has(channel.username)}
              <span class="tick"><Icon name="check" size={18} /></span>
            {/if}
          </button>
        {/each}
      </div>
    {/if}
  {:else}
    <h2 class="step-title">{t('onboarding.featTitle')}</h2>
    <div class="feats">
      <div class="feat">
        <span class="feat-icon"><Icon name="check" size={20} /></span>
        <span>
          <strong>{t('onboarding.feat1Title')}</strong>
          <small>{t('onboarding.feat1Text')}</small>
        </span>
      </div>
      <div class="feat">
        <span class="feat-icon"><Icon name="folder" size={20} /></span>
        <span>
          <strong>{t('onboarding.feat2Title')}</strong>
          <small>{t('onboarding.feat2Text')}</small>
        </span>
      </div>
      <div class="feat">
        <span class="feat-icon"><Icon name="deck" size={20} /></span>
        <span>
          <strong>{t('onboarding.feat3Title')}</strong>
          <small>{t('onboarding.feat3Text')}</small>
        </span>
      </div>
    </div>
  {/if}

  <svelte:fragment slot="footer">
    <Button variant="text" size="lg" on:click={skip}>{t('onboarding.skipAll')}</Button>
    <span class="spacer"></span>
    {#if step === 1}
      <Button size="lg" on:click={next}>{t('onboarding.next')}</Button>
    {:else if step === 2}
      <Button size="lg" on:click={next}>
        {picked.size ? t('onboarding.pickAdd', { n: picked.size }) : t('onboarding.pickSkip')}
      </Button>
    {:else}
      <Button size="lg" on:click={finish}>{t('onboarding.finish')}</Button>
    {/if}
  </svelte:fragment>
</Modal>

<style>
  .welcome {
    display: flex;
    flex-direction: column;
    align-items: center;
    text-align: center;
    gap: var(--ui-space-base);
    padding: var(--ui-space-roomy) 0;
    color: var(--ui-ink-soft);
  }

  .welcome :global(svg) {
    color: var(--ui-accent-text);
  }

  .welcome h2 {
    margin: 0;
    color: var(--ui-ink);
    font-size: 22px;
  }

  .welcome p {
    margin: 0;
    max-width: 46ch;
  }

  .step-title {
    margin: 0 0 var(--ui-space-snug);
    font-size: 19px;
  }

  .step-sub {
    margin: 0 0 var(--ui-space-base);
    color: var(--ui-ink-soft);
    font-size: 14px;
  }

  .hint {
    color: var(--ui-ink-soft);
    font-size: 13px;
  }

  .skeletons {
    display: flex;
    flex-direction: column;
    gap: var(--ui-space-snug);
  }

  .suggests {
    display: flex;
    flex-direction: column;
    gap: var(--ui-space-snug);
    max-height: 46vh;
    overflow-y: auto;
  }

  .suggest {
    display: flex;
    align-items: center;
    gap: var(--ui-space-base);
    width: 100%;
    min-height: 56px;
    padding: var(--ui-space-snug) var(--ui-space-base);
    border: 1px solid var(--ui-line);
    border-radius: var(--ui-radius);
    background: var(--ui-surface);
    color: var(--ui-ink);
    font: inherit;
    text-align: left;
    cursor: pointer;
  }

  .suggest.is-on {
    border-color: var(--ui-accent);
    background: var(--ui-surface-2);
  }

  .suggest:focus-visible {
    outline: 2px solid var(--ui-focus);
    outline-offset: 2px;
  }

  .mark {
    flex: 0 0 auto;
    display: grid;
    place-items: center;
    width: 40px;
    height: 40px;
    border-radius: 999px;
    overflow: hidden;
    background: var(--ui-surface-2);
    font-weight: 700;
  }

  .mark img {
    width: 100%;
    height: 100%;
    object-fit: cover;
  }

  .copy {
    flex: 1 1 auto;
    min-width: 0;
    display: flex;
    flex-direction: column;
    gap: 2px;
  }

  .name {
    font-weight: 700;
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
  }

  .meta {
    color: var(--ui-ink-soft);
    font-size: 12.5px;
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
  }

  .tick {
    flex: 0 0 auto;
    display: inline-flex;
    color: var(--ui-success-text);
  }

  .feats {
    display: flex;
    flex-direction: column;
    gap: var(--ui-space-base);
  }

  .feat {
    display: flex;
    gap: var(--ui-space-base);
    align-items: flex-start;
  }

  .feat-icon {
    flex: 0 0 auto;
    display: inline-flex;
    align-items: center;
    justify-content: center;
    width: 44px;
    height: 44px;
    border-radius: 999px;
    background: var(--ui-surface-2);
    color: var(--ui-accent-text);
  }

  .feat strong {
    display: block;
    margin-bottom: 2px;
  }

  .feat small {
    color: var(--ui-ink-soft);
    font-size: 13.5px;
    line-height: 1.5;
  }

  .spacer {
    flex: 1 1 auto;
  }
</style>
