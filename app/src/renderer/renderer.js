'use strict';
// Fresh renderer: spreadsheet readers and comparison engine remain in the trusted main process.
const api = window.sravnenie;
const sides = { A: { file: null, model: null, products: [], matches: new Map(), imageSizes: [] }, B: { file: null, model: null, products: [], matches: new Map(), imageSizes: [] } };
const imageCache = new Map();
const pairCursor = { A: new Map(), B: new Map() };
const $ = (id) => document.getElementById(id);
let busy = false;
function status(text, ready = false) { $('status').textContent = text; $('status').parentElement.classList.toggle('ready', ready); }
function textValue(c) { const v = c?.v; return v == null ? '' : typeof v === 'object' ? String(v) : String(v); }
function productMap(side) { const m = new Map(); side.products.forEach((p,i)=>{const k=`${p.sheetIndex}:${p.row}`; if(!m.has(k))m.set(k,[]);m.get(k).push(i)});return m; }
async function openFile(key, path) {
  if (!path) return;
  status(`Читаю ${path.split(/[\\/]/).pop()}…`);
  const r = await api.invoke('openFile', {path, side:key});
  if (!r?.ok) { status(`Не удалось открыть файл: ${r?.error || 'неизвестная ошибка'}`); return; }
  for(const cacheKey of imageCache.keys())if(cacheKey.startsWith(`${key}:`))imageCache.delete(cacheKey);
  Object.assign(sides[key], {file:r.file,model:r.model,products:r.products,matches:new Map(),imageSizes:r.imageSizes||[]});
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
  const lazyImages=[];
  (side.model.sheets||[]).forEach((sh,si)=>{
    const imageRows=new Map();for(const im of sh.images||[]){if(!imageRows.has(im.row))imageRows.set(im.row,[]);imageRows.get(im.row).push(im)}
    const covered=new Set(),hiddenCols=new Set(sh.hiddenCols||[]);for(const m of sh.merges||[])for(let rr=m.r0;rr<=m.r1;rr++)for(let cc=m.c0;cc<=m.c1;cc++)if(rr!==m.r0||cc!==m.c0)covered.add(`${rr}:${cc}`);
    const visible=(sh.rows||[]).filter(row=>!row.hidden&&(row.cells?.some(c=>textValue(c).trim() || c.img?.length || (c.s||0)>0) || imageRows.has(row.r)));
    if(!visible.length)return;
    const section=document.createElement('section'); section.className='sheet-block';
    const caption=document.createElement('div'); caption.className='sheet-caption'; caption.textContent=sh.name || `Лист ${si+1}`;
    const count=document.createElement('span');count.textContent=`${visible.length.toLocaleString('ru-RU')} строк`;caption.append(count);section.append(caption);
    const table=document.createElement('table');table.className='sheet-table';
    const maxCol=Math.min(24,Math.max(0,...visible.flatMap(row=>[...(row.cells||[]).map(c=>c.c||0),...(imageRows.get(row.r)||[]).map(im=>im.col||0)])));
    const colgroup=document.createElement('colgroup');const numberCol=document.createElement('col');numberCol.style.width='35px';colgroup.append(numberCol);
    for(let c=0;c<=maxCol;c++){if(hiddenCols.has(c))continue;const col=document.createElement('col');const excelWidth=sh.colWidths?.[c]||sh.defaultColWidth||8.43;col.style.width=`${Math.max(35,Math.min(420,excelWidth*7.2))}px`;colgroup.append(col)}
    const actionCol=document.createElement('col');actionCol.style.width='100px';colgroup.append(actionCol);table.append(colgroup);
    for(const row of visible){
      const tr=document.createElement('tr');tr.dataset.row=`${si}:${row.r}`;if(row.height>0)tr.style.height=`${Math.max(20,Math.min(160,row.height*4/3))}px`;
      const ids=pmap.get(`${si}:${row.r}`)||[];
      if(ids.length){tr.classList.add('product-row');tr.id=`${key}-p-${ids[0]}`;}
      const num=document.createElement('td');num.className='row-no';num.textContent=String((row.r||0)+1);tr.append(num);
      const cellList=row.cells||[], anchors=imageRows.get(row.r)||[];const last=maxCol;
      const byCol=new Map(cellList.map(c=>[c.c,c]));
      for(let col=0;col<=last;col++){
        const c=byCol.get(col);if(hiddenCols.has(col)||covered.has(`${row.r}:${col}`))continue;
        const td=document.createElement('td');td.textContent=textValue(c);td.title=td.textContent;if(c?.mc)td.colSpan=c.mc+1;if(c?.mr)td.rowSpan=c.mr+1;
        const st=side.model.styles?.xfs?.[c?.s]; if(st){const font=st.font||{};const fill=st.fill||{};if(font.color)td.style.color=font.color;if(font.bold)td.style.fontWeight='700';if(font.italic)td.style.fontStyle='italic';if(font.size)td.style.fontSize=`${font.size}px`;if(fill.fg)td.style.backgroundColor=fill.fg;if(st.alignment?.horizontal)td.style.textAlign=st.alignment.horizontal;if(st.borders){for(const edge of ['left','right','top','bottom'])if(st.borders[edge]?.style)td.style[`border${edge[0].toUpperCase()}${edge.slice(1)}`]=`1px solid ${st.borders[edge].color||'#cbd3df'}`;}}
        for(const im of anchors.filter(x=>(x.col||0)===col)){const image=document.createElement('img');image.className='excel-image';image.alt='Фото товара';image.loading='lazy';const size=side.imageSizes[im.imgIndex]||[];if(size[0])image.style.maxWidth=`${Math.min(180,size[0])}px`;if(size[1])image.style.maxHeight=`${Math.min(110,size[1])}px`;td.append(image);lazyImages.push({image,index:im.imgIndex,side:key});}
        if(ids.length && side.products[ids[0]]?.name && td.textContent.trim()===side.products[ids[0]].name.trim())td.classList.add('product-name');
        tr.append(td);
      }
      if(ids.length){const td=document.createElement('td');td.className='action-cell';for(const id of ids){const hits=side.matches.get(id)||[];const b=document.createElement('button');b.className='match-action'+(hits.length?'':' none');b.textContent=hits.length?`${hits.length} пар · ${Math.round(hits[0].score*100)}%`:'—';b.title=hits.length>1?'Нажимайте повторно, чтобы перейти к следующей паре':'Показать найденную пару';b.disabled=!hits.length;b.addEventListener('click',()=>showMatches(key,id));td.append(b)}tr.append(td)}
      table.append(tr);
    }
    section.append(table);host.append(section);
  });
  const imageLookup=new Map(lazyImages.map(item=>[item.image,item]));
  const loadImage=async item=>{try{if(!imageCache.has(`${item.side}:${item.index}`))imageCache.set(`${item.side}:${item.index}`,api.invoke('getImage',{side:item.side,index:item.index}).then(r=>r?.dataUrl||''));const src=await imageCache.get(`${item.side}:${item.index}`);if(src)item.image.src=src;}catch(e){item.image.alt='Изображение недоступно';}};
  if(typeof IntersectionObserver==='function'){const observer=new IntersectionObserver(entries=>{for(const entry of entries)if(entry.isIntersecting){const item=imageLookup.get(entry.target);if(item)loadImage(item);observer.unobserve(entry.target)}},{root:host,rootMargin:'300px'});lazyImages.forEach(x=>observer.observe(x.image));}
  else lazyImages.forEach(loadImage);
}
async function compare(){
  const a=sides.A,b=sides.B;if(!a.file||!b.file){status('Загрузите оба прайс-листа');return}
  if(busy)return;busy=true;status('Сравниваю названия товаров…');
  try{
    const t=Math.max(0,Math.min(100,Number($('threshold').value)||0))/100;
    const r=await api.invoke('match',{threshold:t});if(!r?.ok)throw Error(r?.error||'Ошибка сопоставления');
    const mapList=list=>new Map((list||[]).map(x=>[x.index,x.matches||[]]));a.matches=mapList(r.forward);b.matches=mapList(r.backward);
    pairCursor.A.clear();pairCursor.B.clear();renderSide('A');renderSide('B');
    $('summary-count').textContent=`${r.pairs.toLocaleString('ru-RU')} пар найдено`;
    $('summary-detail').textContent=`Порог совпадения — ${Math.round(t*100)}%`;
    status(`Сравнение завершено · ${r.pairs.toLocaleString('ru-RU')} пар · ${r.ms||0} мс`,true);
  }catch(e){status(`Ошибка сравнения: ${e.message}`)}finally{busy=false}
}
function showMatches(from,id){
  const side=sides[from],otherKey=from==='A'?'B':'A',other=sides[otherKey],matches=side.matches.get(id)||[];
  if(!matches.length)return;
  const current=pairCursor[from].get(id)??-1;const position=(current+1)%matches.length;pairCursor[from].set(id,position);
  const best=matches[position],target=other.products[best.index];if(!target)return;
  document.querySelectorAll('.target-row').forEach(x=>x.classList.remove('target-row'));
  const el=document.getElementById(`${otherKey}-p-${best.index}`);if(el){el.classList.add('target-row');el.scrollIntoView?.({behavior:'smooth',block:'center',inline:'center'});}
  const source=side.products[id];status(`Пара ${position+1} из ${matches.length} · ${Math.round(best.score*100)}%: ${source.name} ↔ ${target.name}`,true);
}
$('recompare').addEventListener('click',compare);$('threshold').addEventListener('change',()=>{if(sides.A.file&&sides.B.file)compare()});
$('export').addEventListener('click',async()=>{if(!sides.A.file||!sides.B.file){status('Сначала загрузите оба файла');return}const r=await api.invoke('exportCsv',{threshold:Math.max(0,Math.min(100,Number($('threshold').value)||0))/100});if(r?.ok)status(`CSV сохранён: ${r.path}`,true);else if(!r?.canceled)status(`Ошибка экспорта: ${r?.error||'неизвестная ошибка'}`)});
for(const key of ['A','B']){
  const input=$(`file${key}`);$(`open${key}`).addEventListener('click',()=>input.click());input.addEventListener('change',async()=>{const f=input.files?.[0];if(f)await openFile(key,api.getPathForFile(f));input.value=''});
  const drop=$(`drop${key}`);drop.addEventListener('dragover',e=>{e.preventDefault();drop.classList.add('drag')});drop.addEventListener('dragleave',()=>drop.classList.remove('drag'));drop.addEventListener('drop',async e=>{e.preventDefault();drop.classList.remove('drag');const f=e.dataTransfer.files?.[0];if(f)await openFile(key,api.getPathForFile(f))});
}
api.ready?.().then(r=>{for(const [i,path] of (r?.preload||[]).entries())openFile(i?'B':'A',path)});
