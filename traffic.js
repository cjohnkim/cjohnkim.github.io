(() => {
  'use strict';
  const declared = document.currentScript.dataset.page;
  const page = declared === 'jin' && /^\/jin\/opening\//.test(location.pathname) ? 'opening' : declared;
  if(document.prerendering)document.addEventListener('prerenderingchange',start,{once:true});
  else start();

  function start(){
    if (!['cjohnkim.com','www.cjohnkim.com'].includes(location.hostname)
        || navigator.globalPrivacyControl || navigator.doNotTrack === '1'
        || window.top !== window) return;
    const project=page==='projects'||page.startsWith('projects/');
    const params = new URLSearchParams(location.search);
    const clean = value => /^[a-z0-9][a-z0-9._-]{0,47}$/i.test(value||'') ? value.toLowerCase() : '';
    const tags = ['source','medium','campaign','content','term'].map(name=>clean(params.get('utm_'+name)));
    let host = '';
    try {host = new URL(document.referrer).hostname.replace(/^www\./,'');} catch {}
    const internal = host === 'cjohnkim.com';
    if(tags.every(t=>!t)) {
      try {
        const previous = JSON.parse(sessionStorage.getItem('cjk:campaign'));
        if(previous && Date.now()-previous.time < 1800000 && (internal || !host)
          && Array.isArray(previous.tags) && previous.tags.length===5) {
          tags.splice(0,5,...previous.tags.map(clean));
        }
      } catch {}
      if(!tags[0] && host && !internal){
        tags[0]=['google.com','bing.com','duckduckgo.com','linkedin.com','t.co','github.com','reddit.com','facebook.com','instagram.com','chatgpt.com','claude.ai','perplexity.ai','gemini.google.com','copilot.microsoft.com'].includes(host)?host:'referral';
      }
    }
    if(tags[0]!=='sitecheck')try {sessionStorage.setItem('cjk:campaign',JSON.stringify({tags,time:Date.now()}))} catch {}
    if (tags[0] === 'sitecheck' && location.origin) {
      for (const link of document.querySelectorAll('a[href]')) {
        const url = new URL(link.href);
        if (url.origin === location.origin && /^\/(?:(?:jin(?:\/opening)?|memos|projects(?:\/[a-z-]+){0,2})\/)?$/.test(url.pathname)) {
          url.searchParams.set('utm_source', 'sitecheck');
          link.href = url.href;
        }
      }
    }
    function send(event) {
      try {
        fetch('https://script.google.com/macros/s/AKfycbwFypTXgO8DyM3opTpQtFMIqomVnnTmncWBzkl24rH7O6KGF1qHBzMp-JzQdvLcqeiM/exec',{method:'POST',mode:'no-cors',credentials:'omit',keepalive:true,
          referrerPolicy:'no-referrer',
          body:JSON.stringify({site:'cjohnkim.com',page,event,tags})}).catch(()=>{});
      } catch {}
    }
    let viewed=false;
    function visible(){
      if(!viewed && document.visibilityState==='visible'){viewed=true; send('view')}
    }
    visible();
    document.addEventListener('visibilitychange',visible);
    const sent=new Set();
    function once(name){ if(!sent.has(name)){sent.add(name);send(name)} }
    document.addEventListener('click',e=>{
      if(!e.isTrusted)return;
      const control=e.target.closest('a[data-count],button[data-count],summary');
      if(!control)return;
      const details=control.tagName==='SUMMARY' && control.closest('details');
      if(details && details.open)return;
      const action=control.dataset.count || details?.dataset?.count;
      if(project && action==='example')once(action);
      else if(action)send(action);
    },true);
    if(project)document.addEventListener('playing',e=>{
      if(e.isTrusted && e.target.tagName==='AUDIO')once('example');
    },true);
    if(page==='jin' || page==='opening'){
      const num=document.getElementById('vnum');
      if(num)new MutationObserver(()=>{
        const [frame,total]=num.textContent.split('/').map(Number);
        if(frame>1)once('advance');
        if(frame>=total/2)once('half');
        if(frame===total)once('last');
      }).observe(num,{childList:true,subtree:true,characterData:true});
      const player=document.getElementById('projector');
      if(player)new MutationObserver(()=>{
        if(player.classList.contains('rolling') || player.classList.contains('running'))once('play')
      }).observe(player,{attributes:true,attributeFilter:['class']});
    } else if(page==='home' || page==='memos') {
      document.querySelector('audio')?.addEventListener('playing',()=>send('sample'),{once:true});
    }
  }
})();

