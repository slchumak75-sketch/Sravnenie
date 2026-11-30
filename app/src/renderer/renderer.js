'use strict';
// Fresh renderer: spreadsheet readers and comparison engine remain in the trusted main process.
const api = window.sravnenie;
const sides = { A: { file: null, model: null, products: [], matches: new Map() }, B: { file: null, model: null, products: [], matches: new Map() } };
const $ = (id) => document.getElementById(id);
let busy = false;
function status(text, ready = false) { $('status').textContent = text; $('status').parentElement.classList.toggle('ready', ready); }
function esc(s) { return String(s ?? '').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c])); }
function textValue(c) { const v = c?.v; return v == null ? '' : typeof v === 'object' ? String(v) : String(v); }
function productMap(side) { const m = new Map(); side.products.forEach((p,i)=>{const k=`${p.sheetIndex}:${p.row}`; if(!m.has(k))m.set(k,[]);m.get(k).push(i)});return m; }
async function chooseFile(key) {
  const r = await api.invoke('pickFile', {}); if (r?.ok) await openFile(key, r.path);
}
async function openFile(key, path) {
  if (!path) return;
  status(`Читаю ${path.split(/[\\/]/).pop()}…`);
  const r = await api.invoke('openFile', {path, side:key});
  if (!r?.ok) { status(`Не удалось открыть файл: ${r?.error || 'неизвестная ошибка'}`); return; }
  Object.assign(sides[key], {file:r.file,model:r.model,products:r.products,matches:new Map()});
  $(`meta${key}`).textContent = `${r.file.name} · ${r.products.length.toLocaleString('ru-RU')} позиций`;
  $(`drop${key}`).classList.add('loaded');
  renderSide(key);
  $('summary-count').textContent = sides.A.file && sides.B.file ? 'Файлы загружены' : 'Загружен один файл';
  $('summary-detail').textContent = sides.A.file && sides.B.file ? 'Можно запускать сравнение' : 'Выберите второй прайс-лист';
  if(sides.A.file && sides.B.file) await compare(); else status('Файл загружен — выберите второй прайс');
}
function renderSide(key) {
  const side=sides[key], host=$(`sheet${key}`); host.replaceChildren();
  if(!side.model) return;
  const pmap=productMap(side);
  (side.model.sheets||[]).forEach((sh,si)=>{
    const visible=(sh.rows||[]).filter(row=>row.cells?.some(c=>textValue(c).trim() || c.img?.length));
    if(!visible.length)return;
    const section=document.createElement('section'); section.className='sheet-block';
    const caption=document.createElement('div'); caption.className='sheet-caption'; caption.textContent=sh.name || `Лист ${si+1}`;
    const count=document.createElement('span');count.textContent=`${visible.length.toLocaleString('ru-RU')} строк`;caption.append(count);section.append(caption);
    const table=document.createElement('table');table.className='sheet-table';
    for(const row of visible){
      const tr=document.createElement('tr');tr.dataset.row=`${si}:${row.r}`;
      const ids=pmap.get(`${si}:${row.r}`)||[];
      if(ids.length){tr.classList.add('product-row');tr.id=`${key}-p-${ids[0]}`;}
      const num=document.createElement('td');num.className='row-no';num.textContent=String((row.r||0)+1);tr.append(num);
      const cellList=row.cells||[];const last=Math.min(24,Math.max(...cellList.map(c=>c.c||0),0));
      const byCol=new Map(cellList.map(c=>[c.c,c]));
      for(let col=0;col<=last;col++){
        const c=byCol.get(col); if(c?.mcRaw && c.mcRaw>1) continue;
        const td=document.createElement('td');td.textContent=textValue(c);td.title=td.textContent;
        const st=side.model.styles?.xfs?.[c?.s]; if(st){const font=st.font||{};const fill=st.fill||{};if(font.color)td.style.color=font.color;if(font.bold)td.style.fontWeight='700';if(font.italic)td.style.fontStyle='italic';if(font.size)td.style.fontSize=`${font.size}px`;if(fill.fg)td.style.backgroundColor=fill.fg;if(st.alignment?.horizontal)td.style.textAlign=st.alignment.horizontal;if(st.borders){for(const edge of ['left','right','top','bottom'])if(st.borders[edge]?.style)td.style[`border${edge[0].toUpperCase()}${edge.slice(1)}`]=`1px solid ${st.borders[edge].color||'#cbd3df'}`;}}
        if(ids.length && side.products[ids[0]]?.name && td.textContent.trim()===side.products[ids[0]].name.trim())td.classList.add('product-name');
        tr.append(td);
      }
      if(ids.length){const td=document.createElement('td');td.className='action-cell';for(const id of ids){const hits=side.matches.get(id)||[];const b=document.createElement('button');b.className='match-action'+(hits.length?'':' none');b.textContent=hits.length?`${hits.length} пар · ${Math.round(hits[0].score*100)}%`:'—';b.disabled=!hits.length;b.addEventListener('click',()=>showMatches(key,id));td.append(b)}tr.append(td)}
      table.append(tr);
    }
    section.append(table);host.append(section);
  });
}
async function compare(){
  const a=sides.A,b=sides.B;if(!a.file||!b.file){status('Загрузите оба прайс-листа');return}
  if(busy)return;busy=true;status('Сравниваю названия товаров…');
  try{
    const t=Math.max(0,Math.min(100,Number($('threshold').value)||0))/100;
    const r=await api.invoke('match',{threshold:t});if(!r?.ok)throw Error(r?.error||'Ошибка сопоставления');
    const mapList=list=>new Map((list||[]).map(x=>[x.index,x.matches||[]]));a.matches=mapList(r.forward);b.matches=mapList(r.backward);
    renderSide('A');renderSide('B');
    $('summary-count').textContent=`${r.pairs.toLocaleString('ru-RU')} пар найдено`;
    $('summary-detail').textContent=`Порог совпадения — ${Math.round(t*100)}%`;
    status(`Сравнение завершено · ${r.pairs.toLocaleString('ru-RU')} пар · ${r.ms||0} мс`,true);
  }catch(e){status(`Ошибка сравнения: ${e.message}`)}finally{busy=false}
}
function showMatches(from,id){
  const side=sides[from],otherKey=from==='A'?'B':'A',other=sides[otherKey],matches=side.matches.get(id)||[];
  if(!matches.length)return;
  const best=matches[0],target=other.products[best.index];if(!target)return;
  document.querySelectorAll('.target-row').forEach(x=>x.classList.remove('target-row'));
  const el=document.getElementById(`${otherKey}-p-${best.index}`);if(el){el.classList.add('target-row');el.scrollIntoView?.({behavior:'smooth',block:'center',inline:'center'});}
  const source=side.products[id];status(`Совпадение ${Math.round(best.score*100)}%: ${source.name} ↔ ${target.name}`,true);
}
$('recompare').addEventListener('click',compare);$('threshold').addEventListener('change',()=>{if(sides.A.file&&sides.B.file)compare()});
$('export').addEventListener('click',async()=>{if(!sides.A.file||!sides.B.file){status('Сначала загрузите оба файла');return}const r=await api.invoke('exportCsv',{threshold:Math.max(0,Math.min(100,Number($('threshold').value)||0))/100});if(r?.ok)status(`CSV сохранён: ${r.path}`,true);else if(!r?.canceled)status(`Ошибка экспорта: ${r?.error||'неизвестная ошибка'}`)});
for(const key of ['A','B']){
  const input=$(`file${key}`);$(`open${key}`).addEventListener('click',()=>input.click());input.addEventListener('change',async()=>{const f=input.files?.[0];if(f)await openFile(key,api.getPathForFile(f));input.value=''});
  const drop=$(`drop${key}`);drop.addEventListener('dragover',e=>{e.preventDefault();drop.classList.add('drag')});drop.addEventListener('dragleave',()=>drop.classList.remove('drag'));drop.addEventListener('drop',async e=>{e.preventDefault();drop.classList.remove('drag');const f=e.dataTransfer.files?.[0];if(f)await openFile(key,api.getPathForFile(f))});
}
api.ready?.().then(r=>{for(const [i,path] of (r?.preload||[]).entries())openFile(i?'B':'A',path)});
