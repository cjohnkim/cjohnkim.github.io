'use strict';
const $ = id => document.getElementById(id);
const audio = $('audio'), clips = $('clips');
const drafts = new Map();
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
async function refreshList(preferred){
  rows=await request(db.transaction('recordings').objectStore('recordings').getAll());
  rows.sort((a,b)=>b.created-a.created);
  $('library').replaceChildren(...rows.map(r=>new Option(r.title,r.id)));
  $('library').hidden=!rows.length;
  const searchable=rows.filter(r=>r.segments.length).length;
  $('search').hidden=!searchable;
  $('count').textContent=rows.length ? searchable+' of '+rows.length+' searchable.' : '';
  if(rows.length)await show(rows.some(r=>r.id===preferred)?preferred:rows[0].id);
  else try{localStorage.removeItem('memos-trial-focus');}catch{}
}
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
      const file=await readAudio(id);
      if(version!==serial)return;
      const url=URL.createObjectURL(file.blob);
      audio.pause();
      if(objectURL)URL.revokeObjectURL(objectURL);
      objectURL=url;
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
      try{localStorage.setItem('memos-trial-focus',id);}catch{}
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
  try{await showNotes(id);}catch{if(version===serial)$('noteStatus').textContent='Could not load saved notes.';}
}
audio.onerror=()=>{$('audioStatus').textContent='This browser could not decode the recording. Try an M4A export.';};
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
      clearMatches();
      await refreshList(saved[0].id);
      if($('query').value.trim()&&!$('search').hidden)search();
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
    if(current.id===id){
      if($('note').value.trim()===text)$('note').value='';
      await showNotes(id);
      $('noteStatus').textContent='Note saved on this device.';
    }
  }catch{$('noteStatus').textContent='The note could not be saved.';}
};

// Search transcript text only. Read the original audio on demand for the selected passage.
function clearMatches(){
  stopMatches();
  matches=[];
  $('results').replaceChildren();
  $('matches').hidden=$('back').hidden=true;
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
      open.className='link';open.textContent='Open recording';
      open.setAttribute('aria-label','Open recording '+item.title+' at '+time(segment.start));
      open.onclick=()=>show(item.id,segment);
      li.append(item.title+' · '+time(segment.start)+' · ',open,p);
      $('results').append(li);
      matches.push({item,segment,li});
    }
  }
  $('matches').hidden=$('back').hidden=!matches.length;
  $('summary').textContent=matches.length?
    matches.length+(matches.length===1?' passage':' passages')+' in '+sources.size+(sources.size===1?' recording.':' recordings.'):
    'No matching passages. Try a shorter phrase from a transcript.';
}
$('find').onsubmit=e=>{e.preventDefault();search();};
$('query').oninput=clearMatches;
$('back').onclick=()=>$('play').focus();

// The queue uses its own audio element so switching excerpts never changes a draft note.
function stopMatches(message=''){
  const active=playing;
  playing=null;
  if(active){
    clearTimeout(active.timer);
    active.match.li.removeAttribute('aria-current');
    clips.onended=clips.ontimeupdate=clips.onplaying=clips.onerror=null;
    clips.pause();
    clips.removeAttribute('src');
    if(active.url)URL.revokeObjectURL(active.url);
  }
  $('stop').hidden=true;
  $('play').textContent='Play matches';
  $('progress').textContent=message;
}
function playClip(active){
  const {match,index}=active;
  const label=(index+1)+' of '+matches.length+' · '+match.item.title+' · '+time(match.segment.start);
  active.paused=false;
  $('play').textContent='Pause';
  $('progress').textContent=label;
  clips.play().catch(error=>{
    if(playing!==active||active.paused)return;
    if(error.name==='NotAllowedError'){
      active.paused=true;
      $('play').textContent='Resume';
      $('progress').textContent='Press Resume to play '+label;
    }else stopMatches('Could not play '+match.item.title+'. Open the recording to check the audio.');
  });
}
async function startMatch(index){
  stopMatches();
  const match=matches[index];
  if(!match){$('progress').textContent='Finished playing matches.';return;}
  audio.pause();
  const active=playing={match,index};
  $('stop').hidden=false;
  $('play').textContent='Pause';
  $('progress').textContent='Opening '+match.item.title+'…';
  match.li.setAttribute('aria-current','true');
  reveal($('results'),match.li);
  const fail=()=>{if(playing===active)stopMatches('Could not play '+match.item.title+'. Open the recording to check the audio.');};
  try{
    const file=await readAudio(match.item.id);
    if(playing!==active)return;
    active.url=URL.createObjectURL(file.blob);
    const {start,end}=match.segment;
    const until=end>start?end:start+20;
    const next=()=>{if(playing===active&&!active.paused)startMatch(index+1);};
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
    clips.src=active.url;
    clips.currentTime=start;
    if(!active.paused)playClip(active);
  }catch{fail();}
}
$('play').onclick=()=>{
  if(!playing)return startMatch(0);
  if(playing.paused){
    playing.paused=false;
    if(playing.url)playClip(playing);
    else $('play').textContent='Pause';
  }else{
    playing.paused=true;
    clearTimeout(playing.timer);
    clips.pause();
    $('play').textContent='Resume';
  }
};
$('stop').onclick=()=>stopMatches();
(async()=>{db=await database();let id;
  try{id=localStorage.getItem('memos-trial-focus');}catch{}
  await refreshList(id);
})().catch(()=>say('Local storage is unavailable. Open this page in a regular browser window.'));
