"""The read-only listening page for one saved remix."""
from html import escape

def page(mix, key):
    def stamp(t):
        return f"{int(t)//60}:{int(t)%60:02d}"
    rows = []
    for c in mix["clips"]:
        rows.append(f'<li><button data-offset="{float(c["offset"])}" data-start="{float(c["start"])}" data-length="{float(c["duration"])}"><b>{escape(c["title"])}</b> · {stamp(c["start"])}–{stamp(c["end"])}</button><p>{escape(c["text"])}</p></li>')
    template = """<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Memos · Listen</title><style>body{max-width:45rem;margin:2rem auto;padding:0 1.2rem;color:#263323;background:#f6f5ee;font:17px/1.5 system-ui,sans-serif}h1{font:normal 2.5rem Georgia,serif}audio{width:100%}li{margin:1rem 0}button{background:transparent;color:#245737;border:0;padding:0;text-align:left;font:inherit;text-decoration:underline;cursor:pointer}li p{margin:.2rem 0}button[aria-current=true]{color:#172714;background:#dce8d3}#player{position:sticky;top:0;background:#f6f5ee;padding:.7rem 0;border-bottom:1px solid #c7cbbf}</style></head><body><main><header>Memos / Listening room</header><h1>TITLE</h1><section id="player"><audio controls preload="metadata" src="/mix-audio?key=KEY"></audio><div id="position"></div></section><ol>ROWS</ol></main><script>
const a=document.querySelector('audio'),bs=[...document.querySelectorAll('li button')],label=document.querySelector('#position');
const time=t=>Math.floor(t/60)+':'+String(Math.floor(t%60)).padStart(2,'0');
function update(){const b=bs.filter(x=>+x.dataset.offset<=a.currentTime).pop()||bs[0];if(!b)return;for(const x of bs)x.setAttribute('aria-current',String(x===b));label.textContent=b.querySelector('b').textContent+' · Source '+time(+b.dataset.start+a.currentTime-(+b.dataset.offset))+' / '+time(+b.dataset.length);}
for(const b of bs)b.onclick=()=>{a.currentTime=+b.dataset.offset;a.play().catch(()=>a.focus());};a.ontimeupdate=update;update();
</script></body></html>"""
    return template.replace("KEY",key).replace("ROWS","".join(rows)).replace("TITLE",escape(mix["prompt"]),1).encode()
