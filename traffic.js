(() => {
  'use strict';
  const page = document.currentScript.dataset.page;
  if (!['cjohnkim.com','www.cjohnkim.com'].includes(location.hostname)
      || navigator.globalPrivacyControl || navigator.doNotTrack === '1'
      || window.top !== window || document.prerendering) return;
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
      tags[0]=['google.com','bing.com','duckduckgo.com','linkedin.com','t.co','github.com','reddit.com','facebook.com','instagram.com'].includes(host)?host:'referral';
    }
  }
  if(tags[0]!=='sitecheck')try {sessionStorage.setItem('cjk:campaign',JSON.stringify({tags,time:Date.now()}))} catch {}
  function send(event) {
    try {
      fetch('https://script.google.com/macros/s/AKfycbwFypTXgO8DyM3opTpQtFMIqomVnnTmncWBzkl24rH7O6KGF1qHBzMp-JzQdvLcqeiM/exec',{method:'POST',mode:'no-cors',credentials:'omit',keepalive:true,
        referrerPolicy:'no-referrer',redirect:'manual',
        body:JSON.stringify({site:'cjohnkim.com',page,event,tags})}).catch(()=>{});
    } catch {}
  }
  let viewed=false;
  function visible(){
    if(!viewed && document.visibilityState==='visible'){viewed=true; send('view')}
  }
  visible();
  document.addEventListener('visibilitychange',visible);
  document.addEventListener('click',e=>{
    const action=e.target.closest('a[data-count]')?.dataset.count;
    if(e.isTrusted && action)send(action);
  },true);
  if(page==='jin'){
    const sent=new Set(), num=document.getElementById('vnum');
    function once(name){ if(!sent.has(name)){sent.add(name);send(name)} }
    if(num)new MutationObserver(()=>{
      const [frame,total]=num.textContent.split('/').map(Number);
      if(frame>1)once('advance');
      if(frame>=total/2)once('half');
      if(frame===total)once('last');
    }).observe(num,{childList:true,subtree:true,characterData:true});
    const player=document.getElementById('projector');
    if(player)new MutationObserver(()=>{
      if(player.classList.contains('running'))once('play')
    }).observe(player,{attributes:true,attributeFilter:['class']});
  }
  document.querySelector('audio')?.addEventListener('playing',()=>send('sample'),{once:true});
})();

