(() => {
  'use strict';
  const declared = document.currentScript.dataset.page;
  const page = declared === 'jin' && /^\/jin\/opening\//.test(location.pathname) ? 'opening' : declared;
  if(document.prerendering)document.addEventListener('prerenderingchange',start,{once:true});
  else start();

  // Identify only explicit crawler tokens or WebDriver. Never send the user agent.
  function agentType(){
    const ua=navigator.userAgent||'';
    if(/\b(?:GPTBot|ChatGPT-User|OAI-SearchBot)\b/i.test(ua))return 'ChatGPT';
    if(/\b(?:ClaudeBot|Claude-User|Claude-SearchBot|Claude-Web|anthropic-ai)\b/i.test(ua))return 'Claude';
    if(/\b(?:PerplexityBot|Perplexity-User)\b/i.test(ua))return 'Perplexity';
    if(/\b(?:Googlebot|GoogleOther|Google-InspectionTool|Google-Extended|AdsBot-Google|Google-CloudVertexBot)\b/i.test(ua))return 'Google';
    if(/\b(?:bingbot|BingPreview|adidxbot)\b/i.test(ua))return 'Bing';
    if(/\b(?:Applebot|DuckDuckBot|YandexBot|Baiduspider|Bytespider|CCBot|Amazonbot|AhrefsBot|SemrushBot|PetalBot|facebookexternalhit|meta-externalagent|meta-externalfetcher|Twitterbot|LinkedInBot|Slackbot|Discordbot)\b/i.test(ua))return 'Other bot';
    return navigator.webdriver?'Automation':'browser';
  }

  // Compare calendar days, even across 23- and 25-hour days in New York.
  function easternDay(now){
    const parts=new Intl.DateTimeFormat('en-US',{timeZone:'America/New_York'}).formatToParts(now);
    const {year,month,day}=Object.fromEntries(parts.map(p=>[p.type,p.value]));
    return Date.UTC(year,month-1,day)/86400000;
  }

  function start(){
    if (!['cjohnkim.com','www.cjohnkim.com'].includes(location.hostname)
        || /^\/(?:memos\/try|projects\/[^/]+\/play)(?:\/|$)/.test(location.pathname)
        || navigator.globalPrivacyControl || navigator.doNotTrack === '1'
        || window.top !== window) return;
    const agent=agentType();
    const project=page==='projects'||page.startsWith('projects/');
    const params = new URLSearchParams(location.search);
    const clean = value => /^[a-z0-9][a-z0-9._-]{0,47}$/i.test(value||'') ? value.toLowerCase() : '';
    const tags = ['source','medium','campaign','content','term'].map(name=>clean(params.get('utm_'+name)));
    let host = '';
    try {host = new URL(document.referrer).hostname.replace(/^www\./,'');} catch {}
    const internal = host === 'cjohnkim.com';
    const ai=Number(['chatgpt.com','chat.openai.com','claude.ai','perplexity.ai','gemini.google.com','copilot.microsoft.com'].includes(host));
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
    function send(event,fields) {
      try {
        fetch('https://script.google.com/macros/s/AKfycbwFypTXgO8DyM3opTpQtFMIqomVnnTmncWBzkl24rH7O6KGF1qHBzMp-JzQdvLcqeiM/exec',{method:'POST',mode:'no-cors',credentials:'omit',keepalive:true,
          referrerPolicy:'no-referrer',
          body:JSON.stringify({site:'cjohnkim.com',page,event,tags,...fields})}).catch(()=>{});
      } catch {}
    }
    const diagnostic=tags[0]==='sitecheck', measure=agent==='browser'||diagnostic;
    const historyKey='cjk:last', minute=60000;
    let remember=agent==='browser'&&!diagnostic;
    function view(now){
      // Per browser, across tabs. No IDs, page history or campaign labels in this record.
      let gap=-1,session=0;
      if(remember)try {
        const day=easternDay(now), last=JSON.parse(localStorage.getItem(historyKey));
        const known=Number.isInteger(last?.day)&&last.day<=day&&Number.isFinite(last.time)&&last.time<=now;
        localStorage.setItem(historyKey,JSON.stringify({day,time:now}));
        gap=known?Math.min(31,day-last.day):31;
        session=Number(!known||now-last.time>30*minute);
      } catch {remember=false}
      send('view',{v:5,gap,session,agent,ai});
    }

    let viewed=false, away=false, timer=null, since=null, lastInput=0;
    let active=0, reported=0, flags=0, sentFlags=0;
    function advance(now){
      if(since===null)return;
      active+=Math.max(0,Math.min(now,lastInput+minute)-since);
      since=now;
    }
    function flush(){
      const now=Date.now();
      advance(now);
      if(away || document.visibilityState!=='visible' || document.hasFocus?.()===false || now-lastInput>=minute){
        since=null;
        window.clearInterval?.(timer);
        timer=null;
      }
      const total=Math.floor(active/1000);
      if(total>=10)flags|=1;
      if(total>=30)flags|=2;
      if(total>=60)flags|=4;
      const fresh=flags & ~sentFlags;
      if(reported===total && !fresh)return;
      // Update the inactivity clock, preserving the most recent view day from any tab.
      if(remember)try {
        const last=JSON.parse(localStorage.getItem(historyKey));
        if(last?.time<lastInput)localStorage.setItem(historyKey,JSON.stringify({day:last.day,time:lastInput}));
      }catch{remember=false}
      send('engage',{v:5,seconds:Math.min(total-reported,1800),flags:fresh});
      reported=total;
      sentFlags=flags;
    }
    function resume(now){
      advance(now);
      lastInput=since=now;
      if(timer==null)timer=window.setInterval?.(flush,minute);
    }
    function visible(){
      if(away || document.visibilityState!=='visible'){flush();return}
      const now=Date.now();
      if(!viewed){viewed=true;view(now)}
      if(measure && since===null && document.hasFocus?.()!==false)resume(now);
    }
    function activity(e){
      if(!measure || !viewed || away || !e.isTrusted || document.visibilityState!=='visible' || document.hasFocus?.()===false)return;
      resume(Date.now());
      if(e.type==='click' && e.target.closest('a[href]'))flags|=32;
      if(e.type==='scroll'){
        const root=document.scrollingElement||document.documentElement;
        const range=root.scrollHeight-(window.innerHeight||root.clientHeight);
        if(range>0){
          const fraction=(window.scrollY??root.scrollTop)/range;
          if(fraction>=.5)flags|=8;
          if(fraction>=.9)flags|=16;
        }
      }
    }
    if(measure){
      for(const type of ['keydown','pointerdown','pointermove','touchstart','wheel','scroll'])
        document.addEventListener(type,activity,{passive:true});
      window.addEventListener?.('blur',()=>{flush();since=null});
      window.addEventListener?.('focus',visible);
      window.addEventListener?.('pagehide',()=>{away=true;flush()});
      window.addEventListener?.('pageshow',()=>{away=false;visible()});
    }
    visible();
    document.addEventListener('visibilitychange',visible);
    const sent=new Set();
    function once(name){ if(!sent.has(name)){sent.add(name);send(name)} }
    document.addEventListener('click',e=>{
      if(!e.isTrusted)return;
      activity(e);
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

