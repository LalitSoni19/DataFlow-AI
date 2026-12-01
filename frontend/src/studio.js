import {icons} from './icons.js';

const pages = {overview:'Overview',explorer:'Data Explorer',analyst:'AI Analyst',sql:'SQL Workspace',pipelines:'Pipelines',quality:'Data Quality',settings:'Settings'};
const sub = {overview:'Sales performance and warehouse activity',explorer:'Inspect your analytical tables',analyst:'Ask questions grounded in your warehouse',sql:'Query approved reporting fields',pipelines:'Follow ingestion and transformation runs',quality:'Review validation results and rejected records',settings:'Your workspace connection'};
const esc = value => String(value ?? '—').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const fmt = value => value == null ? '—' : Number(value).toLocaleString(undefined,{maximumFractionDigits:2});
const button = (id,label,primary=false) => '<button type="button" id="'+id+'" class="'+(primary?'btn-glossy':'btn-obsidian')+'">'+esc(label)+'</button>';
const card = (title,body) => '<section class="obsidian-card card block reveal"><header><h2>'+esc(title)+'</h2></header>'+body+'</section>';
export function table(rows){
 if(!rows?.length)return '<p class="empty">No results available.</p>';
 const cols=Object.keys(rows[0]);
 return '<div class="scroll"><table><thead><tr>'+cols.map(c=>'<th>'+esc(c.replaceAll('_',' '))+'</th>').join('')+'</tr></thead><tbody>'+rows.map(row=>'<tr>'+cols.map(c=>'<td>'+esc(row[c])+'</td>').join('')+'</tr>').join('')+'</tbody></table></div>';
}
function download(name,content,type){
 const u=URL.createObjectURL(new Blob([content],{type})); const a=document.createElement('a');a.href=u;a.download=name;a.click();setTimeout(()=>URL.revokeObjectURL(u),1000);
}
function csv(rows){
 const cols=Object.keys(rows[0]||{}); const quote=v=>'"'+String(v??'').replace(/^[=+@-]/,"'$&").replaceAll('"','""')+'"';
 return [cols,...rows.map(row=>cols.map(c=>row[c]))].map(r=>r.map(quote).join(',')).join('\r\n');
}
const svg=(view,content,cls='chart')=>'<svg role="img" aria-label="Warehouse chart" class="'+cls+'" viewBox="'+view+'">'+content+'</svg>';
export function line(values,mini=false){
 if(!values.length)return '<p class="empty">No dated records.</p>';
 const nums=values.map(v=>Number(v.value)||0),low=Math.min(0,...nums),high=Math.max(...nums,low+1);
 const coords=nums.map((v,i)=>[10+i*460/Math.max(1,nums.length-1),140-(v-low)/(high-low)*125]);
 const path=coords.map((p,i)=>(i?'L':'M')+p.join(' ')).join(' ');
 return svg('0 0 480 155','<path d="'+path+' L'+coords.at(-1)[0]+' 150 L10 150Z" fill="#38bdf81a"/><path d="'+path+'" fill="none" stroke="#38bdf8" stroke-width="3" class="'+(mini?'sparkline-path':'chart-main-line')+'"/>'+coords.map(([x,y],i)=>'<circle cx="'+x+'" cy="'+y+'" r="4" fill="#38bdf8"><title>'+esc(values[i].label)+' · '+fmt(nums[i])+'</title></circle>').join(''),mini?'spark':'chart');
}
const colors=['#38bdf8','#2563eb','#8b5cf6','#d97757','#f59e0b','#10b981'];
export function donut(rows){
 const total=rows.reduce((n,r)=>n+Number(r.orders||0),0);
 if(!total)return '<p class="empty">Order counts unavailable.</p>';
 let offset=0;const rings=rows.map((r,i)=>{const pct=100*r.orders/total;const o=offset;offset+=pct;return '<circle data-segment="'+i+'" class="donut-slice" cx="60" cy="60" r="43" pathLength="100" fill="none" stroke="'+colors[i%6]+'" stroke-width="12" stroke-dasharray="'+pct+' '+(100-pct)+'" stroke-dashoffset="'+(-o)+'" transform="rotate(-90 60 60)"><title>'+esc(r.category)+' · '+fmt(r.orders)+'</title></circle>';});
 return '<div class="row">'+svg('0 0 120 120',rings.join('')+'<text id="donut-value" x="60" y="64" text-anchor="middle" fill="white" font-size="12">'+fmt(total)+'</text>','donut')+'<div class="legend">'+rows.map((r,i)=>'<button data-segment="'+i+'"><span style="color:'+colors[i%6]+'">●</span> '+esc(r.category)+' · '+fmt(r.orders)+'</button>').join('')+'</div></div>';
}

function answerChart(rows){
 const sample=rows[0]||{};
 const label=Object.keys(sample).find(k=>typeof sample[k]==='string');
 const value=Object.keys(sample).find(k=>typeof sample[k]==='number');
 if(!label||!value||rows.length<2)return '';
 const shown=rows.slice(0,8);
 const max=Math.max(1,...shown.map(r=>Math.abs(Number(r[value])||0)));
 return '<div class="answer-chart"><small>'+esc(value.replaceAll('_',' '))+'</small>'+shown.map(r=>'<div class="chart-row"><span>'+esc(r[label])+'</span><div class="bar"><i style="width:'+100*Math.abs(Number(r[value])||0)/max+'%"></i></div><span>'+fmt(r[value])+'</span></div>').join('')+'</div>';
}

export function mountStudio(root,{apiBase='', accessToken}={}){
 const ac=new AbortController();
 let viewEvents=new AbortController(), modalEvents=new AbortController();
 function on(el,name,fn){
  const scope=el?.closest?.('main,#currencies')?viewEvents:el?.closest?.('dialog')?modalEvents:ac;
  el?.addEventListener(name,fn,{signal:scope.signal});
 }
 const $=s=>root.querySelector(s); let data=null,metric='revenue',currency='',rowLimit=200,chat=[],sql='',result=[],preview='',working=false,lastRun=false,requestNumber=0;
 const reduced=matchMedia('(prefers-reduced-motion:reduce)');
 const observer=new IntersectionObserver(items=>items.forEach(i=>{if(i.isIntersecting){i.target.classList.add('in-view');observer.unobserve(i.target);}}));
 const page=()=>Object.hasOwn(pages,location.hash.slice(1))?location.hash.slice(1):'overview';
 async function api(path,opts={}){
  const url=new URL(apiBase+path,location.origin); if(currency)url.searchParams.set('currency',currency);
  const headers=new Headers(opts.headers);
  if(accessToken)headers.set('Authorization','Bearer '+await accessToken());
  const res=await fetch(url,{...opts,headers,signal:ac.signal,cache:'no-store'});
  if(!res.ok){let message='Request failed ('+res.status+').';try{const body=await res.json();if(typeof body.detail==='string')message=body.detail;}catch{}throw Error(message);}
  return res.headers.get('content-type')?.includes('json')?res.json():res.text();
 }
 function notify(msg){const n=document.createElement('div');n.className='toast';n.setAttribute('role','status');n.textContent=msg;root.append(n);setTimeout(()=>n.remove(),3600);}
 const bind=(id,fn)=>{const el=$('#'+id);on(el,'click',async()=>{if(el.disabled)return;el.disabled=true;try{await fn();}catch(e){notify(e.message);}finally{el.disabled=false;}});};
 root.innerHTML='<div id="scroll-progress"></div><div class="shell"><aside class="rail"><div class="brand"><b class="mark">D</b><div>DataFlow AI<small>Lakehouse Analytics Platform</small></div></div>'+button('closemenu','Close menu')+'<nav>'+Object.entries(pages).map(([id,label])=>'<a class="nav-item" href="#'+id+'">'+icons[id]+label+'</a>').join('')+'</nav><div class="environment">● &nbsp; Analytics workspace</div></aside><div class="content"><header class="toolbar"><div class="row">'+button('menu','☰')+'<div><h1></h1><p></p></div></div><div class="actions"><span id="currencies"></span>'+button('import','＋ Import Data',true)+'</div></header><main class="page"></main></div></div><dialog class="dialog"></dialog>';
 $('#menu').setAttribute('aria-label','Open navigation');$('#menu').classList.add('menubtn');$('#closemenu').classList.add('closemenu');
 bind('menu',()=>$('.rail').classList.add('open'));bind('closemenu',()=>$('.rail').classList.remove('open'));
 bind('import',openImport);
 on(window,'scroll',()=>{$('#scroll-progress').style.width=100*scrollY/Math.max(1,document.documentElement.scrollHeight-innerHeight)+'%';});
 on(root,'pointermove',e=>{const el=e.target.closest('.obsidian-card');if(!el||e.pointerType==='touch')return;const r=el.getBoundingClientRect();el.style.setProperty('--mouse-x',e.clientX-r.left+'px');el.style.setProperty('--mouse-y',e.clientY-r.top+'px');});
 on(window,'hashchange',()=>{render();window.scrollTo(0,0);});
 async function refresh(){const n=++requestNumber;const next=await api('/api/studio/overview');if(n!==requestNumber)return;data=next;render();}
 function stats(){
  const k=data.kpis||{},run=data.runs?.[0]||{};
  return '<div class="grid kpis">'+[['Revenue · '+data.currency,k.total_revenue],['Orders',k.total_orders],['Active customers',k.active_customers],['Acceptance (%)',run.quality_score]].map(([name,v],i)=>'<div class="obsidian-card card reveal" style="transition-delay:'+i*70+'ms"><span class="muted">'+esc(name)+'</span><div class="number" data-count="'+esc(v??'')+'">'+fmt(v)+'</div>'+(i<2?line(data.trend.map(r=>({label:r.year_month,value:r[i?'orders':'revenue']})),true):'')+'</div>').join('')+'</div>';
 }
 function overview(){return stats()+'<div class="grid pair">'+card('Monthly trend','<div class="actions">'+button('revenue','Revenue')+button('orders','Orders')+'</div>'+line(data.trend.map(r=>({value:r[metric],label:r.year_month})))+'<small>'+esc(data.trend[0]?.year_month||'')+' — '+esc(data.trend.at(-1)?.year_month||'')+'</small>')+card('Orders by category',donut(data.categories))+'</div>'+card('Recent pipeline executions',table(data.runs.slice(0,5)))+card('Top products',table(data.products))+card('Monthly reports','<div class="row"><select aria-label="Report month" id="month">'+data.months.map(x=>'<option>'+esc(x)+'</option>').join('')+'</select>'+button('report','Download monthly report')+'</div>');}
 function sqlView(){
  const choices=Object.keys(data.templates).map(name=>'<option>'+esc(name)+'</option>').join('');
  const limits=[50,100,200,500,1000].map(n=>'<option '+(n===rowLimit?'selected':'')+'>'+n+'</option>').join('');
  return card('Interactive SQL scratchpad','<div class="row"><label>Query template <select id="template"><option value="">Custom query</option>'+choices+'</select></label><label>Maximum rows <select id="row-limit">'+limits+'</select></label></div><label for="query">Approved analytical SQL</label><textarea id="query">'+esc(sql||'SELECT * FROM '+(data.tables[0]?.table||'analytics.fact_sales')+' LIMIT 10')+'</textarea><div class="row">'+button('run','Run query',true)+button('export','Download results')+'</div>')+card('Results',table(result));}
 function askView(){return card('AI Analyst',button('reset','New chat')+chat.map((m,i)=>'<article class="message"><span class="eyebrow">'+esc(m.role)+'</span><p class="editorial">'+esc(m.text)+'</p>'+(m.sql?'<details><summary>Generated SQL</summary><pre>'+esc(m.sql)+'</pre><button class="btn-obsidian" data-copy="'+i+'">Copy SQL</button></details>':'')+(m.rows?.length?answerChart(m.rows)+table(m.rows)+'<button class="btn-obsidian" data-answer="'+i+'">Download answer CSV</button>':'')+(m.source?'<small>'+esc(m.source)+'</small>':'')+'</article>').join('')+'<div class="chips">'+['What is total revenue?','Show top products','Show monthly revenue'].map(q=>'<button class="btn-obsidian" data-prompt="'+q+'">'+q+'</button>').join('')+'</div><form id="ask"><textarea id="question" required minlength="3" maxlength="1000" placeholder="Ask about your sales data" aria-label="Question"></textarea><button class="btn-glossy" '+(working?'disabled':'')+'>'+(working?'Analyzing…':'Ask your data')+'</button></form>');}
 function layers(active=false){const conduit=svg('0 0 80 8','<path class="conduit-particles" d="M0 4 H80" stroke="#d97757" stroke-width="2"/>','flow');return '<div class="layers '+(active?'conduit-fast':'')+'"><span class="layer">Bronze · Raw</span>'+conduit+'<span class="layer">Silver · Staging</span>'+conduit+'<span class="layer">Gold · Analytics</span></div>'; }
 function pipelines(){return card('Medallion flow',layers())+card('Pipeline runs',table(data.runs))+card('Restore an import',data.history.length?'<select id="history" aria-label="Previous import">'+data.history.map((x,i)=>'<option value="'+esc(x)+'">Import '+(data.history.length-i)+'</option>').join('')+'</select> '+button('restore','Restore as new version'):'No archived imports.');}
 function render(){
  viewEvents.abort();viewEvents=new AbortController();
  const id=page();$('.rail').classList.remove('open');$('.toolbar h1').textContent=pages[id];$('.toolbar p').textContent=sub[id];
  root.querySelectorAll('nav a').forEach(a=>a.classList.toggle('active',a.hash==='#'+id));
  const codes=data?.coverage?.map(x=>x.currency_code)||[];$('#currencies').innerHTML=codes.length?'<select aria-label="Reporting currency">'+codes.map(c=>'<option '+(c===data.currency?'selected':'')+'>'+esc(c)+'</option>').join('')+'</select>':'';
  on($('#currencies select'),'change',async e=>{currency=e.target.value;result=[];chat=[];try{await refresh();}catch(err){notify(err.message);}});
  let html;if(id==='settings')html=card('Workspace settings','<p>Warehouse · '+esc(data?.storage||'Connecting')+'</p><p>AI and database credentials are managed on the server.</p>');
  else if(!data)html=card('Opening workspace','Connecting to the analytics API…');
  else if(!data.ready)html=card('Start your workspace','<p>Import a sales export or build the sample warehouse to explore your first metrics.</p>'+button('sample','Build sample warehouse',true));
  else if(id==='overview')html=overview();else if(id==='analyst')html=askView();else if(id==='sql')html=sqlView();else if(id==='pipelines')html=pipelines();
  else if(id==='quality')html=card('Dataset validation',table(data.quality));
  else html=card('Lakehouse catalog',data.tables.map(t=>'<p><button class="btn-obsidian" data-table="'+esc(t.table)+'">'+esc(t.table)+'</button> '+esc(t.description)+'</p>').join(''));
  observer.disconnect();$('.page').innerHTML=html;root.querySelectorAll('.reveal').forEach(el=>observer.observe(el));
  root.querySelectorAll('[data-count]').forEach(el=>{if(reduced.matches||el.dataset.count==='')return;const end=Number(el.dataset.count),start=performance.now();function tick(now){if(!el.isConnected)return;const t=Math.min(1,(now-start)/1200);el.textContent=fmt(t===1?end:Math.round(end*(1-(1-t)**3)));if(t<1)requestAnimationFrame(tick);}requestAnimationFrame(tick);});
  if(lastRun&&id==='overview'&&!$('dialog').open){$('.page tbody tr')?.classList.add('row-highlight-new');lastRun=false;}
  root.querySelectorAll('[data-segment]').forEach(el=>{const highlight=()=>{const idx=Number(el.dataset.segment);$('#donut-value').textContent=fmt(data.categories[idx].orders);root.querySelectorAll('.donut-slice').forEach(s=>s.style.opacity=s.dataset.segment===String(idx)?1:.35);};const reset=()=>{$('#donut-value').textContent=fmt(data.categories.reduce((n,r)=>n+r.orders,0));root.querySelectorAll('.donut-slice').forEach(s=>s.style.opacity=1);};on(el,'mouseenter',highlight);on(el,'mouseleave',reset);on(el,'focus',highlight);on(el,'blur',reset);});
  if(id==='settings')showPrivacy();
  bind('sample',async()=>{await api('/api/studio/sample',{method:'POST'});await refresh();});
  for(const m of ['revenue','orders'])bind(m,()=>{metric=m;render();});
  bind('report',async()=>{const month=$('#month').value;if(month)download('sales-'+month+'.md',await api('/api/reports/monthly?month='+encodeURIComponent(month)),'text/markdown');});
  bind('restore',async()=>{await api('/api/studio/restore/'+$('#history').value,{method:'POST'});await refresh();notify('Restored as a new version.');});
  root.querySelectorAll('[data-table]').forEach(b=>on(b,'click',()=>{sql='SELECT * FROM '+b.dataset.table+' LIMIT 20';result=[];location.hash='sql';}));
  on($('#template'),'change',e=>{const text=data.templates[e.target.value];if(text)$('#query').value=sql=text;});
  on($('#query'),'input',e=>{sql=e.target.value;$('#template').value='';});
  on($('#row-limit'),'change',e=>{rowLimit=Number(e.target.value);});
  bind('run',async()=>{const selectedCurrency=currency;sql=$('#query').value;result=[];const r=await api('/api/studio/query',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({sql,limit:rowLimit})});if(currency===selectedCurrency){result=r.rows;render();}});
  bind('export',()=>{if(result.length)download('results.csv',csv(result),'text/csv');else notify('Run a query with results first.');});
  root.querySelectorAll('[data-copy]').forEach(b=>on(b,'click',async()=>{try{await navigator.clipboard.writeText(chat[b.dataset.copy].sql);notify('SQL copied.');}catch{notify('Select the SQL above to copy it.');}}));
  root.querySelectorAll('[data-answer]').forEach(b=>on(b,'click',()=>download('answer.csv',csv(chat[b.dataset.answer].rows),'text/csv')));
  bind('reset',()=>{if(!working){chat=[];render();}});
  on($('#ask'),'submit',async e=>{e.preventDefault();if(working)return;const question=$('#question').value.trim();if(!question)return;const thread=chat;working=true;chat.push({role:'You',text:question});render();try{const r=await api('/api/ask',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({question})});thread.push({role:'DataFlow AI',text:r.answer,sql:r.sql,rows:r.rows,source:[r.provider,...r.source_documents,r.warning].filter(Boolean).join(' · ')});}catch(err){notify(err.message);}finally{working=false;render();}});
  root.querySelectorAll('[data-prompt]').forEach(b=>on(b,'click',()=>{$('#question').value=b.dataset.prompt;$('#ask').requestSubmit();}));
 }
 async function showPrivacy(){
  const signal=viewEvents.signal;
  try {
   const access=await api('/api/privacy/capabilities');
   if(signal.aborted||!access.manage_customers)return;
   $('.page').insertAdjacentHTML('beforeend',card('Customer privacy',
    '<label>Customer ID <input id="customer-id" type="password" autocomplete="off"></label><p><label><input id="authorize" type="checkbox"> I am authorized to permanently anonymize this customer.</label></p>'+
    button('privacy-status','Check status')+' '+button('privacy-erase','Anonymize customer')+'<p role="status" id="privacy-result"></p>'));
   observer.observe($('.page').lastElementChild);
   for(const erase of [false,true])bind(erase?'privacy-erase':'privacy-status',async()=>{
    const customer=$('#customer-id').value.trim();
    if(!customer || (erase&&!$('#authorize').checked))throw Error('Enter a customer ID and confirm authorization before anonymizing.');
    const reply=await api('/api/privacy/customers/'+encodeURIComponent(customer)+(erase?'/delete':'/status'),erase?{method:'POST'}:{});
    if(signal.aborted)return;
    $('#privacy-result').textContent=erase||reply.is_anonymized?'Customer anonymized.':'Customer has active personal data.';
    $('#authorize').checked=false;
   });
  }catch(e){if(!signal.aborted)notify(e.message);}
 }
 function openImport(){
  modalEvents.abort();modalEvents=new AbortController();
  const d=$('dialog');preview='';d.innerHTML='<div class="row"><div><span class="eyebrow">Data Ingestion Studio</span><h2>Import into lakehouse</h2></div>'+button('dismiss','Close')+'</div><label class="drop">Drop files here or choose sales exports<input id="files" type="file" multiple accept=".csv,.tsv,.xlsx,.json,.jsonl,.parquet"></label><details><summary>Connect an HTTPS JSON source</summary><label>Source URL <input id="remote-url" type="url" placeholder="https://"></label><label>Optional bearer token <input id="remote-token" type="password" autocomplete="off"></label></details><div id="review" aria-live="polite"></div>'+button('reviewfiles','Preview import',true);
  d.setAttribute('aria-label','Data Ingestion Studio');d.showModal();on(d,'close',()=>{modalEvents.abort();d.replaceChildren();});bind('dismiss',()=>d.close());let files=[];
  const reset=next=>{files=Array.from(next);preview='';$('#review').textContent=files.map(f=>f.name).join(', ');};
  on($('#remote-url'),'input',()=>{preview='';$('#review').textContent='';});on($('#files'),'change',e=>reset(e.target.files));on($('.drop'),'dragover',e=>{e.preventDefault();$('.drop').classList.add('over');});on($('.drop'),'drop',e=>{e.preventDefault();$('.drop').classList.remove('over');reset(e.dataTransfer.files);});
  bind('reviewfiles',async()=>{const url=$('#remote-url').value.trim();if(!files.length&&!url)throw Error('Select files or enter an HTTPS source.');if(files.length&&url)throw Error('Review one source type at a time.');const form=new FormData();files.forEach(f=>form.append('files',f));const review=$('#review');review.innerHTML='<p>Reading selected files…</p><progress></progress>';let r;try{r=url?await api('/api/studio/preview-url',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({url,token:$('#remote-token').value||null})}):await api('/api/studio/preview',{method:'POST',body:form});}catch(e){review.textContent=e.message;throw e;}if(!d.open||review!==$('#review')||(!url && Array.from(form.getAll('files')).some((f,i)=>f!==files[i]))||url!==$('#remote-url').value.trim())return;preview=r.ticket;review.innerHTML='<h3>'+esc(r.model)+'</h3><p>'+esc(r.rows??r.files)+' '+(r.rows!=null?'rows reviewed':'source files')+(r.rejected!=null?' · '+esc(r.rejected)+' rejected':'')+'</p>'+Object.entries(r.mapping||{}).map(([k,v],i)=>'<span class="badge" style="animation-delay:'+i*70+'ms">'+esc(k)+' ← '+esc(v)+'</span>').join('')+'<p>'+button('publish','Publish reviewed files',true)+'</p>';
   bind('publish',async()=>{const ticket=preview;preview='';review.innerHTML=layers(true)+'<p>Publishing the reviewed files…</p><progress></progress>';let p;try{p=await api('/api/studio/publish/'+ticket,{method:'POST'});}catch(e){review.textContent=e.message;throw e;}lastRun=true;await refresh();if(!d.open||review!==$('#review'))return;review.innerHTML='<div class="success"><i class="ring burst-ring"></i> Warehouse updated · '+fmt(p.accepted)+' accepted rows</div>'+button('done','View updated dashboard',true);bind('done',()=>{d.close();location.hash='overview';render();});});
  });
 }
 render();refresh().catch(e=>{$('.page').innerHTML=card('Workspace unavailable','<p>'+esc(e.message)+'</p>'+button('retry','Reconnect'));$('.page .card').classList.add('in-view');bind('retry',refresh);});
 return ()=>{ac.abort();viewEvents.abort();modalEvents.abort();observer.disconnect();root.replaceChildren();};
}
