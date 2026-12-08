'use strict';
const $=id=>document.getElementById(id);
const nativeReader=window.webkit?.messageHandlers?.reader;
const webPlayer=nativeReader?null:new Audio();
let webAudioId='';
async function api(action,data={}){
  if(nativeReader)return nativeReader.postMessage({action,...data});
  if(action==='pause'){webPlayer.pause();return;}
  if(action==='play'){
    if(webAudioId!==data.id){webAudioId=data.id;webPlayer.src='/audio?id='+encodeURIComponent(data.id);}
    webPlayer.currentTime=data.start||0;
    await webPlayer.play();
    return;
  }
  const response=await fetch('/api',{method:'POST',headers:{'Content-Type':'application/json','X-Memos-Reader':'1'},
    body:JSON.stringify({action,...data})});
  const result=await response.json();
  if(!response.ok)throw Error(result.error||'The reader could not load this request.');
  return result;
}
for(const event of ['timeupdate','playing','pause','ended']){
  webPlayer?.addEventListener(event,()=>window.playerUpdate({id:webAudioId,time:webPlayer.currentTime,playing:!webPlayer.paused}));
}
const el=(tag,text='',cls='')=>{const n=document.createElement(tag);n.textContent=text;if(cls)n.className=cls;return n;};
const time=n=>Math.floor(n/60)+':'+String(Math.floor(n%60)).padStart(2,'0');
const seconds=s=>String(s).split(':').reduce((a,b)=>a*60+Number(b),0);
const date=s=>new Date(s);
const fmt=(s,opt)=>date(s).toLocaleDateString('en-US',opt);
let library=[],doc=null,version=0,busy=false,activeResult=null,turns=[],selected='',currentParams={},transcriptOn=false;
let playing=false,position=0,audioId='',refreshing=false;
function msg(s){$('status').textContent=s;}
function setBusy(v){busy=v;$('cut').disabled=v;$('send').disabled=v;$('apply').disabled=v;$('save').disabled=v||!doc;}
function fail(e){msg(e.message||String(e));}
function button(text,fn,cls){const b=el('button',text,cls);b.type='button';b.onclick=()=>Promise.resolve(fn()).catch(fail);return b;}
function setSelection(v){selected=v.slice(0,2000);$('seltext').textContent='Selected · '+selected;$('selbar').hidden=!selected;}
function list(){
  const query=$('search').value.trim().toLowerCase(),area=$('collection').value,period=$('period').value;
  const now=new Date(), weekStart=new Date(now.getFullYear(),now.getMonth(),now.getDate()-(now.getDay()+6)%7);
  const cutoff=period==='week'?weekStart.getTime():period==='month'?new Date(now.getFullYear(),now.getMonth(),1).getTime():Date.now()-Number(period)*86400000;
  const filtered=library.filter(m=>(!area||m.areas.includes(area))&&(!period||date(m.date).getTime()>=cutoff)&&
    query.split(/\s+/).every(w=>[m.title,m.name,m.summary,...m.areas,...m.topics].join(' ').toLowerCase().includes(w)));
  $('count').textContent=filtered.length;$('list').replaceChildren();let month='';
  for(const m of filtered){const group=fmt(m.date,{month:'long',year:'numeric'});
    if(group!==month){$('list').append(el('div',group,'month'));month=group;}
    const b=button('',()=>openMemo(m.id),'memo'+(doc?.id===m.id?' on':''));
    b.setAttribute('aria-label',m.title);b.setAttribute('aria-current',String(doc?.id===m.id));
    b.append(el('span',fmt(m.date,{month:'short',day:'numeric'})+' · '+date(m.date).toLocaleTimeString('en-US',{hour:'numeric',minute:'2-digit'})+(m.topics.length?' · '+m.topics[0]:''),'date'),el('span',m.title,'ttl'),
      el('span',m.summary||m.topics.join(' · '),'take'));if(m.topics.length)b.title=m.topics.join(' · ');$('list').append(b);
  }
  if(!filtered.length)$('list').append(el('div','No recordings match these filters.','empty'));
}
async function syncLibrary(){const l=await api('library');library=l;list();}
function resetFilters(){for(const [k,v] of Object.entries({cut:'Original',scope:'memo',area:'',window:'all',focus:'',from:'0:00',to:'5:00'}))$(k).value=v;$('ranges').hidden=true;}
function memoUrl(id,origin){
  const url=new URL(location.href);
  for(const name of ['topic','inquiry','memo'])url.searchParams.delete(name);
  for(const topic of origin?.groups||[])url.searchParams.append('topic',topic);
  if(origin?.inquiry)url.searchParams.set('inquiry',origin.inquiry);
  if(id)url.searchParams.set('memo',id);
  return url;
}
async function openMemo(id,origin=null,select=true){
  const serial=++version;setBusy(false);msg('');
  const d=await api('open',{id,select,groups:origin?.groups||[],inquiry:origin?.inquiry||null});
  if(serial!==version)return;
  await api('pause');if(serial!==version)return;doc=d;turns=[];activeResult=null;currentParams={};transcriptOn=false;
  audioId=id;playing=false;position=0;$('elapsed').title=d.title;$('play').textContent='▶';$('scrub').max=d.duration;$('scrub').value=0;$('duration').textContent=time(d.duration);$('elapsed').textContent='0:00';$('ask').value='';
  setSelection('');resetFilters();$('filters').hidden=true;$('settings').setAttribute('aria-expanded','false');
  $('headline').textContent=d.title;$('dateline').textContent=(d.name&&d.name!==d.title?d.name+'   ·   ':'')+fmt(d.date,{weekday:'long',month:'long',day:'numeric',year:'numeric'})+'   ·   '+date(d.date).toLocaleTimeString('en-US',{hour:'numeric',minute:'2-digit'});
  $('tags').replaceChildren(...[...d.areas,...d.topics.filter(t=>!d.areas.some(a=>a.toLowerCase()===t.toLowerCase()))].slice(0,5).map(tag=>button(tag,()=>{$('search').value=tag;list();},'tag')));
  $('topicBack').hidden=!origin;$('readerCrumb').hidden=!!origin;
  if(origin){
    const names=origin.groups.map(g=>g.slice(g.indexOf('/')+1));
    $('topicBack').textContent='‹ '+(names.join(' + ')||(origin.inquiry?'Saved inquiry':'Topic lab'));
    $('topicBack').onclick=()=>openLab(origin);
  }
  if(select&&!nativeReader)history.replaceState(null,'',memoUrl(id,origin));
  list();render();$('scroll').scrollTop=0;await loadSaved(id);
  if(serial===version)setBusy(false);
  return serial===version;
}
async function loadSaved(id){const cuts=await api('saved',{id});if(doc?.id!==id)return;
  $('saved').replaceChildren(new Option('Saved cuts'+(cuts.length?' ('+cuts.length+')':''),''),...cuts.map(c=>new Option(c.name,c.id)));
}
function options(){
  const p={cut:$('cut').value,focus:$('focus').value.trim(),scope:$('scope').value,area:$('area').value,window:$('window').value};
  if(p.window==='custom'){p.from=seconds($('from').value);p.to=seconds($('to').value);
    if(!Number.isFinite(p.from)||!Number.isFinite(p.to)||p.from<0||p.to<=p.from)throw Error('Enter a valid start and end time.');}
  return p;
}
function applyOptions(p){for(const k of ['cut','focus','scope','area','window'])if(p[k]!=null)$(k).value=p[k];
  if(p.from!=null)$('from').value=time(p.from);if(p.to!=null)$('to').value=time(p.to);$('ranges').hidden=$('window').value!=='custom';}
function renderActive(){
  const p=currentParams;const values=[p.focus&&'Focus · '+p.focus,{related:'Related memos',month:'Related this month'}[p.scope],
    p.area&&p.area+' passages',{last5:'Last 5 minutes',first5:'First 5 minutes',custom:p.from!=null?time(p.from)+'–'+time(p.to):''}[p.window]];
  $('active').replaceChildren(...values.filter(Boolean).map(t=>el('span',t,'statechip')));
}
async function play(id,t){
  const m=library.find(e=>e.id===id);if(!m)return;audioId=id;$('elapsed').title=m.title;msg(id===doc.id?'':'Playing '+m.title);$('scrub').max=m.duration;$('duration').textContent=time(m.duration);
  $('play').title='Play or pause '+m.title;position=t;await api('play',{id,start:t});
}
window.playerUpdate=s=>{if(s.id!==audioId)return;playing=s.playing;position=s.time;$('scrub').value=position;$('elapsed').textContent=time(position);
  $('play').textContent=playing?'Ⅱ':'▶';$('play').setAttribute('aria-label',playing?'Pause recording':'Play recording');};
function citation(r){const foreign=r.id!==doc.id;const b=button((foreign?r.title+' · ':'')+time(r.start),async()=>{
  await play(r.id,r.start);const box=$('evidence');if(box){box.hidden=false;box.replaceChildren(el('strong',r.title+' · '+time(r.start)+'   '),document.createTextNode(r.text));}
},'source');b.title=r.text;return b;}
function localRef(t){const s=doc.segments.find(s=>s.start<=t&&s.end>=t)||doc.segments.find(s=>s.start>=t);return {id:doc.id,title:doc.title,start:t,text:s?.text.trim()||''};}
function inline(n,s){
  const re=/\[([^\]]+)\]\(([^)]+)\)|\b(\d{1,3}:\d{2})\b|\*\*([^*]+)\*\*|`([^`]+)`/g;
  let end=0;for(const m of s.matchAll(re)){n.append(document.createTextNode(s.slice(end,m.index)));
    if(m[1]){const href=decodeURIComponent(m[2]);const other=library.find(v=>href.split('/').pop()===v.id+'.md');
      if(/^\d+:\d+$/.test(m[1]))n.append(citation(localRef(seconds(m[1]))));else if(other)n.append(button(m[1],()=>openMemo(other.id),'source'));else n.append(document.createTextNode(m[1]));
    }else if(m[3])n.append(citation(localRef(seconds(m[3]))));else n.append(el(m[4]?'strong':'code',m[4]||m[5]));
    end=m.index+m[0].length;
  }n.append(document.createTextNode(s.slice(end)));
}
function original(){
  const box=el('section','','reading');
  // Earlier batches have long edited transcripts and a separately curated short summary.
  if(!doc.name || !doc.report){box.append(el('p',doc.summary||'Open the transcript to read this recording.'));
    if(doc.segments.length&&doc.summary){const set=new Set(doc.summary.toLowerCase().match(/\b[a-z]{5,}\b/g)||[]);
      const best=doc.segments.map(s=>({s,score:[...new Set(s.text.toLowerCase().split(/\W+/))].filter(w=>set.has(w)).length})).sort((a,b)=>b.score-a.score)[0];
      if(best?.score)box.append(citation(localRef(best.s.start)));}
    return box;}
  for(let p of doc.report.trim().split(/\n\s*\n/)){
    if(p.startsWith('# ')||p.startsWith('**'+doc.name+'**')||/^\d{4}-\d\d-\d\d \d\d:/.test(p)||/\]\(\.\.\/raw\//.test(p))continue;
    let tag='p';if(p.startsWith('> ')){tag='blockquote';p=p.slice(2);}else if(p.startsWith('## ')){tag='h3';p=p.slice(3);}
    const node=el(tag);inline(node,p);box.append(node);
  }return box;
}
function blocks(result){
  const box=el('section','','reading');if(!result.blocks.length){box.append(el('p','No passages match this view. Try a wider time range, another focus, or all passages.','subtle'));return box;}
  for(const b of result.blocks){const p=el('p',b.text+' ');for(const i of b.refs){const r=result.refs[i];if(r)p.append(citation(r));}box.append(p);}
  if(result.mode.includes('unavailable'))box.prepend(el('p',result.mode,'subtle'));return box;
}
function render(){
  renderActive();const c=$('content');c.replaceChildren();$('transcript').textContent=transcriptOn?'Back to report':'Transcript';
  if(transcriptOn){for(const s of doc.segments){const row=el('div','','sourcerow');row.append(citation(localRef(s.start)),el('span',s.text.trim()));c.append(row);}
    if(!doc.segments.length)c.append(el('p','No transcribed speech.','subtle'));
  }else{
    c.append(activeResult?blocks(activeResult):original());
    for(const t of turns){const section=el('section','','answer');section.append(el('h3',t.q),blocks(t.result));c.append(section);}
  }
  const evidence=el('p','','subtle');evidence.id='evidence';evidence.hidden=true;c.append(evidence);
}
function parseInstruction(text,p){
  let view=false;const match=text.match(/(?:show|make|give|as|use|switch|cut|into|write|create)\b.*?\b(product brief|decisions(?: and open questions)?|creative excerpts|verbatim|brief)\b/i);
  if(match){p.cut=({'product brief':'Product brief','creative excerpts':'Creative excerpts',verbatim:'Verbatim',brief:'Brief'})[match[1].toLowerCase()]||'Decisions & questions';view=true;}
  const f=text.match(/focus(?:ed|ing)?\s+(?:only\s+)?on\s+(.+?)(?:[.!?;]|,\s*(?:use|from|only)|$)/i);if(f){p.focus=f[1];view=true;}
  if(/last (?:five|5) min/i.test(text)){p.window='last5';view=true;}if(/first (?:five|5) min/i.test(text)){p.window='first5';view=true;}
  if(/entire recording|whole memo/i.test(text)){p.window='all';view=true;}
  if(/where else|where did (?:that|this|the) idea come from|across (?:my |the )?(?:archive|memos)|related memos/i.test(text)){
    p.scope=/this month/i.test(text)?'month':'related';if(p.window!=='all'&&!/minutes/i.test(text))p.window='all';
  }else if(/this memo only|only this memo/i.test(text))p.scope='memo';
  const a=text.match(/\b(work|plays|pieces)[- ]tagged/i);if(a){p.area=a[1][0].toUpperCase()+a[1].slice(1).toLowerCase();view=true;}
  return view;
}
async function requestView(q='',forced=false){
  if(!doc||busy)return;
  const p=options();
  if (/^(?:show|list|browse|find)\s+(?:me\s+)?(?:all\s+|my\s+|recent\s+|the\s+|just\s+|work\s+|plays?\s+|pieces?\s+)*(?:memos|recordings)\b/i.test(q) && !/related|cut|brief/i.test(q)){
    const area=q.match(/\b(work|plays|pieces)\b/i);
    $('collection').value=area?area[1][0].toUpperCase()+area[1].slice(1).toLowerCase():'';
    $('period').value=/this week/i.test(q)?'week':/last (?:seven|7) days/i.test(q)?'7':/this month/i.test(q)?'month':'';
    $('search').value=(q.match(/(?:about|tagged)\s+(.+?)[?.!]?$/i)||[])[1]||'';
    $('layout').classList.remove('closed'); list(); $('ask').value=''; msg($('count').textContent+' recordings match.');return;
  }
  const view=parseInstruction(q,p)||forced;applyOptions(p);
  if(forced&&p.cut==='Original'&&!p.focus&&p.scope==='memo'&&!p.area&&p.window==='all'){
    activeResult=null;turns=[];currentParams={};transcriptOn=false;render();msg('');return;}
  if(p.cut==='Original'&&view){p.cut='Brief';applyOptions(p);}
  const id=doc.id,serial=++version;const history=turns.slice(-2).map(t=>t.q+' '+t.result.blocks.map(b=>b.text).join(' '));
  if(activeResult)history.unshift(activeResult.blocks.map(b=>b.text).join(' '));
  const selection=selected;setBusy(true);msg('Reading the selected sources…');
  try{
    const result=await api('ask',{...p,action:'ask',id,cut:p.cut==='Original'?'Brief':p.cut,
      question:view&&!q.includes('?')?'':q,selection,history});
    if(version!==serial)return;
    if(view){activeResult=result;turns=[];$('filters').hidden=true;$('settings').setAttribute('aria-expanded','false');}else{turns.push({q,result});}
    currentParams={...p};transcriptOn=false;setSelection('');$('ask').value='';render();
    if(view)$('scroll').scrollTop=0;else $('content').querySelector('.answer:last-of-type')?.scrollIntoView({block:'start'});
    msg(result.mode.includes('unavailable')?'Local model unavailable. Showing matching source passages.':'');
  }catch(e){if(serial===version)fail(e);}finally{if(serial===version)setBusy(false);}
}
function saveDialog(name){
  if(!doc||busy)return;$('saveName').value=name||($('cut').value==='Original'?'Reading notes':$('cut').value);
  $('saveDialog').showModal();$('saveName').focus();$('saveName').select();
}
async function saveCut(){
  const name=$('saveName').value.trim();if(!name)return;
  const result=turns.at(-1)?.result||activeResult||{mode:'Original',blocks:[{text:original().textContent,refs:[]}],refs:[]};
  const snapshot={params:currentParams,result,original:!activeResult,activeResult,turns};
  if(!result.blocks.length){msg('Choose a cut with content first.');$('saveDialog').close();return;}
  const id=doc.id;await api('save',{id,name,snapshot});$('saveDialog').close();if(doc.id===id){await loadSaved(id);msg('Saved “'+name+'”.');}
}
async function restore(){
  const key=$('saved').value;if(!key)return;const id=doc.id,serial=++version;setBusy(false);
  const snapshot=await api('restore',{id,key});if(serial!==version)return;resetFilters();currentParams=snapshot.params||{};applyOptions(currentParams);
  activeResult=snapshot.activeResult||(!snapshot.turns?.length?snapshot.result:null);turns=snapshot.turns||[];
  transcriptOn=false;setSelection('');render();$('scroll').scrollTop=0;msg('Saved cut opened.');
}
$('search').oninput=list;$('collection').onchange=list;$('period').onchange=list;
$('toggleLibrary').onclick=()=>$('layout').classList.toggle('closed');
$('settings').onclick=()=>{$('filters').hidden=!$('filters').hidden;$('settings').setAttribute('aria-expanded',String(!$('filters').hidden));};
$('apply').onclick=()=>requestView('',true).catch(fail);$('cut').onchange=()=>{if($('cut').value==='Original')resetFilters();requestView('',true).catch(fail);};
$('window').onchange=()=>{$('ranges').hidden=$('window').value!=='custom';};
$('transcript').onclick=()=>{transcriptOn=!transcriptOn;render();$('scroll').scrollTop=0;};
$('play').onclick=()=>{(playing?api('pause'):play(audioId||doc.id,position)).catch(fail);};
$('scrub').onchange=()=>play(audioId||doc.id,Number($('scrub').value)).catch(fail);
$('composer').onsubmit=ev=>{ev.preventDefault();const q=$('ask').value.trim();if(!q)return;const m=q.match(/^save (?:this|it)(?: cut)? as\s+["“]?(.+?)["”]?[.!]?$/i);if(m){saveDialog(m[1]);return;}requestView(q).catch(fail);};
$('content').onmouseup=()=>{const s=getSelection().toString().trim();if(s)setSelection(s);};
$('clearSel').onclick=()=>setSelection('');
$('save').onclick=()=>saveDialog('');$('cancelSave').onclick=()=>$('saveDialog').close();
$('saveForm').onsubmit=ev=>{ev.preventDefault();saveCut().catch(fail);};$('saved').onchange=()=>restore().catch(fail);
async function init(){
  await syncLibrary();
  const params=new URLSearchParams(location.search);
  const groups=params.getAll('topic'), inquiry=params.get('inquiry');
  const origin=groups.length||params.has('inquiry')?{groups,inquiry}:null;
  const requested=library.find(m=>m.id===params.get('memo'));
  if(library.length)await openMemo((requested||library[0]).id,requested?origin:null,!!requested);
  if(!library.length)msg('The archive has no recordings yet.');
  if(origin&&!requested)openLab(origin);
}
setInterval(async()=>{if(refreshing||document.hidden)return;refreshing=true;try{await syncLibrary();}catch(e){fail(e);}finally{refreshing=false;}},60000);

// A question owns one frozen evidence packet. Every run below reuses it.
let experiment=null, labCatalog=null, labSelection=new Set(), labIds=new Set(), labDataset=null;
const labApi=(op, data={})=>api('research',{op,...data});
async function labTask(work){
  const dialog=$('researchDialog');
  if(dialog.ariaBusy==='true')return;
  dialog.ariaBusy='true';
  const controls=[...dialog.querySelectorAll('button,input,select,textarea')].filter(n=>n.id!=='researchClose'&&!n.disabled);
  controls.forEach(n=>n.disabled=true);
  $('labStatus').textContent='Working…';
  try{await work();$('labStatus').textContent='';}
  catch(e){$('labStatus').textContent=e.message||String(e);}
  finally{controls.forEach(n=>n.disabled=false);dialog.ariaBusy='false';if(labCatalog)$('labRun').disabled=!labCatalog.models.length;}
}
function labScope(){
  const byLayer=new Map();
  const chips=$('labGroups');chips.replaceChildren();
  for(const group of labSelection){
    const layer=group.split('/')[0];
    if(!byLayer.has(layer))byLayer.set(layer,new Set());
    for(const id of labCatalog.groups[group])byLayer.get(layer).add(id);
    chips.append(button(group+' ×',()=>{labSelection.delete(group);labScope();},'tag'));
  }
  const matches=library.filter(m=>[...byLayer.values()].every(ids=>ids.has(m.id)));
  const visible=new Set(matches.map(m=>m.id));
  for(const id of labIds)if(!visible.has(id))labIds.delete(id);
  const count=()=>$('labCount').textContent=(labIds.size||matches.length)+' recordings selected';
  $('labMembers').replaceChildren(...matches.map(m=>{
    const row=el('div','','recordingRow'), box=el('input');box.type='checkbox';box.checked=labIds.has(m.id);
    box.setAttribute('aria-label','Include '+m.title+' in inquiry');
    box.onchange=()=>{if(box.checked)labIds.add(m.id);else labIds.delete(m.id);count();};
    row.append(box,memoLink(m,{groups:[...labSelection],inquiry:null}));return row;
  }));
  count();
}
function memoLink(m,origin){
  const link=button(m.title,()=>labTask(async()=>{
    if(await openMemo(m.id,origin)){
      $('researchDialog').close();$('ask').focus();
    }
  }),'memoLink');
  link.append(el('small',m.date.slice(0,10)));
  return link;
}
function labRender(q){
  experiment=q;$('labCreate').hidden=!!q;$('labExperiment').hidden=!q;
  if(!q)return;
  $('labHeading').textContent=q.question;
  const members=q.members||[];
  $('inquiryMembers').replaceChildren(...members.map(m=>memoLink(m,{groups:q.groups||[],inquiry:q.key})));
  const coverage=new Set(q.passages.map(p=>p.memo)).size;
  $('labCoverage').textContent=q.recordings+' recordings in snapshot · '+q.passages.length+' excerpts from '+coverage+' recordings in each run';
  $('labSources').replaceChildren(...q.passages.map(p=>el('p',p.label+' · '+p.title+' · '+time(p.start)+' — '+p.text)));
  $('labJobs').textContent=(q.jobs||[]).filter(j=>j.state!=='failed').map(j=>j.model+' · '+j.state).join(' / ');
  $('labResults').replaceChildren(...q.runs.map(r=>{
    const box=el('section');box.append(el('strong',r.model),el('p',r.prompt,'subtle'),el('p',(r.status==='failed'?'Failed · ':'')+r.output),
      ...(labCatalog.background?[button('Replay exact run',()=>labTask(async()=>labRender(await labApi('replay',{key:q.key,run:r.key}))))]:[]),
      ...(r.cited&&r.status==='complete'?[el('small','Source labels cited · '+(r.cited.join(', ')||'None')+(r.unknown_citations.length?' · Unknown labels '+r.unknown_citations.join(', '):''))]:[]),
      button('Use these settings',()=>{$('labModel').value=r.model;$('labPrompt').value=r.prompt;}));return box;
  }));
  $('labNotes').replaceChildren(...q.observations.map(o=>el('p',o.author+' · '+o.sources.join(', ')+'\n'+o.text)));
}
function labHistory(items){
  $('labHistory').replaceChildren(new Option('New inquiry',''),...items.map(q=>new Option(q.question,q.key)));
}
$('researchOpen').onclick=()=>openLab();
function openLab(origin=null){
  $('researchDialog').showModal();
  labTask(async()=>{
    labCatalog=await labApi('library');
    labHistory(labCatalog.questions);
    const select=$('labGroup');select.replaceChildren(new Option('Choose a group…',''));
    for(const layer of ['Thread','Collection','Tag']){
      const opt=document.createElement('optgroup');opt.label=layer;
      for(const key of Object.keys(labCatalog.groups).filter(k=>k.startsWith(layer+'/')).sort())
        opt.append(new Option(key.slice(layer.length+1)+' ('+labCatalog.groups[key].length+')',key));
      select.append(opt);
    }
    $('labModel').replaceChildren(...labCatalog.models.map(m=>new Option(m,m)));
    if(labCatalog.models.includes('llama3.2:3b'))$('labModel').value='llama3.2:3b';
    if(!labCatalog.models.length)$('labModel').append(new Option('Local model service unavailable',''));
    if(!$('labPrompt').value)$('labPrompt').value=labCatalog.prompt;
    if(origin){
      const missing=origin.groups.find(g=>!Object.hasOwn(labCatalog.groups,g));
      if(missing)throw Error('This topic is no longer in the library.');
      labSelection=new Set(origin.groups);
      experiment=origin.inquiry?{key:origin.inquiry}:null;
      if(!experiment){
        $('labCreate').hidden=false;$('labExperiment').hidden=true;
        $('labChoose').hidden=false;$('labGroup').hidden=false;$('labGroups').hidden=false;
        labDataset=null;
      }
      $('labChoose').open=true;
    }
    if(experiment){$('labHistory').value=experiment.key;labRender(await labApi('detail',{key:experiment.key}));}
    labScope();
  });
}
$('researchClose').onclick=()=>$('researchDialog').close();
function newLabQuestion(snapshot){
  labDataset=snapshot?.dataset||null;
  $('labChoose').hidden=!!snapshot;$('labGroup').hidden=!!snapshot;$('labGroups').hidden=!!snapshot;
  if(snapshot)$('labCount').textContent=snapshot.recordings+' recordings in frozen snapshot';
  else labScope();
  $('labQuestion').value='';labRender(null);$('labQuestion').focus();
}
$('labFollow').onclick=()=>{$('labHistory').value='';newLabQuestion(experiment);};
$('labHistory').onchange=()=>labTask(async()=>{
  if($('labHistory').value)labRender(await labApi('detail',{key:$('labHistory').value}));
  else newLabQuestion(null);
});
$('labGroup').onchange=()=>{const select=$('labGroup');if(select.value)labSelection.add(select.value);select.value='';$('labChoose').open=true;labScope();};
$('labCreate').onsubmit=e=>{e.preventDefault();labTask(async()=>{
  const q=await labApi('inquire',{groups:[...labSelection],ids:[...labIds],dataset:labDataset,question:$('labQuestion').value});
  if(![...$('labHistory').options].some(o=>o.value===q.key))$('labHistory').add(new Option(q.question,q.key));
  $('labHistory').value=q.key;labRender(q);
});};
$('labRun').onclick=()=>labTask(async()=>{
  const prompts=$('labPrompt').value.trim().split(/\n\s*\n/);
  const key=experiment.key, model=$('labModel').value;
  if(nativeReader||!labCatalog.background){
    for(const prompt of prompts)labRender(await labApi('run',{key,model,prompt}));
    return;
  }
  const jobs=[];
  for(const prompt of prompts)jobs.push(await labApi('enqueue',{key,model,prompt}));
  const failures=[];
  for(const [index,{job}] of jobs.entries()){
    $('labStatus').textContent='Running prompt '+(index+1)+' of '+jobs.length+'…';
    let state;
    do{
      await new Promise(resolve=>setTimeout(resolve,1500));
      state=await labApi('job',{job});
    }while(state.state==='queued'||state.state==='running');
    labRender(await labApi('detail',{key}));
    if(state.state==='failed')failures.push(experiment.runs.find(r=>r.key===state.result)?.output||state.result);
  }
  if(failures.length)throw Error('Run failed · '+failures.join(' · '));
});
$('labNote').onsubmit=e=>{e.preventDefault();labTask(async()=>{
  labRender(await labApi('observe',{key:experiment.key,text:$('labText').value,author:'Me',sources:$('labRefs').value.trim().toUpperCase().split(/[\s,]+/)}));
  $('labNote').reset();
});};

init().catch(fail);

setInterval(async()=>{
  const key=experiment?.key, dialog=$('researchDialog');
  if(!key||!dialog.open||document.hidden||dialog.ariaBusy==='true')return;
  try{
    const q=await labApi('detail',{key});
    if(experiment?.key===key && dialog.ariaBusy!=='true' &&
       (q.runs.length!==experiment.runs.length||q.observations.length!==experiment.observations.length||JSON.stringify(q.jobs)!==JSON.stringify(experiment.jobs)))labRender(q);
  }catch(e){$('labStatus').textContent=e.message||String(e);}
},8000);

async function showSetup(op) {
  const output=$('setupStatus');
  output.textContent=op==='connect'?'Choose the Recordings folder in the Mac dialog…':'Checking…';
  const result=await api('setup',{op});
  if(result.message){output.textContent=result.message;return;}
  const scan=result.scan||{};
  output.textContent=[
    result.connected?'Voice Memos connected.':'Voice Memos sync paused.',
    result.models.length?'Local models: '+result.models.join(', ')+'.':'Ollama is optional. Source excerpts are available.',
    scan.checked_at?'Last scan '+new Date(scan.checked_at).toLocaleTimeString()+'.':'Waiting for first scan.',
    ...(scan.errors||[]),op==='scan'?'Scan requested. Reopen Setup to check.':''
  ].filter(Boolean).join(' ');
}
$('setupOpen').onclick=()=>{$('setupDialog').showModal();showSetup('status').catch(fail);};
for(const b of document.querySelectorAll('[data-setup]')){
  b.onclick=async()=>{b.disabled=true;try{await showSetup(b.dataset.setup);}catch(e){$('setupStatus').textContent=e.message;}finally{b.disabled=false;}};
}
async function refreshNotes(){
  const notes=await api('notes',{id:doc.id});
  $('noteList').replaceChildren(...notes.flatMap(n=>n.turns.map(t=>el('p',t.speaker+' · '+t.text))));
}
$('notesOpen').onclick=async()=>{if(!doc)return;try{await refreshNotes();$('notesDialog').showModal();}catch(e){fail(e);}};
$('notesClose').onclick=()=>$('notesDialog').close();
$('noteForm').onsubmit=async event=>{
  event.preventDefault();
  try{await api('note',{id:doc.id,turns:[{speaker:'You',text:$('noteText').value}]});$('noteText').value='';await refreshNotes();}
  catch(e){fail(e);}
};

let listeningMix=null;
const mixPlayer=$('remixPlayer');
function mixClip(){
  if(!listeningMix)return null;
  return [...listeningMix.clips].reverse().find(c=>c.offset<=mixPlayer.currentTime)||listeningMix.clips[0];
}
function mixSourceTime(c){return Math.min(c.end,c.start+Math.max(0,mixPlayer.currentTime-c.offset));}
function mixPosition(){
  const c=mixClip();if(!c)return;
  $('remixPosition').textContent='Remix '+time(mixPlayer.currentTime)+' / '+time(listeningMix.duration)+' · '+c.title+' · Source '+time(mixSourceTime(c))+' / '+time(c.duration);
  [...$('remixList').children].forEach((b,i)=>b.setAttribute('aria-current',listeningMix.clips[i]===c?'true':'false'));
}
mixPlayer.ontimeupdate=mixPosition;
$('remixOpen').onclick=async()=>{
  $('remixDialog').showModal();
  try{
    const items=await api('story',{op:'list'});
    $('storyShelf').replaceChildren(new Option('Choose a story…',''),...items.map(i=>new Option(i.title,i.key)));
  }catch(err){$('remixStatus').textContent=err.message;}
};
$('remixClose').onclick=()=>$('remixDialog').close();
$('remixDialog').onclose=()=>mixPlayer.pause();
$('remixForm').onsubmit=async e=>{
  e.preventDefault();
  const submit=e.submitter||$('remixForm').querySelector('button');
  if(submit.disabled)return;
  submit.disabled=true;mixPlayer.pause();await api('pause');
  $('remixStatus').textContent='Finding passages and assembling audio…';
  try{
    let key=$('storyShelf').value;
    const prompt=$('remixPrompt').value.trim();
    if(!key&&/\bstor(?:y|ies)\b/i.test(prompt)){
      const story=await api('story',{op:'discover',prompt});key=story.key;
    }
    const mix=await api('remix',key?{key}:{prompt});
    listeningMix=mix;mixPlayer.src='/mix-audio?key='+encodeURIComponent(mix.key);
    $('remixList').replaceChildren(...mix.clips.map(c=>{
      const b=el('button',time(c.offset)+' · '+c.title+' · '+time(c.start)+'–'+time(c.end));
      b.title=c.text;b.onclick=()=>{mixPlayer.currentTime=c.offset;mixPlayer.play().catch(fail);};return b;
    }));
    $('remixFlag').disabled=false;mixPosition();
    $('remixStatus').textContent=mix.clips.length+(mix.clips.length===1?' excerpt · ':' excerpts · ')+time(mix.duration);
    if($('remixDialog').open)await mixPlayer.play().catch(()=>{});
  }catch(err){$('remixStatus').textContent=err.message;}
  finally{submit.disabled=false;}
};
$('remixFlag').onclick=async()=>{
  const c=mixClip();if(!c)return;
  try{const f=await api('flag',{id:c.memo,position:mixSourceTime(c)});$('remixStatus').textContent='Flagged '+time(f.start)+' · '+f.label;}
  catch(err){$('remixStatus').textContent=err.message;}
};

$('storyShelf').onchange=()=>{
  const option=$('storyShelf').selectedOptions[0];
  if(option?.value){$('remixPrompt').value=option.text;$('remixForm').requestSubmit();}
};
$('remixPrompt').oninput=()=>{$('storyShelf').value='';};
