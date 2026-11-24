const player = document.querySelector('video')!;
const params = new URLSearchParams(location.search);
const source = params.get('video');
const volume = Number(params.get('volume') ?? 100);
const showError = () => { document.getElementById('error')!.hidden = false; };

player.addEventListener('error', showError);
player.volume = Number.isFinite(volume) ? Math.max(0, Math.min(1, volume / 100)) : 1;
if (source?.startsWith('file:///') && source.endsWith('.mp4')) player.src = source;
else showError();
