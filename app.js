'use strict';
const $=id=>document.getElementById(id);
const state={
  data:null,datasets:[],busy:false,worker:null,id:0,
  plot:null,plotMeta:null,ready:false,previewUrl:null,
  groupFilter:null,chipsExpanded:false,chipQuery:'',selectedCol:null,
  lastResult:null,page:1,pageSize:20,totalPages:1
};
const controls=['analysis-controls','plot-controls'];
const names={
  cox:'Cox 比例風險模型 · 右設限資料，Efron 同時事件校正，固定顯示 95% 信賴區間。',
  descriptive:'描述單一數值欄位的分布，SD 採樣本標準差。',
  normality:'以 Shapiro-Wilk 檢定評估數值是否近似常態，協助決定參數或無母數方法。',
  welch:'兩個獨立組別的平均值比較（雙尾），不要求等變異；可從多組資料選兩組。',
  mannwhitney:'兩個獨立組別的無母數比較（雙尾），不要求常態分布，適合偏態或含離群值資料。',
  paired_t:'比較同一組樣本前後測（或兩配對數值欄）的平均差異。',
  wilcoxon:'成對樣本的無母數檢定（Wilcoxon signed-rank），不要求差值服從常態。',
  anova:'比較兩組以上獨立樣本平均值，並自動附上 Tukey HSD 事後多重比較。',
  welch_anova:'不等變異單因子 ANOVA，當 Levene 檢定顯著時可替代傳統 ANOVA。',
  kruskal:'無母數多組比較（Kruskal-Wallis），並自動附上 Holm 校正兩兩事後比較。',
  chi:'比較兩個類別變項的獨立性（2×2 列聯表同步提供 Fisher 精確檢定）。',
  pearson:'以完整配對資料計算雙尾 Pearson r 及 p 值。',
  spearman:'以完整配對資料計算雙尾 Spearman ρ，對偏態與極端離群值較具穩健性。',
  linreg:'以最小平方法配適簡單線性迴歸（Y = β₀ + β₁X），輸出斜率、R² 與 95% CI。',
  logreg:'二元羅吉斯迴歸（結局 ~ 數值預測變項），輸出 Odds Ratio 與 95% 信賴區間。',
  km:'Kaplan-Meier 存活分析（時間 + 事件狀態，選填分組欄位即可進行 Log-rank 檢定）。',
  roc:'計算連續生物標記預測二元結局的 ROC 曲線、AUC 與 Youden Index 最佳切點。'
};
const twoGroupMethods=['welch','mannwhitney'];
const multiGroupMethods=['anova','welch_anova','kruskal'];
const groupMethods=[...twoGroupMethods,...multiGroupMethods];
const pairedNumMethods=['pearson','spearman','paired_t','wilcoxon','linreg'];
const eventMethods=['logreg','km','roc','cox'];

function el(tag,text,cls){const e=document.createElement(tag);if(text!==undefined)e.textContent=text;if(cls)e.className=cls;return e;}
function msg(text='',bad=false){const e=$('global-message');e.textContent=text;e.hidden=!text;e.classList.toggle('bad',bad);}
function runtime(text,kind){$('runtime-status').textContent=text;$('runtime-dot').className='dot '+kind;}
function busy(v){
  state.busy=v;
  for(const c of controls)$(c).disabled=v||!state.data;
  $('prep-controls').disabled=v||!state.data;
  $('analysis-controls').disabled=v||(!state.data&&!EXT.methods[$('method').value]?.free);
  $('open-power').disabled=v;
  for(const c of ['file-input','demo','reset-data','sheet','run-merge'])$(c).disabled=v;
  for(const c of ['download-png','download-svg','download-pdf','download-tiff'])$(c).disabled=v||!state.plot;
  $('download-xlsx').disabled=v||!state.lastResult;
  $('download-html').disabled=v||(!state.lastResult&&!state.plot);
  $('download-csv').disabled=v||!state.data;
}

function ask(request,bytes,fontBytes){return new Promise((resolve,reject)=>{
  if(!state.worker){state.worker=new Worker('worker.js?v=20261223a');}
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
  if(old!==''&&[...s.options].some(o=>o.value===old))s.value=old;
}

const numeric=c=>c.numeric&&c.valid>0;
const categorical=c=>c.valid>0&&c.unique>=2&&c.unique<=50;
const binaryCat=c=>c.valid>0&&c.unique===2;
const plotCat=c=>c.valid>0&&c.unique>=1&&c.unique<=30;

function columns(filter=()=>true,preferNonNumeric=false){
  let list=(state.data?.columns||[]).filter(filter);
  if(preferNonNumeric){list=[...list.filter(c=>c.derived),...list.filter(c=>!c.numeric&&!c.derived),...list.filter(c=>c.numeric)];}
  return list.map(c=>({value:c.name,label:c.name+(c.numeric?' · 數值':' · 類別')}));
}
function getCol(name){return state.data?.columns.find(c=>c.name===name);}

function guessEventValue(vals){
  const hit=vals.find(v=>/^(1|1:|deceased|dead|yes|true|event|progression|recurred|positive)/i.test(v));
  return hit||vals[vals.length-1]||'';
}

function populateEventSelect(colName,selectId){
  const c=getCol(colName),vals=c?.categories||[],counts=c?.counts||{};
  const items=vals.map(v=>({value:v,label:counts[v]!==undefined?`${v} (n=${counts[v]})`:v}));
  optionList(selectId,items,guessEventValue(vals));
}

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
function selectedMultiGroups(){return [...$('multi-group-list').querySelectorAll('input[type=checkbox]:checked')].map(i=>i.value);}

function analysisFields(){
  const m=$('method').value;
  if(EXT.syncAnalysis(m))return;
  const single=m==='descriptive'||m==='normality';
  const group=groupMethods.includes(m),isChi=m==='chi',isEv=eventMethods.includes(m);
  $('method-note').textContent=names[m];
  $('x-label').firstChild.textContent=
    isChi?'第一個類別欄位':
    ['km','cox'].includes(m)?'存活時間欄位（數值）':
    m==='linreg'?'自變項 X（數值）':
    m==='logreg'?'預測變項 X（數值）':
    m==='roc'?'連續指標／分數（數值）':
    pairedNumMethods.includes(m)?'第一個數值欄位':'數值欄位';
  $('y-label').hidden=single;

  $('y-label').firstChild.textContent=
    group?'分組欄位':
    isChi?'第二個類別欄位':
    ['km','cox'].includes(m)?'事件狀態欄位（二元／類別）':
    (m==='logreg'||m==='roc')?'二元結局欄位':
    m==='linreg'?'應變項 Y（數值）':'第二個數值欄位';

  const xItems=columns(isChi?categorical:numeric,isChi);
  const oldX=$('x').value;
  const xPrefer=isChi&&getCol(oldX)?.numeric&&xItems.some(i=>!getCol(i.value)?.numeric)?'':undefined;
  optionList('x',xItems,xPrefer);

  let yItems=[];
  let yPreferNonNum=false;
  if(group||isChi){yItems=columns(categorical,true);yPreferNonNum=true;}
  else if(m==='logreg'||m==='roc'){yItems=columns(binaryCat,true);yPreferNonNum=true;}
  else if(['km','cox'].includes(m)){yItems=columns(c=>c.valid>0&&c.unique>=2&&c.unique<=10,true);yPreferNonNum=true;}
  else{yItems=columns(numeric);}
  yItems=yItems.filter(c=>c.value!==$('x').value);
  const oldY=$('y').value;
  const yPrefer=!['km','cox'].includes(m)&&yPreferNonNum&&getCol(oldY)?.numeric&&yItems.some(i=>!getCol(i.value)?.numeric)?'':undefined;
  optionList('y',yItems,yPrefer);

  const isTwo=twoGroupMethods.includes(m);
  for(const id of ['group-a-label','group-b-label'])$(id).hidden=!isTwo;
  if(isTwo)groupOptions();
  renderMultiGroups();

  $('event-val-label').hidden=!isEv;
  if(isEv)populateEventSelect($('y').value,'event-val');

  $('km-group-label').hidden=m!=='km';
  renderTerms();
  if(m==='km'){
    const gItems=[{value:'',label:'（不分組：整體存活）'},...columns(c=>c.valid>0&&c.unique>=2&&c.unique<=20&&c.name!==$('x').value&&c.name!==$('y').value,true)];
    optionList('km-group',gItems);
  }
}

function updateGroupFilterUI(){
  const f=state.groupFilter;
  const show=!!(f&&['box','violin','bar'].includes($('plot-type').value)&&$('plot-x').value===f.x&&($('plot-type').value==='bar'||$('plot-y').value===f.y));
  $('welch-filter-label').hidden=!show;
  if(show)$('welch-filter-text').textContent=`只繪製剛才分析所選的 ${f.groups.length} 個組別`;
}

function plotFields(x,y,evVal,kmGrp){
  const t=$('plot-type').value;
  if(EXT.syncPlot(t))return;
  const cat=['box','violin','bar'].includes(t);
  const isKm=t==='km',isRoc=t==='roc';
  const hasY=['box','violin','scatter','km','roc'].includes(t);

  $('plot-x-label').firstChild.textContent=
    isKm?'存活時間欄位（數值）':
    isRoc?'預測分數欄位（數值）':
    cat?'X 軸（類別欄位）':'X 軸（數值欄位）';
  $('plot-y-label').hidden=!hasY;
  $('plot-y-label').firstChild.textContent=
    isKm?'事件狀態欄位':
    isRoc?'二元結局欄位':'Y 軸欄位';
  $('plot-order-label').hidden=!cat;
  $('plot-event-label').hidden=!(isKm||isRoc);
  $('plot-km-group-label').hidden=!isKm;
  $('show-points-label').hidden=!['box','violin','scatter'].includes(t);
  $('show-points-text').textContent=t==='scatter'?'疊加線性迴歸趨勢線':'疊加原始資料點（Jitter）';

  const xItems=columns(cat?plotCat:numeric,cat);
  const oldX=$('plot-x').value;
  const xPrefer=x!==undefined?x:(cat&&getCol(oldX)?.numeric&&xItems.some(i=>!getCol(i.value)?.numeric)?'':undefined);
  optionList('plot-x',xItems,xPrefer);

  let yItems=[];
  if(isKm)yItems=columns(c=>c.valid>0&&c.unique>=2&&c.unique<=10,true);
  else if(isRoc)yItems=columns(binaryCat,true);
  else yItems=columns(numeric);
  yItems=yItems.filter(c=>c.value!==$('plot-x').value);
  optionList('plot-y',yItems,y);

  if(isKm||isRoc){
    populateEventSelect($('plot-y').value,'plot-event');
    if(evVal&&[...$('plot-event').options].some(o=>o.value===evVal))$('plot-event').value=evVal;
  }
  if(isKm){
    const gItems=[{value:'',label:'（不分組：整體存活）'},...columns(c=>c.valid>0&&c.unique>=2&&c.unique<=20&&c.name!==$('plot-x').value&&c.name!==$('plot-y').value,true)];
    optionList('plot-km-group',gItems,kmGrp);
  }
  renderStyles();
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

function renderDatasetBar(){
  const list=state.datasets||[],bar=$('dataset-bar');
  bar.hidden=list.length===0;
  bar.replaceChildren();
  for(const ds of list){
    const tab=el('div',undefined,'ds-tab'+(ds.active?' active':''));
    const btn=el('button',`${ds.name} (${ds.rows}×${ds.cols})`,'ds-btn');
    btn.type='button';
    btn.addEventListener('click',async()=>{
      if(state.busy||ds.active)return;
      busy(true);
      try{renderData(await ask({op:'select_dataset',id:ds.id}));msg(`已切換至「${ds.name}」。`);}
      catch(e){msg('切換失敗：'+e.message,true);}
      finally{busy(false);}
    });
    const rm=el('button','×','ds-rm');rm.type='button';rm.setAttribute('aria-label',`移除 ${ds.name}`);
    rm.addEventListener('click',async()=>{
      if(state.busy)return;
      busy(true);
      try{
        const res=await ask({op:'remove_dataset',id:ds.id});
        if(res.empty){state.data=null;state.datasets=[];$('file-info').hidden=true;renderDatasetBar();clearResult();clearPlot();analysisFields();plotFields();EXT.dropData();msg('已移除資料表。');}
        else{renderData(res);msg(`已移除「${ds.name}」。`);}
      }catch(e){msg('移除失敗：'+e.message,true);}
      finally{busy(false);}
    });
    tab.append(btn,rm);bar.append(tab);
  }
  const showMerge=list.length>=2;
  $('merge-details').hidden=!showMerge;
  if(showMerge){
    const items=list.map(d=>({value:d.id,label:`${d.name} (${d.rows}列)`}));
    optionList('merge-left',items,list[0].id);
    optionList('merge-right',items,list[1].id);
    updateMergeKeys();
  }
}

function updateMergeKeys(){
  const mode=$('merge-mode').value;
  for(const id of ['merge-lk-label','merge-rk-label','merge-how-label'])$(id).hidden=mode!=='join';
  if(mode!=='join')return;
  const lds=state.datasets.find(d=>d.id===$('merge-left').value);
  const rds=state.datasets.find(d=>d.id===$('merge-right').value);
  const lcols=lds?.columns||[],rcols=rds?.columns||[];
  const common=lcols.find(c=>rcols.includes(c));
  optionList('merge-left-key',lcols,common||lcols[0]);
  optionList('merge-right-key',rcols,common||rcols[0]);
}

function renderColumnDetail(c){
  const box=$('column-detail');
  if(!c){box.hidden=true;return;}
  box.hidden=false;
  const typeText=c.valid===0?'全缺失（不納入分析）':(c.numeric?'數值欄位':'類別欄位');
  const topCats=c.categories.slice(0,8).map(v=>`${v} (${c.counts[v]})`).join('、');
  box.replaceChildren(
    el('strong',c.name),
    el('span',` · ${typeText} · 有效 ${c.valid} 筆 · 缺失 ${c.missing} 筆 · 唯一值 ${c.unique} 個`),
    topCats?el('div',`類別分布：${topCats}${c.categories.length>8?' …':''}`,'muted small'):el('div','','muted small')
  );
}

function renderChips(){
  const d=state.data;
  if(!d)return;
  const q=state.chipQuery.trim().toLowerCase();
  const cols=q?d.columns.filter(c=>c.name.toLowerCase().includes(q)):d.columns;
  const limit=10,many=d.columns.length>limit;
  $('column-bar').hidden=!many;
  if(many){
    const emptyCount=d.columns.filter(c=>c.valid===0).length;
    $('column-bar-label').textContent=`共 ${d.columns.length} 欄${emptyCount?`（${emptyCount} 欄全缺失已排除）`:''} · 點擊欄位標籤可查看詳情`;
    $('column-toggle').textContent=state.chipsExpanded?'收合欄位清單':`展開全部 ${d.columns.length} 欄`;
  }
  const shown=(!q&&many&&!state.chipsExpanded)?cols.slice(0,limit):cols;
  $('column-info').replaceChildren(...shown.map(c=>{
    const typeLabel=c.valid===0?'全缺失':(c.numeric?'數值':'類別');
    const b=el('button',`${c.name}｜${typeLabel}｜缺失 ${c.missing}`,'chip'+(c.valid===0?' empty-col':'')+(state.selectedCol===c.name?' active':''));
    b.type='button';
    b.addEventListener('click',()=>{
      state.selectedCol=state.selectedCol===c.name?null:c.name;
      renderChips();
      renderColumnDetail(state.selectedCol?c:null);
    });
    return b;
  }));
}

function renderPreviewTable(cols,rows,meta){
  const tab=table(cols,rows).firstChild;
  $('preview').replaceChildren(...tab.children);
  state.page=meta.page;state.pageSize=meta.pageSize;state.totalPages=meta.totalPages;
  $('pager-info').textContent=`顯示第 ${meta.rowStart}–${meta.rowEnd} 筆（共 ${meta.rows.toLocaleString()} 筆）· 原始資料不會改寫`;
  $('page-num').textContent=`第 ${meta.page} / ${meta.totalPages} 頁`;
  $('page-prev').disabled=meta.page<=1;
  $('page-next').disabled=meta.page>=meta.totalPages;
}

function renderData(d){
  state.data=d;state.datasets=d.datasets||[];state.chipsExpanded=false;state.chipQuery='';state.selectedCol=null;
  $('column-search').value='';$('column-detail').hidden=true;
  $('file-info').hidden=false;
  $('filename').textContent=d.name;
  $('data-summary').textContent=`${d.rows.toLocaleString()} 列 · ${d.columns.length} 欄 · ${d.missing.toLocaleString()} 格缺失值`;
  $('sheet-label').hidden=d.sheets.length===0;
  optionList('sheet',d.sheets,d.sheet);
  renderDatasetBar();
  renderChips();
  renderPreviewTable(d.columns.map(c=>c.name),d.preview,d);
  analysisFields();plotFields();clearResult();clearPlot();EXT.renderPrep();
}

function clearResult(){
  if($('plot-type').value==='forest'){$('plot-type').value='km';plotFields();}
  state.cox=null; $('plot-type').querySelector('[value=forest]').disabled=true; $('forest-labels').replaceChildren();if(state.plot)markPlotStale();
  state.groupFilter=null;state.lastResult=null;updateGroupFilterUI();
  $('results').replaceChildren(empty('等待分析','載入資料並執行檢定，結果將顯示於此。'));
  busy(state.busy);
}
function empty(title,body){const box=el('div',undefined,'empty');box.append(el('span',title),el('p',body));return box;}

function clearPlot(){
  state.plot=null;state.plotMeta=null;
  if(state.previewUrl)URL.revokeObjectURL(state.previewUrl);
  state.previewUrl=null;
  $('plot-panel').classList.remove('stale');$('plot-stale').hidden=true;
  $('plot-panel').querySelector('.empty').hidden=false;
  $('plot-image').hidden=true;$('plot-image').removeAttribute('src');
  $('plot-meta').textContent='完成分析或生成圖表後即可匯出。';
  busy(state.busy);
}
function markPlotStale(){if(!state.plot)return;state.plot=null;busy(state.busy);$('plot-panel').classList.add('stale');$('plot-stale').hidden=false;}

async function loadFiles(files){
  if(state.busy||!files||!files.length)return;
  const list=[...files];
  for(const f of list){
    if(!/\.(csv|tsv|txt|json|xlsx|xls)$/i.test(f.name)){msg(`不支援檔案「${f.name}」，請選擇 CSV、TSV、TXT、JSON 或 Excel。`,true);return;}
    if(f.size>20*1024*1024){msg(`「${f.name}」超過 20 MB，請縮小資料範圍。`,true);return;}
  }
  busy(true);msg(`載入 ${list.length} 份資料中。首次啟動會下載科學運算套件，請保留此頁面。`);
  try{
    let last=null;
    for(const f of list){last=await ask({op:'load',name:f.name},await f.arrayBuffer());}
    if(last)renderData(last);
    EXT.dropData();
    msg(list.length>1?`已匯入 ${list.length} 份資料，可於上方分頁切換或展開「多檔合併資料表」。`:'資料已匯入，可選擇統計分析或生成圖表。');
  }catch(e){msg('匯入失敗：'+e.message,true);}
  finally{busy(false);}
}

$('file-input').addEventListener('change',e=>{if(e.target.files.length)loadFiles(e.target.files);e.target.value='';});
$('demo').addEventListener('click',async()=>{
  if(state.busy)return;
  try{const r=await fetch('sample.csv');if(!r.ok)throw Error('無法載入範例檔');await loadFiles([new File([await r.blob()],'sample.csv',{type:'text/csv'})]);}
  catch(e){msg(e.message,true);}
});
$('column-toggle').addEventListener('click',()=>{state.chipsExpanded=!state.chipsExpanded;renderChips();});
$('column-search').addEventListener('input',e=>{state.chipQuery=e.target.value;renderChips();});
$('merge-mode').addEventListener('change',updateMergeKeys);
$('merge-left').addEventListener('change',updateMergeKeys);
$('merge-right').addEventListener('change',updateMergeKeys);
$('run-merge').addEventListener('click',async()=>{
  if(state.busy)return;
  busy(true);msg('正在合併資料表…');
  try{
    const res=await ask({op:'merge_datasets',leftId:$('merge-left').value,rightId:$('merge-right').value,mode:$('merge-mode').value,leftKey:$('merge-left-key').value,rightKey:$('merge-right-key').value,how:$('merge-how').value});
    renderData(res);$('merge-details').open=false;
    msg(`已合併為「${res.name}」（${res.rows} 列 × ${res.columns.length} 欄）。`);
  }catch(e){msg('合併失敗：'+e.message,true);}
  finally{busy(false);}
});

async function goPage(pg){
  if(state.busy||!state.data)return;
  busy(true);
  try{
    const res=await ask({op:'preview',page:pg,pageSize:Number($('page-size').value)});
    renderPreviewTable(state.data.columns.map(c=>c.name),res.preview,res);
  }catch(e){msg('翻頁失敗：'+e.message,true);}
  finally{busy(false);}
}
$('page-prev').addEventListener('click',()=>goPage(state.page-1));
$('page-next').addEventListener('click',()=>goPage(state.page+1));
$('page-size').addEventListener('change',()=>goPage(1));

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
dz.addEventListener('drop',e=>{if(e.dataTransfer.files.length)loadFiles(e.dataTransfer.files);});

$('reset-data').addEventListener('click',async()=>{
  if(state.busy)return;
  if(state.worker&&state.ready){busy(true);try{await ask({op:'clear'});}catch{}busy(false);}
  else if(state.worker){state.worker.terminate();state.worker=null;state.ready=false;runtime('尚未啟動統計引擎','idle');}
  state.data=null;state.datasets=[];$('file-info').hidden=true;renderDatasetBar();
  clearResult();clearPlot();analysisFields();plotFields();EXT.dropData();busy(false);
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

$('method').addEventListener('change',()=>{const m=$('method').value;analysisFields();if(['km','cox'].includes(m)&&state.data&&state.survivalFor!==state.data){state.survivalFor=state.data;EXT.presetSurvival(m);}clearResult();});
$('x').addEventListener('change',()=>{analysisFields();clearResult();});
$('y').addEventListener('change',()=>{groupOptions();renderMultiGroups();if(eventMethods.includes($('method').value))populateEventSelect($('y').value,'event-val');if($('method').value==='km')refreshGroups('');renderTerms();clearResult();});
for(const id of ['group-a','group-b','event-val','km-group','missing','alpha'])$(id).addEventListener('change',clearResult);

async function copyText(text,btn,doneLabel){
  try{await navigator.clipboard.writeText(text);const old=btn.textContent;btn.textContent=doneLabel;setTimeout(()=>{btn.textContent=old;},1800);}
  catch{msg('瀏覽器不允許自動複製，請手動選取內容。',true);}
}
function tablesToTsv(tables){return tables.map(t=>[t.title,t.headers.join('\t'),...t.rows.map(r=>r.map(fmt).join('\t'))].join('\n')).join('\n\n');}

function showResult(r){
  state.lastResult=r;EXT.addNote(r);
  const c=el('div',undefined,'result-content');
  const head=el('div',undefined,'result-head');
  head.append(el('h4',r.title));
  const actions=el('div',undefined,'result-actions');
  if(r.summary){const b1=el('button','複製摘要','copy-btn');b1.type='button';b1.addEventListener('click',()=>copyText(r.summary,b1,'已複製摘要'));actions.append(b1);}
  if(r.tables.length){const b2=el('button','複製表格','copy-btn');b2.type='button';b2.addEventListener('click',()=>copyText(tablesToTsv(r.tables),b2,'已複製表格'));actions.append(b2);}
  const edit=el('button','調整並繪圖 →','copy-btn');
  edit.type='button';edit.onclick=()=>{$('figure').scrollIntoView();$('plot-type').focus({preventScroll:true});};
  if(!EXT.methods[$('method').value])actions.append(edit);
  if(['cox','km',...groupMethods].includes($('method').value)){
    const quick=el('button','直接生成圖表','copy-btn');
    quick.type='button';
    quick.onclick=()=>{if(!state.busy){$('run-plot').click();$('plot-panel').scrollIntoView({block:'center'});}};
    actions.append(quick);
  }
  head.append(actions);
  c.append(head,el('p',`有效樣本 n = ${r.n} · 排除缺失 ${r.removed} 列${r.excluded?` · 排除未選組別 ${r.excluded} 列`:''}${r.p!==null?` · α = ${r.alpha}`:''}`,'summary-line'));
  const grid=el('div',undefined,'metrics');
  for(const [k,v] of r.metrics){const card=el('div',undefined,'metric');card.append(el('span',k),el('strong',fmt(v)));grid.append(card);}
  c.append(grid);
  if(r.p!==null){
    const interp=r.title.includes('常態性')
      ?(r.p<r.alpha?'p < α：資料顯著偏離常態分布，建議優先考慮無母數檢定（如 Mann-Whitney U、Kruskal-Wallis、Spearman）。':'p ≥ α：未見顯著偏離常態之證據，可使用參數檢定。')
      :(r.p<r.alpha?'p < α：在設定顯著水準下拒絕虛無假設。':'p ≥ α：證據不足以拒絕虛無假設；不代表證明無差異或無關聯。');
    c.append(el('p',interp));
  }
  if(r.figure)c.append(EXT.figure(r));
  for(const t of r.tables){c.append(el('h4',t.title),table(t.headers,t.rows));}
  if(r.notes.length){const ul=el('ul',undefined,'warning-list');for(const n of r.notes)ul.append(el('li',n));c.append(ul);}
  $('results').replaceChildren(c);
  busy(state.busy);
}

$('run-analysis').addEventListener('click',async()=>{
  if(state.busy)return;
  if(EXT.methods[$('method').value]){EXT.runAnalysis($('method').value);return;}
  if(!state.data)return;
  const method=$('method').value,x=$('x').value,y=$('y').value;
  const single=method==='descriptive'||method==='normality';
  if(!x||(!single&&!y)){msg('請先選擇符合條件的欄位。',true);return;}
  const req={
    op:'analyze',method,x,y,missing:$('missing').value,alpha:Number($('alpha').value),
    groupA:$('group-a').value,groupB:$('group-b').value,
    eventVal:$('event-val').value,groupCol:$('km-group').value,p:EXT.extraP()
  };
  if(method==='cox'){
    req.terms=selectedTerms();
    if(!req.terms.length){msg('請勾選至少一個共變數。',true);return;}
  }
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
      state.groupFilter={x:y,y:x,groups:[$('group-a').value,$('group-b').value]};$('welch-filter').checked=true;
    }else if(multiGroupMethods.includes(method)&&chosenGroups){
      if(chosenGroups.length<(getCol(y)?.categories||[]).length){state.groupFilter={x:y,y:x,groups:chosenGroups};$('welch-filter').checked=true;}
    }
    if(method==='cox')prepareForest(req,r);
    else if(groupMethods.includes(method)){$('plot-type').value='box';plotFields(y,x);}
    else if(method==='km'){$('plot-type').value='km';plotFields(x,y,$('event-val').value,$('km-group').value);}
    else if(method==='roc'){$('plot-type').value='roc';plotFields(x,y,$('event-val').value);}
    else if(pairedNumMethods.includes(method)){$('plot-type').value='scatter';plotFields(x,y);}
    else if(single){$('plot-type').value='hist';plotFields(x);}
    else{$('plot-type').value='bar';plotFields(x);}
    markPlotStale();
    msg('統計分析已完成。可至圖表區調整並生成圖片，或直接匯出結果。');
  }catch(e){msg('分析未完成：'+e.message,true);$('results').replaceChildren(empty('無法完成分析',e.message));}
  finally{busy(false);}
});

$('plot-type').addEventListener('change',()=>{plotFields();markPlotStale();});
$('plot-x').addEventListener('change',()=>{plotFields();markPlotStale();});
$('plot-y').addEventListener('change',()=>{
  if(['km','roc'].includes($('plot-type').value))populateEventSelect($('plot-y').value,'plot-event');
  if($('plot-type').value==='km')refreshGroups('plot-');renderStyles();updateGroupFilterUI();markPlotStale();
});
$('font').addEventListener('change',()=>{$('font-file-label').hidden=$('font').value!=='custom';markPlotStale();});
for(const id of ['plot-event','plot-km-group','plot-order','show-points','welch-filter','plot-title','xlabel','ylabel','plot-color','font-file','font-size','plot-width','plot-height','dpi','xmin','xmax','xstep','ymin','ymax','ystep'])$(id).addEventListener('change',markPlotStale);

function num(id){const s=$(id).value.trim();return s===''?null:Number(s);}
function blob64(str,mime){const raw=atob(str);const b=Uint8Array.from(raw,c=>c.charCodeAt(0));return new Blob([b],{type:mime});}

$('run-plot').addEventListener('click',async()=>{
  if(state.busy||!state.data)return;
  const type=$('plot-type').value,x=$('plot-x').value,y=$('plot-y').value,font=$('font').value,ff=$('font-file').files[0];
  if(type==='forest'&&!state.cox){msg('請先執行 Cox 比例風險迴歸。',true);return;}
  const gallery=EXT.plots[type];
  if(!gallery&&(!x||(['box','violin','scatter','km','roc'].includes(type)&&!y))){msg('請選擇符合圖表類型的欄位。',true);return;}
  if(font==='custom'&&(!ff||ff.size>30*1024*1024)){msg('請上傳 30 MB 以內的 TTF 或 OTF 字型。',true);return;}
  busy(true);msg('正在繪製科學圖表…');
  try{
    const opts={
      ...styles(),op:'plot',type,x,y,font,color:$('plot-color').value,
      title:$('plot-title').value,xlabel:$('xlabel').value,ylabel:$('ylabel').value,
      fontSize:num('font-size'),width:num('plot-width'),height:num('plot-height'),
      dpi:num('dpi'),missing:$('missing').value,
      order:$('plot-order').value,showPoints:$('show-points').checked,
      eventVal:$('plot-event').value,groupCol:$('plot-km-group').value
    };
    if(type==='forest'){
      if(!state.cox)throw Error('請先執行 Cox 比例風險迴歸。');
      Object.assign(opts,state.cox,{op:'plot',type});
    }
    if(gallery)Object.assign(opts,EXT.plotRequest(type));
    if(!$('welch-filter-label').hidden&&$('welch-filter').checked)opts.groups=state.groupFilter.groups;
    for(const f of ['xmin','xmax','xstep','ymin','ymax','ystep'])opts[f]=num(f);
    const r=await ask(opts,undefined,font==='custom'?await ff.arrayBuffer():undefined);
    const png=blob64(r.png,'image/png'),svg=blob64(r.svg,'image/svg+xml'),pdf=blob64(r.pdf,'application/pdf'),tiff=blob64(r.tiff,'image/tiff');
    if(state.previewUrl)URL.revokeObjectURL(state.previewUrl);
    state.plot={png,svg,pdf,tiff,pngB64:r.png};
    state.plotMeta={type,x:gallery?'':x,y:['box','violin','scatter','km','roc'].includes(type)?y:''};
    state.previewUrl=URL.createObjectURL(png);
    $('plot-image').src=state.previewUrl;$('plot-image').hidden=false;
    $('plot-panel').querySelector('.empty').hidden=true;
    $('plot-panel').classList.remove('stale');$('plot-stale').hidden=true;
    const caption=`seaborn ${r.seaborn} · ${r.width} × ${r.height} inch · ${r.dpi} DPI · n = ${r.n} · 排除缺失 ${r.removed} 列`;
    $('plot-meta').textContent=caption;
    EXT.addPlot(r.png,$('plot-title').value||$('plot-type').selectedOptions[0].textContent,caption);
    msg('圖表已生成，可下載 PNG、SVG、PDF、TIFF 或完整報告。'+r.notes.join(' '));
  }catch(e){msg('繪圖失敗：'+e.message,true);}
  finally{busy(false);}
});

function slug(s){return String(s||'').trim().replace(/[^a-zA-Z0-9\u4e00-\u9fff_-]+/g,'-').replace(/^-+|-+$/g,'').slice(0,28);}
function triggerDownload(blob,filename){
  const a=document.createElement('a'),u=URL.createObjectURL(blob);
  a.href=u;a.download=filename;document.body.append(a);a.click();a.remove();
  setTimeout(()=>URL.revokeObjectURL(u),60000);
}
function downloadChart(kind){
  if(!state.plot||!state.plot[kind])return;
  const m=state.plotMeta;
  const parts=['epure',m?.type,slug(m?.x),slug(m?.y)].filter(Boolean);
  triggerDownload(state.plot[kind],parts.join('-')+'.'+kind);
}

$('download-png').addEventListener('click',()=>downloadChart('png'));
$('download-svg').addEventListener('click',()=>downloadChart('svg'));
$('download-pdf').addEventListener('click',()=>downloadChart('pdf'));
$('download-tiff').addEventListener('click',()=>downloadChart('tiff'));

$('download-xlsx').addEventListener('click',async()=>{
  if(!state.lastResult||state.busy)return;
  busy(true);
  try{
    const r=await ask({op:'export_xlsx'});
    triggerDownload(blob64(r.xlsx,'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'),`epure-results-${slug(state.data?.name||'data')}.xlsx`);
  }catch(e){msg('匯出 Excel 失敗：'+e.message,true);}
  finally{busy(false);}
});

$('download-csv').addEventListener('click',async()=>{
  if(!state.data||state.busy)return;
  busy(true);
  try{
    const r=await ask({op:'export_csv'});
    triggerDownload(blob64(r.csv,'text/csv;charset=utf-8'),`epure-data-${slug(state.data.name)}.csv`);
  }catch(e){msg('匯出 CSV 失敗：'+e.message,true);}
  finally{busy(false);}
});

function escHtml(s){return String(s??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));}
$('download-html').addEventListener('click',()=>{
  if(!state.lastResult&&!state.plot)return;
  const r=state.lastResult;
  const tblHtml=(r?.tables||[]).map(t=>`<h3>${escHtml(t.title)}</h3><table><thead><tr>${t.headers.map(h=>`<th>${escHtml(h)}</th>`).join('')}</tr></thead><tbody>${t.rows.map(row=>`<tr>${row.map(v=>`<td>${escHtml(fmt(v))}</td>`).join('')}</tr>`).join('')}</tbody></table>`).join('');
  const metricsHtml=r?`<div class="metrics">${r.metrics.map(([k,v])=>`<div class="metric"><span>${escHtml(k)}</span><strong>${escHtml(fmt(v))}</strong></div>`).join('')}</div>`:'';
  const imgHtml=state.plot?.pngB64?`<h2>科學圖表</h2><img src="data:image/png;base64,${state.plot.pngB64}" alt="Figure">`:'';
  const doc=`<!doctype html><html lang="zh-Hant"><head><meta charset="UTF-8"><title>Épure Biostat 分析報告</title><style>body{font-family:Georgia,"Noto Serif TC","Microsoft JhengHei",sans-serif;max-width:920px;margin:40px auto;padding:0 24px;color:#1b2026;line-height:1.7}h1{border-bottom:2px solid #897451;padding-bottom:8px}h2{margin-top:32px;color:#2b3642}table{width:100%;border-collapse:collapse;margin:14px 0;font-size:14px}th,td{padding:8px 10px;border-bottom:1px solid #d8d3c8;text-align:left}thead th{border-top:2px solid #222;border-bottom:1.5px solid #222;background:#f7f5f0}tbody tr:last-child td{border-bottom:2px solid #222}.metrics{display:flex;flex-wrap:wrap;gap:12px;margin:16px 0}.metric{border:1px solid #d8d3c8;background:#f7f5f0;padding:10px 14px;min-width:120px}.metric span{display:block;font-size:12px;color:#666}.metric strong{font-size:20px}img{max-width:100%;height:auto;border:1px solid #ddd;margin-top:12px}.summary{background:#f7f5f0;border-left:3px solid #897451;padding:10px 14px;font-family:monospace}</style></head><body><h1>Épure Biostat 分析報告</h1><p>資料檔案：<strong>${escHtml(state.data?.name||'')}</strong> · 生成時間：${new Date().toLocaleString()}</p>${r?`<h2>${escHtml(r.title)}</h2><p>有效樣本 n = ${r.n} · 排除缺失 ${r.removed} 列</p>${r.summary?`<p class="summary">${escHtml(r.summary)}</p>`:''}${metricsHtml}${tblHtml}`:''}${imgHtml}</body></html>`;
  triggerDownload(new Blob([doc],{type:'text/html;charset=utf-8'}),`epure-report-${slug(state.data?.name||'biostat')}.html`);
});

const palettes={
  epure:['#897451','#3b5b7a','#a85a4c','#4c7c68','#7a638e','#b5843f'],
  science:['#0065a3','#e64b35','#008878','#644693','#f19c31','#49352c'],
  nejm:['#bc3c29','#0072b5','#e18727','#20854e','#7876b1','#6f99ad'],
  lancet:['#00468b','#ed0000','#42b540','#0099b4','#925e9f','#fdaf91'],
  jama:['#374e55','#df8f44','#00a1d5','#b24745','#79af97','#6a6599'],
  jco:['#0073c2','#efc000','#868686','#cd534c','#7aa6dc','#003c67'],
  gray:['#222222','#888888','#555555','#bbbbbb','#777777','#dddddd'],
  nature:['#3c5488','#00a087','#e64b35','#4dbbd5','#8491b4','#f39b7f'],
  accessible:['#0072b2','#d55e00','#009e73','#cc79a7','#e69f00','#56b4e9']
};
function refreshGroups(prefix){
  const x=$(prefix+'x').value,y=$(prefix+'y').value;
  optionList(prefix+'km-group',[{value:'',label:'（不分組：整體存活）'},...columns(c=>c.valid>0&&c.unique>=2&&c.unique<=20&&![x,y].includes(c.name),true)]);
}
function renderTerms(){
  const panel=$('cox-panel');
  panel.hidden=$('method').value!=='cox';
  if(panel.hidden)return;
  const old=panel.boundData===state.data?selectedTerms():[];panel.boundData=state.data;
  $('terms').replaceChildren();
  const all=state.data?.columns||[];
  for(const c of [...all.filter(c=>c.derived),...all.filter(c=>!c.derived)]){
    if([$('x').value,$('y').value].includes(c.name)||c.unique<2||(!c.numeric&&c.unique>20))continue;
    const row=el('div',undefined,'term'), label=el('label'), box=el('input'), choice=el('select');
    box.type='checkbox';box.value=c.name;
    const prev=old.find(t=>t.name===c.name);
    box.checked=!!prev;
    label.append(box,document.createTextNode(c.name));
    choice.setAttribute('aria-label',c.name+' 編碼或參照組');
    if(c.numeric)choice.add(new Option('連續 • 每增加 1 單位',''));
    if(c.unique<=20)for(const v of c.categories||[])choice.add(new Option('參照組 • '+v,'='+v));
    if(prev)choice.value=prev.ref===null?'':'='+prev.ref;
    choice.disabled=!box.checked;
    box.onchange=()=>choice.disabled=!box.checked;
    row.append(label,choice);$('terms').append(row);
  }
  if(!$('terms').childElementCount)$('terms').textContent='沒有可用的共變數，請確認時間及事件欄位。';
}
function selectedTerms(){
  return [...$('terms').querySelectorAll('input:checked')].map(b=>({name:b.value,ref:b.closest('.term').querySelector('select').value.slice(1)||null}));
}
function renderStyles(reset=false){
  const t=$('plot-type').value,km=t==='km',forest=t==='forest';
  $('km-style').hidden=!km;$('forest-style').hidden=!forest;
  $('point-style').hidden=!['box','violin','scatter','strip','swarm','resid','lmplot','relplot','pairplot','pairgrid','jointgrid','facetgrid','objects'].includes(t);
  $('p-style').hidden=!km&&!forest;$('p-position').hidden=!km;
  $('legend-config').hidden=!km&&t!=='roc';
  $('plot-x-label').hidden=forest;
  $('lineWidth').parentElement.hidden=!forest&&!km;
  $('group-colors').hidden=forest;
  $('palette').parentElement.hidden=forest;
  $('plot-type').querySelector('[value=forest]').disabled=!state.cox;
  $('axes').hidden=forest||t==='roc';
  const col=km?$('plot-km-group').value:['box','violin','bar'].includes(t)?$('plot-x').value:'';
  const cats=getCol(col)?.categories||[], panel=$('group-colors');
  const key=JSON.stringify([col,cats]);
  if(reset||panel.dataset.key!==key){
    panel.replaceChildren();panel.dataset.key=key;
    const palette=palettes[$('palette').value];
    cats.forEach((v,i)=>{
      const label=el('label',v),input=el('input');
      input.type='color';input.value=i?palette[i%palette.length]:$('plot-color').value;
      input.oninput=()=>{if(!i)$('plot-color').value=input.value;};
      label.append(input);panel.append(label);
    });
  }
}
function styles(){
  const size=num('font-size')||12, palette=palettes[$('palette').value];
  const picks=[...$('group-colors').querySelectorAll('input')];
  const opts={colors:Array.from({length:30},(_,i)=>picks[i]?.value||(i?palette[i%palette.length]:$('plot-color').value)),
    colorMap:Object.fromEntries(picks.map(p=>[p.parentElement.textContent,p.value])),
    riskTitle:$('riskTitle').value,forestLabels:[...$('forest-labels').querySelectorAll('input')].map(i=>i.value.trim())};
  for(const k of ['risk','showP','legend','showStats','showCI'])opts[k]=$(k).checked;
  for(const [k,v] of Object.entries({titleSize:size+2,axisSize:size,tickSize:size-1,legendSize:size-1,statSize:size-1,riskSize:size-2,riskTitleSize:size,groupSize:size-2,pointSize:4,opacity:65,markerSize:7,lineWidth:2,pX:3,pY:8})){
    if($(k).closest('[hidden]')===null&&!$(k).checkValidity())throw Error('請確認「'+$(k).parentElement.firstChild.textContent+'」的數值範圍。');
    opts[k]=$(k).checkValidity()?(num(k)??v):v;
  }
  return opts;
}
$('terms').addEventListener('change',clearResult);
$('palette').onchange=()=>{$('plot-color').value=palettes[$('palette').value][0];renderStyles(true);};
$('plot-color').oninput=()=>{const first=$('group-colors').querySelector('input');if(first)first.value=$('plot-color').value;};
$('plot-km-group').addEventListener('change',()=>renderStyles());
$('design').addEventListener('input',markPlotStale);
$('design').addEventListener('change',markPlotStale);
$('plot-controls').addEventListener('input',markPlotStale);
function prepareForest(req,r){
  state.cox=req;
  $('plot-type').querySelector('[value=forest]').disabled=false; $('plot-type').value='forest';
  plotFields(req.x,req.y);
  $('forest-labels').replaceChildren();
  for(const row of r.tables[0].rows){
    const label=el('label',row[0]),input=el('input');
    input.placeholder=row[0];input.maxLength=80;label.append(input);$('forest-labels').append(label);
  }
}


EXT.init();analysisFields();plotFields();busy(false);
