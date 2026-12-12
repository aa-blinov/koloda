<script>
  /**
   * The entry to the profile: the sign in, the registration, the confirmation of
   * the address by a letter and the recovery of the password. One mode is one
   * screen: a form, or a short message with one action. The links from the
   * letters open /verify?token=… and /reset?token=… straight into their mode.
   */
  import { createEventDispatcher, onDestroy, onMount } from 'svelte';
  import { Button, Card, Notice, PasswordField, SegmentedControl, TextField } from '@monos/ui';

  import Icon from './Icon.svelte';
  import { api } from '../lib/api.js';
  import { t } from '../lib/i18n.js';

  export let bootError = '';
  // Вошедший открыл ссылку из письма: после подтверждения или сброса выходим в ленту,
  // а не в форму входа, которая для него бессмысленна.
  export let signedIn = false;

  const dispatch = createEventDispatcher();

  // Как на сервере: письмо повторно не уходит чаще раза в минуту.
  const RESEND_SECONDS = 60;
  // Сервер отвечает одинаково, уйдёт письмо или нет (лимит, неизвестный адрес), поэтому текст не утверждает отправку.

  const formModes = ['login', 'register', 'forgot', 'reset'];
  const resendModes = ['check', 'verify-failed', 'forgot-sent'];

  function titleFor(value) {
    if (value === 'login' || value === 'register') return t('auth.titleFeed');
    if (value === 'forgot') return t('auth.title.forgot');
    if (value === 'reset') return t('auth.title.reset');
    if (value === 'check' || value === 'forgot-sent') return t('auth.title.check');
    if (value === 'verify') return t('auth.title.verify');
    if (value === 'verified') return t('auth.title.verified');
    if (value === 'verify-failed' || value === 'reset-failed') return t('auth.title.verifyFailed');
    if (value === 'reset-done') return t('auth.title.resetDone');
    return t('auth.titleFeed');
  }

  function labelFor(value) {
    if (value === 'register') return t('auth.label.register');
    if (value === 'forgot') return t('auth.label.forgot');
    if (value === 'reset') return t('auth.label.reset');
    if (value === 'reset-failed') return t('auth.label.resetFailed');
    return t('auth.label.login');
  }

  let mode = 'login';
  let email = '';
  let sentTo = ''; // куда ушло письмо в этой вкладке; пусто, если адрес неизвестен
  let username = '';
  let password = '';
  let confirm = '';
  let token = '';
  let status = null; // { tone, title, text }
  let busy = false;
  let cooldown = 0;
  let timer = null;

  $: formMode = formModes.includes(mode);
  $: resendMode = resendModes.includes(mode);
  $: blocked = resendMode && cooldown > 0;
  $: resendLabel = cooldown > 0 ? t('auth.resendIn', { n: cooldown }) : t('auth.resend');
  $: label = resendMode ? resendLabel : labelFor(mode);

  const isEmail = (value) => /^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(value.trim());
  const cleanAddress = () => history.replaceState(history.state, '', '/');

  function fail(text) {
    status = { tone: 'danger', title: t('common.somethingWrong'), text };
  }

  function show(next) {
    mode = next;
    status = null;
    // Токен в адресе нужен только его экрану; со всех остальных адрес возвращается к корню.
    if (next !== 'reset' && location.search) cleanAddress();
  }

  function passwordProblem() {
    const length = [...password].length;
    if (length < 8 || length > 128) return t('auth.passwordLength');
    if (password !== confirm) return t('auth.passwordMismatch');
    return '';
  }

  function startCooldown() {
    clearInterval(timer);
    cooldown = RESEND_SECONDS;
    timer = setInterval(() => {
      cooldown -= 1;
      if (cooldown <= 0) clearInterval(timer);
    }, 1000);
  }

  onDestroy(() => clearInterval(timer));

  onMount(() => {
    token = new URLSearchParams(location.search).get('token') || '';
    if (location.pathname === '/verify') {
      cleanAddress();
      if (token) confirmEmail();
      else mode = 'verify-failed';
    } else if (location.pathname === '/reset') {
      cleanAddress();
      mode = token ? 'reset' : 'reset-failed';
    }
  });

  async function confirmEmail() {
    mode = 'verify';
    busy = true;
    try {
      await api.verifyEmail(token);
      token = '';
      show('verified');
    } catch (err) {
      show('verify-failed');
      // Истёкшая или уже использованная ссылка объясняется текстом экрана, остальное показываем ошибкой.
      if (err.status !== 400) fail(err.message);
    } finally {
      busy = false;
    }
  }

  async function submit() {
    if (busy) return;
    if (mode === 'verified' || mode === 'reset-done') return signedIn ? dispatch('done') : show('login');
    if (mode === 'reset-failed') return show('forgot');
    if (resendMode) return resend();
    status = null;
    if (mode === 'register' || mode === 'reset') {
      const problem = passwordProblem();
      if (problem) return fail(problem);
    }
    if ((mode === 'register' || mode === 'forgot') && !isEmail(email)) {
      return fail(t('auth.emailInvalid'));
    }
    busy = true;
    try {
      if (mode === 'login') {
        await api.login(username.trim(), password);
        await afterLogin();
      } else if (mode === 'register') {
        const answer = await api.register(username.trim(), password, email.trim());
        if (answer && answer.verification_required) {
          sentTo = email.trim();
          show('check');
          startCooldown();
        } else {
          await afterLogin();
        }
      } else if (mode === 'forgot') {
        await api.forgot(email.trim());
        sentTo = email.trim();
        show('forgot-sent');
        startCooldown();
      } else if (mode === 'reset') {
        await api.resetPassword(token, password);
        token = '';
        show('reset-done');
      }
    } catch (err) {
      if (mode === 'login' && err.status === 403) {
        // Пароль верный, а почта ещё не подтверждена: сервер так и говорит.
        sentTo = '';
        show('check');
        status = { tone: 'warning', title: t('auth.emailUnconfirmedTitle'), text: err.message };
      } else if (mode === 'reset' && err.status === 400) {
        show('reset-failed');
      } else {
        fail(err.message || t('auth.loginFail'));
      }
    } finally {
      busy = false;
    }
  }

  async function resend() {
    if (busy || cooldown > 0) return;
    const address = (sentTo || email).trim();
    if (!isEmail(address)) return fail(t('auth.enterEmailForProfile'));
    busy = true;
    status = null;
    try {
      if (mode === 'forgot-sent') await api.forgot(address);
      else await api.resendVerification(address);
      status = { tone: 'info', title: t('auth.title.check'), text: t('auth.neutral') };
      startCooldown();
    } catch (err) {
      fail(err.message);
    } finally {
      busy = false;
    }
  }

  async function afterLogin() {
    // Профиль читает оболочка: она же ставит сессию и грузит состояние.
    // Если сделать это здесь, а потом ещё раз там, лента mounts дважды и
    // запрос уходит дважды.
    await api.me();
    dispatch('done');
  }
</script>

<main class="auth-screen" id="authScreen">
  <div class="auth-card">
    <Card>
    <div class="auth-brand">
      <Icon name="deck" size={40} />
      <span>Колода</span>
    </div>
    <h1>{titleFor(mode)}</h1>

    {#if mode === 'login' || mode === 'register'}
      <p class="auth-lead">{t('auth.lead')}</p>

      <!-- Переключатель, а не две кнопки: так видно, где ты сейчас. -->
      <div class="auth-modes">
        <span id="authRegisterMode">
          <SegmentedControl
            options={[
              { value: 'login', label: t('auth.modeLogin') },
              { value: 'register', label: t('auth.modeRegister') },
            ]}
            value={mode}
            label={t('auth.actionLabel')}
            on:change={(event) => show(event.detail.value)}
          />
        </span>
      </div>
    {/if}

    <form novalidate on:submit|preventDefault={submit}>
      {#if mode === 'register' || mode === 'forgot'}
        <TextField variant="boxed"
          id="authEmail"
          type="email"
          label={t('auth.email')}
          bind:value={email}
          placeholder={t('auth.emailPh')}
          autocomplete="email"
          size="lg"
        />
      {/if}

      {#if mode === 'login' || mode === 'register'}
        <TextField variant="boxed"
          id="authUsername"
          label={t('auth.username')}
          bind:value={username}
          autocomplete="username"
          placeholder={t('auth.usernamePh')}
          size="lg"
        />
      {/if}

      {#if mode === 'login' || mode === 'register' || mode === 'reset'}
        <PasswordField variant="boxed"
          id="authPassword"
          label={mode === 'reset' ? t('auth.newPassword') : t('auth.password')}
          bind:value={password}
          autocomplete={mode === 'login' ? 'current-password' : 'new-password'}
          placeholder={mode === 'login' ? t('auth.passwordPhLogin') : t('auth.passwordPhNew')}
          showLabel={t('auth.showPassword')}
          size="lg"
        />
      {/if}

      {#if mode === 'register' || mode === 'reset'}
        <PasswordField variant="boxed"
          id="authConfirm"
          label={t('auth.confirm')}
          bind:value={confirm}
          autocomplete="new-password"
          placeholder={t('auth.confirmPh')}
          showLabel={t('auth.showPassword')}
          size="lg"
        />
      {/if}

      {#if formMode}
        <p class="auth-help">{t('auth.help.' + mode)}</p>
      {:else if mode === 'check' && sentTo}
        <p class="auth-text">{t('auth.checkSent', { email: sentTo, neutral: t('auth.neutral') })}</p>
      {:else if mode === 'check'}
        <p class="auth-text">{t('auth.checkNoSent', { neutral: t('auth.neutral') })}</p>
        <TextField variant="boxed"
          id="authEmail"
          type="email"
          label={t('auth.email')}
          bind:value={email}
          placeholder={t('auth.emailPh')}
          hint={t('auth.emailHint')}
          autocomplete="email"
          size="lg"
        />
      {:else if mode === 'verify'}
        <p class="auth-text">{t('auth.verifying')}</p>
      {:else if mode === 'verified'}
        <p class="auth-text">{t('auth.verifiedText')}</p>
      {:else if mode === 'verify-failed'}
        <p class="auth-text">{t('auth.verifyFailedText', { neutral: t('auth.neutral') })}</p>
        <TextField variant="boxed"
          id="authEmail"
          type="email"
          label={t('auth.email')}
          bind:value={email}
          placeholder={t('auth.emailPh')}
          hint={t('auth.emailHint')}
          autocomplete="email"
          size="lg"
        />
      {:else if mode === 'forgot-sent'}
        <p class="auth-text">{t('auth.forgotSent', { neutral: t('auth.neutral') })}</p>
      {:else if mode === 'reset-done'}
        <p class="auth-text">{t('auth.resetDoneText')}</p>
      {:else if mode === 'reset-failed'}
        <p class="auth-text">{t('auth.resetFailedText')}</p>
      {/if}

      <div id="authMessage" role="status">
        {#if status}
          <Notice tone={status.tone} title={status.title}>{status.text}</Notice>
        {/if}
      </div>
      {#if bootError}
        <Notice tone="warning" title={t('common.somethingWrong')}>{bootError}</Notice>
      {/if}

      {#if label}
        <span id="authSubmit" class="submit">
          <Button class="cta" type="submit" full loading={busy} disabled={blocked} size="lg">{label}</Button>
        </span>
      {/if}

      <div class="auth-links">
        {#if mode === 'login'}
          <Button variant="text" size="sm" on:click={() => show('forgot')}>{t('auth.forgotLink')}</Button>
        {:else if mode !== 'verify' && mode !== 'verified' && mode !== 'reset-done'}
          <Button variant="text" size="sm" on:click={() => show('login')}>{t('auth.backToLogin')}</Button>
        {/if}
      </div>
    </form>

    {#if mode === 'login' || mode === 'register'}
      <p class="auth-footnote">{t('auth.footnote')}</p>
    {/if}
    </Card>
  </div>
</main>

<style>
  .auth-screen {
    display: grid;
    place-items: center;
    min-height: 100vh;
    padding: var(--ui-space-roomy) var(--ui-space-comfortable);
  }

  .auth-card {
    width: 100%;
    max-width: 420px;
  }

  .auth-brand {
    display: flex;
    flex-direction: row-reverse;
    justify-content: space-between;
    align-items: center;
    gap: var(--ui-space-snug);
    color: var(--ui-ink-soft);
    font-size: 13px;
    margin-bottom: var(--ui-space-comfortable);
  }

  h1 {
    font-size: 24px;
    line-height: 1.25;
    font-weight: 700;
    letter-spacing: -0.025em;
    margin: 0 0 var(--ui-space-snug);
  }

  .auth-lead {
    color: var(--ui-ink-soft);
    font-size: 14px;
    margin: 0 0 var(--ui-space-roomy);
    max-width: 42ch;
  }

  .auth-modes {
    display: flex;
    justify-content: center;
    gap: var(--ui-space-base);
    margin-bottom: var(--ui-space-comfortable);
  }

  /* Кит не переносит подписи в кнопках переключателя, а «Уже есть профиль» и
     «Создать профиль» в одну строку занимают 314 px: экран входа переливался
     на 44 px при ширине 320. Перенос срабатывает только когда строка не влезает. */
  .auth-modes :global(button) {
    white-space: normal;
  }

  /* Переключатель входа — пилюля: контейнер второй поверхности, выбранный
     сегмент залит ink с текстом фона (та же пара, что у основного действия
     кита). Равные половины даёт full у контрола. */
  .auth-modes :global([role='group']) {
    width: 100%;
    min-height: 44px;
    padding: var(--ui-space-hair);
    border: 1px solid var(--ui-line);
    border-radius: 999px;
    background: var(--ui-surface-2);
  }

  .auth-modes :global(button) {
    border-radius: 999px;
    color: var(--ui-ink-soft);
    font-size: 11px;
    letter-spacing: 0.05em;
  }

  .auth-modes :global(button:not([aria-pressed='true']):hover) {
    color: var(--ui-ink);
  }

  .auth-modes :global(button[aria-pressed='true']) {
    color: var(--ui-bg);
  }

  .auth-modes :global(button[aria-pressed='true'] > span[aria-hidden='true']) {
    background: var(--ui-ink);
    box-shadow: none;
    border-radius: 999px;
  }

  .auth-modes :global(button:focus-visible) {
    outline: 2px solid var(--ui-focus);
    outline-offset: 2px;
  }

  form {
    display: flex;
    flex-direction: column;
    gap: var(--ui-space-base);
  }

  .auth-help {
    color: var(--ui-ink-faint);
    font-size: 12.5px;
  }

  /* Плейсхолдер кита бледный до нечитаемости: поднимаем до ink-soft. */
  .auth-screen :global(input::placeholder) {
    color: var(--ui-ink-soft);
    opacity: 1;
  }

  .auth-text {
    color: var(--ui-ink-soft);
    font-size: 14px;
    line-height: 1.5;
    margin: 0;
  }

  .auth-links {
    display: flex;
    gap: var(--ui-space-base);
    flex-wrap: wrap;
  }

  .auth-footnote {
    margin-top: var(--ui-space-roomy);
    padding-top: var(--ui-space-comfortable);
    border-top: 1px solid var(--ui-line);
    color: var(--ui-ink-faint);
    font-size: 12px;
  }
</style>
