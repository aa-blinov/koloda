/**
 * The wording of the state of the history of a channel. The reader has to
 * understand from one line whether the channel waits in the queue or its
 * history is already here.
 */

const STR = {
  ru: {
    loading: (item, cap) => 'загружаем историю: ' + item.fetched + ' из ' + cap,
    waiting: () => 'ждёт очереди на загрузку',
    paused: () => 't.me не отвечает, вернёмся позже',
    done: () => 'вся история загружена',
    partial: (item) => 'загружено ' + item.fetched + ' постов, остальные — только в Telegram',
    loadingFull: (item, cap) => 'Загружаем историю канала: ' + item.fetched + ' из ' + cap,
    prefix: (detail) => 'История канала: ' + detail,
  },
  en: {
    loading: (item, cap) => 'loading history: ' + item.fetched + ' of ' + cap,
    waiting: () => 'waiting in the download queue',
    paused: () => 't.me is not answering, we will come back later',
    done: () => 'the whole history is loaded',
    partial: (item) => 'loaded ' + item.fetched + ' posts, the rest is only in Telegram',
    loadingFull: (item, cap) => 'Loading channel history: ' + item.fetched + ' of ' + cap,
    prefix: (detail) => 'Channel history: ' + detail,
  },
};

function strings(langCode) {
  return STR[langCode === 'en' ? 'en' : 'ru'];
}

export function historyDetail(item, cap, langCode = 'ru') {
  if (!item) return '';
  const s = strings(langCode);
  // Формулировка про то, что видит человек, а не про то, что делает фон.
  if (item.state === 'loading') return s.loading(item, cap);
  if (item.state === 'waiting') return s.waiting();
  if (item.state === 'paused') return s.paused();
  if (item.state === 'done') return s.done();
  return s.partial(item);
}

export function channelHistoryText(item, cap, pending, langCode = 'ru') {
  if (!item) return '';
  const s = strings(langCode);
  if (item.state === 'loading') return s.loadingFull(item, cap);
  const detail = historyDetail(item, cap, langCode);
  return pending ? s.prefix(detail) : detail;
}

export function historyPercent(item, cap) {
  if (!item) return 0;
  if (item.state === 'done' || item.state === 'capped') return 100;
  if (!cap) return 0;
  return Math.min(100, Math.round((100 * item.fetched) / cap));
}
