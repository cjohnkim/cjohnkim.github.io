'use strict';
const $ = id => document.getElementById(id);
const audio = $('audio'), clips = $('clips');
const drafts = new Map();
// Fictional voice notes. Each cue points into the actual MP3. Only imported
// recordings belong in the IndexedDB audio and recordings stores.
const examples = [
  ['shopping','Shopping list',2.98,7.72,
    'Eggs, milk, uh, paper towels.',
    'Oh, and coffee filters. The little ones. The big ones fold over.'],
  ['leaving','On the way out',3.28,6.69,
    'The library books are in the blue bag.',
    'I put the spare keys in the side pocket.'],
  ['breakfast','Breakfast',4.53,7.94,
    'That coffee place across from the library opens at seven.',
    'Get Mom one of those almond cookies.'],
  ['home','Back home',5.14,10.02,
    'I found my keys. I left them next to the coffee grinder.',
    'Oh, and skip the milk. There’s a whole carton behind the orange juice.']
].map(([name,title,split,end,first,second])=>({
  id:'sample-'+name,title,src:'samples/'+name+'.mp3',
  segments:[{start:0,end:split,text:first},{start:split,end,text:second}]
}));
let demo=true, personal=[], personalFocus, sampleFocus, sampleQuery='coffee', ownQuery='';
let db, current, objectURL, serial=0, rows=[];
let matches=[], playing=null;
const say = text => {$('status').textContent=text;};
function request(req) {
  return new Promise((resolve,reject)=>{req.onsuccess=()=>resolve(req.result);req.onerror=()=>reject(req.error);});
}
async function database(){
  const req=indexedDB.open('memos-browser-trial-v1',1);
  req.onupgradeneeded=()=>{
    req.result.createObjectStore('recordings',{keyPath:'id'});
    req.result.createObjectStore('audio',{keyPath:'id'});
    req.result.createObjectStore('notes',{keyPath:'key',autoIncrement:true}).createIndex('memo','memo');
  };
  return request(req);
}
function commit(tx){
  return new Promise((resolve,reject)=>{tx.oncomplete=resolve;tx.onabort=()=>reject(tx.error);tx.onerror=()=>reject(tx.error);});
}
// Apple embeds a length-prefixed tsrp JSON atom. Scan backwards in bounded chunks.
async function appleGuide(file){
  for(let end=file.size;end>0;){
    const start=Math.max(0,end-256*1024);
    const bytes=new Uint8Array(await file.slice(Math.max(0,start-8),end).arrayBuffer());
    for(let i=bytes.length-5;i>=4;i--){
      if(bytes[i]!==116||bytes[i+1]!==115||bytes[i+2]!==114||bytes[i+3]!==112||bytes[i+4]!==123)continue;
      const length=new DataView(bytes.buffer).getUint32(i-4);
      const offset=Math.max(0,start-8)+i-4;
      if(length<9||length>8*1024*1024||offset+length>file.size)continue;
      try{
        const data=JSON.parse(await file.slice(offset+8,offset+length).text()).attributedString;
        const out=[];
        for(let j=0;j<data.runs.length;j+=2){
          const text=data.runs[j],range=data.attributeTable?.[data.runs[j+1]]?.timeRange;
          if(typeof text!=='string'||!Array.isArray(range)||!Number.isFinite(range[0])||!Number.isFinite(range[1])||range[0]<0||range[1]<=range[0])continue;
          const last=out.at(-1);
          if(!last||range[0]-last.end>=3||range[0]-last.start>=20)out.push({start:Math.max(0,range[0]),end:range[1],text});
          else{last.end=range[1];last.text+=text;}
        }
        if(out.length)return out.filter(s=>s.text.trim());
      }catch{/* Other MP4 data can contain the same letters. */}
    }
    end=start;
  }
  return [];
}
const time = seconds => Math.floor(seconds/60)+':'+String(Math.floor(seconds%60)).padStart(2,'0');
const readAudio = id => request(db.transaction('audio').objectStore('audio').get(id));
function reveal(box,child){
  const bounds=box.getBoundingClientRect(), row=child.getBoundingClientRect();
  if(row.top<bounds.top || row.bottom>bounds.bottom)box.scrollTop+=row.top-bounds.top;
}
async function refreshList(){
  personal=await request(db.transaction('recordings').objectStore('recordings').getAll());
  personal.sort((a,b)=>b.created-a.created);
}
async function selectLibrary(useSamples, preferred){
  if(rows.length){
    if(demo)sampleQuery=$('query').value;
    else ownQuery=$('query').value;
  }
  ++serial;
  clearMatches();
  audio.pause();
  say('');
  demo=useSamples;
  rows=demo?examples:personal;
  $('samples').setAttribute('aria-pressed',String(demo));
  $('mine').setAttribute('aria-pressed',String(!demo));
  $('import').hidden=demo;
  $('intro').hidden=$('suggestions').hidden=!demo;
  $('recording').classList.toggle('sample',demo);
  $('query').value=demo?sampleQuery:ownQuery;
  $('library').replaceChildren(...rows.map(r=>new Option(r.title,r.id)));
  $('library').hidden=!rows.length;
  const searchable=rows.filter(r=>r.segments.length).length;
  $('search').hidden=!searchable;
  $('count').textContent=rows.length ? searchable+' of '+rows.length+' searchable.' : '';
  if(searchable&&$('query').value.trim())search();
  $('recording').hidden=!rows.length;
  if(rows.length){
    const id=preferred||(demo?sampleFocus:personalFocus);
    await show(rows.some(r=>r.id===id)?id:rows[0].id);
  }else if(!db)say('Local storage is unavailable. You can still play the sample memos.');
}
function choose(useSamples){
  // A fresh visit through the public demo link always starts on samples.
  // Reloading this tab can still take you back to your own files.
  try{history.replaceState(null,'',useSamples?'#demo':'#mine');}catch{}
  try{localStorage.setItem('memos-trial-library',useSamples?'samples':'mine');}catch{}
  return selectLibrary(useSamples);
}
$('samples').onclick=()=>choose(true);
$('mine').onclick=()=>choose(false);
async function showNotes(id){
  const notes=await request(db.transaction('notes').objectStore('notes').index('memo').getAll(id));
  if(current?.id!==id)return;
  $('notes').replaceChildren(...notes.map(n=>{const p=document.createElement('p');p.className='note';p.textContent=n.text;return p;}));
}
function playSource(segment){
  stopMatches();
  $('audioStatus').textContent='';
  for(const p of $('passages').children)p.classList.toggle('selected',p.segment===segment);
  const selected=$('passages').querySelector('.selected');
  if(selected)reveal($('passages'),selected);
  const version=serial;
  audio.currentTime=segment.start;
  audio.play().catch(error=>{
    if(version!==serial||error.name==='AbortError')return;
    $('audioStatus').textContent=error.name==='NotAllowedError'?'Press Play on the recording to listen.':'This browser could not play that audio format.';
  });
}
async function show(id,segment){
  const version=++serial;
  stopMatches();
  const item=rows.find(r=>r.id===id);
  try{
    if(!item)throw new Error();
    if(current!==item){
      const file=item.src?null:await readAudio(id);
      if(version!==serial)return;
      const url=item.src||URL.createObjectURL(file.blob);
      audio.pause();
      if(objectURL)URL.revokeObjectURL(objectURL);
      objectURL=item.src?null:url;
      audio.src=url;
      $('audioStatus').textContent='';
      if(current)drafts.set(current.id,$('note').value);
      current=item;
      $('recording').hidden=false;
      $('library').value=id;
      $('title').textContent=item.title;
      $('note').value=drafts.get(id)||'';
      $('notes').replaceChildren();
      $('noteStatus').textContent='';
      $('passages').replaceChildren();
      $('passages').scrollTop=0;
      if(!item.segments.length)$('passages').textContent='This file has no readable embedded transcript. You can still play it and save notes. To search, choose an M4A with a timed Apple transcript. This player doesn’t create transcripts.';
      for(const s of item.segments){
        const p=document.createElement('p'),b=document.createElement('button');
        p.className='passage';p.segment=s;b.className='link cue';
        b.textContent=time(s.start);
        b.onclick=()=>playSource(s);
        p.append(b,document.createTextNode(s.text.trim()));$('passages').append(p);
      }
      if(item.src)sampleFocus=id;
      else {
        personalFocus=id;
        try{localStorage.setItem('memos-trial-focus',id);}catch{}
      }
    }
    if(segment){
      $('title').focus();
      playSource(segment);
    }
  }catch{
    if(version===serial){
      $('library').value=current?.id||'';
      say('This recording is unavailable. Choose another file.');
    }
    return;
  }
  if(db)try{await showNotes(id);}catch{if(version===serial)$('noteStatus').textContent='Could not load saved notes.';}
}
audio.onerror=()=>{$('audioStatus').textContent=demo?'Could not load this sample. Reload to try again.':'This browser could not decode the recording. Try an M4A export.';};
audio.onplay=()=>{if(!audio.paused)stopMatches();};
$('library').onchange=()=>{say('');return show($('library').value);};
$('file').onchange=async()=>{
  const files=Array.from($('file').files);
  if(!files.length)return;
  if(!db){say('Browser storage is unavailable. Try a regular browser window.');return;}
  $('file').disabled=true;
  const failed=[], saved=[];
  try{
    for(const [index,file] of files.entries()){
      say('Reading '+(index+1)+' of '+files.length+' on this device…');
      try{
        if(!file.size||(!file.type.startsWith('audio/')&&!/\.(m4a|mp4|mp3|wav|aac|ogg|opus|flac|webm)$/i.test(file.name)))throw new Error();
        const id=crypto.randomUUID(),segments=await appleGuide(file);
        const tx=db.transaction(['recordings','audio'],'readwrite');
        tx.objectStore('recordings').put({id,title:file.name,created:Date.now(),segments});
        tx.objectStore('audio').put({id,blob:file});await commit(tx);
        saved.push({id,segments});
      }catch{failed.push(file.name);}
    }
    if(saved.length){
      await refreshList();
      await selectLibrary(false,saved[0].id);
    }
    const missing=saved.filter(r=>!r.segments.length).length;
    say([
      saved.length?'Saved '+saved.length+(saved.length===1?' recording':' recordings')+' in this browser.':'',
      missing?missing+(missing===1?' file has':' files have')+' no timed Apple transcript. You can still listen and take notes.':'',
      failed.length?'Could not save '+failed.join(', ')+'. Check the audio files and available browser storage.':''
    ].filter(Boolean).join(' '));
  }catch{say('Could not open the library. Reload the page to see saved recordings.');}
  finally{$('file').value='';$('file').disabled=false;}
};
$('form').onsubmit=async e=>{
  e.preventDefault();const text=$('note').value.trim(),id=current?.id;if(!text||!id)return;
  try{
    const tx=db.transaction('notes','readwrite');tx.objectStore('notes').add({memo:id,text});await commit(tx);
    if(current?.id===id){
      if($('note').value.trim()===text)$('note').value='';
      await showNotes(id);
      $('noteStatus').textContent='Note saved on this device.';
    }
  }catch{$('noteStatus').textContent='The note could not be saved.';}
};

// The order belongs to this search. Each row keeps its original audio and cue.
const list=$('results');
let cancelDrag;
function updateArrows(){
  matches.forEach(({up,down},index)=>{
    up.disabled=index===0;
    down.disabled=index===matches.length-1;
  });
}
function moveClip(match,to,focus){
  const from=matches.indexOf(match);
  if(from<0||to===from||to<0||to>=matches.length)return;
  matches.splice(from,1);
  matches.splice(to,0,match);
  list.insertBefore(match.li,matches[to+1]?.li||null);
  updateArrows();
  if(focus)(focus.disabled?(to===0?match.down:match.up):focus).focus({preventScroll:true});
  reveal(list,match.li);
  $('moved').textContent=match.item.title+' moved to '+(to+1)+' of '+matches.length+'.';
  if(playing)$('progress').textContent=playbackLabel(playing);
}
function dragClip(event,match){
  if(event.button!==0||cancelDrag)return;
  const grip=event.currentTarget, id=event.pointerId;
  grip.setPointerCapture(id);
  match.li.classList.add('sorting');
  let target=match;
  function point(e){
    if(e.pointerId!==id)return;
    target.li.classList.remove('before','after');
    const bounds=list.getBoundingClientRect();
    if(e.clientY<bounds.top+16)list.scrollTop-=12;
    if(e.clientY>bounds.bottom-16)list.scrollTop+=12;
    target=matches.find(m=>e.clientY<m.li.getBoundingClientRect().bottom)||matches.at(-1);
    if(target!==match)target.li.classList.add(matches.indexOf(target)<matches.indexOf(match)?'before':'after');
  }
  function cancel(){
    target.li.classList.remove('before','after');
    match.li.classList.remove('sorting');
    grip.onpointermove=grip.onpointerup=grip.onpointercancel=grip.onlostpointercapture=null;
    document.removeEventListener('keydown',escape);
    cancelDrag=null;
  }
  function escape(e){if(e.key==='Escape')cancel();}
  cancelDrag=cancel;
  document.addEventListener('keydown',escape);
  grip.onpointermove=point;
  grip.onpointercancel=grip.onlostpointercapture=cancel;
  grip.onpointerup=e=>{
    if(e.pointerId!==id)return;
    cancel();
    moveClip(match,matches.indexOf(target));
  };
}
function addOrderControls(match){
  const header=match.li.firstElementChild;
  const grip=document.createElement('div'),arrows=document.createElement('div');
  grip.className='grip';
  grip.textContent='⠿';
  grip.title='Drag to change playback order';
  grip.setAttribute('aria-hidden','true');
  grip.onpointerdown=e=>dragClip(e,match);
  arrows.className='arrows';
  for(const [name,step,symbol] of [['up',-1,'↑'],['down',1,'↓']]){
    const b=document.createElement('button');
    b.className='link '+name;
    b.textContent=symbol;
    b.title='Move '+match.item.title+' at '+time(match.segment.start)+' '+name;
    b.setAttribute('aria-label',b.title);
    b.onclick=()=>moveClip(match,matches.indexOf(match)+step,b);
    arrows.append(b);
    match[name]=b;
  }
  header.prepend(grip);
  header.append(arrows);
}
// Search transcript text only. Read the original audio on demand for the selected passage.
function clearMatches(){
  cancelDrag?.();
  $('moved').textContent='';
  stopMatches();
  matches=[];
  $('results').replaceChildren();
  $('matches').hidden=$('back').hidden=$('queue').hidden=true;
  $('summary').textContent='';
}
function search(){
  clearMatches();
  const phrase=$('query').value.trim().replace(/\s+/g,' ');
  if(!phrase){$('summary').textContent='Enter a phrase to search.';return;}
  const needle=phrase.toLowerCase();
  const sources=new Set();
  for(const item of rows){
    for(const segment of item.segments){
      const text=segment.text.trim().replace(/\s+/g,' ');
      const index=text.toLowerCase().indexOf(needle);
      if(index<0)continue;
      sources.add(item.id);
      const li=document.createElement('li'), p=document.createElement('p');
      const mark=document.createElement('mark'), open=document.createElement('button');
      mark.textContent=text.slice(index,index+phrase.length);
      p.append(text.slice(0,index),mark,text.slice(index+phrase.length));
      const header=document.createElement('div'),label=document.createElement('span');
      const preview=document.createElement('button'),match={item,segment,li,preview};
      header.className='row';
      label.className='label';
      label.textContent=item.title+' · '+time(segment.start);
      preview.className='link preview';
      preview.textContent='Play';
      preview.setAttribute('aria-label','Play clip from '+label.textContent);
      preview.onclick=()=>playing?.match===match?togglePause():startMatch(matches.indexOf(match),true);
      open.className='link open';open.textContent='Open recording';
      open.setAttribute('aria-label','Open recording '+item.title+' at '+time(segment.start));
      open.onclick=()=>show(item.id,segment);
      header.append(preview,label,open);
      li.append(header,p);
      $('results').append(li);
      matches.push(match);
    }
  }
  if(matches.length>1){
    matches.forEach(addOrderControls);
    updateArrows();
  }
  $('matches').hidden=$('back').hidden=$('queue').hidden=!matches.length;
  $('play').textContent=playLabel();
  $('summary').textContent=matches.length?
    demo?'From '+sources.size+(sources.size===1?' memo':' memos'):
    matches.length+(matches.length===1?' passage':' passages')+' in '+sources.size+(sources.size===1?' recording.':' recordings.'):
    'No matching passages. Try a shorter phrase from a transcript.';
}
$('find').onsubmit=e=>{e.preventDefault();search();};
$('query').oninput=()=>{
  if(demo&&$('query').value.trim())search();
  else clearMatches();
};
for(const button of $('suggestions').querySelectorAll('button')){
  button.onclick=()=>{$('query').value=button.textContent;search();};
}
$('back').onclick=()=>$('play').focus();

// The queue uses its own audio element so switching excerpts never changes a draft note.
function playLabel(){
  return demo?'Play '+matches.length+(matches.length===1?' clip':' clips'):'Play matches';
}
function updatePlay(active,action){
  const {match:{preview,item,segment},single}=active;
  preview.textContent=action;
  preview.setAttribute('aria-label',action+' clip from '+item.title+' at '+time(segment.start));
  preview.toggleAttribute('data-playing',action==='Pause');
  $('play').toggleAttribute('data-playing',!single&&action==='Pause');
  $('play').textContent=single||action==='Play'?playLabel():action;
}
function stopMatches(message=''){
  const active=playing;
  playing=null;
  if(active){
    clearTimeout(active.timer);
    active.match.li.removeAttribute('aria-current');
    updatePlay(active,'Play');
    clips.onended=clips.ontimeupdate=clips.onplaying=clips.onerror=clips.onloadedmetadata=null;
    clips.pause();
    clips.removeAttribute('src');
    if(active.url&&!active.match.item.src)URL.revokeObjectURL(active.url);
  }
  $('stop').hidden=true;
  $('play').textContent=playLabel();
  $('progress').textContent=message;
}
function playbackLabel({match,single}){
  return (single?'':(matches.indexOf(match)+1)+' of '+matches.length+' · ')+match.item.title+' · '+time(match.segment.start);
}
function playClip(active){
  const {match}=active;
  active.paused=false;
  updatePlay(active,'Pause');
  $('progress').textContent=playbackLabel(active);
  clips.play().catch(error=>{
    if(playing!==active||active.paused)return;
    if(error.name==='NotAllowedError'){
      active.paused=true;
      updatePlay(active,'Resume');
      $('progress').textContent='Press Resume to play '+playbackLabel(active);
    }else stopMatches('Could not play '+match.item.title+'. Open the recording to check the audio.');
  });
}
async function startMatch(index,single=false){
  stopMatches();
  const match=matches[index];
  if(!match){$('progress').textContent='Finished playing matches.';return;}
  audio.pause();
  const active=playing={match,single};
  $('stop').hidden=false;
  updatePlay(active,'Pause');
  $('progress').textContent='Opening '+match.item.title+'…';
  match.li.setAttribute('aria-current','true');
  reveal($('results'),match.li);
  const fail=()=>{if(playing===active)stopMatches('Could not play '+match.item.title+'. Open the recording to check the audio.');};
  try{
    // Start sample playback in the click itself, including on mobile Safari.
    const file=match.item.src?null:await readAudio(match.item.id);
    if(playing!==active)return;
    active.url=match.item.src||URL.createObjectURL(file.blob);
    const {start,end}=match.segment;
    const until=end>start?end:start+20;
    const next=()=>{
      if(playing!==active||active.paused)return;
      if(single)stopMatches();
      else startMatch(matches.indexOf(match)+1);
    };
    const check=()=>{
      clearTimeout(active.timer);
      if(playing!==active||active.paused)return;
      const remaining=until-clips.currentTime;
      if(remaining<=0)next();
      else if(!clips.paused)active.timer=setTimeout(check,Math.min(5000,Math.max(25,remaining*1000)));
    };
    clips.onerror=fail;
    clips.onended=next;
    clips.onplaying=clips.ontimeupdate=check;
    clips.onloadedmetadata=()=>{
      if(playing===active&&clips.currentTime<start)clips.currentTime=start;
    };
    clips.src=active.url;
    clips.currentTime=start;
    if(!active.paused)playClip(active);
  }catch{fail();}
}
function togglePause(){
  if(playing.paused){
    playing.paused=false;
    if(playing.url)playClip(playing);
    else updatePlay(playing,'Pause');
  }else{
    playing.paused=true;
    clearTimeout(playing.timer);
    clips.pause();
    updatePlay(playing,'Resume');
  }
}
$('play').onclick=()=>!playing||playing.single?startMatch(0):togglePause();
$('stop').onclick=()=>stopMatches();
(async()=>{
  // The public demo also works when the visitor blocks browser storage.
  // Opening the installed app or returning to a chosen library restores it.
  const installed=navigator.standalone||window.matchMedia?.('(display-mode: standalone)').matches;
  let savedMode;
  try{
    personalFocus=localStorage.getItem('memos-trial-focus');
    savedMode=localStorage.getItem('memos-trial-library');
  }catch{}
  $('annotations').hidden=true;
  $('file').disabled=true;
  const initial=selectLibrary(true);
  try{
    db=await database();
    await refreshList();
    if(!personal.length)try{localStorage.removeItem('memos-trial-focus');}catch{}
    $('annotations').hidden=false;
    $('file').disabled=false;
  }catch{db=null;}
  await initial;
  const restore=installed&&personal.length&&savedMode!=='samples'&&location.hash!=='#demo';
  if(!demo||location.hash==='#mine'||restore){
    await selectLibrary(false);
  }else if(db&&current)await showNotes(current.id);
})().catch(()=>say('Could not open saved notes.'));
