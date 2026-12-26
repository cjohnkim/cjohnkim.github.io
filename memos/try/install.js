(() => {
  'use strict';
  const button = document.getElementById('install');
  const help = document.getElementById('installHelp');
  const note = document.getElementById('installNote');
  let offer;

  function instructions(show) {
    help.hidden = !show;
    button.setAttribute('aria-expanded', String(show));
  }
  function installed() {
    offer = null;
    instructions(false);
    button.hidden = note.hidden = true;
  }

  if (navigator.standalone || window.matchMedia?.('(display-mode: standalone)').matches) {
    installed();
  } else {
    button.hidden = false;
    window.addEventListener('beforeinstallprompt', event => {
      event.preventDefault();
      offer = event;
    });
    window.addEventListener('appinstalled', installed);
    button.addEventListener('click', async () => {
      if (!offer) return instructions(help.hidden);
      const event = offer;
      offer = null; // A browser install prompt can only be used once.
      instructions(false);
      try {
        const result = await event.prompt() || await event.userChoice;
        if (result?.outcome === 'accepted') installed();
      } catch {
        instructions(true);
      }
    });
  }
  async function enableOffline() {
    try {
      await navigator.serviceWorker?.register('./sw.js', {scope:'./', updateViaCache:'none'});
    } catch {
      // Playback and notes also work in browsers that block service workers.
    }
  }
  enableOffline();
})();
