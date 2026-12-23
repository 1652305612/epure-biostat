/* Browser-scoped Python worker. Only public runtime dependencies are downloaded. */
const BASE='https://cdn.jsdelivr.net/pyodide/v0.27.7/full/';
let runtime;
async function init(){
  if(runtime)return runtime;
  postMessage({type:'status',text:'載入 Python 科學運算環境…'});
  importScripts(BASE+'pyodide.js');
  const p=await loadPyodide({indexURL:BASE});
  postMessage({type:'status',text:'載入 SciPy、pandas 與 Matplotlib…'});
  await p.loadPackage(['numpy','pandas','scipy','matplotlib','micropip','xlrd']);
  postMessage({type:'status',text:'安裝 seaborn 與 Excel 讀取套件…'});
  const wheels=['et_xmlfile-2.0.0-py3-none-any.whl','openpyxl-3.1.5-py2.py3-none-any.whl','seaborn-0.13.2-py3-none-any.whl'].map(name=>new URL('vendor/'+name,self.location.href).href);
  p.globals.set('wheel_urls_json',JSON.stringify(wheels));
  await p.runPythonAsync("import json, micropip\nawait micropip.install(json.loads(wheel_urls_json), deps=False)");
  for(const file of ['engine.py','extra.py']){
    const res=await fetch(file+'?v=20261223a'); if(!res.ok)throw Error('無法載入統計引擎程式。');
    await p.runPythonAsync(await res.text());
  }
  runtime=p;
  postMessage({type:'status',text:'統計引擎就緒',ready:true}); return p;
}
self.onmessage=async ({data:m})=>{
  try{
    const p=await init();
    if(m.request.method==='cox'||m.request.type==='forest'||m.request.needsModels){
      postMessage({type:'status',text:'載入迴歸模型套件…'});
      await p.loadPackage('statsmodels');
    }
    if(m.bytes){p.FS.writeFile('/inputdata',new Uint8Array(m.bytes));}
    if(m.fontBytes){p.FS.writeFile('/customfont',new Uint8Array(m.fontBytes));}
    p.globals.set('request_json',JSON.stringify(m.request));
    const result=await p.runPythonAsync('json.dumps(dispatch(json.loads(request_json)), ensure_ascii=False, allow_nan=False)');
    postMessage({type:'result',id:m.id,result:JSON.parse(result)});
  }catch(error){
    let message=String(error.message||error); const lines=message.trim().split('\n'); message=lines[lines.length-1].replace(/^(ValueError|RuntimeError|ParserError|KeyError|Error):\s*/,'');
    postMessage({type:'error',id:m.id,message,uninitialized:!runtime});
  }finally{if(runtime){for(const f of ['/inputdata','/customfont'])try{runtime.FS.unlink(f)}catch{}}}
};
