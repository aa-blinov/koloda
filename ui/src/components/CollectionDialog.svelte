<script>
  /**
   * The editor of a collection: the name and the channels of it. The channels
   * can only be from the subscriptions — the server checks that too.
   *
   * The same dialog serves the other direction: the collections a channel
   * belongs to. That is the quick "into a collection" from the list of the
   * channels, and it saves at once.
   */
  import { createEventDispatcher } from 'svelte';
  import { get } from 'svelte/store';
  import { Button, Modal, Notice, TextField } from '@monos/ui';

  import Icon from './Icon.svelte';
  import { api } from '../lib/api.js';
  import { subs, titles, collections, refreshCollections } from '../lib/stores.js';

  export let open = false;
  export let collection = null;
  // Канал, чьи коллекции правятся. Пусто — правится сама коллекция.
  export let channel = '';

  const dispatch = createEventDispatcher();

  let name = '';
  let picked = [];
  let busy = false;
  let problem = '';

  // Поля наполняются один раз — при открытии. Пока окно открыто, их нельзя
  // трогать: сброс имени на каждый ввод стирал бы то, что человек напечатал.
  let wasOpen = false;
  // Версия коллекции на момент открытия: сохранение с чужой версией сервер
  // отклонит 409, чтобы правка с другого устройства не стёрлась молча.
  let baseUpdated = 0;
  $: if (open && !wasOpen) {
    wasOpen = true;
    name = collection ? collection.name : '';
    picked = collection ? [...(collection.channels || [])] : [];
    baseUpdated = collection && typeof collection.updated === 'number' ? collection.updated : 0;
    problem = '';
  } else if (!open) {
    wasOpen = false;
  }

  // В списке все подписки: снять галочку с канала, который уже в коллекции,
  // должно быть можно — для этого он должен быть виден.
  $: available = $subs;

  function toggle(channelName, on) {
    picked = on
      ? [...new Set([...picked, channelName])]
      : picked.filter((c) => c !== channelName);
  }

  // Галочка коллекции сохраняется сразу: человек не ждёт кнопки «Сохранить»
  // после каждой галочки. Сохранения идут цепочкой: быстрый второй клик не
  // теряется, а ждёт первое и читает актуальный состав из стора.
  let chain = Promise.resolve();

  function toggleInCollection(coll, checked) {
    const id = coll.id;
    const channelName = channel;
    chain = chain.catch(() => {}).then(async () => {
      busy = true;
      problem = '';
      try {
        const current = get(collections).find((c) => String(c.id) === String(id));
        if (!current) return;
        const channels = checked
          ? [...new Set([...(current.channels || []), channelName])]
          : (current.channels || []).filter((c) => c !== channelName);
        const answer = await api.saveCollection({
          id: current.id, name: current.name, channels, updated: current.updated || 0,
        });
        const saved = answer.collection || answer;
        collections.update((list) => list.map((c) => (c.id === saved.id ? saved : c)));
      } catch (err) {
        if (err && err.status === 409) {
          await refreshCollections();
          problem = 'Коллекцию уже изменили на другом устройстве. Отметь галочки заново.';
        } else {
          problem = err && err.message ? err.message : 'Не удалось сохранить коллекцию.';
        }
      } finally {
        busy = false;
      }
    });
    return chain;
  }

  async function save() {
    if (busy) return;
    busy = true;
    problem = '';
    try {
      const body = { name: name.trim(), channels: picked };
      if (collection && collection.id) {
        body.id = collection.id;
        body.updated = baseUpdated;
      }
      await api.saveCollection(body);
      // Порядок списка задаёт сервер (по названию): перечитываем, чтобы только
      // что отредактированная коллекция не прыгала в конец до следующего открытия.
      await refreshCollections();
      dispatch('close');
    } catch (err) {
      if (err && err.status === 409 && err.data && err.data.collection) {
        // Состав на экране устарел: подхватываем серверную версию и её версию,
        // чтобы следующее сохранение ушло уже от неё, а не затирало чужую правку.
        baseUpdated = err.data.collection.updated || 0;
        picked = [...(err.data.collection.channels || [])];
        name = err.data.collection.name;
        await refreshCollections();
        problem = 'Коллекцию уже изменили на другом устройстве: состав и название обновлены с сервера. Проверь и сохрани снова.';
      } else {
        problem = err && err.message ? err.message : 'Не удалось сохранить коллекцию.';
        // Коллекцию уже удалили в другом месте: список обновляем, и её строка уходит.
        if (err && err.status === 404) refreshCollections();
      }
    } finally {
      busy = false;
    }
  }

  async function remove() {
    if (!collection || !collection.id || busy) return;
    busy = true;
    problem = '';
    try {
      await api.deleteCollection(collection.id);
      collections.update((list) => list.filter((c) => c.id !== collection.id));
      dispatch('deleted', collection.id);
      dispatch('close');
    } catch (err) {
      problem = err && err.message ? err.message : 'Не удалось удалить коллекцию.';
    } finally {
      busy = false;
    }
  }
</script>

<div id="collOvl">
<Modal
  {open}
  title={channel ? 'Коллекции канала' : collection && collection.id ? 'Коллекция' : 'Новая коллекция'}
  description={channel
    ? 'Отметь коллекции, в которых лежит канал. Галочка сохраняется сразу.'
    : 'Каналы берутся из подписок. Название — до 32 символов.'}
  closeLabel="Закрыть"
  on:close={() => dispatch('close')}
>
  {#if channel}
    {#if !$collections.length}
      <p class="hint">Коллекций пока нет. Создай первую в списке каналов.</p>
    {:else}
      <ul class="picks" id="chanCollList">
        {#each $collections as coll (coll.id)}
          <li>
            <label>
              <input
                type="checkbox"
                value={coll.id}
                checked={(coll.channels || []).includes(channel)}
                on:change={(event) => toggleInCollection(coll, event.currentTarget.checked)}
              />
              <span>{coll.name}</span>
            </label>
          </li>
        {/each}
      </ul>
    {/if}
  {:else}
    <TextField variant="boxed" id="collName" label="Название" bind:value={name} placeholder="Новости" />

    <div class="channels" id="collPick">
      {#if !available.length}
        <p class="hint">Подписок нет: сперва подпишись на канал в каталоге.</p>
      {:else}
        <ul>
          {#each available as name (name)}
            <li>
              <label>
                <input
                  type="checkbox"
                  value={name}
                  checked={picked.includes(name)}
                  on:change={(event) => toggle(name, event.currentTarget.checked)}
                />
                <span>{($titles && $titles[name]) || name}</span>
              </label>
            </li>
          {/each}
        </ul>
      {/if}
    </div>

    {#if picked.length}
      <p class="hint">В коллекции: {picked.map((c) => ($titles && $titles[c]) || c).join(', ')}</p>
    {/if}
  {/if}

  {#if problem}
    <div id="collMsg">
      <Notice tone="danger" title="Не получилось">{problem}</Notice>
    </div>
  {/if}

  <svelte:fragment slot="footer">
    {#if collection && collection.id && !channel}
      <span id="collDelete">
        <Button variant="danger" on:click={remove} disabled={busy}>Удалить</Button>
      </span>
    {/if}
    <Button variant="secondary" on:click={() => dispatch('close')}>Отмена</Button>
    {#if !channel}
      <span id="collSave">
        <Button class="cta" on:click={save} loading={busy}>Сохранить</Button>
      </span>
    {/if}
  </svelte:fragment>
</Modal>
</div>

<style>
  .channels {
    margin: var(--ui-space-base) 0;
  }

  .channels ul {
    list-style: none;
    padding: 0;
    margin: 0;
    max-height: 40vh;
    overflow-y: auto;
  }

  .channels li {
    border-bottom: 1px solid var(--ui-line);
  }

  .channels label {
    display: flex;
    align-items: center;
    gap: var(--ui-space-snug);
    min-height: var(--ui-control-touch);
    cursor: pointer;
  }



  .picks {
    list-style: none;
    padding: 0;
    margin: 0;
  }

  .picks li {
    border-bottom: 1px solid var(--ui-line);
  }

  .picks label {
    display: flex;
    align-items: center;
    gap: var(--ui-space-snug);
    min-height: var(--ui-control-touch);
    cursor: pointer;
  }

  .hint {
    color: var(--ui-ink-faint);
    font-size: 12.5px;
    margin: 0;
  }
</style>
