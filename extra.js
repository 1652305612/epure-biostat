'use strict';
/* Forms and flows for extra.py. Loaded before app.js; reads its helpers ($, el, ask, state…) at call time. */
const EXT=(()=>{
  const ALT=['alt','對立假設','sel',[['two-sided','雙尾'],['greater','單尾：大於'],['less','單尾：小於']]];
  const ADJ=['adjust','多重比較校正','sel',[['holm','Holm'],['bonferroni','Bonferroni'],['fdr_bh','FDR (Benjamini-Hochberg)'],['none','不校正']]];
  /* spec: [key, label, type, options/filter/default, extra]; types: col, cols, sel, num, text, level, flag */
  const methods={
    describe_multi:{g:'資料探索與常態性',t:'多變數描述統計（可分組）',n:'一次描述多個數值或類別欄位，可依組別分開呈現。',f:[['x','變數（可複選）','cols','any'],['group','分組欄位（選填）','col','cat?']]},
    table1:{g:'資料探索與常態性',t:'Table 1 基本特性表',n:'論文常用的基本特性表，依資料分布自動選擇摘要方式與檢定。',f:[['group','分組欄位','col','cat'],['x','要列入的變數（可複選）','cols','any'],['rule','數值變數呈現','sel',[['auto','自動（依 Shapiro-Wilk）'],['normal','一律 mean ± SD'],['nonnormal','一律 median [IQR]']]]]},
    normality_multi:{g:'資料探索與常態性',t:'常態性檢定（多變數／分組，附 Q–Q 圖）',n:'同時檢查多個欄位或各組的常態性。',f:[['x','數值欄位（可複選）','cols','num'],['group','分組欄位（選填）','col','cat?']]},
    ttest_one:{g:'兩組比較',t:'單一樣本 t 檢定',n:'比較平均值與指定數值。',f:[['x','數值欄位','col','num'],['mu','檢定值 μ₀','num',0],ALT]},
    ttest_ind:{g:'兩組比較',t:'獨立樣本 t 檢定（Student + Welch）',n:'分組欄位需剛好兩組，並以 Levene 檢定提示採用哪一列。',f:[['x','數值欄位','col','num'],['group','分組欄位（2 組）','col','bin'],ALT]},
    sign:{g:'兩組比較',t:'符號檢定（Sign test）',n:'只看差值方向的成對或單一樣本檢定。',f:[['x','第一個數值欄位','col','num'],['y','第二個數值欄位（空白則與檢定值比較）','col','num?'],['mu','檢定值','num',0]]},
    anova2:{g:'多組比較（附事後比較）',m:1,t:'雙因子 ANOVA（Two-way）',n:'同時檢定兩個因子及其交互作用。',f:[['y','依變項（數值）','col','num'],['a','因子 A','col','cat'],['b','因子 B','col','cat'],['inter','交互作用','sel',[['yes','納入'],['no','不納入']]],['ss','平方和','sel',[['2','Type II'],['3','Type III']]]]},
    ancova:{g:'多組比較（附事後比較）',m:1,t:'共變數分析（ANCOVA）',n:'控制連續共變數後比較各組平均。',f:[['y','依變項（數值）','col','num'],['group','分組欄位','col','cat'],['x','共變數（可複選）','cols','num']]},
    rm_anova:{g:'多組比較（附事後比較）',t:'重複量數 ANOVA（RM-ANOVA）',n:'每列一位受試者、每欄一個時點（寬格式）。',f:[['x','各時點欄位（依順序勾選）','cols','num'],ADJ]},
    friedman:{g:'多組比較（附事後比較）',t:'Friedman 檢定（重複量測無母數）',n:'三個以上重複量測的無母數比較。',f:[['x','各時點欄位（至少 3 個）','cols','num'],ADJ]},
    mcnemar:{g:'類別關聯與相關分析',t:'McNemar 檢定（配對二元）',n:'同一批受試者前後兩次二元結果的改變。',f:[['x','第一次結果','col','bin'],['y','第二次結果','col','bin']]},
    cochran:{g:'類別關聯與相關分析',t:"Cochran's Q 檢定",n:'三個以上配對二元結果的比較。',f:[['x','二元欄位（至少 3 個）','cols','bin']]},
    binomial:{g:'類別關聯與相關分析',t:'單一比例檢定（二項式）',n:'觀察比例與指定比例的精確檢定。',f:[['x','類別欄位','col','cat'],['eventVal','要計算比例的類別','level','x'],['p0','檢定比例','num',.5],ALT]},
    corr_matrix:{g:'類別關聯與相關分析',t:'相關矩陣（Pearson／Spearman／Kendall／偏相關）',n:'兩兩相關並附熱圖；加入控制變項即為偏相關。',f:[['x','數值欄位（至少 2 個）','cols','num'],['method','方法','sel',[['pearson','Pearson'],['spearman','Spearman'],['kendall','Kendall τ-b']]],['cov','控制變項（選填）','cols','num?']]},
    mlinreg:{g:'迴歸、存活分析與診斷效能',m:1,t:'多元線性迴歸',n:'多個自變項預測數值結果，附標準化係數、VIF 與殘差圖。',f:[['y','依變項（數值）','col','num'],['x','自變項（可複選）','cols','any']]},
    mlogreg:{g:'迴歸、存活分析與診斷效能',m:1,t:'多變量羅吉斯迴歸（附森林圖）',n:'多個自變項預測二元結果，輸出調整後與單變量 OR。',f:[['y','二元結果','col','bin'],['eventVal','事件類別','level','y'],['x','自變項（可複選）','cols','any']]},
    poisson:{g:'迴歸、存活分析與診斷效能',m:1,t:'Poisson／負二項迴歸',n:'計數資料迴歸，輸出發生率比 IRR。',f:[['y','計數結果','col','num'],['x','自變項（可複選）','cols','any'],['offset','暴露量（選填）','col','num?'],['family','模型','sel',[['poisson','Poisson'],['negbin','負二項（過度離散）']]]]},
    lmm:{g:'迴歸、存活分析與診斷效能',m:1,t:'線性混合模型（LMM）',n:'處理重複量測或群集資料；資料需為長格式。',f:[['y','依變項（數值）','col','num'],['x','固定效果（可複選）','cols','any'],['group','群集／受試者欄位','col','id'],['slope','隨機斜率（選填）','col','num?']]},
    roc_multi:{g:'迴歸、存活分析與診斷效能',m:1,t:'多指標 ROC 比較（DeLong）',n:'比較多個指標的 AUC，可加入合併模型。',f:[['y','二元結果','col','bin'],['eventVal','陽性類別','level','y'],['x','指標（可複選）','cols','num'],['dir','方向','sel',[['auto','自動'],['higher','數值越高越傾向陽性'],['lower','數值越低越傾向陽性']]],['combine','加入合併模型（羅吉斯）','flag']]},
    diagnostic:{g:'診斷一致性與研究設計',t:'診斷檢定 2×2（敏感度／特異度）',n:'敏感度、特異度、PPV、NPV、概似比與信賴區間。',f:[['x','檢驗結果','col','bin'],['testVal','檢驗陽性類別','level','x'],['y','黃金標準','col','bin'],['refVal','有病類別','level','y']]},
    kappa:{g:'診斷一致性與研究設計',t:'Kappa 一致性（Cohen／Fleiss）',n:'兩位評分者用 Cohen，三位以上自動改用 Fleiss。',f:[['x','評分者欄位（可複選）','cols','cat'],['weights','加權（限兩位評分者）','sel',[['none','不加權'],['linear','線性'],['quadratic','平方']]]]},
    icc:{g:'診斷一致性與研究設計',t:'組內相關係數 ICC',n:'連續評分的信度，列出六種 ICC。',f:[['x','評分者欄位（可複選）','cols','num']]},
    bland_altman:{g:'診斷一致性與研究設計',t:'Bland-Altman 一致性分析',n:'比較兩種量測方法的偏差與一致性界限。',f:[['x','方法 A','col','num'],['y','方法 B','col','num']]},
    power:{g:'診斷一致性與研究設計',m:1,free:1,t:'樣本數／檢定力計算（不需資料）',n:'雙尾檢定、兩組 1:1 分配。',f:[['design','研究設計','sel',[['ttest2','兩獨立組平均數'],['paired','成對平均數'],['anova','多組平均數（ANOVA）'],['prop2','兩組比例'],['corr','相關係數'],['logrank','存活分析（Log-rank）']]],['solve','要計算','sel',[['n','所需樣本數'],['power','檢定力']]],
      ['power','目標檢定力','num',.8,{solve:['n']}],['n','每組樣本數（相關為總數）','num',50,{solve:['power']}],['d',"Cohen's d",'num',.5,{design:['ttest2','paired']}],['f',"Cohen's f",'num',.25,{design:['anova']}],['k','組數','num',3,{design:['anova']}],['p1','第一組比例','num',.3,{design:['prop2']}],['p2','第二組比例','num',.5,{design:['prop2']}],['r','預期相關 r','num',.3,{design:['corr']}],['hr','預期 HR','num',.7,{design:['logrank']}],['er','事件發生比例','num',.5,{design:['logrank']}]]}
  };
  /* extra options attached to methods that already have their own controls */
  const more={
    km:[['weight','組間檢定','sel',[['logrank','Log-rank（標準）'],['wilcoxon','Gehan-Breslow-Wilcoxon'],['tarone','Tarone-Ware'],['peto','Peto-Peto']]],['timepoints','特定時間點存活率（選填）','text','例如 12, 24']],
    cox:[['strata','分層變數（選填）','col','cat?']],
    welch:[ALT],mannwhitney:[ALT],paired_t:[ALT],wilcoxon:[ALT],
    chi:[['yates','2×2 使用 Yates 連續性校正','flag']]
  };
  const X=['x','X 軸（類別）','col','cat'],XN=['x','X 軸（數值）','col','num'],Y=['y','Y 軸（數值）','col','num'],YO=['y','Y 軸（選填，數值）','col','num?'],H=['hue','顏色分組（選填）','col','cat?'],C=['col','分面欄位（選填）','col','cat?'],V=['vars','數值欄位（至少 2 個）','cols','num'],
    ERR=['err','誤差線','sel',[['ci','95% CI'],['se','標準誤 SE'],['sd','標準差 SD'],['none','不顯示']]],EST=['est','中心值','sel',[['mean','平均值'],['median','中位數']]],K=(...o)=>['kind','圖形種類','sel',o.map(v=>[v,v])],
    MAP=['cmap','色階','sel',['vlag','coolwarm','icefire','RdBu_r','viridis','mako','rocket'].map(v=>[v,v])];
  const plots={
    strip:['類別比較','帶狀散點圖 Strip plot',[X,Y,H]],swarm:['類別比較','蜂群圖 Swarm plot',[X,Y,H]],boxen:['類別比較','增強盒鬚圖 Boxen plot',[X,Y,H]],point:['類別比較','點估計圖 Point plot',[X,Y,H,ERR,EST]],barmean:['類別比較','長條圖（平均 ± 誤差）',[X,Y,H,ERR,EST]],
    line:['分布與關係','折線圖 Line plot',[XN,Y,H,ERR,EST]],kde:['分布與關係','核密度圖 KDE plot',[XN,YO,H]],ecdf:['分布與關係','經驗累積分布 ECDF',[XN,H]],rug:['分布與關係','地毯圖 Rug plot',[XN,H]],resid:['分布與關係','殘差圖 Residual plot',[XN,Y]],
    heatmap:['矩陣','相關熱圖 Heatmap',[V,['corr','相關方法','sel',[['pearson','Pearson'],['spearman','Spearman'],['kendall','Kendall']]],MAP]],clustermap:['矩陣','階層聚類熱圖 Clustermap',[V,MAP]],
    catplot:['分面與組合圖','catplot（類別 × 分面）',[X,Y,H,C,K('strip','swarm','box','violin','boxen','bar','point')]],displot:['分面與組合圖','displot（分布 × 分面）',[XN,H,C,K('hist','kde','ecdf')]],relplot:['分面與組合圖','relplot（關係 × 分面）',[XN,Y,H,C,K('scatter','line')]],lmplot:['分面與組合圖','lmplot（迴歸 × 分面）',[XN,Y,H,C]],
    pairplot:['分面與組合圖','pairplot（兩兩配對）',[V,H]],jointplot:['分面與組合圖','jointplot（雙變數＋邊際分布）',[XN,Y,H,K('scatter','kde','hist','hex','reg')]],facetgrid:['分面與組合圖','FacetGrid（自訂分面）',[XN,YO,['col','分面欄位','col','cat'],H]],pairgrid:['分面與組合圖','PairGrid（上散布／下密度）',[V,H]],jointgrid:['分面與組合圖','JointGrid（散布＋盒鬚邊際）',[XN,Y,H]],
    objects:['分面與組合圖','so.Plot（Objects 介面）',[['x','X 軸','col','any'],Y,H]],palette:['工具','調色盤預覽',[]]
  };
  const test={any:c=>c.valid>0&&c.unique>=2,num:c=>c.numeric&&c.valid>0,cat:c=>c.valid>0&&c.unique>=2&&c.unique<=20,bin:c=>c.valid>0&&c.unique===2,id:c=>c.unique>=3};
  const cols=()=>state.data?.columns||[];

  /* ---- generic form ---- */
  function checklist(items,{selected=[],onchange,note}={}){
    const box=el('div',undefined,'picker'),bar=el('div',undefined,'picker-bar'),find=el('input'),count=el('span','','muted small'),list=el('div',undefined,'picker-list');
    find.type='search';find.placeholder='搜尋欄位…';find.setAttribute('aria-label','搜尋欄位');
    const order=[];
    const sync=()=>{count.textContent=order.length?`已選 ${order.length}：${order.join('、')}`:'尚未選擇';};
    for(const c of items){
      const l=el('label',undefined,'group-chip'),b=el('input');b.type='checkbox';b.value=c.name;
      if(selected.includes(c.name)){b.checked=true;order.push(c.name);}
      b.addEventListener('change',()=>{const i=order.indexOf(c.name);if(b.checked&&i<0)order.push(c.name);if(!b.checked&&i>=0)order.splice(i,1);sync();onchange?.();});
      l.append(b,document.createTextNode(c.name+(note?note(c):'')));list.append(l);
    }
    if(!items.length)list.append(el('span','沒有符合條件的欄位','muted small'));
    find.addEventListener('input',()=>{const q=find.value.trim().toLowerCase();for(const l of list.querySelectorAll('label'))l.hidden=!l.textContent.toLowerCase().includes(q);});
    if(items.length>8)bar.append(find);
    bar.append(count);box.append(bar,list);sync();
    box.values=()=>[...order];
    return box;
  }
  function form(host,spec,onchange){
    const same=host.spec===spec&&host.bound===state.data;
    if(same)return;
    const old=host.spec===spec&&host.read?host.read():{};
    host.spec=spec;host.bound=state.data;host.replaceChildren();
    const ctl={},grid=el('div',undefined,'form-grid');host.append(grid);
    const levelOf=(key,src)=>{const c=getCol(ctl[src].value),v=c?.categories||[];const s=ctl[key],keep=s.value;s.replaceChildren(...v.map(a=>new Option(`${a} (n=${c.counts[a]})`,a)));s.value=v.includes(keep)?keep:guessEventValue(v);};
    const used=new Set();
    for(const [key,label,type,arg] of spec){
      if(type==='cols'){
        const w=el('div',undefined,'picker-wrap');w.append(el('strong',label));
        const box=checklist(cols().filter(test[arg.replace('?','')]),{selected:old[key]||[],onchange});w.append(box);host.append(w);ctl[key]={get value(){return box.values();},wrap:w};continue;
      }
      const l=el('label',type==='flag'?undefined:label);let c;
      if(type==='flag'){c=el('input');c.type='checkbox';l.className='flag';l.append(c,document.createTextNode(label));c.checked=!!old[key];}
      else if(type==='num'){c=el('input');c.type='number';c.step='any';c.value=old[key]??arg;}
      else if(type==='text'){c=el('input');c.placeholder=arg||'';c.value=old[key]||'';}
      else{
        c=el('select');
        if(type==='sel')c.append(...arg.map(([v,t])=>new Option(t,v)));
        if(type==='col'){
          const opt=arg.endsWith('?'),f=arg.replace('?','');let list=cols().filter(test[f]);
          if(['cat','bin','id'].includes(f))list=[...list.filter(q=>q.derived),...list.filter(q=>!q.numeric&&!q.derived),...list.filter(q=>q.numeric)];
          if(opt)c.append(new Option('（不使用）',''));
          c.append(...list.map(q=>new Option(q.name,q.name)));
          if(!list.length&&!opt)c.append(new Option('沒有符合條件的欄位',''));
          if(!opt){const free=list.find(q=>!used.has(q.name));if(free){c.value=free.name;used.add(free.name);}}
        }
        if(old[key]!==undefined&&[...c.options].some(o=>o.value===old[key]))c.value=old[key];
      }
      l.append(c);grid.append(l);ctl[key]=c;c.wrap=l;
    }
    const sync=()=>{for(const [key,,type,arg,when] of spec){if(type==='level')levelOf(key,arg);if(when)ctl[key].wrap.hidden=!Object.entries(when).every(([k,v])=>v.includes(ctl[k].value));}};
    for(const [key,,type] of spec)if(type!=='cols')ctl[key].addEventListener('change',()=>{for(const [k,,t,a] of spec)if(t==='level'&&a===key)levelOf(k,a);for(const [k,,,,when] of spec)if(when&&key in when)ctl[k].wrap.hidden=!when[key].includes(ctl[key].value)||!Object.entries(when).every(([q,v])=>v.includes(ctl[q].value));onchange?.();});
    sync();
    for(const [key,,type] of spec)if(type==='level'&&old[key]&&[...ctl[key].options].some(o=>o.value===old[key]))ctl[key].value=old[key];
    host.read=()=>Object.fromEntries(spec.map(([k,,t])=>[k,t==='flag'?ctl[k].checked:ctl[k].value]));
    host.ctl=ctl;
  }
  function missingField(host){for(const [k,label,t,a] of host.spec){if(t==='col'&&!a.endsWith('?')&&!host.ctl[k].value||t==='cols'&&!a.endsWith('?')&&!host.ctl[k].value.length)return label;}return '';}

  /* ---- analysis panel ---- */
  function syncAnalysis(m){
    const full=methods[m],host=$('method-extra'),spec=full?full.f:more[m];
    host.hidden=!spec;
    if(spec)form(host,spec,clearResult);else host.spec=null;
    $('x-label').hidden=!!full;
    if(!full)return false;
    for(const id of ['y-label','group-a-label','group-b-label','event-val-label','km-group-label','multi-group-wrap','cox-panel'])$(id).hidden=true;
    $('method-note').textContent=full.n;
    return true;
  }
  const extraP=()=>$('method-extra').hidden?{}:$('method-extra').read();
  async function runAnalysis(m){
    const host=$('method-extra'),need=missingField(host);
    if(need){msg(`請選擇「${need}」。`,true);return;}
    busy(true);clearResult();msg('正在計算統計結果…');
    try{showResult(await ask({op:'analyze_ext',method:m,p:host.read(),alpha:Number($('alpha').value),missing:$('missing').value,needsModels:!!methods[m].m}));msg('統計分析已完成。');}
    catch(e){msg('分析未完成：'+e.message,true);$('results').replaceChildren(empty('無法完成分析',e.message));}
    finally{busy(false);}
  }

  /* ---- plot panel ---- */
  function syncPlot(t){
    const spec=plots[t]?.[2],host=$('plot-extra');
    host.hidden=!spec?.length;
    if(!spec){host.spec=null;return false;}
    form(host,spec,markPlotStale);
    for(const id of ['plot-x-label','plot-y-label','plot-event-label','plot-km-group-label','plot-order-label','show-points-label'])$(id).hidden=true;
    renderStyles();updateGroupFilterUI();
    return true;
  }
  function plotRequest(t){const need=missingField($('plot-extra'));if(need)throw Error(`請選擇「${need}」。`);return {op:'plot_ext',p:$('plot-extra').read(),...(t==='palette'?{palettes}:{})};}

  /* ---- survival defaults ---- */
  const TIME=[/^overall survival.*(month|day|year|time)/i,/^(os|pfs|dfs|rfs|dss)\b.*(month|day|year|time)/i,/(survival|follow).*(month|day|year|time)/i,/(time|month|follow|存活|追蹤)/i];
  const EVENT=[/^overall survival status/i,/^(os|pfs|dfs|rfs|dss)\b.*(status|event)/i,/(event|death|died|vital|死亡|事件)/i,/status/i];
  const hit=(rules,list)=>{for(const r of rules){const c=list.find(q=>r.test(q.name));if(c)return c.name;}return '';};
  function survivalGuess(){return {time:hit(TIME,cols().filter(c=>c.numeric&&c.unique>5)),event:hit(EVENT,cols().filter(c=>c.unique===2))};}
  function presetSurvival(m,group){
    const g=survivalGuess();
    if(g.time&&[...$('x').options].some(o=>o.value===g.time)){$('x').value=g.time;analysisFields();}
    if(g.event&&[...$('y').options].some(o=>o.value===g.event)){$('y').value=g.event;populateEventSelect(g.event,'event-val');if(m==='km')refreshGroups('');renderTerms();}
    group=group||cols().findLast(c=>c.derived)?.name;
    if(!group)return;
    if(m==='km'&&[...$('km-group').options].some(o=>o.value===group))$('km-group').value=group;
    if(m==='cox')for(const b of $('terms').querySelectorAll('input'))if(b.value===group&&!b.checked){b.checked=true;b.dispatchEvent(new Event('change',{bubbles:true}));}
  }
  function goSurvival(m,group){$('method').value=m;$('method').dispatchEvent(new Event('change'));presetSurvival(m,group);$('analysis').scrollIntoView();}

  /* ---- preparation chapter ---- */
  const CUT=[['method','分組方式','sel',[['median','中位數'],['mean','平均值'],['tertile','三分位（3 組）'],['quartile','四分位（4 組）'],['custom','自訂切點'],['opt_surv','最佳切點：存活（最大選擇 log-rank）'],['opt_binary','最佳切點：二元結果（ROC Youden）']]],
    ['labels','組別標籤','sel',[['en','Low (≤ c) / High (> c)'],['plain','Low / High'],['zh','低 (≤ c) / 高 (> c)'],['range','≤ c / > c']]],
    ['name','新欄位名稱（選填）','text','空白則自動命名，例如 MSLN_median'],['cuts','自訂切點','text','例如 3, 10',{method:['custom']}],
    ['time','存活時間','col','num',{method:['opt_surv']}],['event','事件狀態','col','bin',{method:['opt_surv']}],['eventVal','事件發生的值','level','event',{method:['opt_surv']}],
    ['outcome','二元結果','col','bin',{method:['opt_binary']}],['outcomeVal','陽性的值','level','outcome',{method:['opt_binary']}],
    ['minprop','每組最少比例','num',.1,{method:['opt_surv','opt_binary']}],['perm','排列檢定次數','sel',[['1000','1,000'],['5000','5,000'],['0','不做']],{method:['opt_surv','opt_binary']}]];
  let cleanList,cutList;
  function renderPrep(){
    const list=cols().filter(c=>c.valid>0),gaps=c=>c.missing?`（缺 ${c.missing}）`:'';
    cleanList=checklist([...list.filter(c=>c.missing),...list.filter(c=>!c.missing)],{note:gaps});$('clean-cols').replaceChildren(cleanList);
    cutList=checklist(list.filter(c=>c.numeric&&c.unique>2));$('cut-x').replaceChildren(cutList);
    form($('cut-form'),CUT);
    const g=survivalGuess(),k=$('cut-form').ctl;
    if(g.time)k.time.value=g.time;
    if(g.event){k.event.value=g.event;k.event.dispatchEvent(new Event('change'));}
    $('prep-target').textContent=state.data?`目前資料表：${state.data.name}（n = ${state.data.rows}）`:'';
  }
  function modeText(){const a=$('clean-mode').value==='auto';$('clean-hint').textContent=a?'勾選結果變數（例如存活時間、事件）：這些欄位不插補，缺失的列直接刪除。其餘欄位依缺失率自動刪除或插補。':'勾選的欄位只要有缺失，該列就會刪除；未勾選的欄位保持原樣。';}
  function dropData(){for(const id of ['quality-result','clean-result','cut-result'])$(id).replaceChildren();renderPrep();}
  async function job(req,host,after,wait){
    if(!state.data||state.busy)return;
    busy(true);msg(wait);
    try{const r=await ask(req);if(r.data)renderData(r.data);host.replaceChildren(resultCard(r.result||r));addNote(r.result||r);after(r);}
    catch(e){msg(e.message,true);}
    finally{busy(false);}
  }
  function bindPrep(){
    $('run-quality').onclick=()=>job({op:'quality'},$('quality-result'),()=>msg('資料健檢完成。'),'正在檢查資料完整性…');
    $('clean-mode').onchange=modeText;modeText();
    $('run-clean').onclick=()=>{
      const c=cleanList?.values()||[],mode=$('clean-mode').value;
      if(mode==='custom'&&!c.length){msg('請先勾選要去除缺失值的欄位。',true);return;}
      $('cut-result').replaceChildren();
      job({op:'clean',mode,cols:c,sentinel:$('clean-codes').checked},$('clean-result'),r=>msg(`清理完成：${r.result.metrics[0][1]} 列 → ${r.result.n} 列，已切換至「${r.data.name}」。原始資料仍保留在上方分頁。`),'正在清理缺失值…');
    };
    $('run-cut').onclick=()=>{
      const x=cutList?.values()||[];
      if(!x.length){msg('請先選擇要分組的數值欄位。',true);return;}
      job({op:'cutpoint',p:{x,...$('cut-form').read()}},$('cut-result'),r=>{
        const bar=el('div',undefined,'result-actions next-actions');
        for(const [m,t] of [['km','用此分組做 Kaplan-Meier →'],['cox','用此分組做 Cox 迴歸 →']]){const b=el('button',t,'copy-btn');b.type='button';b.onclick=()=>goSurvival(m,r.made[0]);bar.append(b);}
        $('cut-result').firstChild.append(bar);msg(`已新增分組欄位：${r.made.join('、')}。`);
      },'正在建立分組…');
    };
  }

  /* ---- results notebook ---- */
  const notes=[];
  function resultCard(r){
    const c=el('div',undefined,'result-panel'),b=el('div',undefined,'result-content');c.append(b);b.append(el('h4',r.title));
    const g=el('div',undefined,'metrics');for(const [k,v] of r.metrics){const m=el('div',undefined,'metric');m.append(el('span',k),el('strong',fmt(v)));g.append(m);}b.append(g);
    if(r.figure)b.append(figure(r));
    for(const t of r.tables)b.append(el('h4',t.title),table(t.headers,t.rows));
    if(r.notes.length){const u=el('ul',undefined,'warning-list');for(const n of r.notes)u.append(el('li',n));b.append(u);}
    return c;
  }
  function figure(r){const w=el('figure',undefined,'inline-figure'),i=el('img');i.src='data:image/png;base64,'+r.figure;i.alt=r.title+' 圖表';const b=el('button','下載圖片 PNG','copy-btn');b.type='button';b.onclick=()=>triggerDownload(blob64(r.figure,'image/png'),`epure-${slug(r.title)||'figure'}.png`);w.append(i,b);return w;}
  function addNote(r){notes.push({kind:'result',r,data:state.data?.name||'（不需資料）',at:new Date()});if(notes.length>60)notes.shift();renderNotes();}
  function addPlot(png,title,meta){notes.push({kind:'plot',png,r:{title},meta,data:state.data?.name||'',at:new Date()});if(notes.length>60)notes.shift();renderNotes();}
  function renderNotes(){
    $('notebook-count').textContent=notes.length?`共 ${notes.length} 項`:'尚無結果';
    for(const id of ['notebook-export','notebook-clear'])$(id).disabled=!notes.length;
    $('notebook-list').replaceChildren(...notes.map((n,i)=>{
      const d=el('details',undefined,'note-item'),s=el('summary',`${i+1}. ${n.r.title}`),line=el('span',` ${n.data} · ${n.at.toLocaleTimeString()}`,'muted small');s.append(line);d.append(s);
      d.addEventListener('toggle',()=>{if(!d.open||d.childElementCount>1)return;if(n.kind==='plot'){const im=el('img');im.src='data:image/png;base64,'+n.png;im.alt=n.r.title;d.append(im,el('p',n.meta,'muted small'));}else d.append(resultCard(n.r));const x=el('button','移除此項','chip-toggle');x.type='button';x.onclick=()=>{notes.splice(notes.indexOf(n),1);renderNotes();};d.append(x);});
      return d;}).reverse());
  }
  function exportNotes(){
    const T=t=>`<h3>${escHtml(t.title)}</h3><div class="w"><table><tr>${t.headers.map(h=>`<th>${escHtml(h)}</th>`).join('')}</tr>${t.rows.map(r=>`<tr>${r.map(v=>`<td>${escHtml(fmt(v))}</td>`).join('')}</tr>`).join('')}</table></div>`,I=b=>`<img alt="" src="data:image/png;base64,${b}">`;
    const body=notes.map((n,i)=>`<section><h2>${i+1}. ${escHtml(n.r.title)}</h2><p class="m">${escHtml(n.data)} · ${escHtml(n.at.toLocaleString())}</p>${n.kind==='plot'?I(n.png)+`<p class="m">${escHtml(n.meta)}</p>`:`${n.r.summary?`<p class="s">${escHtml(n.r.summary)}</p>`:''}<p>${n.r.metrics.map(([k,v])=>`<b>${escHtml(k)}</b> ${escHtml(fmt(v))}`).join('　')}</p>${n.r.figure?I(n.r.figure):''}${n.r.tables.map(T).join('')}${n.r.notes.length?`<ul>${n.r.notes.map(q=>`<li>${escHtml(q)}</li>`).join('')}</ul>`:''}`}</section>`).join('');
    triggerDownload(new Blob([`<!doctype html><html lang="zh-Hant"><meta charset="UTF-8"><title>Épure Biostat 結果簿</title><style>body{font:15px/1.7 "Segoe UI","Microsoft JhengHei",sans-serif;max-width:960px;margin:40px auto;padding:0 24px;color:#1b2026}h1,h2{font-family:Georgia,"PMingLiU",serif;font-weight:400}section{border-top:1px solid #b8b1a4;padding:14px 0;break-inside:avoid-page}.w{overflow:auto}table{border-collapse:collapse;font-size:13px;margin:8px 0}th,td{padding:6px 10px;border-bottom:1px solid #d8d3c8;text-align:left}th{background:#f7f5f0}img{max-width:100%}.m{color:#666;font-size:13px}.s{background:#f7f5f0;padding:8px 12px;font-family:monospace}</style><h1>Épure Biostat 結果簿</h1>${body}</html>`],{type:'text/html;charset=utf-8'}),'epure-notebook.html');
  }

  function init(){
    const addOption=(sel,label,value,text)=>{let g=[...sel.querySelectorAll('optgroup')].find(o=>o.label===label);if(!g){g=el('optgroup');g.label=label;sel.append(g);}g.append(new Option(text,value));};
    for(const [k,m] of Object.entries(methods))addOption($('method'),m.g,k,m.t);
    for(const [k,p] of Object.entries(plots))addOption($('plot-type'),p[0],k,p[1]);
    bindPrep();renderPrep();renderNotes();
    $('notebook-export').onclick=exportNotes;$('notebook-clear').onclick=()=>{notes.length=0;renderNotes();};
    $('open-power').onclick=()=>{$('method').value='power';$('method').dispatchEvent(new Event('change'));busy(state.busy);$('analysis').scrollIntoView();};
  }
  return {init,methods,plots,more,syncAnalysis,extraP,runAnalysis,syncPlot,plotRequest,presetSurvival,renderPrep,dropData,addNote,addPlot,figure};
})();
