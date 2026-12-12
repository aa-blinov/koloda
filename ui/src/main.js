import App from './App.svelte';
// Сначала стили кита: токены, палитры и база. Стили приложения идут после
// них и опираются на те же токены.
import '@monos/ui/styles.css';
import './app.css';

// Профиль устройства кита: высоты полос и касания берутся от него. Касание —
// телефон или планшет, и тогда различаем iOS и Android по устройству.
const coarsePointer = window.matchMedia('(pointer: coarse)');
const ios = /iPhone|iPad|iPod/.test(navigator.userAgent);
function applyProfile() {
  document.documentElement.dataset.profile = coarsePointer.matches ? (ios ? 'iphone' : 'android') : 'desktop';
}
applyProfile();
if (coarsePointer.addEventListener) coarsePointer.addEventListener('change', applyProfile);

const app = new App({ target: document.getElementById('app') });

export default app;
