'use strict';
const $ = id => document.getElementById(id);
const sample = {id:'garden-bells',title:'Garden bells',segments:[
  {start:0,text:'A low bell opens the phrase.'},{start:2,text:'The second bell sounds higher.'},
  {start:4,text:'The highest bell closes the phrase.'}
]};
let db, current, objectURL, serial=0;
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
          const text=data.runs[j],range=data.attributeTable[data.runs[j+1]].timeRange;
          if(typeof text!=='string'||!Array.isArray(range)||!Number.isFinite(range[0])||!Number.isFinite(range[1]))continue;
          const last=out.at(-1);
          if(!last||range[0]-last.end>=3||range[0]-last.start>=20)out.push({start:Math.max(0,range[0]),end:range[1],text});
          else{last.end=range[1];last.text+=text;}
        }
        if(out.length)return out;
      }catch{/* Other MP4 data can contain the same letters. */}
    }
    end=start;
  }
  return [];
}
async function refreshList(){
  const rows=await request(db.transaction('recordings').objectStore('recordings').getAll());
  $('library').replaceChildren(...[sample,...rows.sort((a,b)=>b.created-a.created)].map(r=>new Option(r.title,r.id)));
  $('library').disabled=false;
}
async function showNotes(id){
  const notes=await request(db.transaction('notes').objectStore('notes').index('memo').getAll(id));
  if(current?.id!==id)return;
  $('notes').replaceChildren(...notes.map(n=>{const p=document.createElement('p');p.className='note';p.textContent=n.text;return p;}));
}
async function show(id){
  const version=++serial;
  const item=id===sample.id?sample:await request(db.transaction('recordings').objectStore('recordings').get(id));
  if(!item)return show(sample.id);
  const audio=id===sample.id?null:await request(db.transaction('audio').objectStore('audio').get(id));
  if(version!==serial)return;
  current=item;
  $('library').value=id;$('title').textContent=item.title;$('note').value='';
  $('audio').pause();if(objectURL)URL.revokeObjectURL(objectURL);
  objectURL=audio?URL.createObjectURL(audio.blob):null;
  $('audio').src=objectURL||'../garden-bells.m4a';
  $('passagesTitle').textContent=id===sample.id?'Listening guide':'Transcript';
  $('passages').replaceChildren();
  if(!item.segments.length)$('passages').textContent='This file has no readable embedded transcript. You can still play it and save notes.';
  for(const s of item.segments){
    const p=document.createElement('p'),b=document.createElement('button');p.className='passage';b.className='cue';
    b.textContent=Math.floor(s.start/60)+':'+String(Math.floor(s.start%60)).padStart(2,'0');
    b.onclick=()=>{$('audio').currentTime=s.start;$('audio').play().catch(()=>say('This browser could not play that audio format.'));};
    p.append(b,document.createTextNode(s.text.trim()));$('passages').append(p);
  }
  try{localStorage.setItem('memos-trial-focus',id);}catch{}
  await showNotes(id);
}
$('audio').onerror=()=>say('This browser could not decode the recording. Try an M4A export.');
$('library').onchange=()=>{say('');show($('library').value).catch(()=>say('Could not load this recording.'));};
$('file').onchange=async()=>{
  const file=$('file').files[0];if(!file)return;
  if(!db){say('Browser storage is unavailable. Try a regular browser window.');return;}
  $('file').disabled=true;say('Reading the file on this device…');
  try{
    const id=crypto.randomUUID(),segments=await appleGuide(file);
    const tx=db.transaction(['recordings','audio'],'readwrite');
    tx.objectStore('recordings').put({id,title:file.name,created:Date.now(),segments});
    tx.objectStore('audio').put({id,blob:file});await commit(tx);
    await refreshList();await show(id);say('Saved in this browser.');
  }catch{say('Could not save this file. Check available browser storage and try again.');}
  finally{$('file').value='';$('file').disabled=false;}
};
$('form').onsubmit=async e=>{
  e.preventDefault();const text=$('note').value.trim(),id=current?.id;if(!text||!id)return;
  try{
    const tx=db.transaction('notes','readwrite');tx.objectStore('notes').add({memo:id,text});await commit(tx);
    if(current.id===id){$('note').value='';await showNotes(id);say('Note saved on this device.');}
  }catch{say('The note could not be saved.');}
};
(async()=>{db=await database();await refreshList();let id=sample.id;
  try{id=localStorage.getItem('memos-trial-focus')||id;}catch{}
  await show(id);
})().catch(()=>say('Local storage is unavailable. Open this page in a regular browser window.'));
