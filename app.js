'use strict';
const $=id=>document.getElementById(id);
const state={data:null,busy:false,worker:null,id:0,plot:null,plotMeta:null,ready:false,previewUrl:null,groupFilter:null,chipsExpanded:false,lastResult:null};
const controls=['analysis-controls','plot-controls'];
const names={
  descriptive:'描述單一數值欄位的分布，SD 採樣本標準差。',
  welch:'兩個獨立組別的平均值比較（雙尾），不要求等變異；可從多組資料選兩組。',
  mannwhitney:'兩個獨立組別的無母數比較（雙尾），不要求常態分布，適合偏態或含離群值資料。',
  anova:'比較兩組以上獨立樣本平均值，為傳統等變異單因子 ANOVA。可勾選納入比較的組別。',
  kruskal:'比較兩組以上獨立樣本的無母數檢定（Kruskal-Wallis），不要求常態或等變異。',
  chi:'比較兩個類別變項的獨立性，採無 Yates 校正的 Pearson χ²（2×2 同步計算 Fisher 精確檢定）。',
  pearson:'以完整配對資料計算雙尾 Pearson r 及 p 值。',
  spearman:'以完整配對資料計算雙尾 Spearman ρ，對偏態與極端離群值較具穩健性。'
};
const twoGroupMethods=['welch','mannwhitney'];
const multiGroupMethods=['anova','kruskal'];
const groupMethods=[...twoGroupMethods,...multiGroupMethods];

function el(tag,text,cls){const e=document.createElement(tag);if(text!==undefined)e.textContent=text;if(cls)e.className=cls;return e;}
function msg(text='',bad=false){const e=$('global-message');e.textContent=text;e.hidden=!text;e.classList.toggle('bad',bad);}
function runtime(text,kind){$('runtime-status').textContent=text;$('runtime-dot').className='dot '+kind;}
function busy(v){
  state.busy=v;
  for(const c of controls)$(c).disabled=v||!state.data;
  for(const c of ['file-input','demo','reset-data','sheet'])$(c).disabled=v;
  for(const c of ['download-png','download-svg'])$(c).disabled=v||!state.plot;
}
function ask(request,bytes,fontBytes){return new Promise((resolve,reject)=>{
  if(!state.worker){state.worker=new Worker('worker.js');}
  const w=state.worker,id=++state.id;
  function cleanup(){w.removeEventListener('message',receive);w.removeEventListener('error',fail);}
  function fail(e){cleanup();w.terminate();state.worker=null;state.ready=false;runtime('統計引擎啟動失敗','error');reject(Error(e.message||'無法啟動運算。'));}
  function receive({data:m}){
    if(m.type==='status'){runtime(m.text,m.ready?'':'busy');if(m.ready)state.ready=true;return;}
    if(m.id!==id)return;
    cleanup();
    if(m.type==='error'){
      if(m.uninitialized){w.terminate();state.worker=null;state.ready=false;runtime('啟動失敗，請檢查網路後重試','error');}
      else runtime('統計引擎就緒','');
      reject(Error(m.message));
    }else{runtime('統計引擎就緒','');resolve(m.result);}
  }
  w.addEventListener('message',receive);w.addEventListener('error',fail);
  runtime(state.ready?'正在運算…':'正在啟動統計引擎…','busy');
  const transfer=[bytes,fontBytes].filter(Boolean);
  w.postMessage({id,request,bytes,fontBytes},transfer);
});}

function optionList(id,items,prefer){
  const s=$(id),old=prefer!==undefined?prefer:s.value;
  s.replaceChildren();
  for(const a of items){
    const v=typeof a==='string'?a:a.value;
    const o=el('option',typeof a==='string'?a:a.label);
    o.value=v;s.append(o);
  }
  if(items.length===0){const o=el('option','沒有符合條件的欄位');o.value='';s.append(o);}
  if(old&&[...s.options].some(o=>o.value===old))s.value=old;
}

const numeric=c=>c.numeric&&c.valid>0;
const categorical=c=>c.valid>0&&c.unique>=2&&c.unique<=50;
const plotCat=c=>c.valid>0&&c.unique>=1&&c.unique<=30;

function columns(filter=()=>true,preferNonNumeric=false){
  let list=(state.data?.columns||[]).filter(filter);
  if(preferNonNumeric){
    list=[...list.filter(c=>!c.numeric),...list.filter(c=>c.numeric)];
  }
  return list.map(c=>({value:c.name,label:c.name+(c.numeric?' · 數值':' · 類別')}));
}

function getCol(name){return state.data?.columns.find(c=>c.name===name);}

function groupOptions(){
  const c=getCol($('y').value),vals=c?.categories||[],counts=c?.counts||{};
  const items=vals.map(v=>({value:v,label:counts[v]!==undefined?`${v} (n=${counts[v]})`:v}));
  optionList('group-a',items);optionList('group-b',items);
  if(vals.length>1&&$('group-a').value===$('group-b').value){
    $('group-b').value=vals.find(v=>v!==$('group-a').value);
  }
}

function renderMultiGroups(){
  const m=$('method').value,wrap=$('multi-group-wrap'),list=$('multi-group-list');
  const show=multiGroupMethods.includes(m)&&!!state.data;
  wrap.hidden=!show;
  if(!show){list.replaceChildren();return;}
  const c=getCol($('y').value),vals=c?.categories||[],counts=c?.counts||{};
  list.replaceChildren();
  for(const v of vals){
    const n=counts[v]??0;
    const lbl=el('label',undefined,'group-chip'+(n<2?' low-n':''));
    const cb=document.createElement('input');
    cb.type='checkbox';cb.value=v;cb.checked=n>=2;
    cb.addEventListener('change',clearResult);
    lbl.append(cb,document.createTextNode(`${v} (n=${n})`));
    list.append(lbl);
  }
}

function selectedMultiGroups(){
  return [...$('multi-group-list').querySelectorAll('input[type=checkbox]:checked')].map(i=>i.value);
}

function analysisFields(){
  const m=$('method').value;
  const desc=m==='descriptive',group=groupMethods.includes(m),isChi=m==='chi';
  $('method-note').textContent=names[m];
  $('x-label').firstChild.textContent=isChi?'第一個類別欄位':(m==='pearson'||m==='spearman')?'第一個數值欄位':'數值欄位';
  $('y-label').hidden=desc;
  $('y-label').firstChild.textContent=group?'分組欄位':isChi?'第二個類別欄位':'第二個數值欄位';

  const xItems=columns(isChi?categorical:numeric,isChi);
  const oldX=$('x').value;
  const xPrefer=isChi&&getCol(oldX)?.numeric&&xItems.some(i=>!getCol(i.value)?.numeric)?'':undefined;
  optionList('x',xItems,xPrefer);

  const yNeedsCat=group||isChi;
  const yItems=columns(yNeedsCat?categorical:numeric,yNeedsCat).filter(c=>c.value!==$('x').value);
  const oldY=$('y').value;
  const yPrefer=yNeedsCat&&getCol(oldY)?.numeric&&yItems.some(i=>!getCol(i.value)?.numeric)?'':undefined;
  optionList('y',yItems,yPrefer);

  const isTwo=twoGroupMethods.includes(m);
  for(const id of ['group-a-label','group-b-label'])$(id).hidden=!isTwo;
  if(isTwo)groupOptions();
  renderMultiGroups();
}

function updateGroupFilterUI(){
  const f=state.groupFilter;
  const show=!!(f&&['box','violin','bar'].includes($('plot-type').value)&&$('plot-x').value===f.x&&($('plot-type').value==='bar'||$('plot-y').value===f.y));
  $('welch-filter-label').hidden=!show;
  if(show)$('welch-filter-text').textContent=`只繪製剛才分析所選的 ${f.groups.length} 個組別`;
}

function plotFields(x,y){
  const t=$('plot-type').value;
  const cat=['box','violin','bar'].includes(t),hasY=['box','violin','scatter'].includes(t);
  $('plot-x-label').firstChild.textContent=cat?'X 軸（類別欄位）':'X 軸（數值欄位）';
  $('plot-y-label').hidden=!hasY;
  $('plot-order-label').hidden=!cat;
  $('show-points-label').hidden=!['box','violin'].includes(t);

  const xItems=columns(cat?plotCat:numeric,cat);
  const oldX=$('plot-x').value;
  const xPrefer=x!==undefined?x:(cat&&getCol(oldX)?.numeric&&xItems.some(i=>!getCol(i.value)?.numeric)?'':undefined);
  optionList('plot-x',xItems,xPrefer);
  optionList('plot-y',columns(numeric).filter(c=>c.value!==$('plot-x').value),y);
  updateGroupFilterUI();
}

function fmt(v){
  if(v===null||v===undefined)return '—';
  if(typeof v!=='number')return String(v);
  if(v!==0&&(Math.abs(v)<.0001||Math.abs(v)>=1e6))return v.toExponential(2);
  return Number.isInteger(v)?String(v):String(+v.toPrecision(4));
}

function table(headers,rows){
  const wrap=el('div',undefined,'table-wrap');
  wrap.tabIndex=0;wrap.setAttribute('aria-label','統計結果資料表');
  const t=el('table'),head=el('thead'),tr=el('tr');
  const numCols=headers.map((_,ci)=>rows.some(r=>typeof r[ci]==='number'));
  headers.forEach((h,ci)=>{const th=el('th',h,numCols[ci]?'num':'');th.scope='col';tr.append(th);});
  head.append(tr);t.append(head);
  const body=el('tbody');
  for(const row of rows){
    const line=el('tr');
    row.forEach((item,ci)=>line.append(el('td',fmt(item),numCols[ci]?'num':'')));
    body.append(line);
  }
  t.append(body);wrap.append(t);return wrap;
}

function renderChips(){
  const d=state.data;
  if(!d)return;
  const cols=d.columns,limit=10,many=cols.length>limit;
  $('column-bar').hidden=!many;
  if(many){
    const emptyCount=cols.filter(c=>c.valid===0).length;
    $('column-bar-label').textContent=`共 ${cols.length} 欄${emptyCount?`（其中 ${emptyCount} 欄全缺失，已自動從分析選單排除）`:''}`;
    $('column-toggle').textContent=state.chipsExpanded?'收合欄位清單':`展開全部 ${cols.length} 欄`;
  }
  const shown=many&&!state.chipsExpanded?cols.slice(0,limit):cols;
  $('column-info').replaceChildren(...shown.map(c=>{
    const typeLabel=c.valid===0?'全缺失':(c.numeric?'數值':'類別');
    return el('span',`${c.name}｜${typeLabel}｜缺失 ${c.missing}`,'chip'+(c.valid===0?' empty-col':''));
  }));
}

function renderData(d){
  state.data=d;state.chipsExpanded=false;
  $('file-info').hidden=false;
  $('filename').textContent=d.name;
  $('data-summary').textContent=`${d.rows.toLocaleString()} 列 · ${d.columns.length} 欄 · ${d.missing.toLocaleString()} 格缺失值`;
  $('sheet-label').hidden=d.sheets.length===0;
  optionList('sheet',d.sheets,d.sheet);
  renderChips();
  const tab=table(d.columns.map(c=>c.name),d.preview).firstChild;
  $('preview').replaceChildren(...tab.children);
  analysisFields();plotFields();clearResult();clearPlot();
}

function clearResult(){
  state.groupFilter=null;state.lastResult=null;updateGroupFilterUI();
  $('results').replaceChildren(empty('等待分析','載入資料並執行檢定，結果將顯示於此。'));
}
function empty(title,body){const box=el('div',undefined,'empty');box.append(el('span',title),el('p',body));return box;}

function clearPlot(){
  state.plot=null;state.plotMeta=null;
  if(state.previewUrl)URL.revokeObjectURL(state.previewUrl);
  state.previewUrl=null;
  $('plot-panel').classList.remove('stale');
  $('plot-stale').hidden=true;
  $('plot-panel').querySelector('.empty').hidden=false;
  $('plot-image').hidden=true;$('plot-image').removeAttribute('src');
  $('plot-meta').textContent='生成圖表後即可下載。';
  $('download-png').disabled=true;$('download-svg').disabled=true;
}

function markPlotStale(){
  if(!state.plot)return;
  $('plot-panel').classList.add('stale');
  $('plot-stale').hidden=false;
}

async function loadFile(file){
  if(state.busy)return;
  if(!/\.(csv|tsv|xlsx|xls)$/i.test(file.name)){msg('請選擇 CSV、TSV 或 Excel 檔案。',true);return;}
  if(file.size>20*1024*1024){msg('檔案超過 20 MB，請縮小資料範圍。',true);return;}
  busy(true);msg('載入資料中。首次啟動會下載科學運算套件，請保留此頁面。');
  try{
    const data=await ask({op:'load',name:file.name},await file.arrayBuffer());
    renderData(data);
    msg('資料已匯入，可選擇統計分析或生成圖表。');
  }catch(e){msg('匯入失敗：'+e.message,true);}
  finally{busy(false);}
}

$('file-input').addEventListener('change',e=>{const file=e.target.files[0];if(file)loadFile(file);e.target.value='';});
$('demo').addEventListener('click',async()=>{
  if(state.busy)return;
  try{const r=await fetch('sample.csv');if(!r.ok)throw Error('無法載入範例檔');await loadFile(new File([await r.blob()],'sample.csv',{type:'text/csv'}));}
  catch(e){msg(e.message,true);}
});
$('column-toggle').addEventListener('click',()=>{state.chipsExpanded=!state.chipsExpanded;renderChips();});
$('groups-valid').addEventListener('click',()=>{
  const c=getCol($('y').value),counts=c?.counts||{};
  for(const cb of $('multi-group-list').querySelectorAll('input[type=checkbox]'))cb.checked=(counts[cb.value]??0)>=2;
  clearResult();
});
$('groups-all').addEventListener('click',()=>{
  for(const cb of $('multi-group-list').querySelectorAll('input[type=checkbox]'))cb.checked=true;
  clearResult();
});

const dz=$('dropzone');
for(const ev of ['dragenter','dragover'])dz.addEventListener(ev,e=>{e.preventDefault();if(!state.busy)dz.classList.add('drag');});
for(const ev of ['dragleave','drop'])dz.addEventListener(ev,e=>{e.preventDefault();dz.classList.remove('drag');});
dz.addEventListener('drop',e=>{if(e.dataTransfer.files.length)loadFile(e.dataTransfer.files[0]);});

$('reset-data').addEventListener('click',async()=>{
  if(state.busy)return;
  if(state.worker&&state.ready){
    busy(true);
    try{await ask({op:'clear'});}catch{}
    busy(false);
  }else if(state.worker){
    state.worker.terminate();state.worker=null;state.ready=false;
    runtime('尚未啟動統計引擎','idle');
  }
  state.data=null;$('file-info').hidden=true;
  clearResult();clearPlot();analysisFields();plotFields();busy(false);
  msg('資料已清除（統計引擎保持就緒，可直接匯入下一份檔案）。');
});

$('sheet').addEventListener('change',async()=>{
  if(state.busy)return;
  const sheet=$('sheet').value,old=state.data.sheet;
  busy(true);msg('正在切換工作表…');
  try{renderData(await ask({op:'sheet',sheet}));msg('工作表已切換。');}
  catch(e){$('sheet').value=old;msg('切換失敗：'+e.message,true);}
  finally{busy(false);}
});

$('method').addEventListener('change',()=>{analysisFields();clearResult();});
$('x').addEventListener('change',()=>{analysisFields();clearResult();});
$('y').addEventListener('change',()=>{groupOptions();renderMultiGroups();clearResult();});
for(const id of ['group-a','group-b','missing','alpha'])$(id).addEventListener('change',clearResult);

async function copyText(text,btn,doneLabel){
  try{
    await navigator.clipboard.writeText(text);
    const old=btn.textContent;btn.textContent=doneLabel;
    setTimeout(()=>{btn.textContent=old;},1800);
  }catch{msg('瀏覽器不允許自動複製，請手動選取內容。',true);}
}

function tablesToTsv(tables){
  return tables.map(t=>[t.title,t.headers.join('\t'),...t.rows.map(r=>r.map(fmt).join('\t'))].join('\n')).join('\n\n');
}

function showResult(r){
  state.lastResult=r;
  const c=el('div',undefined,'result-content');
  const head=el('div',undefined,'result-head');
  head.append(el('h4',r.title));
  const actions=el('div',undefined,'result-actions');
  if(r.summary){
    const b1=el('button','複製摘要','copy-btn');b1.type='button';
    b1.addEventListener('click',()=>copyText(r.summary,b1,'已複製摘要'));
    actions.append(b1);
  }
  if(r.tables.length){
    const b2=el('button','複製表格','copy-btn');b2.type='button';
    b2.addEventListener('click',()=>copyText(tablesToTsv(r.tables),b2,'已複製表格'));
    actions.append(b2);
  }
  head.append(actions);
  c.append(head,el('p',`有效樣本 n = ${r.n} · 排除缺失 ${r.removed} 列${r.excluded?` · 排除未選組別 ${r.excluded} 列`:''}${r.p!==null?` · α = ${r.alpha}`:''}`,'summary-line'));
  const grid=el('div',undefined,'metrics');
  for(const [k,v] of r.metrics){
    const card=el('div',undefined,'metric');
    card.append(el('span',k),el('strong',fmt(v)));
    grid.append(card);
  }
  c.append(grid);
  if(r.p!==null)c.append(el('p',r.p<r.alpha?'p < α：在設定顯著水準下拒絕虛無假設。':'p ≥ α：證據不足以拒絕虛無假設；不代表證明無差異或無關聯。'));
  for(const t of r.tables){c.append(el('h4',t.title),table(t.headers,t.rows));}
  if(r.notes.length){const ul=el('ul',undefined,'warning-list');for(const n of r.notes)ul.append(el('li',n));c.append(ul);}
  $('results').replaceChildren(c);
}

$('run-analysis').addEventListener('click',async()=>{
  if(!state.data||state.busy)return;
  const method=$('method').value,x=$('x').value,y=$('y').value;
  if(!x||(method!=='descriptive'&&!y)){msg('請先選擇符合條件的欄位。',true);return;}
  const req={op:'analyze',method,x,y,missing:$('missing').value,alpha:Number($('alpha').value),groupA:$('group-a').value,groupB:$('group-b').value};
  let chosenGroups=null;
  if(multiGroupMethods.includes(method)){
    chosenGroups=selectedMultiGroups();
    if(chosenGroups.length<2){msg('請至少勾選兩個組別進行比較。',true);return;}
    req.groups=chosenGroups;
  }
  busy(true);clearResult();msg('正在計算統計結果…');
  try{
    const r=await ask(req);
    showResult(r);
    if(twoGroupMethods.includes(method)){
      state.groupFilter={x:y,y:x,groups:[$('group-a').value,$('group-b').value]};
      $('welch-filter').checked=true;
    }else if(multiGroupMethods.includes(method)&&chosenGroups){
      const allCount=(getCol(y)?.categories||[]).length;
      if(chosenGroups.length<allCount){
        state.groupFilter={x:y,y:x,groups:chosenGroups};
        $('welch-filter').checked=true;
      }
    }
    if(groupMethods.includes(method)){$('plot-type').value='box';plotFields(y,x);}
    else if(method==='pearson'||method==='spearman'){$('plot-type').value='scatter';plotFields(x,y);}
    else if(method==='descriptive'){$('plot-type').value='hist';plotFields(x);}
    else{$('plot-type').value='bar';plotFields(x);}
    markPlotStale();
    msg('統計分析已完成。可至圖表區調整並生成圖片。');
  }catch(e){
    msg('分析未完成：'+e.message,true);
    $('results').replaceChildren(empty('無法完成分析',e.message));
  }finally{busy(false);}
});

$('plot-type').addEventListener('change',()=>{plotFields();markPlotStale();});
$('plot-x').addEventListener('change',()=>{plotFields();markPlotStale();});
$('font').addEventListener('change',()=>{$('font-file-label').hidden=$('font').value!=='custom';markPlotStale();});
$('plot-y').addEventListener('change',()=>{updateGroupFilterUI();markPlotStale();});
for(const id of ['plot-order','show-points','welch-filter','plot-title','xlabel','ylabel','plot-color','font-file','font-size','plot-width','plot-height','dpi','xmin','xmax','xstep','ymin','ymax','ystep'])$(id).addEventListener('change',markPlotStale);

function num(id){const s=$(id).value.trim();return s===''?null:Number(s);}
function blob64(str,mime){const raw=atob(str);const b=Uint8Array.from(raw,c=>c.charCodeAt(0));return new Blob([b],{type:mime});}

$('run-plot').addEventListener('click',async()=>{
  if(state.busy||!state.data)return;
  const type=$('plot-type').value,x=$('plot-x').value,y=$('plot-y').value,font=$('font').value,ff=$('font-file').files[0];
  if(!x||(['box','violin','scatter'].includes(type)&&!y)){msg('請選擇符合圖表類型的欄位。',true);return;}
  if(font==='custom'&&(!ff||ff.size>30*1024*1024)){msg('請上傳 30 MB 以內的 TTF 或 OTF 字型。',true);return;}
  busy(true);msg('正在使用 seaborn 繪製圖表…');
  try{
    const opts={
      op:'plot',type,x,y,font,color:$('plot-color').value,
      title:$('plot-title').value,xlabel:$('xlabel').value,ylabel:$('ylabel').value,
      fontSize:num('font-size'),width:num('plot-width'),height:num('plot-height'),
      dpi:num('dpi'),missing:$('missing').value,
      order:$('plot-order').value,showPoints:$('show-points').checked
    };
    if(!$('welch-filter-label').hidden&&$('welch-filter').checked)opts.groups=state.groupFilter.groups;
    for(const f of ['xmin','xmax','xstep','ymin','ymax','ystep'])opts[f]=num(f);
    const r=await ask(opts,undefined,font==='custom'?await ff.arrayBuffer():undefined);
    const png=blob64(r.png,'image/png'),svg=blob64(r.svg,'image/svg+xml');
    if(state.previewUrl)URL.revokeObjectURL(state.previewUrl);
    state.plot={png,svg};state.plotMeta={type,x,y:['box','violin','scatter'].includes(type)?y:''};
    state.previewUrl=URL.createObjectURL(png);
    $('plot-image').src=state.previewUrl;$('plot-image').hidden=false;
    $('plot-panel').querySelector('.empty').hidden=true;
    $('plot-panel').classList.remove('stale');$('plot-stale').hidden=true;
    $('plot-meta').textContent=`seaborn ${r.seaborn} · ${r.width} × ${r.height} inch · ${r.dpi} DPI · n = ${r.n} · 排除缺失 ${r.removed} 列`;
    msg('圖表已生成，可下載 PNG 或 SVG。'+r.notes.join(' '));
  }catch(e){msg('繪圖失敗：'+e.message,true);}
  finally{busy(false);}
});

function slug(s){return String(s||'').trim().replace(/[^a-zA-Z0-9\u4e00-\u9fff_-]+/g,'-').replace(/^-+|-+$/g,'').slice(0,28);}
function download(kind){
  if(!state.plot)return;
  const m=state.plotMeta;
  const parts=['epure',m?.type,slug(m?.x),slug(m?.y)].filter(Boolean);
  const a=document.createElement('a'),u=URL.createObjectURL(state.plot[kind]);
  a.href=u;a.download=parts.join('-')+'.'+kind;
  document.body.append(a);a.click();a.remove();
  setTimeout(()=>URL.revokeObjectURL(u),60000);
}
$('download-png').addEventListener('click',()=>download('png'));
$('download-svg').addEventListener('click',()=>download('svg'));
analysisFields();plotFields();busy(false);
