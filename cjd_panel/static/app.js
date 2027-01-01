'use strict';
const $ = id => document.getElementById(id);
const escapeHTML = value => String(value ?? '').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const date = stamp => stamp ? new Date(stamp).toLocaleString('es-ES') : '—';
const fmt = (v,d=1) => Number.isFinite(v)?v.toLocaleString('es-ES',{maximumFractionDigits:d}):'—';
const confirmedOvenReadings=new Map();
function lastConfirmedOvenReading(origin,reading){
 const key='cjd-last-reading-v1:'+origin;
 const valid=sample=>['physical','simulator'].includes(sample?.mode)&&
  typeof sample.timestamp==='string'&&Number.isFinite(Date.parse(sample.timestamp))&&
  Number.isFinite(sample.pv)&&Number.isFinite(sample.sv);
 if(!confirmedOvenReadings.has(origin)){
  let saved=null;
  try{saved=JSON.parse(localStorage.getItem(key));}catch{/* Storage is optional. */}
  confirmedOvenReadings.set(origin,valid(saved)?saved:null);
 }
 const saved=confirmedOvenReadings.get(origin);
 if(valid(reading)){
  const {timestamp,pv,sv,step,state,memory,minutes,mode,port}=reading;
  const sample={timestamp,pv,sv,step,state,memory,minutes,mode,port};
  if(JSON.stringify(saved)!==JSON.stringify(sample)){
   confirmedOvenReadings.set(origin,sample);
   try{localStorage.setItem(key,JSON.stringify(sample));}catch{/* Keep the in-memory reading. */}
  }
  return sample;
 }
 if(!saved||reading?.mode&&saved.mode!==reading.mode)return null;
 if(reading?.mode==='physical'&&reading.port&&saved.port!==reading.port)return null;
 return saved;
}
const duration = seconds => Number.isFinite(seconds)?`${Math.floor(seconds/3600)} h ${Math.floor(seconds%3600/60)} min ${Math.floor(seconds%60)} s`:'—';
const elapsedLabel=seconds=>{
 const total=Math.floor(seconds),hours=Math.floor(total/3600),minutes=Math.floor(total%3600/60);
 return [hours?hours+' h':'',minutes?minutes+' min':'',total%60||!hours&&!minutes?total%60+' s':''].filter(Boolean).join(' ');
};
const states={running:'En curso',paused:'Pausada',ended:'Finalizada',interrupted:'Interrumpida',imported:'Importada'};
const colors=['#11a77c','#d97706','#8b5cf6','#2386e2','#cf4779','#778b17','#a46a39'];
let state={},profiles=[],selected=null,draft=null,dirty=false,firingDirty=false,busy=false,page='control';
let savingProfile=false,profileCreationId=null,profilesLoaded=false;
let firings=[],selectedFirings=new Set(),details=[],detailID=null,loadProfileID=null,importType=null,token=sessionStorage.getItem('cjd-token')||'';
let requestedUpdate=null,lastUpdateError=null;
let editingSchedule=null;
let stateRequest=0;
let pointerDown=false;
window.addEventListener('pointerdown',event=>{
 pointerDown=true;
 if(!$('desktop-curve-options').hidden&&!event.target.closest?.('#desktop-curve-picker'))closeCurvePicker();
},{passive:true});
window.addEventListener('pointerup',()=>{setTimeout(()=>{pointerDown=false;},0);},{passive:true});
window.addEventListener('pointercancel',()=>{pointerDown=false;},{passive:true});
let toastTimer,lastMemoryKey='',lastTableKey='',lastProfileKey='',historyListKey='';
let segmentClock=null;
let journey={memory:null,step:0,fraction:0,active:null},lastState=null,lastModeKey=null;
let lastCompletion=null;
let answeredConnectionPrompt=null;
const connectionPromptReasons={
 usb_missing:'No se detecta el adaptador RS485‑USB. Comprueba que esté conectado al equipo Linux.',
 port_unavailable:'Se detecta el adaptador USB, pero no se puede abrir su puerto. Comprueba si está ocupado o si faltan permisos.',
 no_response:'El adaptador USB está disponible, pero el CJD‑9000P no responde por RS485. Comprueba que el programador esté encendido y revisa la conexión RS485.',
 invalid_response:'Todavía no se ha podido confirmar una lectura válida del CJD‑9000P.'
};
function toast(message,error=false){clearTimeout(toastTimer);$('toast').textContent=message;$('toast').className=error?'error':'';$('toast').hidden=false;toastTimer=setTimeout(()=>$('toast').hidden=true,error?10000:5000);}
function safe(fn){return async(...args)=>{try{await fn(...args);}catch(e){toast(e.message,true);}};}
async function api(path,options={}){
 const headers={'X-CJD-Request':'1',...options.headers};if(token)headers.Authorization='Basic '+btoa(String.fromCharCode(...new TextEncoder().encode(':'+token)));
 if(options.body&&typeof options.body!=='string'&&!(typeof Blob!=='undefined'&&options.body instanceof Blob)){options.body=JSON.stringify(options.body);headers['Content-Type']='application/json';}
 const method=options.method||'GET',route=path.split('?')[0];
 if(method!=='GET'&&state.server_unavailable&&window.cjdAndroidSession)
  throw Error('Sin conexión con el panel. Espera a que se recupere antes de guardar o enviar órdenes.');
 let timeoutMs=method==='GET'?12000:20000;
 let timeoutMessage='El servidor local no responde a tiempo; consulta el estado antes de repetir una orden.';
 if(route==='backup'||route==='backup/latest'){
  timeoutMs=300000;
  timeoutMessage='La copia está tardando demasiado. Comprueba el estado antes de reintentar.';
 }else if(method==='GET'&&route==='firings'){
  timeoutMs=30000;
  timeoutMessage='El historial de cocciones está tardando demasiado en cargar. Vuelve a intentarlo.';
 }else if(method==='GET'&&/^firings\/[^/]+$/.test(route)){
  timeoutMs=45000;
  timeoutMessage='El detalle de la cocción está tardando demasiado en cargar. Vuelve a intentarlo.';
 }
 const controller=new AbortController(),timeout=setTimeout(()=>controller.abort(),timeoutMs);
 try{const response=await fetch('/api/'+path,{...options,headers,cache:'no-store',signal:controller.signal});
 if(response.status===401){
  const connectionDialog=$('connection-prompt-dialog');
  if(connectionDialog.open)connectionDialog.close();
  if(!$('auth-dialog').open)$('auth-dialog').showModal();
  throw Error('Se necesita la clave de acceso.');
 }
 if(!response.ok){
  const data=await response.json().catch(()=>({}));
  const error=Error(data?.error||'No se pudo completar la operación.');
  error.status=response.status;
  error.suggestedName=data?.suggested_name;
  throw error;
 }
 if(options.download==='named'){
  const filename=response.headers.get('Content-Disposition')?.match(/;\s*filename\*=UTF-8''([^;]+)/i)?.[1];
  return {blob:await response.blob(),filename:filename?decodeURIComponent(filename):null};
 }
 return await (options.download?response.blob():response.json());
 }catch(e){if(e.name==='AbortError')throw Error(timeoutMessage);throw e;}finally{clearTimeout(timeout);}
}
async function download(path,name){
 const {blob,filename}=await api(path,{download:'named'});
 const url=URL.createObjectURL(blob),link=document.createElement('a');
 link.href=url;link.download=filename||name;link.click();
 setTimeout(()=>URL.revokeObjectURL(url),1000);
}
async function confirmAction(title,message,{allowSchedule=false,confirmLabel='Confirmar'}={}){const dialog=$('confirm-dialog');if(dialog.open)return false;$('confirm-title').textContent=title;$('confirm-message').textContent=message;$('confirm-schedule').hidden=!allowSchedule;$('confirm-submit').textContent=allowSchedule?'Iniciar ahora':confirmLabel;dialog.returnValue='cancel';dialog.showModal();return new Promise(resolve=>dialog.addEventListener('close',()=>resolve(allowSchedule&&dialog.returnValue==='schedule'?'schedule':dialog.returnValue==='confirm'),{once:true}));}
function timeScale(maximum,{roundUp=false,exactEnd=false}={}){
 const elapsed=maximum>0?maximum*60:1;
 const steps=[1,2,5,10,15,20,30,60,120,300,600,900,1800,3600,7200,14400,21600,43200,86400];
 const step=steps.find(v=>v>=elapsed/5)||Math.ceil(elapsed/5/86400)*86400;
 const seconds=roundUp?Math.ceil(elapsed/step)*step:elapsed;
 const max=seconds/60;
 const ticks=[0];
 for(let tick=step;tick<=seconds-step/2;tick+=step)ticks.push(tick/60);
 ticks.push(max);
 const format=v=>{
  if(exactEnd&&v===max&&seconds>=3600){
   const wholeMinutes=Math.floor((seconds + 1e-6)/60);
   return Math.floor(wholeMinutes/60)+' h'+(wholeMinutes%60?' '+wholeMinutes%60+' min':'');
  }
  return seconds<300?fmt(v*60,0)+' s':seconds<7200?fmt(v)+' min':fmt(v/60)+' h';
 };
 return {max,ticks,format};
}
const compactChartHeight=200;
function chartPointLabel(px,py,width,height,lines){
 const boxWidth=116,boxHeight=36,gap=10;
 const left=Math.max(2,px+gap+boxWidth<=width?px+gap:px-gap-boxWidth);
 const top=Math.max(2,Math.min(height-boxHeight-20,py-boxHeight/2));
 return `<g class="chart-point-label"><rect x="${left}" y="${top}" width="${boxWidth}" height="${boxHeight}" rx="6" fill="#151718" stroke="#76614d"/>`
  +lines.map((label,i)=>`<text x="${left+8}" y="${top+14+i*14}" font-size="12" fill="#e8ecea">${escapeHTML(label)}</text>`).join('')
  +'</g>';
}
function drawChart(target,series,{empty='No hay lecturas disponibles.',markers=[],bands=[],axis='minutos',scale=null,deviation=false,plotWidth=0,plotHeight=340,pointLabel=null,cursor=false}={}){
 let maxTime=-Infinity,maxRaw=-Infinity,minRaw=Infinity;
 for(const {points} of series)for(const point of points){
  if(!point.every(Number.isFinite))continue;
  maxTime=Math.max(maxTime,point[0]);
  maxRaw=Math.max(maxRaw,point[1]);
  minRaw=Math.min(minRaw,point[1]);
 }
 if(maxRaw===-Infinity){target.innerHTML=`<div class="empty">${escapeHTML(empty)}</div>`;return;}
 const W=plotWidth||860,H=plotHeight;
 const L=plotWidth?42:60,R=plotWidth?28:20,T=plotWidth?25:70,B=42;
 const domain=scale||timeScale(maxTime),maxX=domain.max;
 const step=maxRaw<=50?10:maxRaw<=150?25:maxRaw<=400?50:100;
 const extent=Math.max(5,Math.ceil(Math.max(Math.abs(maxRaw),Math.abs(minRaw))/5)*5);
 const maxY=deviation?extent:Math.max(step,Math.ceil(maxRaw/step)*step),minY=deviation?-extent:Math.min(0,Math.floor(minRaw/step)*step);
 const x=v=>L+v/maxX*(W-L-R),y=v=>H-B-(v-minY)/(maxY-minY)*(H-T-B);
 let svg=`<svg viewBox="0 0 ${W} ${H}" role="img" aria-label="${deviation?'Desviación registrada PV menos SV':'Temperatura'} en grados Celsius frente a tiempo" data-time-max="${maxX}"><text x="8" y="16" fill="#a0aaa5" font-size="11">${deviation?'PV − SV · °C':'°C'}</text>`;
 for(const band of bands){const start=Math.max(0,Math.min(maxX,band.start)),end=Math.max(0,Math.min(maxX,band.end));if(end>start)svg+=`<rect x="${x(start)}" y="${T}" width="${x(end)-x(start)}" height="${H-B-T}" fill="${band.kind==='pause'?'#60a5fa':'#a0aaa5'}" opacity=".13"><title>${escapeHTML(band.label)}</title></rect>`;}
 for(let i=0;i<=4;i++){const v=minY+(maxY-minY)*i/4;svg+=`<line x1="${L}" y1="${y(v)}" x2="${W-R}" y2="${y(v)}" stroke="${deviation&&v===0?'#c4d0c8':'#343a37'}" stroke-dasharray="3 5"/><text x="${L-10}" y="${y(v)+4}" text-anchor="end" font-size="11" fill="#a0aaa5">${fmt(v)}</text>`;}
 // Reserve space for the right-aligned last label on narrow screens.
 let previousTick=0;
 const ticks=domain.ticks.filter(v=>{
  if(v===0||v===maxX)return true;
  if(x(v)-x(previousTick)<55||x(maxX)-x(v)<Math.max(76,domain.format(maxX).length*7+25))return false;
  previousTick=v;
  return true;
 });
 for(const v of ticks)svg+=`<text x="${x(v)}" y="${H-16}" text-anchor="${v===maxX?'end':'middle'}" fill="#a0aaa5" font-size="11">${domain.format(v)}</text>`;
 // Keep all marker lines, but only draw labels that fit in a free lane.
 const laneEnds=[-Infinity,-Infinity,-Infinity];
 for(const m of [...markers].sort((a,b)=>a.minute-b.minute)){
  if(!Number.isFinite(m.minute)||m.minute<0||m.minute>maxX)continue;
  const px=x(m.minute),width=m.tag?m.tag.length*7+4:10;
  const left=m.tag?Math.min(W-R-width,px+3):px-5;
  const lane=laneEnds.findIndex(end=>end+2<=left);
  const title=`<title>${escapeHTML(m.label)}</title>`;
  svg+=`<line x1="${px}" y1="${T}" x2="${px}" y2="${H-B}" stroke="${m.color}" stroke-dasharray="4 5" opacity=".5">${title}</line>`;
  if(lane<0)continue;
  laneEnds[lane]=left+width;
  const yLabel=28+lane*14;
  svg+=m.tag?`<text x="${left}" y="${yLabel}" fill="${m.color}" font-size="11">${escapeHTML(m.tag)}${title}</text>`
   :`<circle cx="${px}" cy="${yLabel}" r="4" fill="${m.color}">${title}</circle>`;
 }
 for(const s of series){let runs=[],run=[];for(const p of s.points){if(p.every(Number.isFinite))run.push(p);else if(run.length){runs.push(run);run=[];}}if(run.length)runs.push(run);
 for(const points of runs){if(s.nodes)svg+=points.map((p,i)=>`<circle cx="${x(p[0])}" cy="${y(p[1])}" r="4" fill="${s.color}" stroke="#151718" stroke-width="1.5"><title>${i===0?'Inicio C01':'Fin del tramo '+i} · ${fmt(p[0])} min · ${fmt(p[1])} °C</title></circle>`).join('');svg+=`<polyline fill="none" stroke="${s.color}" stroke-width="${s.width||2.5}" stroke-linecap="round" stroke-linejoin="round" ${s.dotted?'stroke-dasharray="2 5"':s.dashed?'stroke-dasharray="7 4"':''} points="${points.map(p=>`${x(p[0]).toFixed(2)},${y(p[1]).toFixed(2)}`).join(' ')}"/>`;if(points.length===1||s.dot){const p=points.at(-1);svg+=`<circle cx="${x(p[0])}" cy="${y(p[1])}" r="${s.dot?5:2.5}" fill="${s.dot||s.color}"/>`;}}
 }
 if(cursor)svg+='<g class="history-cursor"></g>';
 if(pointLabel)svg+=chartPointLabel(x(pointLabel.point[0]),y(pointLabel.point[1]),W,H,pointLabel.lines);
 svg+=`<text x="${W-R}" y="${H-2}" text-anchor="end" font-size="10" fill="#82978a">${escapeHTML(axis)}</text></svg>`;target.innerHTML=svg;
 return {x,y,width:W,height:H,left:L,right:W-R,bottom:H-B,maxX};
}
const previewReference=25;
function confirmedPV(){return state.online&&Number.isFinite(state.pv)?state.pv:null;}
function previewSegments(segments,temperature=confirmedPV()??previewReference){
 const copy=segments.map(s=>({...s}));
 copy[0].temperature=temperature;
 return copy;
}
function curvePoints(segments){if(!segments?.length)return[];let last=0;for(let i=0;i<19;i++)if(segments[i].minutes>0)last=i+1;if(!last)return[];let t=0;return segments.slice(0,last+1).map(s=>{const p=[t,s.temperature];t+=s.minutes;return p;});}
function curveMetrics(segments){
 const temperatures=curvePoints(segments).map(p=>p[1]).filter(Number.isFinite);
 return {
  maximum:temperatures.length?Math.max(...temperatures):null,
  minutes:segments.slice(0,19).reduce((total,segment)=>total+segment.minutes,0)
 };
}
function metrics(segments){
 const {maximum,minutes}=curveMetrics(segments);
 return `${fmt(maximum,0)} °C máx. · ${fmt(minutes,0)} min`;
}
function metricPills(segments){
 const {maximum,minutes}=curveMetrics(segments);
 const hours=Math.floor(minutes/60),remaining=minutes%60;
 const programmed=hours?`${fmt(hours,0)} h ${remaining} min`:`${remaining} min`;
 return `<span class="metric-pill"><span aria-hidden="true">♨︎</span>${fmt(maximum,0)} °C máx.</span>
 <span class="metric-pill"><span aria-hidden="true">◷</span><span>${programmed}<span class="duration-label"> programados</span></span></span>`;
}
function sameProgram(profile,segments){
 return segments?.length===20&&profile.length===20&&profile.every((s,i)=>s.minutes===segments[i].minutes&&(i===0||s.temperature===segments[i].temperature));
}
function matches(segments){return profiles.filter(p=>sameProgram(p.segments,segments));}
function profilePreviewStart(segments){
 if(state.active_firing&&sameProgram(segments,state.active_program)){
  const temperature=state.active_program[0].temperature;
  return {temperature,label:`C01 registrada · ${fmt(temperature,0)} °C`};
 }
 const pv=state.active_firing?null:confirmedPV();
 return pv===null?{temperature:previewReference,label:`C01 de referencia · ${previewReference} °C`}
  :{temperature:pv,label:`C01 = PV · ${fmt(pv,0)} °C`};
}
function matchingNames(matching){return [...new Set(matching.map(p=>p.name))];}
function matchLabel(matching){return matching.length?matchingNames(matching).join(' / '):'Sin perfil coincidente';}
function radioChoice(field,value,name,summary,reserved=false){
 return `<label class="radio-memory${reserved?' reserved':''}">
  <input type="radio" name="${field}" value="${escapeHTML(value)}" required${reserved?' disabled':''}>
  <span class="memory-option-summary">
   <strong>${escapeHTML(name)}</strong>
   <small>${escapeHTML(summary)}</small>
  </span>
 </label>`;
}
function memoryOptions(ids, field){
 return ids.map(id=>{
  const segments=state.memories?.[id];
  const confirmed=state.online&&segments?.length===20;
  const name=confirmed?matchLabel(matches(segments)):'Contenido sin confirmar';
  const summary=confirmed?` · ${metrics(segments)}`:'';
  const reserved=state.scheduled_start?.memory===id;
  const detail=reserved?' · Reservada para '+scheduleDisplayTime(state.scheduled_start.start_at):summary;
  return radioChoice(field,id,name,`Memoria ${id}${detail}`,reserved);
 }).join('');
}
function memoryMarkup(){
 if(!profilesLoaded)return '<p class="helper">Consultando la biblioteca…</p>';
 const cached=state.online?{}:state.last_memory_reads||{};
 const slots=Object.keys(cached).length
  ?Object.fromEntries([1,2,3,4].map(id=>[id,cached[id]?.segments]))
  :state.memories||{};
 return Object.entries(slots).map(([id,segments])=>{
  const stored=cached[id];
  const known=(state.online||stored)&&segments?.length===20;
  const disabled=busy||!known;
  const pending=state.memory_proposals?.find(p=>p.memory===Number(id));
  const matching=known?matches(segments):[];
  const name=known?matchLabel(matching):'Sin lectura confirmada';
  const summary=known?metrics(segments):'';
  const hint=!known?'':pending?'Editar cambio pendiente':matching.length?'Editar curva':'Editar como nueva curva';
  const label=escapeHTML([`Memoria ${id}`,name,summary,hint].filter(Boolean).join('. '));
  return `<button type="button" class="memory-tile${matching.length?' known':''}"
   data-copy-memory="${id}" aria-label="${label}" ${disabled?'disabled':''}>
   <span class="memory-number" aria-hidden="true">${id}</span>
   <span class="memory-tile-summary">
    <strong>${escapeHTML(name)}</strong>
    ${hint?`<small>${hint}</small>`:''}
    ${summary?`<small>${summary}</small>`:''}
   </span>
   <span class="memory-chevron" aria-hidden="true">›</span>
  </button>`;
 }).join('')||'<p class="helper">Esperando lectura de memorias.</p>';
}
function renderMemories(){
 const key=JSON.stringify([state.online,state.memory,state.memories,state.last_memory_reads,state.memory_proposals,busy,profiles.map(p=>[p.id,p.name,p.updated_at])]);
 if(key!==lastMemoryKey&&!pointerDown){
  $('memories').innerHTML=memoryMarkup();lastMemoryKey=key;
 }
}
function selectedLibraryCurve(){
 return profiles.find(profile=>profile.id===$('control-curve').value);
}
function fillCurveOptions(select,chosen=''){
 select.replaceChildren(new Option('Selecciona una curva',''),...profiles.map(p=>new Option(p.name,p.id)));
 if(profiles.some(p=>p.id===chosen))select.value=chosen;
}
function renderCurveSelect(){
 const select=$('control-curve');
 fillCurveOptions(select,select.value);
 closeCurvePicker();
 $('desktop-curve-options').innerHTML=profiles.map(p=>
  `<button type="button" role="option" tabindex="-1" data-curve="${escapeHTML(p.id)}" aria-selected="${p.id===select.value}">${escapeHTML(p.name)}</button>`).join('');
 syncCurvePicker();
}
function syncCurvePicker(){
 const select=$('control-curve'),button=$('desktop-curve-button');
 const text=selectedLibraryCurve()?.name??'Selecciona una curva';
 if($('desktop-curve-value').dataset.curve!==select.value||$('desktop-curve-value').textContent!==text){
  $('desktop-curve-value').dataset.curve=select.value;
  $('desktop-curve-value').textContent=text;
  for(const option of $('desktop-curve-options').querySelectorAll('[data-curve]')){
   option.setAttribute('aria-selected',String(option.dataset.curve===select.value));
  }
 }
 button.disabled=select.disabled;
 const library=$('control-library');
 library.dataset.awaitingCurve=String(!select.value&&!select.disabled&&!library.hidden);
 if(button.disabled||library.hidden)closeCurvePicker();
}
function closeCurvePicker(restoreFocus=false){
 $('desktop-curve-options').hidden=true;
 const button=$('desktop-curve-button');
 button.setAttribute('aria-expanded','false');
 if(restoreFocus)button.focus({preventScroll:true});
}
function openCurvePicker(preferLast=false){
 const button=$('desktop-curve-button'),list=$('desktop-curve-options');
 if(button.disabled)return;
 if(button.getBoundingClientRect().top<Math.min(240,window.innerHeight*0.42)+12){
  button.scrollIntoView({block:'center'});
 }
 list.style.setProperty('--curve-list-space',Math.max(40,button.getBoundingClientRect().top-12)+'px');
 list.hidden=false;
 button.setAttribute('aria-expanded','true');
 const initial=list.querySelector('[aria-selected="true"]')||(preferLast?list.lastElementChild:list.firstElementChild);
 initial?.focus({preventScroll:true});
 initial?.scrollIntoView({block:'nearest'});
}
function connectionPortLabel(port,index=(state.serial_ports||[]).indexOf(port)){
 if(/^\/dev\/tty(?:USB|ACM)\d+$/.test(port))return port.slice('/dev/'.length);
 return index<0?'USB':`USB ${index+1}`;
}
function scheduleSourceLabel(source,ports){
 return source==='Simulador'?'Simulador':connectionPortLabel(source,ports.indexOf(source));
}
function scheduleDisplayTime(stamp){
 const scheduled=new Date(stamp),today=new Date(),tomorrow=new Date(today);
 tomorrow.setDate(today.getDate()+1);
 const day=scheduled.toDateString();
 const label=day===today.toDateString()?'Hoy':day===tomorrow.toDateString()?'Mañana':scheduled.toLocaleDateString('es-ES');
 return `${label} a las ${scheduled.toLocaleTimeString('es-ES',{hour:'2-digit',minute:'2-digit',hourCycle:'h23'})}`;
}
function renderConnectionPrompt(){
 const dialog=$('connection-prompt-dialog'),prompt=state.connection_prompt;
 const available=prompt?.kind==='physical_available';
 const unavailable=prompt?.kind==='physical_unavailable';
 const simulatedFiring=state.mode==='simulator'&&(state.active_firing||[1,2].includes(state.state));
 const otherDialog=[...document.querySelectorAll('dialog[open]')].some(open=>open!==dialog);
 if(!prompt?.id||(!available&&!unavailable)||prompt.id===answeredConnectionPrompt||
    state.server_unavailable||simulatedFiring||otherDialog){
  if(dialog.open)dialog.close();
  return;
 }
 if(dialog.open&&dialog.dataset.promptId!==prompt.id)dialog.close();
 if(!dialog.open&&(busy||document.hidden))return;
 const message=available
  ? 'El CJD‑9000P está respondiendo. ¿Quieres pasar al modo físico o continuar en el simulador?'
  : prompt.checking
   ? 'El panel está esperando una nueva comprobación antes de pasar al simulador. Puedes elegir Seguir esperando para mantener el modo USB.'
   : `${connectionPromptReasons[prompt.reason]||'No se ha podido confirmar la conexión con el programador.'} ¿Quieres seguir esperando o pasar al simulador?`;
 const description=$('connection-prompt-message'),keep=$('connection-prompt-keep'),change=$('connection-prompt-switch');
 if(description.textContent!==message)description.textContent=message;
 keep.textContent=available?'Mantener el simulador':'Seguir esperando';
 change.textContent=available?`Pasar a ${connectionPortLabel(prompt.port)}`:'Pasar al simulador';
 change.className=available?'button accent':'button secondary';
 keep.disabled=busy;
 change.disabled=busy||!!prompt.checking;
 if(!dialog.open){
  dialog.dataset.promptId=prompt.id;
  $('connection-prompt-error').hidden=true;
  dialog.showModal();
 }
}
async function respondConnectionPrompt(action){
 const dialog=$('connection-prompt-dialog'),promptId=dialog.dataset.promptId;
 if(!dialog.open||busy||state.connection_prompt?.id!==promptId)return;
 const error=$('connection-prompt-error');
 error.hidden=true;
 try{
  await command('respond_connection_prompt',{prompt_id:promptId,action});
  if(state.connection_prompt?.id!==promptId)answeredConnectionPrompt=promptId;
  renderConnectionPrompt();
 }catch(e){
  await refresh({events:false});
  if(!dialog.open||dialog.dataset.promptId!==promptId)throw e;
  error.textContent=e.message;
  error.hidden=false;
 }
}
let lastOven;
function ovenPeers(oven){
 return oven?.peers??(oven?.peer_name&&oven?.peer_url?[{name:oven.peer_name,url:oven.peer_url}]:[]);
}
function renderOven(oven,settingsAllowed){
 const app=!!window.cjdAndroidSession;
 const editable=settingsAllowed&&!app;
 const key=JSON.stringify([oven,editable]);
 if(key===lastOven)return;
 lastOven=key;
 const name=oven?.name||'',peers=ovenPeers(oven);
 $('oven-switcher').hidden=app;
 $('current-oven-name').hidden=app||!name;
 $('current-oven-name').textContent=name;
 $('oven-list').innerHTML=[{name:name||'Este panel',url:''},...peers].map((item,i)=>
  `<button class="settings-entry oven-drawer-card" type="button" data-oven="${escapeHTML(item.url)}" ${i?'':'aria-current="true"'}><span><span class="oven-drawer-heading"><strong>${escapeHTML(item.name)}</strong><span class="oven-drawer-links"></span></span><span class="oven-drawer-summary"></span></span></button>`
 ).join('');
 $('settings-ovens').setAttribute('aria-disabled',String(!editable));
 $('settings-oven-name').textContent=name||'Este panel';
 if(ovenSettingsDialog.open)renderOvenSettings(oven||{});
}
function ovenSwitchOrigin(target){
 const origin=ovenOrigin(target);
 if(!origin||!state.local_oven_switch||!state.oven?.shared)return origin;
 const browser=new URL(location.origin);
 if(browser.protocol!=='http:'||!['localhost','127.0.0.1'].includes(browser.hostname))return origin;
 const currentOrigin=ovenOrigin(state.oven.url);
 if(!currentOrigin)return origin;
 const current=new URL(currentOrigin),destination=new URL(origin);
 const otherPort=browser.port==='8080'?'8090':browser.port==='8090'?'8080':'';
 if(otherPort&&current.port===browser.port&&destination.port===otherPort
    &&current.hostname===destination.hostname&&current.protocol===destination.protocol)return browser.protocol+'//'+browser.hostname+':'+otherPort;
 return origin;
}
const ovenDrawer=$('oven-drawer');
$('oven-switcher').onclick=()=>ovenDrawer.showModal();
$('oven-drawer-close').onclick=()=>ovenDrawer.close();
ovenDrawer.onclick=event=>{
 if(event.target===ovenDrawer&&event.clientX>=ovenDrawer.getBoundingClientRect().right)ovenDrawer.close();
};
let approvedOvenSwitch=false;
$('oven-list').onclick=safe(async event=>{
 const button=event.target.closest('button[data-oven]');
 if(!button)return;
 ovenDrawer.close();
 await openOvenPanel(button.dataset.oven);
});
async function openOvenPanel(target){
 if(!target)return;
 if(busy||editorBusy()||requestedUpdate){
  toast('Espera a que termine la operación en el horno actual.');
  return;
 }
 const destination=ovenSwitchOrigin(target);
 if(!destination)return;
 if(hasPendingEdits()){
  if(!await confirmAction('¿Cambiar de horno?','Se perderán los cambios sin guardar de este panel. Puedes cancelar para guardarlos antes de cambiar.',{confirmLabel:'Descartar y cambiar'}))return;
  if(busy||editorBusy()||requestedUpdate)return;
  // Avoid a second browser prompt for this one approved navigation.
  approvedOvenSwitch=true;
  setTimeout(()=>{approvedOvenSwitch=false;},1000);
 }
 const path=location.pathname.startsWith('/movil')?'/movil':'/';
 const tab=['curves','history','control'].includes(page)?page:'control';
 location.assign(destination+path+'#'+tab);
}
const ovenSettingsDialog=$('oven-settings-dialog');
const ovenSettingsEditor=$('oven-settings-editor');
const ovenAddForm=$('oven-add-form');
function newOvenId(){
 return Array.from(crypto.getRandomValues(new Uint8Array(16)),byte=>byte.toString(16).padStart(2,'0')).join('');
}
async function saveOvenList(values){
 const oven=await api('oven-settings',{method:'PUT',body:values});
 stateRequest++;
 state.oven=oven;
 renderOven(oven,state.oven_settings_allowed);
 return oven;
}
// A form edits one oven. Only the API adapter deals with the complete directory.
let editingOven=null,managedOven=null,removingOven=false,confirmingOvenDraft=false;
function ovenItems(oven){
 return [{id:oven.id,name:oven.name||'',url:oven.url||location.origin},...ovenPeers(oven)];
}
function canManageOvens(){
 return !!state.oven_settings_allowed&&!window.cjdAndroidSession&&!state.server_unavailable;
}
async function saveOvenChange(oven,index,entry){
 if(!canManageOvens())throw Error('No se puede modificar la lista en este momento.');
 const current=state.oven||{};
 if(oven.shared?oven.revision!==current.revision||oven.id!==current.id:
    current.shared||JSON.stringify(ovenItems(oven))!==JSON.stringify(ovenItems(current))){
  throw Error('La lista de hornos ha cambiado. Cierra esta ventana y vuelve a intentarlo.');
 }
 const peers=ovenPeers(oven).slice();
 const values={name:oven.name||'Este horno',peers};
 if(oven.shared)Object.assign(values,{url:oven.url,revision:oven.revision});
 if(index===0){
  values.name=entry.name;
  if(oven.shared)values.url=entry.url;
 }else if(index===-1){
  peers.push(oven.shared?{...entry,id:newOvenId()}:entry);
 }else if(entry){
  peers[index-1]={...peers[index-1],...entry};
 }else{
  peers.splice(index-1,1);
 }
 return saveOvenList(values);
}
function renderOvenSettings(oven){
 // Keep the draft and its row stable if the catalogue changes in the background.
 if(editingOven)return;
 managedOven=oven;
 const rows=ovenItems(oven);
 $('oven-settings-list').innerHTML=rows.map(({name,url},i)=>{
  const label=escapeHTML(name||'Este horno');
  return `<article class="oven-item">
    <button type="button" class="settings-entry oven-item-toggle" data-edit="${i}" aria-expanded="false" aria-controls="oven-edit-${i}" ${!i&&oven.listed===false?'disabled':''}>
     <span class="oven-item-info"><strong>${label}</strong>${i===0?'<span>Actual</span>':''}
      <small>${escapeHTML(ovenOrigin(url)||url)}</small></span>
    </button>
    <div id="oven-edit-${i}" class="oven-edit-fields" hidden></div>
   </article>`;
 }).join('');
 ovenSettingsEditor.hidden=rows.length>=33&&!ovenSettingsEditor.open;
}
function openOvenSettings(oven){
 renderOvenSettings(oven);
 $('oven-settings-error').hidden=true;
 $('settings-app-group').open=true;
 ovenSettingsDialog.open=true;
}
function editOven(oven,index,prefill){
 if(!canManageOvens()||removingOven)return;
 if($('oven-add-save').disabled)return;
 const item=prefill||(index===-1?{name:'',url:''}:ovenItems(oven)[index]);
 if(!item)return;
 editingOven={oven,index,name:item.name,url:item.url};
 const ownAddress=index===0&&!oven.shared;
 $('oven-add-save').textContent=index===-1?'Añadir horno':'Guardar';
 const remove=$('oven-add-remove');
 remove.hidden=index<=0;
 remove.dataset.remove=String(index);
 remove.setAttribute('aria-label','Eliminar '+item.name);
 $('oven-add-name').value=item.name;
 $('oven-add-address').value=item.url;
 $('oven-add-address').readOnly=ownAddress;
 $('oven-address-info').setAttribute('aria-expanded','false');
 $('oven-address-help').hidden=true;
 $('oven-add-error').hidden=true;
 $('oven-settings-error').hidden=true;
 const fields=index===-1?$('oven-settings-fields'):$('oven-edit-'+index);
 fields.append(ovenAddForm);
 if(index===-1){
  ovenSettingsEditor.open=true;
 }else{
  fields.hidden=false;
  $('oven-settings-list').querySelector(`[data-edit="${index}"]`)?.setAttribute('aria-expanded','true');
 }
 $('oven-add-name').focus();
}
function closeOvenEditor(){
 $('oven-settings-fields').append(ovenAddForm);
 ovenSettingsEditor.open=false;
 editingOven=null;
 renderOvenSettings(state.oven||{});
}
function ovenEditorDirty(){
 return editingOven&&($('oven-add-name').value!==editingOven.name||$('oven-add-address').value!==editingOven.url);
}
async function finishOvenEditing(){
 if(!editingOven)return true;
 const save=$('oven-add-save'),dialog=$('oven-draft-dialog');
 if(save.disabled||confirmingOvenDraft)return false;
 if(ovenEditorDirty()){
  confirmingOvenDraft=true;
  dialog.returnValue='cancel';
  dialog.showModal();
  const choice=await new Promise(resolve=>dialog.addEventListener('close',()=>{
   confirmingOvenDraft=false;
   resolve(dialog.returnValue);
  },{once:true}));
  if(choice==='save')return ovenAddForm.reportValidity()&&await saveEditedOven();
  if(choice!=='discard')return false;
 }
 closeOvenEditor();
 return true;
}
$('oven-settings-add').onclick=safe(async event=>{
 event.preventDefault();
 if(!canManageOvens()||removingOven)return;
 const wasOpen=ovenSettingsEditor.open;
 if(editingOven&&!await finishOvenEditing())return;
 if(!wasOpen)editOven(managedOven,-1);
});
$('oven-settings-list').onclick=async event=>{
 const button=event.target.closest('button');
 if(!button||removingOven||!canManageOvens())return;
 const index=Number(button.dataset.edit??button.dataset.remove),item=ovenItems(managedOven)[index];
 if(!item)return;
 const edit=button.dataset.edit!==undefined,same=edit&&editingOven?.index===index;
 if(editingOven&&!await finishOvenEditing())return;
 if(same){
  $('oven-settings-list').querySelector(`[data-edit="${index}"]`)?.focus();
  return;
 }
 const oven=managedOven;
 const target=index===0?0:ovenItems(oven).findIndex(entry=>item.id?entry.id===item.id:entry.url===item.url);
 if(target<0)return;
 if(edit){editOven(oven,target);return;}
 if(target===0)return;
 const error=$('oven-settings-error');
 error.hidden=true;
 const where=oven.shared?' de todos los paneles que usan esta lista':' de este panel';
 if(!await confirmAction('Eliminar horno',`¿Quitar «${item.name}»${where}? Se conservarán sus curvas, cocciones y ajustes.`,{confirmLabel:'Eliminar'}))return;
 removingOven=true;
 button.disabled=true;
 try{
  await saveOvenChange(oven,target,null);
 }catch(failure){
  error.textContent=failure.message;
  error.hidden=false;
 }finally{
  removingOven=false;
  button.disabled=false;
 }
};
$('oven-add-cancel').onclick=safe(async()=>{
 const index=editingOven?.index;
 if(!await finishOvenEditing())return;
 (index===-1?$('oven-settings-add'):$('oven-settings-list').querySelector(`[data-edit="${index}"]`))?.focus();
});
function newOvenAddress(raw){
 const value=raw.trim();
 if(!value||/\s|\\/.test(value))return null;
 if(/^https?:\/\//i.test(value))return ovenOrigin(value);
 const address=ovenOrigin('http://'+value);
 if(!address)return null;
 return /:\d+\/?$/.test(value)?address:address+':8080';
}
$('oven-add-form').onsubmit=async event=>{
 event.preventDefault();
 await saveEditedOven();
};
async function saveEditedOven(){
 const save=$('oven-add-save'),cancel=$('oven-add-cancel'),error=$('oven-add-error');
 if(save.disabled||!editingOven)return false;
 const {oven,index}=editingOven;
 const name=$('oven-add-name').value.trim(),url=newOvenAddress($('oven-add-address').value);
 try{
  if(!name)throw Error('Indica el nombre del horno.');
  if(!url)throw Error('Introduce una IP o una URL del panel sin rutas ni credenciales.');
  if(index!==0&&[location.origin,ovenOrigin(oven.url)].includes(url))throw Error('Esta dirección corresponde al horno actual.');
  const others=ovenItems(oven).filter((_,i)=>i!==index);
  if(others.some(item=>ovenOrigin(item.url)===url))throw Error('Ya hay un horno con esta dirección.');
  if(others.some(item=>item.name.toLowerCase()===name.toLowerCase()))throw Error('Ya hay un horno con este nombre.');
  save.disabled=cancel.disabled=true;
  error.hidden=true;
  await saveOvenChange(oven,index,{name,url});
  closeOvenEditor();
  const savedIndex=index===-1?ovenItems(managedOven).length-1:index;
  $('oven-settings-list').querySelector(`[data-edit="${savedIndex}"]`)?.focus();
  return true;
 }catch(failure){
  error.textContent=failure.message;
  error.hidden=false;
  return false;
 }finally{
  save.disabled=cancel.disabled=false;
 }
}
function ovenOrigin(value){
 try{
  const url=new URL(value);
  if(['http:','https:'].includes(url.protocol)&&!url.username&&!url.password
    &&url.pathname==='/'&&!url.search&&!url.hash)return url.origin;
 }catch(error){/* A complete panel URL is required. */}
 return null;
}
// Older panels can still prefill a single oven. Saving always requires a user action.
function offerOvenReturnLink(){
 const prefix='#enlazar-hornos?';
 if(state.oven?.shared||!canManageOvens()||!location.hash.startsWith(prefix)
    ||document.hidden||document.querySelector('dialog[open]'))return;
 const params=new URLSearchParams(location.hash.slice(prefix.length));
 history.replaceState(history.state,'',location.pathname+location.search);
 const url=ovenOrigin(params.get('origen')||''),name=(params.get('horno')||'').trim();
 if(!url||url===location.origin||!name||name.length>48)return;
 const oven=state.oven||{},index=ovenItems(oven).findIndex(item=>ovenOrigin(item.url)===url);
 if(index>=0&&ovenItems(oven)[index].name===name)return;
 openPanelSettings();
 openOvenSettings(oven);
 editOven(oven,index,{name,url});
}
function confirmedReadingLabel(reading){
 if(!reading)return 'Sin lecturas previas';
 const values=[`PV ${fmt(reading.pv)} °C`,`SV ${fmt(reading.sv)} °C`];
 if(Number.isInteger(reading.step))values.push(`Tramo ${reading.step}`);
 return `Última lectura: ${date(reading.timestamp)} · ${values.join(' · ')}`;
}
function renderConnectionError(online,physical){
 const box=$('connection-error'),message=$('connection-message'),info=$('modbus-info');
 const modbus=physical&&!online&&!state.server_unavailable;
 box.hidden=online;
 info.hidden=!modbus;
 const text=online?'':modbus?'Sin comunicación con el programador':state.error||'Esperando respuesta.';
 if(message.textContent!==text)message.textContent=text;
 if(!modbus){
  $('modbus-help').hidden=true;
  info.setAttribute('aria-expanded','false');
 }
 const diagnosis=state.modbus_diagnosis;
 const reason=diagnosis?.reason;
 const generic='Comprueba que el programador esté encendido y que el adaptador USB y el cable RS485 estén conectados.';
 const settings='Revisa que la dirección Modbus y la velocidad de comunicación coincidan en el panel y el programador.';
 const detail=diagnosis?.detail||state.error||'Aún no se ha recibido una lectura válida por Modbus.';
 const causes=reason==='invalid_response'?settings:
  reason==='no_response'?connectionPromptReasons.no_response+' '+settings:
  connectionPromptReasons[reason]||generic;
 const android=!!window.cjdAndroidSession;
 const lastReading=android?'':confirmedReadingLabel(lastConfirmedOvenReading(location.origin,state));
 if(modbus){
  $('modbus-detail').textContent=detail;
  $('modbus-causes').textContent=causes;
  const last=$('modbus-last-reading');
  last.hidden=android;
  last.textContent=lastReading;
 }
 if(android)return;
 $('transport-title').textContent=physical?'Modbus':'Simulador';
 $('transport-status').textContent=$('connection').title||'Conexión sin confirmar';
 $('transport-detail').textContent=physical
  ?online?'El programador está enviando lecturas válidas.':detail
  :'Datos simulados. Las órdenes que se envían en este modo no actúan sobre el horno físico.';
 $('transport-causes').textContent=modbus?causes:'';
 $('transport-causes').hidden=!modbus;
 $('transport-last-reading').textContent=lastReading;
 $('transport-retry').hidden=!modbus;
}
let lastPanelContact=null;
function setHeaderConnection(button,status,label,hidden=false){
 button.hidden=hidden;
 button.className='header-connection '+status;
 button.title=label;
 button.setAttribute('aria-label',label);
}
function renderState(){
 renderOven(state.oven,state.oven_settings_allowed);

 const online=!!state.online;
 const unconfirmed=state.server_unavailable||typeof state.online!=='boolean';
 const mqtt=state.mqtt||{},mqttLabel=$('mqtt-connection');
 const mqttOnline=!unconfirmed&&mqtt.connected&&mqtt.subscribed;
 const mqttPending=!unconfirmed&&mqtt.connected&&!mqtt.subscribed;
 const android=!!window.cjdAndroidSession;
 setHeaderConnection(mqttLabel,unconfirmed?'unknown':mqttOnline?'online':mqttPending?'pending':'offline',
  unconfirmed?'MQTT · Sin confirmar':mqttOnline?'MQTT · Conectado':mqttPending?'MQTT · Conectando':'MQTT · Desconectado',
  android||!mqtt.enabled);
 $('mqtt-detail-status').textContent=!mqtt.enabled?'':unconfirmed?'El navegador no ha podido confirmar el estado de MQTT.':mqttOnline?'Conexión y suscripciones MQTT confirmadas.':mqtt.error||'Esperando conexión y suscripciones MQTT.';
 $('mqtt-detail-broker').textContent=mqtt.enabled?`${mqtt.host}:${mqtt.port}`:'—';
 $('mqtt-detail-prefix').textContent=mqtt.topic_prefix||'—';
 $('mqtt-detail-pending').textContent=state.server_unavailable?'Sin confirmar':Number.isInteger(mqtt.history_pending)?String(mqtt.history_pending):'—';
 const update=state.update||{};
 if($('panel-settings').open){
  renderSettingsUpdate();
  if(backupsVisible())renderBackupAccess();
 }
 window.cjdOvenToolsState?.();
 $('update-program').hidden=!update.version||!state.update_idle||!!state.server_unavailable||!!requestedUpdate;
 $('update-program').disabled=busy;
 if(update.error&&update.error!==lastUpdateError){
  lastUpdateError=update.error;
  requestedUpdate=null;
  toast(update.error,true);
 }
 if(!update.error)lastUpdateError=null;
 if(requestedUpdate&&state.version===requestedUpdate&&!state.server_unavailable){
  requestedUpdate=null;
  if(!hasPendingEdits()&&!editorBusy())location.reload();
  else toast('Programa actualizado. Guarda tus cambios y recarga el panel.');
 }
 const physical=state.mode==='physical',simulated=state.mode==='simulator';
 document.querySelector('.topbar').classList.toggle('simulator-mode',simulated);
 const linkLabel=unconfirmed?'Sin confirmar':online?(simulated?'Activo':'Conectado')
  :state.communication_status==='connecting'?'Esperando conexión':'Sin comunicación';
 const transport=$('connection');
 transport.dataset.mode=state.mode||'';
 setHeaderConnection(transport,unconfirmed?'unknown':online?(simulated?'simulated':'online')
  :state.communication_status==='connecting'?'pending':'offline',
  (simulated?'Simulador':'Modbus')+' · '+linkLabel,android||(!physical&&!simulated));
 const panelStatus=state.server_unavailable?'offline':state.version||lastPanelContact?'online':'unknown';
 const panelLabel={offline:'Panel no accesible',online:'Panel accesible',unknown:'Comunicación con el panel sin confirmar'}[panelStatus];
 setHeaderConnection($('panel-connection'),panelStatus,panelLabel,android);
 $('panel-connection-status').textContent=panelLabel;
 $('panel-last-contact').textContent=lastPanelContact?`Última comunicación: ${date(lastPanelContact)}`:'Sin comunicación previa confirmada.';
 const connectionMode=$('connection-mode');
 $('connection-mode-label').hidden=!!state.dedicated_oven;
 const selectedPort=physical?state.port:null;
 const detectedPorts=state.serial_ports||[];
 const fallbackPort=selectedPort||(!detectedPorts.length&&state.configured_port);
 const ports=[...new Set([...detectedPorts,...(fallbackPort?[fallbackPort]:[])])];
 if(JSON.stringify(ports)!==connectionMode.dataset.ports){
  const options=ports.map((port,index)=>{
   const option=new Option(connectionPortLabel(port,index),port);
   option.title=port;
   return option;
  });
  connectionMode.replaceChildren(new Option('Simulador','simulator'),...options);
  connectionMode.dataset.ports=JSON.stringify(ports);
 }
 connectionMode.value=selectedPort||'simulator';
 connectionMode.title=selectedPort||'Seleccionar conexión';
 const completion=state.completed_firing;
 connectionMode.disabled=busy||!!state.server_unavailable||!state.physical_usb_supported||!!completion||!!state.active_firing||[1,2].includes(state.state);
 $('mode-label').textContent=physical?'':'SIMULADOR AISLADO';$('mode-label').hidden=physical;
 $('mode-description').parentElement.hidden=physical;
 document.querySelectorAll('[data-sim]').forEach(b=>b.disabled=busy||physical);
 const modeKey=JSON.stringify([state.mode,state.port,state.mode_generation]);
 if(lastModeKey!==null&&lastModeKey!==modeKey){
  if(configurationContext()&&!pendingConfigurationRead){
   configurationRequest++;configuration=null;
   $('configuration-values').innerHTML='';
   $('configuration-status').textContent='Ha cambiado la conexión. Comprueba el horno antes de volver a leer sus ajustes.';
   $('configuration-retry').hidden=false;
  }
  liveRequest++;
  livePending=false;
  nextLive=0;
  $('live-chart').innerHTML='';
  $('live-status').textContent='';
  // The native USB selector may consume pointerup. Refresh even if that tap was left pending.
  pointerDown=false;
  $('control-curve').value='';
  journey={memory:null,step:0,fraction:0,active:null};
  lastMemoryKey=lastTableKey='';
  for(const id of ['load-dialog','start-curve-dialog','schedule-firing-dialog','manage-schedule-dialog',
   'memory-profile-dialog','save-memory-sync','review-memory-sync-dialog']){
   const dialog=$(id);
   if(dialog.open)dialog.close('cancel');
  }
 }
 lastModeKey=modeKey;
 if(configurationContext())updateConfigurationControls();
 $('settings-sync-notice').hidden=!state.configuration_pending;
 const settingsReview=$('settings-review-dialog');
 if(settingsReview.open&&(!state.update_idle||state.server_unavailable||settingsReview.dataset.proposal!==state.configuration_pending))
  settingsReview.close('cancel');
 if(lastCompletion&&!completion){
  journey={memory:null,step:0,fraction:0,active:null};
  $('control-curve').value='';
 }
 lastCompletion=completion?.id??null;
 $('memory-inventory-title').textContent=physical?'Memorias del programador':'Memorias del simulador';
 const memoryWarning=physical&&!online, memoryInfo=$('memory-unconfirmed-info');
 $('memory-unconfirmed').hidden=!memoryWarning;
 if(!memoryWarning){
  $('memory-unconfirmed-help').hidden=true;
  memoryInfo.setAttribute('aria-expanded','false');
 }
 $('settings-about-version').textContent=$('version').textContent=state.version?'v'+state.version:'';
 for(const id of ['pv','sv'])$(id).textContent=online?state[id]:'—';
 const scheduled=state.scheduled_start;
 const pendingStart=online&&state.state===0&&!!scheduled;
 const label=online?['PARADO','FUNCIONANDO','PAUSADO'][state.state]:'SIN COMUNICACIÓN';
 $('state-text').textContent=completion?'FINALIZADO':pendingStart?(scheduled.needs_confirmation?'POR CONFIRMAR':'INICIO PROGRAMADO'):label;
 const stateClass=online?({0:'stopped',1:'running',2:'paused'}[state.state]||''):'';
 $('programmer-state').className='state-metric '+(completion?'finished':pendingStart?'scheduled':stateClass);
 const updated=$('updated');
 updated.dateTime=state.timestamp||'';
 updated.title=state.timestamp?date(state.timestamp):'Esperando sincronización';
 updated.textContent=state.timestamp?new Date(state.timestamp).toLocaleTimeString('es-ES'):'—';
 renderConnectionError(online,physical);
 if(online&&state.state===0&&lastState!==null&&lastState!==0)$('control-curve').value='';
 if(online)lastState=state.state;
 const controlsLocked=busy||!!state.server_unavailable||!online;
 const scheduleLocked=controlsLocked||state.state!==0||!!scheduled||!!completion;
 const editingLocked=busy||!!state.server_unavailable||scheduled?.id!==editingSchedule?.id;
 const timeLocked=editingSchedule?editingLocked:scheduleLocked;
 $('start-date').disabled=timeLocked;
 $('start-hour').disabled=$('start-minute').disabled=timeLocked||!$('start-date').value;
 $('submit-schedule-firing').disabled=timeLocked;
 $('scheduled-start').hidden=!scheduled;
 $('cancel-start').disabled=busy||!!state.server_unavailable;
 const inactiveSchedules=state.inactive_scheduled_starts||[];
 $('inactive-schedules').hidden=!inactiveSchedules.length;
 $('inactive-schedules').textContent=inactiveSchedules.map(item=>
  `Programación en ${scheduleSourceLabel(item.source,ports)} · Memoria ${item.memory} · ${scheduleDisplayTime(item.start_at)}. Vuelve a ese origen antes de la hora prevista.`).join(' ');
 if(scheduled){
  const minutes=Math.max(0,Math.ceil((Date.parse(scheduled.start_at)-Date.now())/60000));
  const waiting=online||state.server_unavailable?'':' · Esperando comunicación Modbus';
  const source=scheduled.source||(physical?state.port:'Simulador');
  $('start-summary').textContent=`${scheduleSourceLabel(source,ports)} · ${scheduled.profile_name||'Memoria '+scheduled.memory} · ${scheduleDisplayTime(scheduled.start_at)}`;
  const hours=Math.floor(minutes/60);
  $('start-countdown').textContent=scheduled.needs_confirmation?'Servidor reiniciado. Confirma la programación para que pueda arrancar.':`Faltan ${hours?hours+' h ':''}${minutes%60} min${waiting}`;
 }
 $('control-library').hidden=[1,2].includes(state.state)||!!completion||!!scheduled;
 $('control-curve').disabled=busy||!profiles.length;
 $('control-empty-library').hidden=!profilesLoaded||profiles.length>0;
 syncCurvePicker();
 $('control-curve-help').textContent=profiles.length?'Elige una curva para revisar su programa antes de iniciar.':'Guarda una curva en Mis curvas para iniciar una cocción.';
 const actions=completion?['run']:scheduled?[]:
  ({0:['run'],1:['pause','stop'],2:['resume','stop']}[state.state]||[]);
 $('program-commands').hidden=!actions.length;
 for(const id of ['run','pause','resume','stop']){
  const button=$(id);
  button.hidden=!actions.includes(id);
  button.disabled=button.hidden||(id==='run'
   ?completion?busy||!!state.server_unavailable:scheduleLocked||!profiles.length
   :controlsLocked);
 }
 if($('load-dialog').open&&$('load-choices').dataset.reservation!==(scheduled?.id||''))renderLoadChoices();
 $('run').textContent=completion?'OK':'▶ Iniciar';
 $('repeat-firing').disabled=!canStartFiring();
 renderMemories();renderProgram();renderSegmentTime();
 if(page==='curves'&&!$('curves-list-view').hidden)drawProfileCharts();
 if(page==='curves'&&!$('editor-view').hidden)previewCurve();
 document.querySelectorAll('[data-profile-action="load"]').forEach(b=>b.disabled=controlsLocked||state.state!==0);
 updatePhysicalBadges();
 renderConnectionPrompt();
 const proposals=state.memory_proposals||[];
 for(const id of reviewedMemoryProposals.keys()){
  if(!proposals.some(p=>p.id===id))reviewedMemoryProposals.delete(id);
 }
 const review=$('review-memory-sync-dialog');
 if(review.open){
  const current=proposals.find(p=>p.id===review.dataset.proposal);
  if(!current||review.dataset.reading!==reviewSignature(current))review.close('cancel');
 }
 const count=proposals.length;
 $('memory-sync-notice').hidden=!count;
 $('memory-sync-count').textContent=count===1?'Una memoria pendiente de actualizar':`${count} memorias pendientes de actualizar`;
 const choices=$('memory-sync-list'),key=proposals.map(p=>p.id).join(',');
 if(choices.dataset.proposals!==key){
  choices.dataset.proposals=key;
  choices.innerHTML=proposals.map(p=>
   `<button type="button" class="button secondary" data-proposal="${escapeHTML(p.id)}">Revisar memoria ${p.memory}</button>`).join('');
 }
}
let liveRequest=0,nextLive=0,livePending=false;
const liveHours=$('live-hours'),liveMinutes=$('live-minutes');
for(const [select,first,last,unit] of [[liveHours,0,12,'h'],[liveMinutes,1,60,'min']]){
 const selected=select.value;
 select.replaceChildren(...Array.from({length:last-first+1},(_,i)=>new Option(`${first+i} ${unit}`,first+i)));
 select.value=selected;
}
function renderLiveReadings(minutes,points){
 const scale=timeScale(minutes);
 const format=scale.format;
 scale.format=minute=>minute===minutes?'Ahora':'−'+format(minutes-minute);
 drawChart($('live-chart'),[
  {color:colors[0],points:historyPoints({points},r=>r.pv)},
  {color:colors[1],dashed:true,points:historyPoints({points},r=>r.sv)}
 ],{scale,axis:'Tiempo hasta ahora',plotWidth:chartContentWidth($('live-chart')),plotHeight:compactChartHeight});
}
async function refreshLiveReadings(reset=false){
 if(reset)livePending=false;
 if(livePending||!$('live-readings').open||page!=='control')return;
 const request=++liveRequest;
 livePending=true;
 const minutes=Number(liveHours.value)*60+Number(liveMinutes.value);
 const status=$('live-status');
 nextLive=performance.now()+5000;
 if(reset){$('live-chart').innerHTML='';status.textContent='Cargando lecturas…';}
 try{
  const result=await api('live-readings?minutes='+minutes);
  if(request!==liveRequest||page!=='control'||!$('live-readings').open
     ||result.mode_generation!==state.mode_generation)return;
  renderLiveReadings(minutes,result.points);
  status.textContent='';
 }catch(e){if(request===liveRequest)status.textContent='No se pudieron actualizar las lecturas.';}
 finally{if(request===liveRequest)livePending=false;}
}
$('live-readings').ontoggle=()=>refreshLiveReadings(true);
liveHours.onchange=liveMinutes.onchange=()=>refreshLiveReadings(true);

function renderSegmentTime(){
 if(state.server_unavailable&&state.online){
  segmentClock=null;
  renderEnlargedProgramStatus();
  return;
 }
 const {online,state:runState,active_firing,memory,step,minutes,mode_generation}=state;
 const total=step>=1&&step<=19?state.memories?.[memory]?.[step-1]?.minutes:null;
 const progress=$('segment-progress'),display=$('segment-progress-display'),caption=$('segment-percentage');
 if(!online||![1,2].includes(runState)||!Number.isInteger(minutes)||minutes<0||total==null){
  segmentClock=null;
  $('segment-time').textContent='—';
  progress.value=0;
  display.hidden=true;
  progress.setAttribute('aria-valuetext','Sin tramo activo');
  renderEnlargedProgramStatus();
  return;
 }
 // El registro del programador aporta minutos enteros. Los segundos se estiman
 // entre cambios de minuto y se congelan cuando se observa una pausa.
 const key=[mode_generation,active_firing,memory,step,minutes].join(':');
 const now=performance.now();
 if(segmentClock?.key!==key)segmentClock={key,runState,since:now,elapsed:0};
 const clock=segmentClock;
 if(clock.runState!==runState){
  if(runState===2)clock.elapsed+=now-clock.since;
  else clock.since=now;
  clock.runState=runState;
 }
 const seconds=Math.min(59,Math.floor((clock.elapsed+(runState===1?now-clock.since:0))/1000));
 $('segment-time').textContent=`${minutes}:${String(seconds).padStart(2,'0')} / ${total>0?total+':00':'—'}`;
 const percent=total>0?Math.min(100,(minutes*60+seconds)/(total*60)*100):0;
 progress.value=percent;
 display.hidden=total<=0;
 caption.textContent=`${fmt(percent,0)} %`;
 progress.setAttribute('aria-valuetext',total>0?caption.textContent:'Sin duración programada');
 renderEnlargedProgramStatus();
}
function segmentDuration(seconds){
 if(seconds>0&&seconds<1)return '<1 s';
 const total=Math.floor(seconds),minutes=Math.floor(total/60),remaining=total%60;
 if(!minutes)return `${remaining} s`;
 return `${minutes} min${remaining?' '+remaining+' s':''}`;
}
let programFrame=0,lastProgramChart='';
function renderProgram(){
 cancelAnimationFrame(programFrame);
 const previous = journey;
 const running=[1,2].includes(state.state);
 const active=state.online&&running;
 const completion=state.completed_firing;
 const scheduled=state.scheduled_start;
 const preview=!running&&!completion?(scheduled?scheduled.program:selectedLibraryCurve()?.segments):null;
 const memory=completion?.memory??scheduled?.memory??state.memory;
 const memoryProgram=running||scheduled?state.memories?.[memory]:null;
 const source=completion?.program??(running?state.active_program:null)??preview??memoryProgram;
 const rawStep=state.step;
 const confirmedStep=active&&Number.isInteger(rawStep)&&rawStep>=1&&rawStep<=19;
 const stepLabel=$('step'),chart=$('program-chart');
 const expandable=active&&!!source&&source.slice(0,19).some(segment=>segment.minutes>0);
 chart.setAttribute('aria-disabled',String(!expandable));
 chart.setAttribute('tabindex',expandable?'0':'-1');
 if(!running&&!completion&&enlargedChart==='program-chart')chartDialog.close();
 $('program-card').hidden=!source;
 $('program-table-card').hidden=!source;
 const programName=$('program-title'),summary=$('program-summary');
 $('progress-method').hidden=!source||state.online||!running;
 if(!source){
  stepLabel.textContent=confirmedStep?rawStep:'—';
  programName.textContent='';
  $('program-metrics').innerHTML='';
  summary.hidden=!running&&!scheduled;
  summary.textContent=summary.hidden?'':'Esperando el programa del horno.';
  if(lastProgramChart){chart.innerHTML='';lastProgramChart='';}
  delete chartPlots['program-chart'];
  if(enlargedChart==='program-chart'&&chartDialog.open){
   drawChart(viewingChart,[],{empty:'Esperando el programa del horno.'});
  }
  $('control-segments').innerHTML='';
  $('segment-target').textContent='Sin programa';
  lastTableKey='';
  return;
 }
 const completed=!!completion;
 const observed=running||completed;
 const segments=observed?source:previewSegments(source);
 const points=curvePoints(segments);
 const programmedSteps=Math.max(0,points.length-1);
 const currentStep=confirmedStep&&rawStep<=programmedSteps;
 stepLabel.textContent=currentStep?`${rawStep} / ${programmedSteps}`:'—';
 const selectedName=scheduled?.profile_name||(!observed&&!scheduled?selectedLibraryCurve()?.name:null);
 const names=selectedName?[]:matchingNames(matches(source));
 programName.textContent=selectedName||(names.length===1?names[0]:memory?'Memoria '+memory:'Programa');
 $('program-metrics').innerHTML=metricPills(source);
 summary.hidden=true;
 summary.textContent='';
 let fraction=0;
 if(currentStep){const start=source[rawStep-1].temperature,end=source[rawStep].temperature,t=source[rawStep-1].minutes;fraction=end!==start?(state.sv-start)/(end-start):t>0?state.minutes/t:0;fraction=Math.max(0,Math.min(1,fraction));
  if(journey.active!==state.active_firing||journey.memory!==memory)journey={memory,step:rawStep,fraction,active:state.active_firing};else journey={...journey,step:rawStep,fraction};
 }
 const plotWidth=chartContentWidth(chart);
 const confirmed=journey;
 const drawProgress=fraction=>{
  const series=[{color:'#b46d68',points,nodes:true}];
  let pointLabel=null;
  if(completed&&points.length>1){
   series.push({color:colors[0],points,dot:colors[0],width:3});
  }else if(currentStep&&confirmed.memory===memory&&points.length>1){
   const i=Math.min(points.length-2,confirmed.step-1),from=points[i],to=points[i+1];
   const dot=[from[0]+(to[0]-from[0])*fraction,from[1]+(to[1]-from[1])*fraction];
   series.push({color:colors[0],points:[...points.slice(0,i+1),dot],dot:colors[1],width:3});
   pointLabel={point:dot,lines:[`PV ${fmt(state.pv)} °C`,`SV ${fmt(state.sv)} °C`]};
  }
  const options={axis:'minutos virtuales programados',empty:'Programa sin tramos con tiempo positivo.'};
  chartPlots['program-chart']={series,options:{...options,pointLabel}};
  if(enlargedChart==='program-chart')renderEnlargedChart();
  if($('program-chart-panel').hidden)return;
  const chartKey=JSON.stringify([plotWidth,series]);
  if(chartKey!==lastProgramChart){
   const scale=timeScale(points.at(-1)?.[0]);
   drawChart(chart,series,{...options,scale,plotWidth,plotHeight:compactChartHeight});
   lastProgramChart=chartKey;
  }
 };
 const animate=state.mode==='simulator'&&active&&state.state===1&&page==='control'
  &&!$('program-chart-panel').hidden&&!matchMedia('(prefers-reduced-motion: reduce)').matches
  &&previous.active===confirmed.active&&previous.memory===memory
  &&currentStep&&previous.step===confirmed.step&&confirmed.fraction>previous.fraction;
 if(animate){
  const started=performance.now();
  const frame=now=>{
   const weight=Math.min(1,(now-started)/450);
   drawProgress(previous.fraction+(confirmed.fraction-previous.fraction)*weight);
   if(weight<1)programFrame=requestAnimationFrame(frame);
  };
  programFrame=requestAnimationFrame(frame);
 }else drawProgress(confirmed.fraction);
 const key=JSON.stringify([memory,source]);
 if(key!==lastTableKey){
  $('control-segments').innerHTML=source.slice(0,programmedSteps).map((s,i)=>
   `<tr data-control-step="${i+1}"><td>${i+1}</td><td><span data-control-start="${i}">${fmt(segments[i].temperature,0)}</span>&nbsp;°C</td><td>${s.minutes} min</td><td data-run-duration>—</td><td>${source[i+1].temperature} °C</td></tr>`
  ).join('')||'<tr><td colspan="5">Sin tramos programados.</td></tr>';
  lastTableKey=key;
 }
 const initial=document.querySelector('[data-control-start="0"]');if(initial)initial.textContent=fmt(segments[0].temperature,0);
 document.querySelectorAll('[data-control-step]').forEach(row=>{const n=Number(row.dataset.controlStep);
  const elapsed=observed?state.segment_run_seconds?.[memory]?.[n]:null;
  row.querySelector('[data-run-duration]').textContent=Number.isFinite(elapsed)?segmentDuration(elapsed):'—';
  row.classList.toggle('segment-active',active&&n===rawStep);
  row.classList.toggle('segment-completed',completed?source[n-1].minutes>0:active&&journey.memory===memory&&n<journey.step);
  if(active&&n===rawStep)row.setAttribute('aria-current','step');else row.removeAttribute('aria-current');});
 $('segment-target').textContent=currentStep?`Objetivo: ${source[rawStep].temperature} °C`:'Sin tramo activo';
}
function updatePhysicalBadges(){
 const idsByProfile=new Map();
 const device=state.mode==='simulator'?'simulador':'horno';
 if(state.online){
  for(const [id,segments] of Object.entries(state.memories||{})){
   for(const profile of matches(segments)){
    const ids=idsByProfile.get(profile.id)||[];
    ids.push(id);
    idsByProfile.set(profile.id,ids);
   }
  }
 }
 for(const badge of document.querySelectorAll('[data-match-profile]')){
  const ids=idsByProfile.get(badge.dataset.matchProfile)||[];
  badge.classList.toggle('is-match',ids.length>0);
  badge.textContent=!state.online?'Memorias sin confirmar':ids.length
   ?`Coincide con ${ids.length===1?'memoria':'memorias'} ${ids.join(', ')} del ${device}`:'Solo en biblioteca';
 }
}
function eventMessage(event) {
 if(event.kind!=='scheduled_start')return event.message;
 return event.message.replace(/\((\d{4}-\d{2}-\d{2}T[^)]+)\)\.$/, (original, stamp)=>
  Number.isFinite(Date.parse(stamp))?`(${date(stamp)}).`:original);
}
function renderEvents(target,events,limit=15){const origins={app:'Aplicación',mqtt:'Home Assistant',observed:'Observado',system:'Sistema',import:'Importado'};target.innerHTML=events.length?events.slice(0,limit).map(e=>`<div class="event-row"><time>${escapeHTML(date(e.timestamp))}</time><span>${escapeHTML(eventMessage(e))}</span><span class="event-origin">${origins[e.origin]||escapeHTML(e.origin)}</span></div>`).join(''):'<div class="empty">Sin eventos registrados.</div>';}
const activityPageSize=15, eventBatchSize=100;
let activity=[],activityLimit=activityPageSize,moreActivity=true,activityPending=false;
function mergeActivity(events){
 const byId=new Map(activity.map(event=>[event.id,event]));
 for(const event of events)byId.set(event.id,event);
 const merged=[...byId.values()].sort((a,b)=>b.id-a.id);
 const limit=activityLimit+eventBatchSize;
 if(merged.length>limit)moreActivity=true;
 activity=merged.slice(0,limit);
}
function renderActivity(){
 renderEvents($('events'),activity,activityLimit);
 $('more-events').hidden=activityLimit>=activity.length&&!moreActivity;
}
$('more-events').onclick=safe(async()=>{
 const button=$('more-events');
 button.disabled=true;
 try{
  if(activityLimit+activityPageSize>activity.length&&moreActivity&&activity.length){
   const older=await api('events?before='+activity.at(-1).id);
   moreActivity=older.length===eventBatchSize;
   mergeActivity(older);
  }
  activityLimit+=activityPageSize;
  renderActivity();
 }finally{button.disabled=false;}
});
async function refreshActivity(){
 if(activityPending||page!=='control'||$('activity-content').hidden)return;
 activityPending=true;
 try{
  const cursor=activity[0]?.id;
  const latest=await api(cursor?'events?after='+cursor:'events');
  if(!cursor)moreActivity=latest.length===eventBatchSize;
  if(latest.length||!cursor){mergeActivity(latest);renderActivity();}
 }catch(e){if(!activity.length)$('events').textContent='No se pudo actualizar la actividad: '+e.message;}
 finally{activityPending=false;}
}
let reportedPanelAccess=false,nextPanelAccessAttempt=0;
function browserAccessSession(){
 let session=sessionStorage.getItem('cjd-browser-session');
 if(!session){
  const bytes=window.crypto?.getRandomValues(new Uint8Array(16));
  if(!bytes)return null;
  session=Array.from(bytes,b=>b.toString(16).padStart(2,'0')).join('');
  sessionStorage.setItem('cjd-browser-session',session);
 }
 return session;
}
function reportPanelAccess(){
 if(reportedPanelAccess)return;
 const androidSession=window.cjdAndroidSession;
 if((!androidSession&&!state.tailscale_client)||performance.now()<nextPanelAccessAttempt)return;
 const session=androidSession||browserAccessSession();
 if(!session)return;
 reportedPanelAccess=true;
 nextPanelAccessAttempt=performance.now()+30000;
 void api(androidSession?'access/android':'access/browser',{method:'POST',body:{session,...(androidSession?{alias:window.cjdAndroidAlias||''}:{})}}).catch(()=>{
  reportedPanelAccess=false;
 });
}
// Android keeps the current document open. Only a fresh state response unlocks writes.
function retainPanelView(){
 if(!window.cjdAndroidSession||!state.version)return false;
 if(!state.server_unavailable){
  state={...state,server_unavailable:true,memory_updates_available:false};
  renderState();
 }
 return true;
}
const webStatePath='state?view=web';
async function refresh({events=true}={}){
 const request=++stateRequest;
 let next;
 for(let attempt=0;attempt<2;attempt++){
  try{next=await api(webStatePath);break;}
  catch(e){
   if(request!==stateRequest)return;
   if(attempt===0&&(e instanceof TypeError||[502,503,504].includes(e.status)))continue;
   if(retainPanelView())return;
   state={...state,online:false,server_unavailable:true,error:'Sin comunicación con el servidor local: '+e.message};
   renderState();
   return;
  }
 }
 if(request!==stateRequest)return;
 state=next;
 lastPanelContact=new Date().toISOString();
 renderState();
 if(pendingConfigurationRead)void readConfigurationWhenReady();
 else if(configurationVisible()&&configuration&&!configuration.confirmed&&state.online&&!configurationBusy
         &&!configuration.reconnectChecked&&!hasConfigurationEdits()){
  configuration.reconnectChecked=true;
  void showConfiguration();
 }
 offerOvenReturnLink();
 reportPanelAccess();
 void safe(maybeReviewMemorySync)();
 void safe(maybeReviewConfiguration)();
 void safe(maybeOfferUpdate)();
 if(events)void refreshActivity();
}
function commandNotification(operation,extra,result){
 switch(operation){
  case 'run_library':return 'Cocción iniciada desde la biblioteca.';
  case 'run':return `Cocción iniciada en la memoria ${extra.memory}.`;
  case 'pause':return 'Cocción pausada.';
  case 'resume':return 'Cocción reanudada.';
  case 'stop':return 'Cocción detenida.';
  case 'load':{
   const device=result.state?.mode==='simulator'?'el simulador':'el programador';
   return `Curva cargada en la memoria ${extra.memory}. Confirmado por ${device}.`;
  }
  default:return result.message;
 }
}
async function authorizeAction(body){
 const kind=state.action_password;
 const labels={apply_configuration:'Enviar ajustes',run:'Iniciar',run_library:'Iniciar',repeat_firing:'Repetir cocción',
  schedule_start:'Programar inicio',reschedule_start:'Cambiar hora',resume:'Reanudar'};
 if(!Object.hasOwn(labels,body.operation)||!kind)return true;
 if(state.mode==='simulator'&&(body.operation!=='apply_configuration'||kind==='unset'))return true;
 if(kind==='unset')throw Error('Configura una clave de órdenes o una contraseña web en el servidor.');
 const dialog=$('action-dialog'),input=$('action-secret'),generation=state.mode_generation;
 if(dialog.open)return false;
 $('action-explanation').textContent=labels[body.operation]+' · '+(state.oven?.name||'CJD-9000P');
 input.value='';dialog.returnValue='cancel';dialog.showModal();input.focus();
 await new Promise(resolve=>dialog.addEventListener('close',resolve,{once:true}));
 const secret=input.value;input.value='';
 if(dialog.returnValue!=='confirm'||!secret)return false;
 if(generation!==state.mode_generation||state.server_unavailable)throw Error('Ha cambiado la conexión. Revisa el horno.');
 body.mode_generation??=generation;
 body.action_password=secret;
 return true;
}
async function command(operation,extra={}){
 if(busy)throw Error('Espera a que termine la orden anterior.');
 busy=true;
 stateRequest++;
 renderState();
 try{
  const body={operation,...extra};
  if(!await authorizeAction(body))return;
  const result=await api('commands',{method:'POST',body});
  if(result.state){
   stateRequest++;
   state={...result.state,version:state.version,oven:state.oven,action_password:state.action_password};
   renderState();
  }
  toast(commandNotification(operation,extra,result));
  await refresh();
  return result;
 }finally{busy=false;renderState();}
}
const helpPages=['ayuda-curvas','ayuda-control','ayuda-cocciones'];
const pages=['control','curves','history','configuration',...helpPages];
const configurationGroups=[
 ['Funcionamiento',[
  ['B7','AL4','Margen de preparación rdY'],['C2','run','Modo de funcionamiento'],
  ['A0','SPC','Memoria seleccionada'],['A1','CYC','Ciclos de la curva']]],
 ['Sensor y temperatura',[
  ['A2','Sn','Tipo de entrada'],['A3','dP','Posición decimal'],['A4','dIL','Límite inferior de visualización'],
  ['A5','dIH','Límite superior de visualización'],['A6','FiLt','Filtro digital'],['A7','ScL','Corrección del límite inferior']]],
 ['Regulación y salida',[
  ['A9','CtrL','Modo de control'],['AA','oPt','Tipo de salida'],['AB','dFct','Histéresis de encendido y apagado'],
  ['AC','SF','Supresión del sobreimpulso'],['AD','oPL','Límite inferior de salida'],['AE','oPH','Límite superior de salida'],
  ['AF','P','Banda proporcional'],['B0','I','Tiempo integral'],['B1','d','Tiempo derivativo'],['B2','t','Ciclo de salida']]],
 ['Alarmas',[
  ['B3','Alt','Modo de alarma'],['B4','AL1','Alarma 1'],['B6','AL3','Umbral de potencia por zonas'],['B8','ALP','Puerto de salida'],
  ['B9','ALr','Supresión de alarmas'],['BA','dF1','Diferencial de alarma 1'],['BC','dF3','Diferencial 3 · según revisión']]],
 ['Comunicaciones y sistema',[
  ['BF','Addr','Dirección Modbus'],['C0','bAud','Código de velocidad'],['C1','CF','Funciones del sistema'],['C3','Loc','Bloqueo del teclado']]]
];
let configurationReturn='control',configurationRequest=0;
const controllerGroup=$('settings-controller-group');
let configurationInSettings=false,configurationSettingsStarted=false;
function configurationContext(){return page==='configuration'||configurationInSettings;}
function configurationVisible(){
 return page==='configuration'||(configurationInSettings&&$('panel-settings').open&&$('settings-oven-group').open&&controllerGroup.open);
}
let checkingPanelVersion=false,checkedPanelVersion='',settingsCheckError='';
function manualUpdateOffer(update){return update?.offline_update||update?.unconnected_update;}
function manualUpdateMessage(offer){
 if(offer.kind==='unconnected')return 'Esta instalación aún no tiene una lectura de un programador físico y el puerto USB configurado está ausente. Confirma que no hay ningún programador conectado. El panel se reiniciará.';
 return `Última lectura confirmada: PARADO · ${date(offer.stopped_at)}. No hay cocciones abiertas ni programadas en el panel.\n\n`
  +'Sin Modbus no se puede comprobar el estado actual. No actualices durante una cocción, aunque esté en pausa. '
  +'Confirma que el horno está apagado. El panel se reiniciará.';
}
function manualUpdateLabel(offer){return offer?.kind==='unconnected'?'Actualizar sin programador':'Actualizar sin Modbus';}
function showUpdateVersion(element,version){
 element.textContent='Instalada · '+(version||'—');
}
function showAvailableUpdate(element,version,detail=''){
 const label=version?'Disponible · '+version:'Al día';
 element.innerHTML=`<strong class="release-available">${escapeHTML(label)}</strong>`+
  (detail?`<span class="release-note"> · ${escapeHTML(detail)}</span>`:'');
}
function renderSettingsUpdate(){
 const update=state.update||{},available=update.version||checkedPanelVersion;
 const installing=!!(requestedUpdate||update.running);
 const disabled=!!(busy||state.server_unavailable||installing||checkingPanelVersion);
 showUpdateVersion($('settings-version'),state.version);
 $('settings-check').disabled=disabled;
 const offline=manualUpdateOffer(update);
 $('settings-install').hidden=!update.version||(!state.update_idle&&!offline)||installing;
 $('settings-install').textContent=offline?manualUpdateLabel(offline):'Actualizar';
 $('settings-install').disabled=disabled;
 const status=$('settings-update-result');
 const message=state.server_unavailable?'Sin conexión con el servidor.':
  installing?'Actualizando el panel…':checkingPanelVersion?'Consultando GitHub…':settingsCheckError||update.error;
 if(message)status.textContent=message;
 else if(available||checkedPanelVersion===null)showAvailableUpdate(status,available,
  !available||state.update_idle?'':offline?(offline.kind==='unconnected'?'Instalación sin programador.':'Sin Modbus. Último estado confirmado: PARADO.'):
  'Espera a que el horno esté comunicado, parado y sin programación.');
 else status.textContent='';
}
$('configuration-link').hidden=!!window.cjdAndroidSettings;
function openPanelSettings(){
 if(settingsDialog.open)return;
 for(const section of settingsSections)section.open=false;
 $('settings-app-group').open=false;
 $('settings-oven-group').open=true;
 $('backup-management').open=false;
 $('backup-storage').hidden=true;
 if(!checkingPanelVersion){checkedPanelVersion='';settingsCheckError='';}
 renderSettingsUpdate();
 settingsDialog.showModal();
}
$('configuration-link').onclick=safe(async()=>{
 // The Android settings still open the configuration page through the WebView.
 if(window.cjdAndroidSession){await navigate('configuration');return;}
 openPanelSettings();
});
$('settings-close').onclick=safe(async()=>{
 if(removingOven||$('oven-add-save').disabled)return;
 if(editingOven&&!await finishOvenEditing())return;
 $('settings-backups-group').open=false;
 $('panel-settings').close();
});
const settingsDialog=$('panel-settings');
const settingsGroups=settingsDialog.querySelectorAll(':scope > details.settings-group');
const settingsSections=settingsDialog.querySelectorAll(':scope > .settings-group > details');
for(const section of [...settingsGroups,...settingsSections]){
 section.addEventListener('toggle',()=>{
  if(section.open){
   if(!('name' in section)){
    for(const other of section.parentElement.children){
     if(other!==section&&other.tagName==='DETAILS')other.open=false;
    }
   }
  }else if(section.classList.contains('settings-group')){
   for(const child of section.querySelectorAll(':scope > details'))child.open=false;
  }
 });
}
function isSettingsBackdrop(event){
 if(event.target!==settingsDialog)return false;
 const {left,right,top,bottom}=settingsDialog.getBoundingClientRect();
 return event.clientX<left||event.clientX>=right||event.clientY<top||event.clientY>=bottom;
}
let settingsBackdropPressed=false;
settingsDialog.addEventListener('pointerdown',event=>{
 settingsBackdropPressed=event.button===0&&isSettingsBackdrop(event);
});
settingsDialog.addEventListener('pointercancel',()=>{settingsBackdropPressed=false;});
settingsDialog.addEventListener('click',safe(async event=>{
 const summary=event.target.closest('summary'),section=summary?.parentElement;
 if(!editingOven||!section||section===ovenSettingsDialog)return;
 const appGroup=$('settings-app-group');
 const closesEditor=section===appGroup&&section.open||
  section===$('settings-oven-group')&&!section.open||
  section.parentElement===appGroup&&!section.open;
 if(!closesEditor)return;
 event.preventDefault();
 if(await finishOvenEditing())section.open=!section.open;
}));
settingsDialog.addEventListener('click',event=>{
 const dismiss=settingsBackdropPressed&&isSettingsBackdrop(event);
 settingsBackdropPressed=false;
 if(dismiss)$('settings-close').click();
});
$('panel-settings').addEventListener('cancel',event=>{
 if(removingOven||$('oven-add-save').disabled)event.preventDefault();
 else if(editingOven){
  event.preventDefault();
  $('settings-close').click();
 }
});
$('panel-settings').addEventListener('close',()=>{
 if($('panel-settings').open)return;
 settingsBackdropPressed=false;
 if(editingOven&&!$('oven-add-save').disabled)closeOvenEditor();
 $('settings-backups-group').open=false;
});
function openControllerSettings(){
 openPanelSettings();
 $('settings-oven-group').open=true;
 controllerGroup.open=true;
}
controllerGroup.addEventListener('toggle',safe(async()=>{
 if(!controllerGroup.open||!$('panel-settings').open)return;
 if(!configurationInSettings){
  $('settings-controller-fields').append($('page-configuration'));
  $('page-configuration').hidden=false;
  configurationInSettings=true;
 }
 if(!configurationSettingsStarted){
  configurationSettingsStarted=true;
  await showConfiguration();
 }else if(pendingConfigurationRead){
  await readConfigurationWhenReady();
 }
 updateConfigurationControls();
}));
$('settings-ovens').onclick=safe(async event=>{
 event?.preventDefault();
 if(!canManageOvens()||removingOven||$('oven-add-save').disabled)return;
 if(ovenSettingsDialog.open){
  if(editingOven&&!await finishOvenEditing())return;
  ovenSettingsDialog.open=false;
 }else openOvenSettings(state.oven||{});
});
$('settings-help-link').onclick=safe(async event=>{
 event.preventDefault();
 if(editingOven&&!await finishOvenEditing())return;
 settingsDialog.close();
 await navigate('ayuda-control');
});
$('settings-check').onclick=async()=>{
 if(checkingPanelVersion||requestedUpdate)return;
 checkingPanelVersion=true;
 settingsCheckError='';
 renderSettingsUpdate();
 try{
  const result=await api('update/check',{method:'POST',body:{}});
  checkedPanelVersion=result.version||null;
  await refresh();
 }catch(error){settingsCheckError=error.message;}
 finally{checkingPanelVersion=false;renderSettingsUpdate();}
};
$('settings-install').onclick=safe(async()=>{
 const version=state.update?.version,offline=manualUpdateOffer(state.update);
 if(!version||state.server_unavailable||(!state.update_idle&&!offline))return;
 $('panel-settings').close();
 if(!allowPanelUpdate())return;
 if(!offline){$('update-program').click();return;}
 const warning=`${state.oven?.name||'Este horno'} · Versión ${version}\n\n`+manualUpdateMessage(offline);
 if(await confirmAction(manualUpdateLabel(offline),warning,{confirmLabel:'Confirmar y actualizar'})){
  await requestPanelUpdate(version,offline.id);
 }
});
$('settings-review').onclick=safe(()=>navigate('configuration'));
$('configuration-back').onclick=safe(()=>navigate(configurationReturn));
// Display ranges from the CJD-9000P function table (4.2.5), not raw RTU scaling.
const settingHelp={
 B7:['Panel · 0 a 9999 °C, enteros',
  'AL4 es la diferencia admisible durante la preparación (rdY). Se compara la temperatura medida (PV) con el objetivo (SV), tanto por encima como por debajo.',
  'En modo de curvas (CtrL = 2), al iniciar, retomar tras un corte o cambiar el programa, el CJD puede esperar antes de avanzar el reloj. Un margen pequeño puede alargar la espera. Uno grande permite avanzar más lejos del objetivo.',
  'El manual indica −1999 a 9999 para el registro. El panel excluye márgenes negativos. El límite de 9999 no es una temperatura recomendada ni un límite de protección del horno.',
  'El manual no aclara el caso de igualdad exacta ni el efecto especial de cero. Para saber si se usa la preparación, mira los millares de run.'],
 C2:['Cuatro cifras independientes · 0000 a 4212',
  'Solo valen las combinaciones de las opciones siguientes. Conserva los ceros de la izquierda. Las cifras resaltadas corresponden al editor. El CJD conserva los valores anteriores hasta que confirmes los cambios.',
  'Los millares indican cómo se incorpora el horno a la curva. Las unidades determinan si se pone en marcha al recibir corriente. Comprueba ambas antes de aplicar un perfil.'],
 A0:['1 a 4','Cada número identifica una de las cuatro memorias físicas. Con CtrL en 2 se utiliza su curva. En los modos 0 y 1 se toma C01 como objetivo fijo. El número no indica que haya una cocción en marcha.'],
 A1:['0 a 200','0 deja sin límite las repeticiones por salto hacia atrás. De 1 a 200 se carga ese número en el contador LC. Cada salto a un tramo anterior descuenta uno. Al agotarse, el programa se detiene. Una curva sin salto puede terminar normalmente con CYC en 0.'],
 A2:['Códigos identificados · 0 a 16',
  'Termopares: 0 K, 1 S, 2 R, 3 T, 4 E, 5 J, 6 B, 7 N, 8 WRe3–WRe25, 9 WRe5–WRe26, 10 F2 y 11 EA-2.',
  'Entradas resistivas: 12 Cu50, 13 Pt100, 14 BA1, 15 BA2 y 16 de 30 a 350 Ω.',
  'Una tabla amplía el rango hasta 29 sin identificar los códigos 17 a 29. Comprueba la referencia de la sonda y la revisión del CJD. Una selección incorrecta puede falsear la temperatura.'],
 A3:['0 a 3 · El panel requiere 0',
  'Con sonda de temperatura, 0 muestra grados enteros. Del 1 al 3 muestra décimas, con cambio a enteros por encima de 1000 °C. Con entrada lineal, el número indica cuántos decimales se muestran. Cambiarlo puede bloquear el control desde el panel.'],
 A4:['−1999 a 9999','Extremo inferior de la escala. Por ejemplo, 0 fija el inicio en cero. Comprueba también dIH y el rango de la sonda. Este ajuste no sustituye una alarma.'],
 A5:['−1999 a 9999','Extremo superior de la escala. Un valor de 1300 indica el extremo de visualización. La temperatura admisible del horno, de la sonda y de la pieza puede ser muy inferior.'],
 A6:['0 a 20','0 ofrece el filtrado mínimo y 20 el máximo. Al subirlo, la medida oscila menos pero tarda más en reflejar un cambio real. No uses el filtro para ocultar saltos provocados por una conexión defectuosa.'],
 A7:['−1999 a 9999','Corrección que se suma a la medida. Con dP en 0 y una lectura de 200 °C, +2 da 202 °C, 0 conserva 200 °C y −2 da 198 °C. Antes de corregir, contrasta la sonda con una referencia calibrada.'],
 A9:['0 a 2','0 alterna encendido y apagado alrededor de C01. 1 regula mediante PID con objetivo fijo C01. 2 usa PID y sigue los objetivos de la curva. El panel exige el modo 2 para iniciar una curva en el equipo físico.'],
 AA:['OUT1 · Códigos documentados 0 y 1','0 indica que no hay módulo. 1 corresponde a salida de conmutación por relé o mando para relé de estado sólido (SSR). El código no distingue esos dos tipos de hardware. Algunas tablas citan hasta 4488 sin explicar las demás combinaciones. Consulta la referencia del módulo.'],
 AB:['1 a 2000 según tabla · Un decimal en el CJD','Separa los umbrales de encendido y apagado. Con calefacción, objetivo 300 °C y margen de 1,0 °C, se corta por encima de 301 y se reactiva por debajo de 299. Un margen mayor reduce las conmutaciones. Interviene en el autoajuste y en CtrL 0.'],
 AC:['0,00 a 1,00','0 usa el PID convencional. Al aumentar SF se frena la acción integral, lo que puede reducir el exceso de temperatura y alargar la estabilización. Comprueba la escala decimal en el CJD.'],
 AD:['0,0 a 100,0 %','En regulación normal fija el mínimo de salida. 0 permite bajar hasta cero. Un mínimo positivo puede mantener aporte de calor. Si la decena de CF vale 1, oPL actúa como límite superior por debajo de AL3.'],
 AE:['0,0 a 100,0 %','Es el techo de la salida. 0 limita a cero y 100 permite todo el recorrido. Con potencia por zonas, este límite se usa por encima de AL3. Permitir el 100 % no obliga al regulador a entregar siempre esa potencia.'],
 AF:['0,1 a 999,9 %','Anchura de la banda proporcional del PID. Una banda pequeña hace que el regulador reaccione con más intensidad al mismo error. Una banda grande suaviza la respuesta. Un cambio excesivo puede causar oscilaciones.'],
 B0:['0 a 6000 s','0 desactiva la parte integral. De 1 a 6000, un tiempo más corto corrige más deprisa un error mantenido y puede aumentar el sobrepaso. Un tiempo mayor actúa más lentamente.'],
 B1:['0 a 3600 s','0 desactiva la parte derivativa. De 1 a 3600, cuanto mayor sea el tiempo, más influye la rapidez con que cambia la medida. También puede aumentar la sensibilidad al ruido de la sonda.'],
 B2:['1 a 120 s','Duración de un ciclo de la salida de potencia. A igual potencia media, un ciclo corto conmuta más veces y puede desgastar un relé mecánico. Un ciclo largo puede aumentar la oscilación térmica. Comprueba el tipo de salida instalado.'],
 B3:['0 a 6','0 avisa cuando PV alcanza o supera AL1. 1 avisa cuando PV cae hasta AL1 o por debajo.',
  '2 avisa desde SV + AL1 hacia arriba. 3 avisa desde SV − AL1 hacia abajo. 4 avisa al alcanzar o rebasar cualquiera de esos límites. 5 avisa dentro de la banda, incluidos los extremos.',
  '6 avisa cuando la medida se sale de escala (HHHH o LLLL). Revisa también ALr, ALP y dF1 antes de interpretar una alarma.'],
 B4:['−1999 a 9999','Con ALt 0 o 1 es un umbral absoluto. Con ALt 2 a 5 es un margen respecto a SV. Por ejemplo, si SV es 500 °C y AL1 vale 10, ALt 2 avisa desde 510 °C. ALt 6 vigila la salida de escala.'],
 B6:['−1999 a 9999','Si la decena de CF es 1, este valor separa dos zonas de potencia. Por debajo de AL3 se limita con oPL y por encima con oPH. Con la decena en 0 esa división está desactivada. No lo interpretes como un corte de seguridad.'],
 B8:['0 o 2','0 deshabilita la salida de alarma y 2 la habilita. Comprueba el relé instalado, su cableado y la función ALt. Una salida habilitada por sí sola no garantiza un corte de potencia.'],
 B9:['0 a 2','0 permite avisar siempre que exista la condición. 1 suprime el primer aviso al encender hasta que se salga de la zona de alarma y se vuelva a entrar. 2 inhibe la alarma con HHHH o LLLL y puede ocultar un fallo de sonda.'],
 BA:['1 a 2000','Margen para desactivar una alarma sin que oscile cerca del umbral. Con ALt 0, se activa al alcanzar AL1 y se borra al bajar de AL1 menos el diferencial. Con ALt 1 se borra al superar AL1 más el diferencial. Consulta en el CJD la escala del margen.'],
 BC:['1 a 2000 según tabla · Función sin confirmar','El protocolo identifica este registro como diferencial de la tercera alarma, pero el manual de funcionamiento lo marca como reservado. No presupongas que modifica la alarma ni la limitación por zonas.'],
 BF:['1 a 247','Es la dirección del CJD dentro del bus RS485. Cada equipo necesita una dirección distinta. El panel debe consultar esa misma dirección. Cambiar solo el CJD interrumpiría la comunicación.'],
 C0:['0 a 4','0 desactiva la comunicación. Los códigos 1, 2, 3 y 4 seleccionan velocidades serie. La tabla disponible es ambigua sobre los bits por segundo de cada código. Verifica la correspondencia en tu revisión. El panel usa 9600 bit/s por defecto y ambos extremos deben coincidir.'],
 C1:['Cuatro cifras · 0000 a 4111','Millares: 0 compensa automáticamente la unión fría del termopar. 1, 2, 3 y 4 suponen una referencia fija de 0, 20, 23 y 26 °C respectivamente.',
  'Centenas: 0 mide los tramos en minutos y 1 en segundos. El panel de horno físico trabaja en minutos. Decenas: 0 usa límites normales y 1 divide la potencia según AL3. Unidades: 0 calefacción y 1 refrigeración. Cambiar esa última cifra invierte el sentido de regulación.'],
 C3:['0 a 9999','1 permite editar parámetros. 2 permite editar el programa, el tramo y el contador de ciclos. 712 permite cambiar todos los ajustes. Los demás valores bloquean la edición salvo la del propio Loc. El panel admite 1 y 712 para aplicar cambios físicos.']
};
const runFields=[
 ['Millares · Inicio y preparación',['Sin inicio desde PV ni preparación','Inicio desde PV, sin preparación','Solo preparación','Inicio desde PV y preparación','Inicio desde PV y preparación solo en T1']],
 ['Centenas · Autoajuste',['Bloqueado','Permitido varias veces','Permitido una vez']],
 ['Decenas · Control manual',['Bloqueado','Permitido']],
 ['Unidades · Al recuperar la corriente',['Quedar parado','Arrancar desde el primer tramo','Continuar desde el corte']]
];
let configuration=null,configurationBusy=false;
function configurationHelp(key,code=key){
 return `<button type="button" class="button secondary curve-help-button" aria-label="Información sobre ${code}" aria-expanded="false" aria-controls="setting-${key}"><span class="help-icon" aria-hidden="true"></span></button>`;
}
function runCode(value){return String(value).padStart(4,'0');}
function settingGuide(key,value){
 const [range,...paragraphs]=settingHelp[key];
 const scale=['AB','AC','AD','AE','AF','BA'].includes(key)
  ?'<p class="guide-warning">El panel muestra el entero del registro. Comprueba los decimales en el programador antes de compararlo con la escala del manual.</p>':'';
 const extra=key==='B7'?'<div id="al4-example"></div>':key==='C2'?'<div id="run-guide"></div>':'';
 return `<div id="setting-${key}" class="setting-guide" hidden><b>${range}</b>
  <p>Valor de referencia · ${key==='C2'||key==='C1'?runCode(value):value}${configuration?.limits?.[key]?'':' · Solo lectura'}</p>
  ${key==='B7'?'<p>'+paragraphs.shift()+'</p>':''}${extra}${paragraphs.map(text=>'<p>'+text+'</p>').join('')}${scale}</div>`;
}
const runExplanations=[
 'El inicio desde PV busca el punto de la rampa equivalente a la temperatura medida. Puede empezar con minutos ya contados. Si encaja, puede evitar la espera rdY. T1 es el primer tramo.',
 'Permitir el autoajuste habilita su inicio desde el teclado. La opción de una vez pasa a 0 al completarlo. El autoajuste puede modificar los parámetros PID.',
 'Permitir el control manual habilita el ajuste directo de la salida desde el equipo. Seleccionar 1 por sí solo no activa el modo manual.',
 'Con 1 o 2, el horno puede volver a calentar sin que pulses Iniciar. Revisa esta cifra también al restaurar una copia.'
];
function runGuide(code){
 const power=['Al volver la corriente, el CJD quedará parado.',
  'Al volver la corriente, el CJD arrancará desde el primer tramo sin que pulses Iniciar.',
  'Al volver la corriente, el CJD puede reanudar el programa sin que pulses Iniciar.'][code[3]];
 return '<b>Selección · '+code+'</b><p class="guide-warning">'+power+'</p>'+runFields.map(([label,choices],i)=>
  `<section><b>${label} · 0 a ${choices.length-1}</b><ul>${choices.map((text,n)=>
    `<li${String(n)===code[i]?' class="guide-selected" aria-current="true"':''}>${n} · ${text}</li>`
  ).join('')}</ul><p>${runExplanations[i]}</p></section>`).join('');
}
function al4Example(margin,first){
 if(first==='0'||first==='1')return 'Con los millares en '+first+', la preparación está desactivada. Cambiar AL4 no activa rdY.';
 const scope=first==='4'?'La preparación solo se usa en el primer tramo. ':'';
 if(margin===0)return scope+'Un margen de 0 no deja tolerancia. No des por hecho que desactiva la espera.';
 const example=margin<10?'La diferencia supera el margen y el reloj puede esperar.':
  margin===10?'La diferencia coincide con el margen. Verifica cómo resuelve la igualdad tu revisión.':
  'La diferencia es menor que el margen y no exigiría esperar por rdY.';
 return scope+'Si durante la preparación el objetivo es 500 °C y la medida es 490 °C, la diferencia es de 10 °C. Has elegido un margen de '+margin+' °C. '+example;
}
function updateSettingGuides(draft){
 const run=$('run-guide'),example=$('al4-example');
 if(!run||!example)return;
 const code=runFields.map((_,i)=>$('run-digit-'+i).value).join('');
 if(!$('setting-C2').hidden&&run.dataset.code!==code){
  run.dataset.code=code;
  run.innerHTML=/^\d{4}$/.test(code)?runGuide(code):'Selecciona las cuatro cifras para ver su significado.';
 }
 if(!$('setting-B7').hidden){
  const text=draft?al4Example(draft.al4,code[0]):'Revisa el margen y los cuatro dígitos de run.';
  if(example.textContent!==text)example.textContent=text;
 }
}
function settingInput(k,value){
 const limit=configuration.limits[k];
 if(!limit){
  const reason={A3:'El panel requiere dP = 0.',BC:'Reservado según el manual.',BF:'Cambiarlo corta la comunicación.',C0:'Velocidad vinculada al puerto.'};
  return value+'<small>Solo lectura · '+reason[k]+'</small>';
 }
 const [name,min,max,choices]=limit;
 const range=choices?choices.join(' o '):configuration.digits[k]?'Cifras 0–4, 0–1, 0–1, 0–1':min+' a '+max;
 return `<input id="config-${k}" aria-describedby="range-${k}" aria-label="${name}" type="number" step="1" min="${min}" max="${max}" required value="${value}"><small id="range-${k}">${range}</small>`;
}
function configurationDraft(){
 const raw=$('setting-al4').value;
 const run=runFields.map((_,i)=>$('run-digit-'+i).value).join('');
 if(!/^\d{1,4}$/.test(raw)||!/^\d{4}$/.test(run))throw Error('Revisa AL4 y las cuatro cifras de run.');
 const settings={B7:Number(raw),C2:Number(run)},r=configuration.registers;
 for(const [k,[name,min,max,choices]] of Object.entries(configuration.limits)){
  if(!Object.hasOwn(r,k))continue;
  const text=k in settings?String(settings[k]):$('config-'+k).value;
  const n=Number(text);
  if(!/^-?\d+$/.test(text))throw Error(name+' requiere un número entero.');
  if(n===r[k]&&!(k in settings))continue;
  if(n<min||n>max||(choices&&!choices.includes(n)))throw Error(name+' admite '+(choices?choices.join(' o '):min+' a '+max)+'.');
  if(configuration.digits[k]?.some((limit,i)=>Number(String(n).padStart(4,'0')[i])>limit))throw Error('Revisa las cifras de '+name+'.');
  settings[k]=n;
 }
 const final={...r,...settings};
 if(('A4' in settings||'A5' in settings)&&final.A4>=final.A5)throw Error('dIL debe ser inferior a dIH.');
 if(('AD' in settings||'AE' in settings)&&final.AD>final.AE)throw Error('oPL no puede superar oPH.');
 const changes=Object.keys(settings).filter(k=>settings[k]!==r[k]);
 return {settings,changes,al4:settings.B7,run:settings.C2};
}
function settingDependencies(){
 const field=k=>$('config-'+k)?.value;
 const mode=field('A9'),cf=field('C1'),first=$('run-digit-0').value;
 const code=runFields.map((_,i)=>$('run-digit-'+i).value).join('');
 const notes={};
 if(first==='0'||first==='1')notes.B7='Con RUN '+code+' la preparación está desactivada. AL4 no influye en la cocción.';
 else if(mode==='0'||mode==='1')notes.B7='AL4 solo interviene en control por curva (CtrL 2).';
 else if(first==='4')notes.B7='Con este RUN, AL4 solo interviene en el primer tramo.';
 if(mode==='0'||mode==='1')notes.A1='Los ciclos de la curva solo se usan con CtrL 2.';
 if(mode==='0')for(const k of ['AF','B0','B1'])notes[k]='Con CtrL 0 (todo o nada) no se utiliza la regulación PID.';
 if(mode==='1'||mode==='2')notes.AB='Con PID, dFct solo interviene durante el autoajuste.';
 if(/^\d{1,4}$/.test(cf)){
  const zones=runCode(cf)[2];
  if(zones==='0')notes.B6='La decena de CF es 0. AL3 no divide la potencia en zonas.';
  if(zones==='1'){
   notes.AD='Con la decena de CF en 1, oPL limita la potencia máxima por debajo de AL3.';
   notes.AE='Con la decena de CF en 1, oPH limita la potencia máxima por encima de AL3.';
  }
 }
 for(const node of document.querySelectorAll('[data-setting-note]')){
  const text=notes[node.dataset.settingNote]||'';
  if(node.textContent!==text)node.textContent=text;
  node.hidden=!text;
 }
 return notes;
}
function configurationEdited(draft){
 if(!draft)return true;
 const {registers,proposal}=configuration;
 return Object.keys(configuration.limits).some(k=>
  (draft.settings[k]??registers[k])!==(proposal?.settings[k]??registers[k]));
}
function configurationComparison({proposal,registers,confirmed,digits}){
 if(!proposal)return '';
 const {baseline,settings}=proposal;
 const changed=Object.keys(baseline).filter(k=>baseline[k]!==registers[k]);
 const labels=Object.fromEntries(configurationGroups.flatMap(([,items])=>items.map(([k,label])=>[k,label])));
 const value=(k,v)=>digits[k]?runCode(v):v;
 const fields=[...new Set([...Object.keys(settings),...changed])];
 const rows=fields.map(k=>{
  const conflict=changed.includes(k)&&registers[k]!==settings[k];
  return `<div class="setting-row"><span>${labels[k]||'0x'+k}</span><span>${value(k,baseline[k])}</span>
   <span class="${conflict?'conflict':''}">${confirmed?value(k,registers[k]):'—'}</span>
   <span class="proposed">${k in settings?value(k,settings[k]):'—'}</span></div>`;
 }).join('');
 const conflict=changed.some(k=>registers[k]!==settings[k]);
 const message=!confirmed?'Al conectar podrás comparar la propuesta con el CJD.':
  conflict?'El CJD también ha cambiado. Revisa los valores en naranja. Los ajustes sin propuesta se conservarán.':
  'Comprueba los cambios antes de enviarlos. Puedes descartar la propuesta y conservar los valores del CJD.';
 return `<article id="configuration-comparison" class="card"><h2>Ajustes pendientes</h2>
  <div class="setting-row helper"><span>Ajuste</span><span>Anterior</span><span>CJD</span><span>Propuesta</span></div>
  ${rows}<p class="helper${confirmed&&conflict?' conflict':''}">${message}</p>
  <div class="setting-actions"><button class="button secondary" id="configuration-discard">Descartar propuesta</button>
  <button class="button secondary" id="configuration-review">Revisar cambios</button></div></article>`;
}
function showConfigurationWarning(unconfirmed){
 $('configuration-unconfirmed').hidden=!unconfirmed;
 if(!unconfirmed){
  $('configuration-info').setAttribute('aria-expanded','false');
  $('configuration-help').hidden=true;
 }
}
function updateConfigurationControls(){
 if(!configuration||!configurationContext())return;
 const reg=configuration.registers;
 const unavailable=configurationBusy||state.server_unavailable;
 $('configuration-import').disabled=!!unavailable;
 $('configuration-export').disabled=!!unavailable||!configuration.export_id;
 if(!reg)return;
 let draft,error='';
 try{draft=configurationDraft();}catch(e){error=e.message;}
 updateSettingGuides(draft);
 settingDependencies();
 const changed=draft?.changes.length;
 if(changed>1&&draft.changes.some(k=>['C3','C1','A9','A2','AA'].includes(k)))
  error='Envía Sn, CtrL, oPt, CF y Loc de uno en uno, sin otros cambios.';
 if(configuration.mode==='physical'&&![1,712].includes(reg.C3)&&!draft?.changes.includes('C3'))
  error='Teclado bloqueado. Comprueba Loc antes de cambiar otros ajustes.';
 const physical=configuration.mode==='physical';
 const pending=configuration.proposal;
 const edited=configurationEdited(draft);
 if(physical&&!state.online&&configuration.confirmed){
  configuration.confirmed=false;
  $('configuration-status').textContent='Última lectura · '+date(configuration.timestamp);
  if(pending)$('configuration-comparison').outerHTML=configurationComparison(configuration);
 }
 const offline=physical&&!configuration.confirmed;
 const blocked=offline||!state.update_idle||!state.online;
 showConfigurationWarning(offline);
 const needsReview=offline&&state.online&&!state.server_unavailable;
 $('configuration-retry').hidden=!needsReview;
 $('configuration-retry').textContent='Leer y comparar con el CJD';
 $('configuration-retry').disabled=!!unavailable;
 const queue=physical&&(blocked||!!pending&&edited);
 $('configuration-queue').hidden=!queue;
 $('configuration-queue').disabled=!!unavailable||!!error||!changed||!edited;
 $('configuration-apply').hidden=offline;
 $('configuration-apply').disabled=!!unavailable||!!error||blocked||!changed||!!pending&&edited;
 $('configuration-save').disabled=!!unavailable||!draft;
 $('configuration-backup').disabled=!!unavailable||offline;
 if(pending)$('configuration-discard').disabled=!!unavailable;
 $('configuration-warning').textContent=error||(state.server_unavailable?'Sin conexión con el servidor. Espera para guardar.':
  needsReview?'Ha vuelto la comunicación. Guarda tus cambios pendientes y pulsa «Leer y comparar con el CJD».':
  offline?'Los cambios se guardarán en el servidor hasta que puedas revisarlos.':
  blocked?'Para aplicar ajustes, el horno debe estar comunicado, parado y sin programación.':
  pending&&edited?'Actualiza la propuesta antes de enviarla.':
  changed?'Cambios sin aplicar · '+draft.changes.map(k=>configuration.limits[k][0]).join(', '):'');
 $('run-result').textContent=draft?runCode(draft.run):'—';
 $('power-warning').textContent=!draft?'':draft.run%10===1?'Al recibir corriente, el CJD arrancará desde el primer tramo.':
  draft.run%10===2?'Al recuperar la corriente, el CJD podrá reanudar el programa.':'';
}
function setConfigurationDraft(reg){
 $('setting-al4').value=reg.B7;
 for(const k of Object.keys(configuration.limits)){
  const input=$('config-'+k);
  if(input)input.value=reg[k]??configuration.registers[k];
 }
 runFields.forEach(([,choices],i)=>{
  const digit=runCode(reg.C2)[i];
  $('run-digit-'+i).value=choices[digit]?digit:'';
 });
 updateConfigurationControls();
}
function backupDetails(p){

 const rows=configurationGroups.flatMap(([,fields])=>fields)
  .filter(([key])=>Number.isInteger(p.registers[key]))
  .map(([key,code,label])=>`<div><dt><strong>${code}</strong>${label}</dt><dd>${p.registers[key]}</dd></div>`).join('');
 return `<details><summary>Ver valores guardados</summary><dl>${rows}</dl></details>`;
}
const transferOrigins={
 'import-lectura':'Lectura de origen','import-reconstruida':'Referencia reconstruida · sin confirmar',
 'import-sin-confirmar':'Lectura de origen sin confirmar','import-simulador':'Datos de simulador'
};
function transferCard(expanded){
 return `<details class="card" id="configuration-transfer" ${expanded?'open':''}>
 <summary class="settings-entry">Transferir configuración</summary>
 <div class="setting-actions">
 <button class="button secondary" id="configuration-export" ${configuration.export_id?'':'hidden'}>Exportar CSV</button>
 <button class="button secondary" id="configuration-import">Importar CSV</button></div>
 <p class="helper">${configuration.registers?'Se exportan los ajustes leídos o recuperados, sin ediciones pendientes. ':''}Importar guarda un perfil para revisar.</p>
 <div id="configuration-imports"></div></details>`;
}
function configurationProfilesCard(expanded, available){
 const controls=available?`<p class="helper">La copia conserva la última lectura completa. El perfil incluye AL4, run y los demás ajustes modificados. Cargar un perfil o una copia prepara los cambios para revisarlos.</p>
 <button id="configuration-backup" class="button secondary">Crear copia de la lectura</button>
 <label>Nombre del perfil<input id="preset-name" maxlength="60" placeholder="Ej. Esmaltes"></label>
 <button id="configuration-save" class="button secondary">Guardar</button>
 <div id="configuration-presets"></div>`:
 '<p class="helper">Los perfiles y las copias estarán disponibles cuando haya una lectura del horno.</p><div id="configuration-presets" hidden></div>';
 return `<details class="card" id="configuration-profile-group" ${expanded?'open':''}>
 <summary class="settings-entry">Perfiles y copias</summary>
 <div class="configuration-profile-content">${controls}</div></details>`;
}
function transferDetails(p,index){
 const current=configuration.registers;
 const changes=current?Object.keys(p.registers).filter(k=>current[k]!==p.registers[k]):[];
 const select=!!current&&!configuration.proposal&&changes.length>0;
 const code=(k,v)=>configuration.digits[k]?runCode(v):v;
 const rows=configurationGroups.flatMap(([,items])=>items).filter(([k])=>Number.isInteger(p.registers[k]))
  .map(([k,name,label])=>{
   const changed=changes.includes(k);
   const checkbox=select&&changed?`<input type="checkbox" value="${k}" aria-label="Preparar ${name}">`:'';
   return `<label class="transfer-row${changed?' different':''}"><span>${checkbox}</span><span>${name}<small>${label}</small></span>
     <span>${current?code(k,current[k]):'—'}</span><span>${code(k,p.registers[k])}</span></label>`;
  }).join('');
 const info=!current?'Podrás comparar al recibir la primera lectura de este horno.':
  !changes.length?'Los valores coinciden con la referencia de este horno.':
  configuration.proposal?'Revisa antes los ajustes pendientes de este horno.':
  'Selecciona los cambios que quieras preparar. Comprueba el sensor, las salidas y los límites de este horno. Prepara Sn, CtrL, oPt, CF y Loc de uno en uno.';
 return `<article><strong>${escapeHTML(p.name)}</strong>
 <small>${transferOrigins[p.kind]} · ${escapeHTML(date(p.timestamp))}</small>
 <details><summary>${current?'Comparar · '+changes.length+(changes.length===1?' diferencia':' diferencias'):'Ver valores importados'}</summary>
 <p class="helper">${info}</p>
 <div class="transfer-row helper"><span></span><span>Ajuste</span><span>Destino</span><span>Origen</span></div>
 ${rows}
 ${select?`<button class="button secondary" data-prepare-transfer="${index}">Preparar selección</button>`:''}</details>
 <button class="text-button" data-remove-preset="${index}">Eliminar perfil</button></article>`;
}
function renderPresets(){
 const imported=p=>Object.hasOwn(transferOrigins,p.kind);
 $('configuration-imports').innerHTML=configuration.presets.map((p,i)=>imported(p)?transferDetails(p,i):'').join('');
 $('configuration-presets').innerHTML=configuration.presets.map((p,i)=>imported(p)?'':
  `<article><strong>${escapeHTML(p.name)}</strong><small>${p.kind==='profile'?'Perfil':'Copia'} · ${escapeHTML(date(p.timestamp))} · AL4 ${escapeHTML(p.registers.B7)} · run ${escapeHTML(runCode(p.registers.C2))}</small>
  ${backupDetails(p)}<div class="setting-actions"><button class="button secondary" data-preset="${i}">${p.kind==='profile'?'Cargar perfil':'Preparar restauración'}</button>
  <button class="button secondary" data-remove-preset="${i}">Eliminar</button></div></article>`).join('')||'<p class="helper">Todavía no hay perfiles ni copias para esta conexión.</p>';
}
function renderConfiguration(result){
 configuration=result;
 const reg=result.registers;
 const values=$('configuration-values');
 const transfer=transferCard($('configuration-transfer')?.open);
 const profiles=configurationProfilesCard($('configuration-profile-group')?.open,!!reg);
 if(!reg){
  showConfigurationWarning(true);
  $('configuration-status').textContent='Todavía no hay una lectura de este horno. Puedes guardar un perfil importado mientras esperas la conexión.';
  values.innerHTML=transfer+profiles;
  renderPresets();
  updateConfigurationControls();
  return;
 }
 const initial={...reg,...result.proposal?.settings};
 const run=runFields.map(([label,choices],i)=>`<label>${label}<select id="run-digit-${i}">${choices.map((choice,j)=>`<option value="${j}">${j} · ${choice}</option>`).join('')}</select></label>`).join('');
 const rows=configurationGroups.map(([title,fields])=>{
  const items=fields.filter(([k])=>!['B7','C2'].includes(k)&&Number.isInteger(reg[k])).map(([k,code,label])=>
   `<div><dt><span><strong>${code}</strong>${label}</span>${configurationHelp(k,code)}</dt><dd>${settingInput(k,reg[k])}</dd><dd data-setting-note="${k}" hidden></dd></div>${settingGuide(k,reg[k])}`).join('');
  return items?`<details class="card"><summary>${title}</summary><dl>${items}</dl></details>`:'';
 });
 values.innerHTML=configurationComparison(result)+transfer+`<details class="card" id="configuration-editor"><summary>RUN y AL4 · Inicio y preparación</summary>
 <h2>RUN · Referencia ${runCode(reg.C2)} ${configurationHelp('C2','run')}</h2>${settingGuide('C2',reg.C2)}
 ${run}<p>Valor resultante <strong id="run-result"></strong></p><p id="power-warning"></p>
 <h2>AL4 · Preparación ${configurationHelp('B7','AL4')}</h2>${settingGuide('B7',reg.B7)}
 <label>Margen en °C · Referencia ${reg.B7}<input id="setting-al4" type="number" min="0" max="9999" step="1" inputmode="numeric"></label>
 <p data-setting-note="B7" role="status" hidden></p>
 </details>${rows.join('')}<article class="card" id="configuration-actions">
 <p class="helper">Revisa la escala del registro, el sensor y las salidas. Un valor admitido por el CJD puede ser inadecuado para tu horno. Envía Sn, CtrL, oPt, CF y Loc por separado.</p>
 <div class="setting-actions"><button id="configuration-reset" class="button secondary">Deshacer edición</button>
 <button class="button accent" id="configuration-queue" hidden>${result.proposal?'Actualizar propuesta':'Guardar pendiente'}</button>
 <button class="button accent" id="configuration-apply">Revisar y enviar</button></div>
 <p class="helper" id="configuration-warning" role="status"></p></article>`+profiles;
 const origin=result.confirmed?'Lectura':result.reconstructed?'Referencia reconstruida a partir de la copia':'Última lectura guardada';
 $('configuration-status').textContent=`${origin} · ${date(result.timestamp)}`+
  (result.mode==='simulator'?' Ajustes simulados. No afectan al ciclo y se reinician con el servicio.':'');
 renderPresets();
 setConfigurationDraft(initial);
}
let configurationFileRequest=0;
$('configuration-file').onchange=safe(async event=>{
 const file=event.target.files[0],current=configuration,request=configurationFileRequest;
 event.target.value='';
 if(!file||!current||configurationBusy||request!==configurationRequest||!configurationContext())return;
 if(!file.size||file.size>16384)throw Error('Selecciona el CSV de configuración del CJD de hasta 16 KB.');
 configurationBusy=true;
 updateConfigurationControls();
 try{
  const body={operation:'import_configuration',token:current.token,mode_generation:state.mode_generation,csv:await file.text()};
  if(request!==configurationRequest)return;
  const preview=await api('commands',{method:'POST',body});
  if(request!==configurationRequest)return;
  const msg=[`Origen · ${preview.name}`,transferOrigins[preview.kind]+' · '+date(preview.timestamp),
    `Destino · ${state.oven?.name||'Este horno'}`,
    `${Object.keys(preview.registers).length} parámetros · RUN ${runCode(preview.registers.C2)} · AL4 ${preview.registers.B7}`,
    'Solo se guardará el perfil en el panel. El programador y los cambios pendientes se mantienen.'].join('\n');
  if(!await confirmAction('¿Guardar el perfil importado?',msg)||request!==configurationRequest)return;
  const result=await api('commands',{method:'POST',body:{...body,confirmed:true}});
  if(request!==configurationRequest)return;
  current.presets=result.presets;
  renderPresets();
  $('configuration-transfer').scrollIntoView({block:'start'});
  toast(result.added?'Perfil importado. El CJD sigue sin cambios.':'Este perfil ya estaba guardado.');
 }finally{configurationBusy=false;updateConfigurationControls();}
});
$('configuration-values').oninput=updateConfigurationControls;
$('configuration-values').onclick=safe(async event=>{
 const button=event.target.closest('button');
 if(!button||configurationBusy||!configuration)return;
 const help=button.getAttribute('aria-controls');
 if(help){$(help).hidden=!$(help).hidden;button.setAttribute('aria-expanded',String(!$(help).hidden));updateConfigurationControls();return;}
 const current=configuration,request=configurationRequest;
 if(button.id==='configuration-import'){
  configurationFileRequest=request;
  $('configuration-file').click();
  return;
 }
 if(button.id==='configuration-export'){
  if(current.export_id)await download('profiles/cjd-'+current.export_id+'/csv','configuracion-cjd.csv');
  return;
 }
 if(button.dataset.prepareTransfer!==undefined){
  if(!current.registers||current.proposal)return;
  const profile=current.presets[button.dataset.prepareTransfer];
  const keys=[...button.closest('details').querySelectorAll('input:checked')].map(e=>e.value);
  if(!keys.length)throw Error('Marca al menos un ajuste diferente.');
  if(keys.length>1&&keys.some(k=>['C3','C1','A9','A2','AA'].includes(k)))
   throw Error('Prepara Sn, CtrL, oPt, CF y Loc de uno en uno, sin otros cambios.');
  if(hasConfigurationEdits()&&!await confirmAction('¿Sustituir la edición actual?','Se perderán los ajustes sin guardar.'))return;
  if(request!==configurationRequest)return;
  setConfigurationDraft({...current.registers,...Object.fromEntries(keys.map(k=>[k,profile.registers[k]]))});
  $('configuration-actions').scrollIntoView({block:'center'});
  toast('Selección preparada para revisar. El CJD sigue sin cambios.');
  return;
 }
 if(button.id==='configuration-review'){
  $('configuration-actions').scrollIntoView({block:'center'});
  return;
 }
 const key=button.dataset.preset;
 if(key!==undefined||button.id==='configuration-reset'){
  setConfigurationDraft(key===undefined?{...current.registers,...current.proposal?.settings}:current.presets[key].registers);
  $('configuration-editor').open=true;
  $('configuration-editor').scrollIntoView({block:'start'});
  if(key!==undefined)toast('Valores cargados para revisar. El programador sigue sin cambios.');
  return;
 }
 const body={token:current.token,mode_generation:state.mode_generation,proposal_id:current.proposal?.id};
 let question,title;
 if(button.id==='configuration-discard'){
  Object.assign(body,{operation:'discard_configuration',confirmed:true});
  title='¿Descartar los ajustes pendientes?';
  question='Se eliminará la propuesta guardada. Los valores del CJD se mantendrán.';
 }else if(button.id==='configuration-apply'||button.id==='configuration-queue'){
  const draft=configurationDraft(),r=current.registers;
  const queue=button.id==='configuration-queue';
  Object.assign(body,{settings:draft.settings,operation:queue?'queue_configuration':'apply_configuration',confirmed:true});
  title=queue?'¿Guardar ajustes pendientes?':'¿Aplicar estos ajustes?';
  const notes=settingDependencies();
  question=[state.oven?.name||'CJD-9000P',...draft.changes.map(k=>{
    const format=v=>current.digits[k]?runCode(v):v;
    return current.limits[k][0]+' · '+format(r[k])+' → '+format(draft.settings[k]);
   }),
   ...runFields.map(([label,options],i)=>runCode(r.C2)[i]===runCode(draft.run)[i]?'':label+' · '+options[runCode(draft.run)[i]]),
   ...new Set(draft.changes.map(k=>notes[k])),
   current.mode==='physical'?$('power-warning').textContent:'Solo en el simulador.',
   queue?'Solo se guarda la propuesta. Tendrás que confirmar el envío con el CJD conectado.':
    'Se hará una copia previa. Si falla una escritura, algún cambio podría quedar aplicado.'].filter(Boolean).join('\n');
 }else if(button.dataset.removePreset!==undefined){
  const preset=current.presets[button.dataset.removePreset];
  Object.assign(body,{operation:'delete_configuration',id:preset.id});
  question='Eliminar «'+preset.name+'» del panel. El programador seguirá igual.';
 }else if(button.id==='configuration-backup'){
  Object.assign(body,{operation:'save_configuration',kind:'backup'});
 }else if(button.id==='configuration-save'){
  Object.assign(body,{settings:configurationDraft().settings,operation:'save_configuration',kind:'profile',name:$('preset-name').value});
 }else return;
 const applying=body.operation==='apply_configuration';
 configurationBusy=true;
 updateConfigurationControls();
 try{
  if(question&&!await confirmAction(title||'¿Eliminar del panel?',question))return;
  if(applying&&!await authorizeAction(body))return;
  if(request!==configurationRequest||!configurationContext())return;
  const result=await api('commands',{method:'POST',body});
  if(request!==configurationRequest)return;
  if(applying||body.operation==='queue_configuration'||body.operation==='discard_configuration'){
   renderConfiguration(result);
   state.configuration_pending=result.proposal?.id;
   $('settings-sync-notice').hidden=!result.proposal;
   window.scrollTo?.(0,0);
   toast(applying?'Ajustes verificados por lectura.':result.proposal?'Propuesta guardada. El CJD sigue sin cambios.':'Propuesta descartada.');
  }
  else{
   current.presets=result;renderPresets();
   if(body.kind==='profile')$('preset-name').value='';
   toast(body.kind==='profile'?'Perfil guardado.':body.kind==='backup'?'Copia guardada.':'Eliminado del panel.');
  }
 }catch(error){
  if(applying&&error.status!==403&&request===configurationRequest){
   configuration=null;$('configuration-values').innerHTML='';
   $('configuration-retry').hidden=false;
   $('configuration-retry').disabled=false;
   $('configuration-status').textContent=error.message+' Vuelve a abrir esta pantalla y comprueba los ajustes. Si algún cambio quedó aplicado, revisa la copia «Antes del cambio».';
  }else throw error;
 }finally{configurationBusy=false;updateConfigurationControls();}
});
// Wait for normal state polling. Never replay a write or replace an open editor.
let pendingConfigurationRead=null;
function hasConfigurationEdits(){
 if(!configuration?.registers||!configurationContext())return false;
 try{return !!$('preset-name').value||configurationEdited(configurationDraft());}
 catch{return true;}
}
function hasPendingEdits(){return dirty||firingDirty||hasConfigurationEdits()||!!ovenEditorDirty();}
function editorBusy(){return savingProfile||configurationBusy||restoringBackup;}
function allowPanelUpdate(){
 if(!hasPendingEdits()&&!editorBusy())return true;
 toast('Termina de guardar o descarta tus cambios antes de actualizar el panel.',true);
 return false;
}
function showConfiguration(){
 configuration=null;
 $('configuration-values').innerHTML='';
 $('configuration-retry').hidden=true;
 $('configuration-retry').disabled=false;
 $('configuration-retry').textContent='Reintentar lectura';
 showConfigurationWarning(false);
 pendingConfigurationRead={request:++configurationRequest,retried:false};
 return readConfigurationWhenReady();
}
async function readConfigurationWhenReady(){
 if(!configurationVisible()||!pendingConfigurationRead)return;
 const status=$('configuration-status');
 const pending=pendingConfigurationRead;
 const allowCached=state.mode==='physical';
 if(state.server_unavailable||!Number.isInteger(state.mode_generation)||
    (!state.online&&(!allowCached||pending.cacheChecked))){
  if(pending.cacheChecked&&!state.server_unavailable)return;
  status.textContent=state.server_unavailable||!state.version
   ?'Esperando conexión con el servidor…'
   :'Esperando comunicación con el programador. Los ajustes se cargarán al conectar.';
  return;
 }
 pendingConfigurationRead=null;
 status.textContent=state.online?'Leyendo la configuración…':'Buscando la última configuración guardada…';
 try{
  const result=await api('commands',{method:'POST',body:{operation:'read_configuration',mode_generation:state.mode_generation,allow_cached:allowCached,include_presets:true}});
  if(pending.request!==configurationRequest)return;
  if(!result){
   showConfigurationWarning(true);
   status.textContent='Todavía no hay una lectura guardada para este horno. Se leerá al conectar.';
   pendingConfigurationRead={...pending,cacheChecked:true};
   return;
  }
  renderConfiguration(result);
 }catch(error){
  if(pending.request!==configurationRequest)return;
  const temporary=error instanceof TypeError||[502,503,504].includes(error.status)
   ||error.message.startsWith('Sin comunicación con el programador')||error.message.startsWith('El servidor local no responde a tiempo');
  if(temporary&&!pending.retried){
   pendingConfigurationRead={...pending,retried:true};
   status.textContent='Lectura interrumpida. Se reintentará al confirmar la conexión.';
   return;
  }
  status.textContent=error.message;
  $('configuration-retry').hidden=false;
 }
}
$('configuration-retry').onclick=safe(async()=>{
 if(hasConfigurationEdits()&&!await confirmAction('¿Volver a leer el CJD?','Se perderá la edición sin guardar. Las propuestas guardadas se conservarán.'))return;
 await showConfiguration();
});
async function navigate(next){
 if(next==='configuration'&&!window.cjdAndroidSession){openControllerSettings();return;}
 if(next===page||savingProfile)return;
 if(page==='configuration'&&hasConfigurationEdits()&&!await confirmAction('¿Salir de Configuración?','Se perderán los cambios que aún no hayas guardado.'))return;
 if(firingDirty&&!await confirmAction('¿Salir del historial?','Las observaciones sin guardar se perderán.'))return;
 firingDirty=false;
 if(page==='history'){if(photoDialog.open)photoDialog.close();if(chartDialog.open)chartDialog.close();detailRequest++;setFiringLoading(false);for(const url of firingPhotoUrls)URL.revokeObjectURL(url);firingPhotoUrls.clear();$('firing-photo-list').innerHTML='';}
 closeCurvePicker();
 if(next==='configuration')configurationReturn=page;
 if(page==='configuration'){configurationRequest++;pendingConfigurationRead=null;}
 page=next;
 $('configuration-link').classList.toggle('active',page==='configuration');
 for(const name of pages)if(name!=='configuration'||!configurationInSettings)$('page-'+name).hidden=name!==page;
 $('help-pages').hidden=!helpPages.includes(page);
 document.querySelectorAll('.topbar [data-page]').forEach(link=>{
  const active=link.dataset.page===page;
  link.classList.toggle('active',active);
  if(active)link.setAttribute('aria-current','page');
  else link.removeAttribute('aria-current');
 });
 document.querySelectorAll('.help-nav a').forEach(link=>{
  if(link.dataset.page===page)link.setAttribute('aria-current','page');
  else link.removeAttribute('aria-current');
 });
 location.hash=page;
 if(page==='configuration'){
  window.scrollTo?.(0,0);
  await showConfiguration();
  return;
 }
 if(helpPages.includes(page))$('help-pages').scrollIntoView({block:'start'});
 if(page==='curves'){
  if($('editor-view').hidden)await loadProfiles();
  else previewCurve();
 }
 if(page==='history'){await loadHistory();if(details.length)renderFiringPhotos();}
}
async function loadProfiles(){profiles=await api('profiles');profilesLoaded=true;lastMemoryKey='';renderCurveSelect();renderProfileList();}
function renderProfileList(){
 const search=$('profile-search').value.toLocaleLowerCase();
 const filtered=profiles.filter(p=>(p.name+' '+p.notes).toLocaleLowerCase().includes(search));
 $('profile-count').textContent=`${profiles.length} ${profiles.length===1?'curva':'curvas'} en la biblioteca`;
 $('export-library').disabled=!profiles.length;
 $('profile-list').innerHTML=filtered.length?filtered.map(p=>`<article id="profile-${escapeHTML(p.id)}" class="profile-card" tabindex="-1">
  <div>
   <div class="profile-heading">
    <div class="profile-title">
     <div class="profile-name"><h2>${escapeHTML(p.name)}</h2><button type="button" class="favorite-curve"
      data-profile-action="favorite" data-id="${escapeHTML(p.id)}" aria-label="Favorita: ${escapeHTML(p.name)}"
      aria-pressed="${!!p.favorite}" title="Marcar o quitar como favorita">${p.favorite?'★':'☆'}</button></div>
     <span class="profile-match" data-match-profile="${escapeHTML(p.id)}"></span>
    </div>
    <div class="profile-metrics">${metricPills(p.segments)}</div>
   </div>
   ${p.notes?.trim()?`<p class="profile-description">${escapeHTML(p.notes)}</p>`:''}
   <p class="profile-meta">Modificada: ${date(p.updated_at)}</p>
  </div>
  <div id="mini-${p.id}" class="chart chart-mini"></div>
  <div class="profile-actions">
   <button class="button outline" data-profile-action="load" data-id="${p.id}">↑ Cargar</button>
   <button class="button secondary" data-profile-action="edit" data-id="${p.id}">✎ Editar</button>
   <button class="button secondary" data-profile-action="duplicate" data-id="${p.id}">⧉ Duplicar</button>
   <button class="button secondary" data-profile-action="delete" data-id="${p.id}"><svg class="trash-icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M4 7h16M9 7V4h6v3m3 0-1 13H7L6 7m4 4v5m4-5v5"/></svg>Eliminar</button>
  </div>
 </article>`).join(''):'<div class="empty"><h2>'+ (profiles.length?'No hay coincidencias':'Todavía no tienes curvas guardadas')+'</h2><p>Crea una curva o copia una memoria del programador.</p></div>';
 lastProfileKey='';
 renderState();
}
function chartContentWidth(chart){
 if(!chart?.clientWidth)return 0;
 const style=getComputedStyle(chart);
 return Math.round(chart.clientWidth-parseFloat(style.paddingLeft)-parseFloat(style.paddingRight));
}
function drawProfileCharts(){
 const plotWidth=chartContentWidth($('profile-list').querySelector('.chart-mini'));
 if(!plotWidth)return;
 const key=JSON.stringify([plotWidth,lastModeKey,state.active_firing,state.active_firing?state.active_program:confirmedPV()]);
 if(key===lastProfileKey)return;
 lastProfileKey=key;
 for(const p of profiles){
  const chart=$('mini-'+p.id);
  if(chart){
   const start=profilePreviewStart(p.segments);
   drawChart(chart,[{color:colors[0],points:curvePoints(previewSegments(p.segments,start.temperature)),nodes:true}],
    {axis:start.label,plotWidth,plotHeight:compactChartHeight});
  }
 }
}
for(const [id,render] of [['profile-list',drawProfileCharts],['program-chart',renderProgram],
 ['history-detail',()=>{if(details.length)renderHistoryChart();}]]){
 let previousWidth=0;
 new ResizeObserver(([entry])=>{
  const width=entry.contentRect.width;
  if(width===previousWidth)return;
  previousWidth=width;
  if(width)render();
 }).observe($(id));
}
async function editMemory(memory){
 const stored=state.online?null:state.last_memory_reads?.[memory];
 const segments=state.online?state.memories?.[memory]:stored?.segments;
 if(busy||!profilesLoaded||segments?.length!==20)return;
 const pending=state.memory_proposals?.find(p=>p.memory===memory);
 const origin={memory,source:state.memory_source,generation:state.mode_generation,
  offline:!state.online,read_at:stored?.read_at||state.timestamp,
  baseline:pending?.baseline||segments,proposal_id:pending?.id};
 const matching=matches(segments);
 let profile=matching[0];
 if(pending){
  profile=profiles.find(p=>p.id===pending.profile_id);
  if(!profile||!sameProgram(profile.segments,pending.program)){
   await loadProfiles();
   throw Error('La propuesta ha cambiado. Vuelve a abrir la memoria.');
  }
 }else if(matching.length>1){
  $('memory-profile-title').textContent=`Memoria ${memory} · ¿Qué curva quieres editar?`;
  $('memory-profile-options').innerHTML=matching.map((p,i)=>
   `<option value="${i}">${escapeHTML(p.name)}</option>`).join('');
  if(await scheduleDialogChoice($('memory-profile-dialog'))!=='edit')return;
  profile=matching[Number($('memory-profile-options').value)];
 }
 await editProfile(profile||{name:'Copia de memoria '+memory,notes:'',segments},profile?.id,origin);
}
async function editProfile(p,ident=null,origin=null){
 if(savingProfile||dirty&&!await confirmAction('¿Cambiar de curva?','Los cambios sin guardar se perderán.'))return;
 selected=ident;profileCreationId=null;draft=structuredClone(p);dirty=false;
 draft.memoryOrigin=origin;
 $('curves-list-view').hidden=true;$('editor-view').hidden=false;
 $('editor-title').textContent=ident?'Editar curva':'Nueva curva';
 const notice=$('editor-memory');
 notice.hidden=!origin;
 if(origin){
  const detail=origin.proposal_id?'Cambio pendiente':ident?'Curva de la biblioteca':'Nueva copia';
  notice.textContent=`Memoria ${origin.memory} · ${detail}`+(origin.offline
   ?` · Sin lectura confirmada. Última lectura guardada el ${date(origin.read_at)}.`:'');
 }
 $('profile-name').value=p.name;$('profile-notes').value=p.notes||'';$('export-profile').disabled=!ident;
 $('segments').innerHTML=p.segments.slice(0,19).map((s,i)=>`<tr><td>${i+1}</td><td>${i===0?'<strong class="initial-pv" id="initial-pv">PV · —</strong>':`<span data-start="${i}"></span>`}</td><td><input type="number" min="0" max="32767" step="1" required value="${s.minutes}" data-minutes="${i}" aria-label="Duración del tramo ${i+1}"><small class="unprogrammed-segment" data-unprogrammed="${i}" hidden>Sin programar</small></td><td><input type="number" min="0" max="1200" step="1" required value="${p.segments[i+1].temperature}" data-temperature="${i+1}" aria-label="Temperatura final C${i+2}"></td></tr>`).join('');previewCurve();
 if(ident||origin)window.scrollTo?.(0,0);
 else $('profile-name').focus();
}
function formProfile(){
 const fallback=draft?.segments?.[0]?.temperature??0;
 const initial=state.active_firing?fallback:(confirmedPV()??fallback);
 return {name:$('profile-name').value,notes:$('profile-notes').value,segments:Array.from({length:20},(_,i)=>({
  temperature:i?Number(document.querySelector(`[data-temperature="${i}"]`).value):initial,
  minutes:i<19?Number(document.querySelector(`[data-minutes="${i}"]`).value):0
 }))};
}
function previewCurve(){
 const p=formProfile(),start=profilePreviewStart(p.segments);
 $('initial-pv').textContent=start.label;
 const preview=previewSegments(p.segments,start.temperature);
 const points=curvePoints(preview),programmedSteps=Math.max(0,points.length-1);
 const last=$('editor-last-programmed');
 last.hidden=programmedSteps===19;
 last.textContent=programmedSteps
  ?`Último tramo programado: ${programmedSteps}. Las filas posteriores con 0 min quedan fuera de la curva. Para incluir otra fila, dale una duración.`
  :'Introduce una duración mayor que 0 en al menos un tramo.';
 document.querySelectorAll('#segments [data-unprogrammed]').forEach((label,i)=>{label.hidden=i<programmedSteps;});
 for(let i=1;i<19;i++){
  const el=document.querySelector(`[data-start="${i}"]`);
  if(!el)continue;
  const unused=i>=programmedSteps&&p.segments[i].minutes===0&&p.segments[i+1].temperature===0;
  el.textContent=unused?'—':`${fmt(p.segments[i].temperature,0)} °C`;
 }
 drawChart($('profile-chart'),[{color:colors[0],points,nodes:true}],{axis:'Minutos programados'});
}
function showCurvesList(){
 dirty=false;selected=null;draft=null;profileCreationId=null;
 $('editor-view').hidden=true;
 $('curves-list-view').hidden=false;
}
async function leaveEditor(){
 if(savingProfile||dirty&&!await confirmAction('¿Descartar cambios?','La curva guardada no se modificará.'))return;
 showCurvesList();
 await loadProfiles();
}
async function chooseProfileMemorySync(body){
 if(draft?.memoryOrigin&&selected)body.expected_profile_version=draft.updated_at;
 if(!draft||sameProgram(draft.segments,body.segments))return {action:'library'};
 const origin=draft.memoryOrigin;
 if(!origin&&!selected)return {action:'library'};
 const offer=selected?await api('profiles/'+selected+'/memory-targets'):{targets:[]};
 if(origin){
  if(origin.source!==state.memory_source||origin.generation!==state.mode_generation){
   throw Error('Cambió el origen de la memoria. Vuelve al horno de origen y abre de nuevo la memoria.');
  }
  // Limit a direct edit to this slot and any other pending changes for the same profile.
  offer.targets=offer.targets.filter(t=>t.memory!==origin.memory&&state.memory_proposals?.some(
   p=>p.memory===t.memory&&p.profile_id===selected));
  const program=state.online?state.memories?.[origin.memory]:state.last_memory_reads?.[origin.memory]?.segments;
  offer.targets.unshift({memory:origin.memory,read_at:origin.read_at,baseline:origin.baseline,program});
  offer.generation=origin.generation;
  offer.available=!origin.offline&&state.online&&state.memory_updates_available&&!!program;
  offer.fromMemory=true;
 }
 if(!offer.targets.length)return {action:'library'};
 const choice=await chooseMemoryTargets(offer);
 if(choice.action==='sync')Object.assign(body,{memory_updates:choice.slots,mode_generation:offer.generation,
  expected_profile_version:draft.updated_at,memory_origin:origin||undefined});
 return {...choice,offer};
}
async function chooseMemoryTargets(offer){
 const immediate=offer.available&&offer.targets.every(t=>sameProgram(t.program,t.baseline));
 const dialog=$('save-memory-sync'),targets=$('save-memory-sync-targets');
 $('save-memory-sync-title').textContent=offer.name?`Reemplazar «${offer.name}»`:'Guardar curva';
 dialog.querySelector('[value=cancel]').textContent=offer.name?'Omitir esta curva':'Cancelar';
 targets.innerHTML='<legend>Memorias que quieres actualizar</legend>'+offer.targets.map(t=>
  `<label><input type="checkbox" value="${t.memory}" checked> Memoria ${t.memory} · lectura ${escapeHTML(date(t.read_at))}</label>`).join('');
 $('save-memory-sync-message').textContent=immediate
  ?'El programa anterior coincide con estas memorias. ¿Quieres sustituirlo también en las memorias seleccionadas?'
  :offer.fromMemory?'Puedes guardar la curva en la biblioteca y dejar pendiente el cambio de memoria. Tendrás que revisar y confirmar la carga con el horno parado y comunicado.'
  :'El programa anterior coincide con la última lectura o con una propuesta pendiente. Podrás revisar y confirmar los cambios cuando el programador esté disponible.';
 $('save-memory-sync-accept').textContent=immediate?'Guardar y actualizar':'Guardar y dejar pendiente';
 const check=()=>{$('save-memory-sync-accept').disabled=!targets.querySelector('input:checked');};
 targets.onchange=check;
 check();
 const action=await scheduleDialogChoice(dialog);
 const slots=action==='sync'?Array.from(targets.querySelectorAll('input:checked'),input=>Number(input.value)):[];
 return {action,slots,immediate};
}

async function applyMemoryUpdate(proposal,generation){
 await command('apply_memory_proposal',{id:proposal.id,generation,expected:proposal.expected});
}

async function saveNamedProfile(path,method,body){
 while(true){
  try{return await api(path,{method,body});}
  catch(error){
   if(error.status!==409||!error.suggestedName)throw error;
   $('profile-name-message').textContent=`«${body.name.trim()}» ya está en la biblioteca. Puedes usar el nombre propuesto o escribir otro.`;
   const name=$('profile-name-suggestion');
   name.value=error.suggestedName;
   if(await scheduleDialogChoice($('profile-name-dialog'))!=='save')return null;
   body.name=name.value.trim();
  }
 }
}
async function saveProfile(event){
 event.preventDefault();
 if(savingProfile)return;
 const body=formProfile(),button=$('save-profile'),wasDirty=dirty;
 const path=selected?'profiles/'+selected:'profiles';
 const method=selected?'PUT':'POST';
 if(!selected){
  // A retry of this draft must address the same row, also over local HTTP.
  profileCreationId??=Array.from(crypto.getRandomValues(new Uint8Array(16)),byte=>byte.toString(16).padStart(2,'0')).join('');
  body.creation_id=profileCreationId;
 }
 button.disabled=savingProfile=true;
 dirty=false;
 try{
  let saved,sync;
  try{
   sync=await chooseProfileMemorySync(body);
   if(sync.action==='cancel'){
    dirty ||= wasDirty;
    return;
   }
   saved=await saveNamedProfile(path,method,body);
   if(!saved){
    dirty ||= wasDirty;
    return;
   }
  }catch(error){
   dirty ||= wasDirty;
   throw error;
  }
  if(dirty){
   const current=formProfile();
   dirty=current.name!==body.name||current.notes!==body.notes||!sameProgram(current.segments,body.segments);
  }
  const index=profiles.findIndex(profile=>profile.id===saved.id);
  if(index===-1)profiles.push(saved);
  else profiles[index]=saved;
  if(dirty){
   selected=saved.id;
   draft=saved;
   $('editor-memory').hidden=true;
   profileCreationId=null;
   $('editor-title').textContent='Editar curva';
   $('export-profile').disabled=false;
  }else{
   showCurvesList();
   renderProfileList();
   $('new-profile').focus();
  }
  try{
   await loadProfiles();
   if(saved.queued_memory_updates?.length){
    // A fresh reading may have arrived while the confirmation dialog was open.
    if(sync.immediate&&saved.queued_memory_updates.every(p=>
     sameProgram(p.expected,sync.offer.targets.find(t=>t.memory===p.memory)?.program))){
     for(const proposal of saved.queued_memory_updates){
      await applyMemoryUpdate(proposal,sync.offer.generation);
     }
     toast('Curva guardada y memorias verificadas.');
    }else{
     await refresh({events:false});
     toast('Curva guardada. La actualización de memoria queda pendiente.');
    }
    return;
   }
  }catch(error){
   toast('La curva se guardó. '+error.message,true);
   return;
  }
  toast(dirty?'Curva guardada. Quedan cambios por guardar.':'Curva guardada en la biblioteca');
 }finally{
  button.disabled=savingProfile=false;
 }
}
function renderLoadChoices(){
 const choices=$('load-choices');
 choices.innerHTML=memoryOptions([1,2,3,4],'load-memory');
 choices.dataset.reservation=state.scheduled_start?.id||'';
}
function openLoad(p){
 loadProfileID=p.id;
 $('load-summary').innerHTML=`<span>${escapeHTML(p.name)}</span><span>${metrics(p.segments)}</span>`;
 renderLoadChoices();
 $('load-dialog').showModal();
}
function firingElapsed(f){
 return f.first_reading&&f.last_reading?(Date.parse(f.last_reading)-Date.parse(f.first_reading))/1000:null;
}
function compareHistory(a,b,field,direction){
 if(field==='name')return direction*a.name.localeCompare(b.name,'es',{sensitivity:'base'});
 const value=f=>field==='duration'?firingElapsed(f):field==='temperature'?f.pv_max:Date.parse(f.started_at);
 const left=value(a),right=value(b);
 if(!Number.isFinite(left))return Number.isFinite(right)?1:0;
 if(!Number.isFinite(right))return -1;
 return direction*(left-right);
}
function filteredHistory(){const search=$('history-search').value.toLocaleLowerCase(),status=$('history-state').value,from=$('history-from').value,to=$('history-to').value;return firings.filter(f=>{const d=new Date(f.started_at),day=`${d.getFullYear()}-${String(d.getMonth()+1).padStart(2,'0')}-${String(d.getDate()).padStart(2,'0')}`;return(!search||(f.name+' '+f.id+' '+f.curve_name).toLocaleLowerCase().includes(search))&&(!status||f.status===status)&&(!from||day>=from)&&(!to||day<=to);}).sort((a,b)=>{
 const [field,order]=($('history-order').value||'date-desc').split('-');
 return compareHistory(a,b,field,order==='asc'?1:-1);
 });}
function historyRow(f){const elapsed=firingElapsed(f);return`<div class="history-item ${selectedFirings.has(f.id)?'selected':''}" data-select-firing="${f.id}"><input type="checkbox" data-compare="${f.id}" ${selectedFirings.has(f.id)?'checked':''} aria-label="Seleccionar ${escapeHTML(f.name)}"><div class="history-main"><strong>${escapeHTML(f.name)}${f.notes?' <span title="Observaciones guardadas" aria-label="Con observaciones">📝</span>':''}</strong><small>${date(f.started_at)} · ${states[f.status]||escapeHTML(f.status)}${f.status==='imported'?'':f.mode==='physical'?' · Horno físico':' · Simulación'}</small></div><div class="history-item-metric"><small>Máxima PV</small><strong>${fmt(f.pv_max)} °C</strong></div><div class="history-item-metric"><small>Duración entre lecturas</small><strong>${duration(elapsed)}</strong></div><button class="button secondary" data-firing="${f.id}">Ver detalle</button></div>`;}
function renderHistory(){if(!historyLoaded)return;const rows=filteredHistory();$('history-count').textContent=`Mostrando ${rows.length} de ${firings.length} cocciones`;let html='';if($('history-group').checked){const groups=new Map();for(const f of rows){const key=f.curve_key||'unknown';if(!groups.has(key))groups.set(key,[]);groups.get(key).push(f);}html=[...groups].map(([key,items])=>`<section class="history-group"><h3>${key==='unknown'?'Sin snapshot de curva':escapeHTML(items[0].curve_name||'Programa registrado')} · ${items.length}</h3>${items.map(historyRow).join('')}</section>`).join('');}else html=rows.map(historyRow).join('');$('firings').innerHTML=html||'<div class="empty">No hay cocciones para estos filtros.</div>';$('selection-count').textContent=selectedFirings.size+' seleccionadas';const compareLabel=selectedFirings.size>1?'Comparar gráficas':'Ver gráfica';$('compare').textContent=compareLabel;$('compare-top').title=compareLabel;$('compare-top').setAttribute('aria-label',compareLabel);$('compare').disabled=$('compare-top').disabled=!selectedFirings.size;$('delete-selected').disabled=!selectedFirings.size||[...selectedFirings].some(id=>!firings.find(f=>f.id===id)?.ended_at);}
let historyLoaded=false,historyListRequest=0;
function setHistoryLoading(loading){
 $('history-loading').hidden=!loading;
 $('refresh-history').disabled=loading;
 $('firings').setAttribute('aria-busy',String(loading));
}
async function loadHistory({showProgress=true}={}){
 const request=++historyListRequest;
 const error=$('history-load-error');
 if(showProgress||!historyLoaded)setHistoryLoading(true);
 error.hidden=true;
 try{
  const result=await api('firings');
  if(request!==historyListRequest)return;
  firings=result;
  const ids=new Set(firings.map(firing=>firing.id));
  selectedFirings=new Set([...selectedFirings].filter(id=>ids.has(id)));
  const key=JSON.stringify([firings,Array.from(selectedFirings),$('history-group').checked]);
  const needsRender=!historyLoaded||key!==historyListKey&&!pointerDown;
  historyLoaded=true;
  if(needsRender){
   renderHistory();
   historyListKey=key;
  }
 }catch(failure){
  if(request!==historyListRequest)return;
  if(showProgress||!historyLoaded){
   error.textContent=failure.message+' Pulsa Actualizar para reintentar.';
   error.hidden=false;
  }
  throw failure;
 }finally{
  if(request===historyListRequest)setHistoryLoading(false);
 }
}
function eventMarkers(f,color){return f.events.filter(e=>['state','started','offline','online','interrupted'].includes(e.kind)).map(e=>({minute:(new Date(e.timestamp)-new Date(f.started_at))/60000,label:`${f.name}: ${e.message}`,color}));}
function historyPoints(f,value){
 const points=[];
 let previousGroup;
 if(Array.isArray(f.points)){
  for(const [seconds,pv,sv,group] of f.points){
   if(previousGroup!==undefined&&group!==previousGroup)points.push([NaN,NaN]);
   points.push([seconds/60,value({pv,sv})]);
   previousGroup=group;
  }
  return points;
 }
 const origin=Date.parse(f.started_at);
 let previousTimestamp=null;
 for(const r of f.readings||[]){
  const timestamp=Date.parse(r.timestamp);
  if(previousTimestamp!==null){
   const seconds=(timestamp-previousTimestamp)/1000;
   const disconnected=r.plot_group!==undefined?r.plot_group!==previousGroup:seconds>5||seconds<=0;
   if(disconnected)points.push([NaN,NaN]);
  }
  points.push([(timestamp-origin)/60000,value(r)]);
  previousTimestamp=timestamp;
  previousGroup=r.plot_group;
 }
 return points;
}
function historyDeviation({pv,sv}){
 return Number.isFinite(pv)&&Number.isFinite(sv)?pv-sv:NaN;
}
const chartPlots={};
const hiddenSeries=new Set();
function comparisonName(f,i){
 return (i+1)+'. '+f.name+' · '+date(f.started_at);
}
function firingFilename(f){
 const t=new Date(f.started_at);
 if(!Number.isFinite(t.getTime()))return 'coccion-'+f.id+'.csv';
 const pad=n=>String(n).padStart(2,'0');
 return 'coccion-'+[t.getFullYear(),pad(t.getMonth()+1),pad(t.getDate())].join('-')+'_'+
  [t.getHours(),t.getMinutes(),t.getSeconds()].map(pad).join('-')+'-'+f.id.slice(0,10)+'.csv';
}
function renderHistoryChart(){const series=[],deviations=[],markers=[],bands=[];let observedEnd=0,programEnd=0;const key=[];
 for(const [i,f] of details.entries()){
 if(hiddenSeries.has(i))continue;
 const origin=new Date(f.started_at),color=colors[i],minute=stamp=>(new Date(stamp)-origin)/60000;
 const pv=historyPoints(f,r=>r.pv),sv=historyPoints(f,r=>r.sv??NaN),dev=historyPoints(f,historyDeviation);
 for(const [elapsed] of pv)if(Number.isFinite(elapsed))observedEnd=Math.max(observedEnd,elapsed);
 series.push({color,points:pv});if($('show-sv').checked)series.push({color,dashed:true,points:sv});
 if($('show-program').checked&&f.snapshot.length){
  const points=curvePoints(f.snapshot);
  programEnd=Math.max(programEnd,points.at(-1)?.[0]??0);
  series.push({color,dotted:true,points});
 }
 deviations.push({color,points:dev});
 if($('show-events').checked){markers.push(...eventMarkers(f,color));for(const p of f.timeline?.pauses||[])bands.push({start:minute(p.start),end:minute(p.end),kind:'pause',label:`${f.name}: PAUSA observada${p.open?' sin reanudación observada':''}`});}
 for(const gap of f.timeline?.gaps||[]){if(gap.seconds>5)bands.push({start:minute(gap.start),end:minute(gap.end),kind:'gap',label:`${f.name}: hueco de ${duration(gap.seconds)}`});}
 const marks=f.timeline?.segments||(f.readings||[]).filter((r,n,rs)=>[1,2].includes(r.state)&&r.step<=19&&(!n||r.step!==rs[n-1].step||r.memory!==rs[n-1].memory));
 for(const r of marks){
  const label=`${f.name} · memoria ${r.memory} · inicio observado del tramo ${r.step}`;
  if($('show-segments').checked)markers.push({minute:minute(r.timestamp),tag:`T${r.step}${details.length>1?' · '+(i+1):''}`,label,color});
  key.push({step:r.step,index:i,time:elapsedLabel(Math.max(0,(Date.parse(r.timestamp)-origin)/1000))});
 }
 }
 const inProgress=details.some(f=>!f.ended_at);
 const observedScale=timeScale(observedEnd,{roundUp:inProgress,exactEnd:!inProgress});
 const historyScale=programEnd>observedScale.max?timeScale(programEnd,{exactEnd:!inProgress}):observedScale;
 chartPlots['history-chart']={series,options:{markers,bands,scale:historyScale,axis:'Tiempo desde el inicio'}};
 chartPlots['deviation-chart']={series:deviations,options:{bands,scale:observedScale,
  deviation:true,axis:'Tiempo registrado desde el inicio'}};
 const comparing=details.length>1;
 for(const id of ['history-chart','deviation-chart']){
  const chart=$(id),plot=chartPlots[id];
  if($(id==='history-chart'?'temperature-section':'deviation-section').open===false)continue;
  drawChart(chart,plot.series,{...plot.options,plotWidth:chartContentWidth(chart),plotHeight:220});
 }
 const legend=details.map((f,i)=>hiddenSeries.has(i)?'':`<span class="series-${i}">${escapeHTML(details.length>1?comparisonName(f,i):'1. '+f.name)}${!f.snapshot.length?' · sin programa guardado':''}</span>`).join('');$('history-legend').innerHTML=legend;$('deviation-legend').innerHTML=legend;
 if(enlargedChart&&enlargedChart!=='program-chart')renderEnlargedChart();
 if(comparing)key.sort((a,b)=>a.step-b.step||a.index-b.index);
 const starts=key.map(({step,index,time},n)=>{
  const heading=comparing&&key[n-1]?.step!==step?`<strong>Tramo ${escapeHTML(String(step))}</strong>`:'';
  const text=comparing?`<b>${time}</b> · ${escapeHTML(comparisonName(details[index],index))}`:`T${escapeHTML(String(step))} · ${time}`;
  return heading+`<span class="series-${index}">${text}</span>`;
 });
 $('history-marker-key').hidden=!key.length;
 $('history-marker-key').innerHTML=key.length?'<summary>Inicios observados de tramo ('+key.length+')</summary><p class="helper">Cada marca indica cuándo se vio comenzar un tramo, contando desde el inicio de la cocción. Las duraciones de cada tramo están en la tabla.</p><div class="segment-key">'+starts.join('')+'</div>':'';
}
let enlargedChart=null,chartWasFullscreen=false;
let zoom=1,chartLeft=0,chartTop=0,chartSize=[],chartGesture=null;
const chartPointers=new Map();
const viewingChart=$('firing-chart-viewport'),chartDialog=$('firing-chart-dialog');
const fullscreenChart=$('firing-chart-fullscreen');

function setChartView(scale,left,top){
 const [width,height]=chartSize;
 if(!width||!height)return;
 zoom=Math.max(1,Math.min(8,scale));
 const visibleWidth=width/zoom,visibleHeight=height/zoom;
 chartLeft=Math.max(0,Math.min(width-visibleWidth,left));
 chartTop=Math.max(0,Math.min(height-visibleHeight,top));
 viewingChart.querySelector('svg')?.setAttribute('viewBox',
  `${chartLeft} ${chartTop} ${visibleWidth} ${visibleHeight}`);
 if(historyCursor)renderHistoryCursor(historyCursor.seconds);
}
function renderEnlargedProgramStatus(){
 if(enlargedChart!=='program-chart'||!chartDialog.open)return;
 $('firing-chart-step').textContent=$('step').textContent;
 $('firing-chart-state').className=state.server_unavailable?'state-metric':$('programmer-state').className;
 $('firing-chart-state-label').textContent=state.server_unavailable?'SIN CONEXIÓN':$('state-text').textContent;
 const {online,state:runState,memory,step,minutes}=state;
 const active=online&&[1,2].includes(runState)&&Number.isInteger(step)&&step>=1&&step<=19;
 const elapsed=active?state.segment_run_seconds?.[memory]?.[step]:null;
 $('firing-chart-time').textContent=Number.isFinite(elapsed)?elapsedLabel(elapsed):'—';
 $('firing-chart-cjd').textContent=active&&Number.isInteger(minutes)&&minutes>=0?fmt(minutes)+' min':'—';
 const progress=$('firing-chart-progress');
 progress.hidden=$('segment-progress-display').hidden;
 progress.value=$('segment-progress').value;
}
let historyCursor=null;
function nearestHistoryReading(readings,seconds){
 let low=0,high=readings.length-1;
 while(low<high){
  const middle=Math.floor((low+high)/2);
  if(readings[middle][0]<seconds)low=middle+1;
  else high=middle;
 }
 if(low>0&&seconds-readings[low-1][0]<=readings[low][0]-seconds)return readings[low-1];
 return readings[low];
}
function historyCursorData(f,deviation){
 const origin=Date.parse(f.started_at);
 const readings=(f.points??(f.readings||[]).map(r=>[(Date.parse(r.timestamp)-origin)/1000,r.pv,r.sv,r.plot_group,r.minutes]))
  .filter(([seconds,pv,sv])=>Number.isFinite(seconds)&&seconds>=0&&Number.isFinite(pv)
   &&(!deviation||Number.isFinite(historyDeviation({pv,sv}))))
  .sort((a,b)=>a[0]-b[0]);
 const starts=(f.timeline?.segments||[]).map(r=>[(Date.parse(r.timestamp)-origin)/1000,r.step])
  .filter(([seconds])=>Number.isFinite(seconds)).sort((a,b)=>a[0]-b[0]);
 return {readings,starts,total:curvePoints(f.snapshot).length-1};
}
function historyCursorSegment(cursor,seconds){
 const start=cursor.starts.findLast(([at])=>at<=seconds);
 return start?{step:cursor.total>0?`${start[1]} / ${cursor.total}`:String(start[1]),elapsed:elapsedLabel(seconds-start[0])}
  :{step:'—',elapsed:'—'};
}
function renderHistoryCursor(seconds){
 const cursor=historyCursor,overlay=viewingChart.querySelector('.history-cursor');
 if(!cursor||!overlay)return;
 const [time,pv,sv,,minutes]=nearestHistoryReading(cursor.readings,seconds);
 const {x,y,width,height,bottom}=cursor.geometry;
 const value=cursor.deviation?historyDeviation({pv,sv}):pv;
 const px=x(time/60),py=y(value),segment=historyCursorSegment(cursor,time);
 const labels=cursor.deviation?['PV − SV',`${value>0?'+':''}${fmt(value)} °C`]
  :[`PV · ${fmt(pv)} °C`,Number.isFinite(sv)?`SV · ${fmt(sv)} °C`:'SV · —'];
 cursor.seconds=time;
 const visibleX=(px-chartLeft)*zoom,visibleY=(py-chartTop)*zoom;
 const visible=visibleX>=0&&visibleX<=width&&visibleY>=0&&visibleY<=height;
 overlay.innerHTML=`<line x1="${px}" y1="${py}" x2="${px}" y2="${bottom}" stroke="#ff9d20" stroke-dasharray="4 4" vector-effect="non-scaling-stroke" opacity=".75"/>`
  + (visible?`<g transform="translate(${chartLeft} ${chartTop}) scale(${1/zoom})">`
  +chartPointLabel(visibleX,visibleY,width,height,labels)
  +`<circle cx="${visibleX}" cy="${visibleY}" r="6" fill="#ff9d20" stroke="#151718" stroke-width="2"/><circle data-history-handle cx="${visibleX}" cy="${visibleY}" r="20" fill="transparent"/></g>`:'');
 $('firing-chart-history-step').textContent=segment.step;
 $('firing-chart-history-time').textContent=elapsedLabel(time);
 $('firing-chart-history-segment-time').textContent=segment.elapsed;
 $('firing-chart-history-cjd').textContent=Number.isFinite(minutes)?fmt(minutes)+' min':'—';
}
function moveHistoryCursor(event){
 const svg=viewingChart.querySelector('svg'),matrix=svg?.getScreenCTM();
 if(!historyCursor||!matrix)return;
 const position=svg.createSVGPoint();
 position.x=event.clientX;position.y=event.clientY;
 const px=position.matrixTransform(matrix.inverse()).x;
 const {left,right,maxX}=historyCursor.geometry;
 renderHistoryCursor((px-left)/(right-left)*maxX*60);
}
function renderEnlargedChart(){
 if(!enlargedChart||!chartDialog.open)return;
 const plot=chartPlots[enlargedChart],width=viewingChart.clientWidth,height=viewingChart.clientHeight;
 if(!plot||!width||!height)return;
 if(chartSize[0]!==width||chartSize[1]!==height){
  chartPointers.clear();chartGesture=null;
  chartSize=[width,height];zoom=1;chartLeft=chartTop=0;
 }
 const live=enlargedChart==='program-chart';
 if(!live){
  const legend=$(plot.options.deviation?'deviation-legend':'history-legend').innerHTML;
  if($('firing-chart-legend').innerHTML!==legend)$('firing-chart-legend').innerHTML=legend;
 }
 const deviation=!!plot.options.deviation;
 const firing=!live&&details.length===1?details[0]:null;
 const data=firing?historyCursorData(firing,deviation):null;
 const cursor=!!data?.readings.length;
 const geometry=drawChart(viewingChart,plot.series,{...plot.options,plotWidth:width,plotHeight:Math.max(height,100),cursor});
 const seconds=historyCursor?.id===firing?.id?historyCursor?.seconds:undefined;
 historyCursor=cursor&&geometry?{...data,geometry,deviation,id:firing.id,seconds:seconds??data.readings[0][0]}:null;
 $('firing-chart-history').hidden=!historyCursor;
 setChartView(zoom,chartLeft,chartTop);
}
function setComparisonOptions(open){
 $('comparison-options').hidden=!open;
 $('chart-options-toggle').setAttribute('aria-expanded',String(open));
 if(!open)return;
 $('comparison-layers').hidden=enlargedChart==='deviation-chart';
 for(const input of document.querySelectorAll('#comparison-layers input'))input.checked=$(input.dataset.layer).checked;
 $('comparison-series').innerHTML=details.map((f,i)=>
  `<label class="check-label series-${i}"><input type="checkbox" data-series="${i}" ${hiddenSeries.has(i)?'':'checked'}>${escapeHTML(comparisonName(f,i))}</label>`).join('');
 lockLastSeries();
}
function lockLastSeries(){
 for(const input of document.querySelectorAll('#comparison-series input')){
  input.disabled=input.checked&&hiddenSeries.size===details.length-1;
 }
}
$('chart-options-toggle').onclick=()=>setComparisonOptions($('comparison-options').hidden);
$('comparison-options').onchange=event=>{
 const {layer,series}=event.target.dataset;
 if(layer)$(layer).checked=event.target.checked;
 else if(series!==undefined){
  if(event.target.checked)hiddenSeries.delete(Number(series));
  else hiddenSeries.add(Number(series));
  lockLastSeries();
 }
 renderHistoryChart();
};
function openEnlargedChart(id){
 const chart=$(id),live=id==='program-chart';
 if(chartDialog.open||!chartPlots[id]||!chart.querySelector('svg')
  ||(live&&chart.getAttribute('aria-disabled')!=='false'))return;
 enlargedChart=id;
 $('firing-chart-title').textContent=live?'Programa del horno':id==='history-chart'?'Temperatura de la cocción':'Desviación PV − SV';
 $('firing-chart-live').hidden=!live;
 $('firing-chart-legend').hidden=live;
 $('chart-options-toggle').hidden=live||details.length<2;
 setComparisonOptions(false);
 chartDialog.showModal();
 renderEnlargedProgramStatus();
 renderEnlargedChart();
 if(document.fullscreenEnabled&&(live||window.matchMedia?.('(pointer:coarse)').matches)){
  fullscreenChart.requestFullscreen?.()?.catch(()=>{});
 }
}
function chartPoint(){
 const points=Array.from(chartPointers.values());
 if(!points.length)return null;
 const [first,second=first]=points,box=viewingChart.getBoundingClientRect();
 return {x:(first.x+second.x)/2-box.left,y:(first.y+second.y)/2-box.top,
  distance:Math.hypot(first.x-second.x,first.y-second.y)};
}
function resetChartGesture(){
 const point=chartPoint();
 chartGesture=point?{...point,zoom,left:chartLeft,top:chartTop}:null;
}
viewingChart.onpointerdown=event=>{
 if(event.pointerType==='mouse'&&event.button!==0)return;
 chartPointers.set(event.pointerId,{x:event.clientX,y:event.clientY});
 viewingChart.setPointerCapture(event.pointerId);
 resetChartGesture();
 if(historyCursor&&chartPointers.size===1&&(zoom===1||event.target.hasAttribute?.('data-history-handle'))){
  chartGesture.scrub=true;
  moveHistoryCursor(event);
 }
};
viewingChart.onpointermove=event=>{
 if(!chartGesture||!chartPointers.has(event.pointerId))return;
 chartPointers.set(event.pointerId,{x:event.clientX,y:event.clientY});
 if(chartGesture.scrub){moveHistoryCursor(event);return;}
 const point=chartPoint(),start=chartGesture;
 const scale=Math.max(1,Math.min(8,start.zoom*(start.distance?point.distance/start.distance:1)));
 setChartView(scale,start.left+start.x/start.zoom-point.x/scale,start.top+start.y/start.zoom-point.y/scale);
};
viewingChart.onpointerup=viewingChart.onpointercancel=viewingChart.onlostpointercapture=event=>{
 if(chartPointers.delete(event.pointerId))resetChartGesture();
};
$('reset-firing-chart').onclick=()=>{setChartView(1,0,0);resetChartGesture();};
$('close-firing-chart').onclick=()=>chartDialog.close();
chartDialog.addEventListener('close',()=>{
 if(document.fullscreenElement===fullscreenChart)document.exitFullscreen().catch(()=>{});
 chartWasFullscreen=false;enlargedChart=null;historyCursor=null;
 $('firing-chart-history').hidden=true;
 chartPointers.clear();chartGesture=null;chartSize=[];
 viewingChart.innerHTML='';
});
window.addEventListener('fullscreenchange',()=>{
 if(document.fullscreenElement===fullscreenChart)chartWasFullscreen=true;
 else if(chartWasFullscreen&&chartDialog.open)chartDialog.close();
});
new ResizeObserver(renderEnlargedChart).observe(viewingChart);
for(const id of ['history-chart','deviation-chart','program-chart']){
 $(id).onclick=()=>openEnlargedChart(id);
 $(id).onkeydown=event=>{
  if(event.key==='Enter'||event.key===' '){event.preventDefault();openEnlargedChart(id);}
 };
}
function seriesHeading(f,i){return `<span class="series-heading series-${i}">${escapeHTML(comparisonName(f,i))}</span>`;}
function observedCell(f,number){const groups=f.statistics.segments.filter(s=>s.step===number);return groups.length?groups.map(s=>`<div class="segment-observation"><strong>${Number.isFinite(s.observed_seconds)?escapeHTML(segmentDuration(s.observed_seconds)):'—'}</strong><small>Memoria ${s.memory||'desconocida'} · |PV − SV| ${fmt(s.mean_abs_deviation)} °C</small><small>${s.samples} muestras · PV ${fmt(s.pv_min)}–${fmt(s.pv_max)} °C</small><small>Media firmada PV − SV: ${fmt(s.mean_deviation)} °C</small></div>`).join(''):'—';}
function renderStatistics(){
 const metricRows=[['Máxima PV','pv_max',v=>fmt(v)+' °C'],['Duración entre lecturas','duration_seconds',duration],['Desviación media |PV − SV|','mean_abs_deviation',v=>fmt(v)+' °C'],['Continuidad temporal (intervalos ≤ 5 s)','continuity_percent',v=>fmt(v)+' %']];
 if(details.length===1){const f=details[0],s=f.statistics;$('history-statistics').innerHTML='<div class="statistics">'+metricRows.map(([label,key,format])=>`<div class="stat"><small>${label}</small><strong>${format(s[key])}</strong></div>`).join('')+'</div>'+`<p class="helper">${s.gaps} huecos mayores de 5 s · ${s.duplicate_or_reversed} intervalos con fechas repetidas o inversas.</p>`;
 $('history-statistics-help').textContent='Los indicadores usan todas las lecturas.';
 const numbers=[...new Set([...curvePoints(f.snapshot).slice(1).map((_,i)=>i+1),...s.segments.map(x=>x.step)])].sort((a,b)=>a-b);
 $('history-segments').innerHTML='<table><thead><tr><th>Tramo</th><th>Desde → Hasta</th><th>Programado</th><th>Tiempo observado, muestras y análisis</th></tr></thead><tbody>'+numbers.map(n=>{const start=f.snapshot[n-1],end=f.snapshot[n];return `<tr><td>${n}</td><td>${start&&end?`${fmt(start.temperature)} → ${fmt(end.temperature)} °C`:'—'}</td><td>${start&&end?fmt(start.minutes)+' min':'—'}</td><td>${observedCell(f,n)}</td></tr>`;}).join('')+'</tbody></table>';
 }else{
 const comparable=details[0].curve_key&&details.every(f=>f.curve_key===details[0].curve_key);
 $('history-statistics-help').textContent=comparable?'Para comparar los programas se excluye la temperatura inicial C01. Los demás puntos coinciden.':'Los programas son diferentes o están incompletos. Compara los resultados teniendo en cuenta esas diferencias.';
 $('history-statistics').innerHTML=metricRows.map(([label,key,format])=>{const max=Math.max(0,...details.map(f=>f.statistics[key]).filter(Number.isFinite));return `<section class="comparison-metric"><h4>${label}</h4>${details.map((f,i)=>{const v=f.statistics[key],width=Number.isFinite(v)&&max>0?Math.max(0,Math.min(100,key==='continuity_percent'?v:v/max*100)):0;return `<div class="comparison-bar-row">${seriesHeading(f,i)}<svg class="metric-track" viewBox="0 0 100 7" preserveAspectRatio="none" role="img" aria-label="${escapeHTML(label)}: ${format(v)}"><rect class="fill-${i}" width="${width}" height="7" rx="3"/></svg><strong>${format(v)}${i?`<small class="metric-delta">${metricDelta(v,details[0].statistics[key],key)}</small>`:''}</strong></div>`;}).join('')}</section>`;}).join('');
 $('comparison-notes').innerHTML=details.map((f,i)=>`<div class="note-preview">${seriesHeading(f,i)}<p>${escapeHTML(f.notes||'Sin observaciones personales.')}</p></div>`).join('');
 const numbers=[...new Set(details.flatMap(f=>f.statistics.segments.map(s=>s.step)))].sort((a,b)=>a-b);
 $('history-segments').innerHTML='<table class="comparison-table"><thead><tr><th>Tramo</th>'+details.map((f,i)=>`<th>${seriesHeading(f,i)}</th>`).join('')+'</tr></thead><tbody>'+numbers.map(n=>`<tr><td>${n}</td>${details.map(f=>`<td>${observedCell(f,n)}</td>`).join('')}</tr>`).join('')+'</tbody></table>';
 }
}
function metricDelta(value,baseline,key){if(!Number.isFinite(value)||!Number.isFinite(baseline))return 'Δ —';const delta=value-baseline,sign=delta>=0?'+':'−';return `Δ ${sign}${key==='duration_seconds'?duration(Math.abs(delta)):fmt(Math.abs(delta))+(key==='continuity_percent'?' puntos porcentuales':' °C')}`;}
const firingPhotoUrls=new Set();
let photoUploadId=null,photoWriting=false;
function renderFiringPhotos(){
 for(const url of firingPhotoUrls)URL.revokeObjectURL(url);
 firingPhotoUrls.clear();
 const entries=details.filter(f=>f.has_photo||detailID===f.id&&f.ended_at);
 $('photos-section').hidden=!detailID&&!entries.length;
 $('firing-photos').hidden=!entries.length;
 $('firing-photo-list').innerHTML=entries.map(f=>`<article class="note-preview" data-photo-card="${escapeHTML(f.id)}">
  <strong>${escapeHTML(details.length>1?comparisonName(f,details.indexOf(f)):"Foto de la cocción")}</strong>
  <div class="tool-buttons">
   ${f.has_photo?'<button type="button" class="button secondary" data-photo-action="view" aria-haspopup="dialog">Ver foto</button>':''}
   ${detailID===f.id&&f.ended_at?`<button type="button" class="button secondary" data-photo-action="upload">${f.has_photo?'Sustituir foto':'Añadir foto'}</button>
   ${f.has_photo?'<button type="button" class="button secondary" data-photo-action="delete">Quitar foto</button>':''}`:''}
  </div>
  <div class="history-loading" role="status" hidden><progress aria-label="Procesando foto"></progress><span></span></div>
 </article>`).join('');
}
async function resizeFiringPhoto(file){
 if(file.size>25*1024*1024)throw Error('Elige una imagen de hasta 25 MB.');
 const image=await createImageBitmap(file).catch(()=>{throw Error('No se pudo abrir la imagen. Prueba con JPEG o PNG.');});
 const canvas=document.createElement('canvas'),scale=Math.min(1,1600/Math.max(image.width,image.height));
 canvas.width=Math.max(1,Math.round(image.width*scale));
 canvas.height=Math.max(1,Math.round(image.height*scale));
 const context=canvas.getContext('2d',{alpha:false});
 context.drawImage(image,0,0,canvas.width,canvas.height);
 image.close();
 for(const quality of [0.85,0.68,0.50,0.35]){
  const jpeg=await new Promise(resolve=>canvas.toBlob(resolve,'image/jpeg',quality));
  if(jpeg&&jpeg.size<=500000)return jpeg;
 }
 throw Error('No se pudo comprimir la foto a 500 KB. Prueba con una imagen más pequeña.');
}
const photoDialog=$('photo-dialog'),photoScreen=$('photo-screen'),photoViewport=$('photo-viewport'),photoImage=$('photo-image');
const photoPointers=new Map();
let photoScale=1,photoX=0,photoY=0,photoFullscreen=false;
function positionPhoto(scale,x,y){
 const w=photoViewport.clientWidth,h=photoViewport.clientHeight;
 const fit=Math.min(w/photoImage.naturalWidth,h/photoImage.naturalHeight);
 const limit=(v,size,space)=>Math.sign(v)*Math.min(Math.abs(v),Math.max(0,(size*fit*scale-space)/2));
 photoX=limit(x,photoImage.naturalWidth,w);
 photoY=limit(y,photoImage.naturalHeight,h);
 photoScale=scale;
 photoImage.style.transform=`translate(${photoX}px,${photoY}px) scale(${scale})`;
 $('photo-minus').disabled=scale<=1;
 $('photo-plus').disabled=scale>=8;
}
function zoomPhoto(factor,x=0,y=0,dx=0,dy=0){
 const scale=Math.min(8,Math.max(1,photoScale*factor));
 positionPhoto(scale,x+dx+(photoX-x)*scale/photoScale,y+dy+(photoY-y)*scale/photoScale);
}
function fitPhoto(){photoPointers.clear();positionPhoto(1,0,0);}
$('photo-fit').onclick=fitPhoto;
$('photo-minus').onclick=()=>zoomPhoto(1/1.5);
$('photo-plus').onclick=()=>zoomPhoto(1.5);
$('photo-close').onclick=()=>photoDialog.close();
photoViewport.onwheel=e=>{
 e.preventDefault();
 const b=photoViewport.getBoundingClientRect();
 zoomPhoto(e.deltaY<0?1.2:1/1.2,e.clientX-b.left-b.width/2,e.clientY-b.top-b.height/2);
};
photoViewport.onpointerdown=e=>{
 if(e.button!==0||photoPointers.size>=2)return;
 photoViewport.setPointerCapture(e.pointerId);
 photoPointers.set(e.pointerId,e);
};
photoViewport.onpointermove=e=>{
 const prev=photoPointers.get(e.pointerId);
 if(!prev)return;
 photoPointers.set(e.pointerId,e);
 const dx=e.clientX-prev.clientX,dy=e.clientY-prev.clientY;
 if(photoPointers.size===1){zoomPhoto(1,0,0,dx,dy);return;}
 const other=[...photoPointers.values()].find(p=>p.pointerId!==e.pointerId);
 const distance=p=>Math.max(1,Math.hypot(p.clientX-other.clientX,p.clientY-other.clientY));
 const b=photoViewport.getBoundingClientRect();
 zoomPhoto(distance(e)/distance(prev),(prev.clientX+other.clientX-b.width)/2-b.left,
  (prev.clientY+other.clientY-b.height)/2-b.top,dx/2,dy/2);
};
photoViewport.onpointerup=photoViewport.onpointercancel=photoViewport.onlostpointercapture=e=>photoPointers.delete(e.pointerId);
new ResizeObserver(()=>{if(photoDialog.open)fitPhoto();}).observe(photoViewport);
photoDialog.onclose=()=>{
 if(document.fullscreenElement===photoScreen)document.exitFullscreen().catch(()=>{});
 photoFullscreen=false;
 photoPointers.clear();
 photoImage.removeAttribute('src');
};
document.addEventListener('fullscreenchange',()=>{
 if(document.fullscreenElement===photoScreen)photoFullscreen=true;
 else if(photoFullscreen&&photoDialog.open)photoDialog.close();
});
async function openPhoto(card,id){
 if(!card.dataset.url){
  const blob=await api('firings/'+id+'/photo',{download:true});
  if(!card.isConnected)return;
  card.dataset.url=URL.createObjectURL(blob);
  firingPhotoUrls.add(card.dataset.url);
 }
 photoImage.src=card.dataset.url;
 photoImage.alt='Foto de '+(detailID?details[0].name:card.querySelector('strong').textContent);
 await photoImage.decode();
 if(!card.isConnected)return;
 photoDialog.showModal();
 fitPhoto();
 if(document.fullscreenEnabled&&matchMedia('(pointer:coarse)').matches)photoScreen.requestFullscreen?.()?.catch(()=>{});
}
function photoStatus(id,message){
 for(const card of $('firing-photo-list').children){
  const status=card.querySelector('[role=status]');
  status.hidden=!message||card.dataset.photoCard!==id;
  status.querySelector('span').textContent=status.hidden?'':message;
  for(const button of card.querySelectorAll('button'))button.disabled=!!message;
 }
}
async function updateFiringPhoto(id,method,file){
 if(photoWriting)return;
 photoWriting=true;
 try{
  if(method==='GET'){
   const card=Array.from($('firing-photo-list').children).find(c=>c.dataset.photoCard===id);
   if(!card.dataset.url)photoStatus(id,'Cargando foto…');
   await openPhoto(card,id);
   return;
  }
  let body;
  if(file){
   photoStatus(id,'Preparando foto…');
   body=await resizeFiringPhoto(file);
  }
  photoStatus(id,file?'Subiendo foto…':'Quitando foto…');
  const result=await api('firings/'+id+'/photo',{method,body,headers:body?{'Content-Type':'image/jpeg'}:{}});
  const firing=details.find(f=>f.id===id);
  if(firing){firing.has_photo=result.has_photo;renderFiringPhotos();}
  toast(file?'Foto guardada':'Foto eliminada');
 }finally{photoWriting=false;photoStatus(null,'');}
}
$('firing-photo-list').onclick=safe(async event=>{
 const button=event.target.closest('[data-photo-action]');
 if(!button)return;
 const card=button.closest('[data-photo-card]'),id=card.dataset.photoCard;
 if(button.dataset.photoAction==='upload'){
  photoUploadId=id;
  $('firing-photo-file').click();
 }else if(button.dataset.photoAction==='delete'){
  if(await confirmAction('Quitar foto','Se eliminará la foto de esta cocción.'))await updateFiringPhoto(id,'DELETE');
 }else await updateFiringPhoto(id,'GET');
});
$('firing-photo-file').onchange=safe(async event=>{
 const id=photoUploadId,file=event.target.files[0];
 event.target.value='';
 photoUploadId=null;
 if(id&&file)await updateFiringPhoto(id,'PUT',file);
});
function canRepeatFiring(firing){
 return !!firing?.ended_at&&firing.snapshot?.length===20&&firing.snapshot.slice(0,19).some(segment=>segment.minutes>0);
}
function canStartFiring(){
 return !busy&&!state.server_unavailable&&state.online&&state.state===0&&!state.scheduled_start&&!state.completed_firing;
}
function renderRecordedConfiguration(){
 const target=$('recorded-settings');
 const captures=details.map(f=>f.configuration);
 if(!captures.some(Boolean)){
  target.textContent='No hay una lectura de configuración guardada para la selección.';
  return;
 }
 const keys=['C2','B7','AF','B0','B1'];
 const fields=configurationGroups.flatMap(([,items])=>items);
 const sorted=keys.map(k=>fields.find(([key])=>key===k)).concat(fields.filter(([k])=>!keys.includes(k)));
 const rows=sorted.filter(([k])=>captures.some(c=>Number.isInteger(c?.registers[k]))).map(([k,code,label])=>{
  const cells=captures.map(c=>{
   const value=c?.registers[k];
   return '<td>'+(!Number.isInteger(value)?'—':['C2','C1'].includes(k)?runCode(value):value)+'</td>';
  });
  return `<tr><th scope="row">${code}<small>${label}</small></th>${cells.join('')}</tr>`;
 });
 const headings=captures.map((c,i)=>`<th scope="col">${details.length>1?seriesHeading(details[i],i):'Lectura'}<small>${c?escapeHTML(date(c.timestamp)):'Sin captura'}</small></th>`);
 target.innerHTML='<p class="helper">Valores de registro leídos al detectar la cocción. Los cambios posteriores no modifican esta captura.</p>'+
  '<div class="table-scroll"><table><thead><tr><th>Parámetro</th>'+headings.join('')+'</tr></thead><tbody>'+rows.join('')+'</tbody></table></div>';
}
$('recorded-section').ontoggle=()=>{
 if($('recorded-section').open&&details.length)renderRecordedConfiguration();
};
function renderFiringDetail(updateForms=true){
 const f=details[0];if(!f)return;
 $('repeat-firing').hidden=!detailID||!canRepeatFiring(f);
 $('repeat-firing').disabled=!canStartFiring();
 $('history-detail').hidden=false;$('export-firing').hidden=!detailID;$('firing-form').hidden=!detailID;
 $('history-title').textContent=detailID?f.name:'Comparación de cocciones';
 const subtitle=$('history-subtitle');
 const summaries=details.map(f=>[
  detailID?null:f.name,date(f.started_at),states[f.status]||f.status,
  f.status==='imported'?null:f.mode==='physical'?'Horno físico':'Simulación',
  `ID ${f.id.slice(0,10)}`,f.memory?`Memoria ${f.memory}`:null,`${f.samples} lecturas`
 ].filter(Boolean).join(' · '));
 if(detailID)subtitle.textContent=summaries[0];
 else subtitle.innerHTML=summaries.map((text,i)=>
  `<span class="comparison-row"><strong>${i+1}-</strong> <span>${escapeHTML(text)}</span></span>`).join('\n');
 if($('recorded-section').open)renderRecordedConfiguration();
 renderHistoryChart();renderStatistics();if(updateForms)renderFiringPhotos();$('history-snapshot').textContent=(detailID?(f.snapshot.length?'Programa guardado: C01 inicial conservada.':'Cocción importada desde CSV.'):'Cada cocción comienza en su propio inicio.')+' La desviación se ajusta al tiempo registrado. PV usa línea continua, SV a rayas y el programa teórico punteado. Las franjas azules indican pausas registradas y las grises indican huecos de comunicación.';
 if(detailID){if(updateForms){$('firing-name').value=f.name;$('firing-notes').value=f.notes||'';}$('delete-firing').disabled=!f.ended_at;}
 renderEvents($('history-events'),details.flatMap(f=>f.events.map(e=>({...e,message:details.length>1?comparisonName(f,details.indexOf(f))+': '+e.message:e.message}))).sort((a,b)=>b.timestamp.localeCompare(a.timestamp)),10000);
 $('detail-update-status').textContent=details.some(f=>!f.ended_at)?'Cocción abierta · actualización automática de lecturas y eventos':'Cocción cerrada';
}
let detailRequest=0;
const pendingFiringDetails=new Map();
function fetchFiringDetail(id){
 const pending=pendingFiringDetails.get(id);
 if(pending)return pending;
 const request=api('firings/'+id+'?view=chart').finally(()=>{
  if(pendingFiringDetails.get(id)===request)pendingFiringDetails.delete(id);
 });
 pendingFiringDetails.set(id,request);
 return request;
}
function setFiringLoading(loading){
 $('firing-loading').hidden=!loading;
 $('history-detail').setAttribute('aria-busy',String(loading));
}
let historyListScroll=0;
function handlePanelBack(){
 if(backupsVisible()){
  if($('confirm-dialog').open)$('confirm-dialog').close('cancel');
  else $('settings-backups-group').open=false;
  return true;
 }
 if($('panel-settings').open&&!document.querySelector('dialog[open]:not(#panel-settings)')){
  $('settings-close').click();
  return true;
 }
 if(photoDialog.open){photoDialog.close();return true;}
 if(chartDialog.open){
  if(!$('comparison-options').hidden)setComparisonOptions(false);
  else chartDialog.close();
  return true;
 }
 if(page==='curves'&&!$('editor-view').hidden){
  if($('confirm-dialog').open)$('confirm-dialog').close('cancel');
  else if(!document.querySelector('dialog[open]'))$('back-curves').click();
  return true;
 }
 if(page==='configuration'&&!document.querySelector('dialog[open]')){
  $('configuration-back').onclick();
  return true;
 }
 if(page!=='history'||$('back-history').hidden||document.querySelector('dialog[open]'))return false;
 $('back-history').onclick();
 return true;
}
function configureHistoryView(){
 const comparing=details.length>1;
 hiddenSeries.clear();
 $('show-segments').checked=false;
 $('history-list').hidden=details.length>0;
 $('back-history').hidden=!details.length;
 $('history-detail').classList.toggle('comparing',comparing);
 $('notes-section').hidden=!comparing;
 $('photos-title').textContent=comparing?'Fotos de las cocciones':'Nombre, observaciones y foto';
 $('results-title').textContent=comparing?'Comparación de resultados':'Resultados de la cocción';
 $('history-marker-key').open=false;
 $('history-chart-help').hidden=true;
 document.querySelector('[aria-controls="history-chart-help"]')?.setAttribute('aria-expanded','false');
 for(const section of document.querySelectorAll('#history-detail .history-section')){
  section.open=section.id==='temperature-section';
 }
}
for(const id of ['temperature-section','deviation-section']){
 $(id).ontoggle=()=>{
  if($(id).open&&details.length&&page==='history')renderHistoryChart();
 };
}
$('back-history').onclick=async()=>{
 if(firingDirty&&!await confirmAction('¿Volver a Mis cocciones?','Se perderán los cambios sin guardar en el nombre y las observaciones.'))return;
 returnToHistory();
};
function returnToHistory(){
 firingDirty=false;
 detailRequest++;
 details=[];detailID=null;
 $('history-detail').hidden=true;
 configureHistoryView();
 renderFiringPhotos();
 $('compare').focus({preventScroll:true});
 window.scrollTo?.(0,historyListScroll);
}
async function showFiring(ids){
 if(firingDirty&&!await confirmAction('¿Cambiar de cocción?','Las observaciones sin guardar se perderán.'))return;
 const request=++detailRequest;
 $('firing-loading-text').textContent=ids.length===1?'Cargando detalle de la cocción…':'Cargando datos para la comparación…';
 setFiringLoading(true);
 try{
  const loaded=await Promise.all(ids.map(fetchFiringDetail));
  if(request!==detailRequest||page!=='history')return;
  const entering=!$('history-list').hidden||ids.length!==1||detailID!==ids[0];
  details=loaded;firingDirty=false;detailID=ids.length===1?ids[0]:null;
  if(entering){
   if(!$('history-list').hidden)historyListScroll=window.scrollY||0;
   configureHistoryView();
  }
  renderFiringDetail();
  if(entering){
   window.scrollTo?.(0,0);
   $('back-history').focus({preventScroll:true});
  }
 }catch(error){
  if(request===detailRequest&&page==='history')throw error;
 }finally{
  if(request===detailRequest)setFiringLoading(false);
 }
}
async function refreshOpenFiring(){if($('history-detail').hidden||!details.some(f=>!f.ended_at))return;const current=details,request=detailRequest;
 try{const loaded=await Promise.all(current.map(f=>f.ended_at?f:fetchFiringDetail(f.id)));if(request!==detailRequest||current!==details||page!=='history')return;details=loaded;renderFiringDetail(!firingDirty);}catch(e){if(request===detailRequest&&current===details&&page==='history')$('detail-update-status').textContent='No se pudo actualizar el detalle: '+e.message;}
}
for(const link of document.querySelectorAll('[data-page]'))link.onclick=safe(async event=>{
 if(event.ctrlKey||event.metaKey||event.shiftKey||event.altKey)return;
 event.preventDefault();
 await navigate(link.dataset.page);
});
document.querySelector('.brand').onclick=safe(async e=>{e.preventDefault();await navigate('control');});
$('mqtt-connection').onclick=()=>$('mqtt-dialog').showModal();
$('connection').onclick=()=>$('transport-dialog').showModal();
$('panel-connection').onclick=()=>$('panel-connection-dialog').showModal();
async function requestPanelUpdate(version,offlineId=null){
 if(requestedUpdate||!allowPanelUpdate())return;
 if(state.server_unavailable||state.update?.version!==version
    ||(offlineId?manualUpdateOffer(state.update)?.id!==offlineId:!state.update_idle)){
  toast('El estado del panel ha cambiado. Vuelve a buscar la actualización.',true);
  return;
 }
 requestedUpdate=version;
 lastUpdateError=null;
 try{
  const body=offlineId?{version,confirm_offline:offlineId}:{version};
  const result=await api('update',{method:'POST',body});
  toast(result.message);
 }catch(error){
  requestedUpdate=null;
  throw error;
 }finally{await refresh();}
}
$('update-program').onclick=safe(async()=>{
 if(!allowPanelUpdate())return;
 const version=state.update?.version;
 if(version&&await confirmAction('Actualizar programa',`Se instalará la versión ${version} y el panel se reiniciará. Guarda antes cualquier cambio pendiente.`)){
  await requestPanelUpdate(version);
 }
});
const reviewedMemoryProposals=new Map();
function reviewSignature(proposal){
 const observed=state.online?state.memories?.[proposal.memory]:null;
 return JSON.stringify([state.memory_updates_available,observed?.map((s,i)=>[i?s.temperature:null,s.minutes])]);
}
function memoryProgramChanges(current,proposed){
 const changes=[];
 for(let i=0;i<19;i++){
  const before=current[i],after=proposed[i];
  const values=[];
  if(current[i+1].temperature!==proposed[i+1].temperature){
   values.push(`objetivo ${current[i+1].temperature} → ${proposed[i+1].temperature} °C`);
  }
  if(before.minutes!==after.minutes)values.push(`duración ${before.minutes} → ${after.minutes} min`);
  if(values.length)changes.push(`Tramo ${i+1} · ${values.join(' · ')}`);
 }
 return changes;
}
async function reviewMemorySync(proposal){
 const generation=state.mode_generation;
 const observed=state.online?state.memories?.[proposal.memory]:null;
 const conflicting=observed&&!sameProgram(observed,proposal.baseline);
 const dialog=$('review-memory-sync-dialog');
 dialog.dataset.proposal=proposal.id;
 dialog.dataset.reading=reviewSignature(proposal);
 $('review-memory-sync-title').textContent=`Memoria ${proposal.memory} · ${proposal.name}`;
 $('review-memory-sync-message').textContent=conflicting
  ?'La memoria también cambió en el programador. A la izquierda ves los valores del horno y a la derecha los de la biblioteca. Si conservas la memoria, tu edición seguirá en la biblioteca.'
  :observed?'La memoria coincide con la lectura original. Estos son los cambios que se cargarán.':'La propuesta está guardada. Se podrá revisar contra la memoria al recuperar la comunicación.';
 $('review-memory-sync-changes').innerHTML=memoryProgramChanges(observed||proposal.baseline,proposal.program)
  .map(text=>`<li>${escapeHTML(text)}</li>`).join('');
 $('apply-memory-sync').disabled=!observed||!state.memory_updates_available;
 if(observed&&state.memory_updates_available)reviewedMemoryProposals.set(proposal.id,dialog.dataset.reading);
 const action=await scheduleDialogChoice(dialog);
 if(action==='apply'||action==='discard'){
  await command(action==='apply'?'apply_memory_proposal':'discard_memory_proposal',
   {id:proposal.id,generation,expected:observed});
 }
}
let offeredConfiguration='';
async function maybeReviewConfiguration(){
 const id=state.configuration_pending;
 if(!id||id===offeredConfiguration||page!=='control'||!state.online||!state.update_idle||state.server_unavailable||
    busy||dirty||firingDirty||configurationBusy||document.hidden||document.querySelector('dialog[open]'))return;
 offeredConfiguration=id;
 const dialog=$('settings-review-dialog');
 dialog.dataset.proposal=id;
 if(await scheduleDialogChoice(dialog)==='review'&&id===state.configuration_pending)await navigate('configuration');
}
async function maybeReviewMemorySync(){
 if(!state.memory_updates_available||busy||savingProfile||dirty||draft?.memoryOrigin||firingDirty||document.hidden||document.querySelector('dialog[open]'))return;
 const proposal=state.memory_proposals?.find(item=>reviewedMemoryProposals.get(item.id)!==reviewSignature(item));
 if(proposal)await reviewMemorySync(proposal);
}
$('memory-sync-list').onclick=safe(async event=>{
 const button=event.target.closest('[data-proposal]');
 const proposal=state.memory_proposals?.find(item=>item.id===button?.dataset.proposal);
 if(proposal)await reviewMemorySync(proposal);
});
async function maybeOfferUpdate(){
 const version=state.update?.version,dialog=$('update-offer');
 if(!version||!state.update_idle||requestedUpdate||state.server_unavailable||busy||
    hasPendingEdits()||editorBusy()||document.hidden||document.body?.classList.contains('compact-panel')||
    sessionStorage.getItem('cjd-update-offered')===version||document.querySelector('dialog[open]'))return;
 $('update-offer-version').textContent=version;
 sessionStorage.setItem('cjd-update-offered',version);
 if(await scheduleDialogChoice(dialog)==='update')await requestPanelUpdate(version);
}
$('connection-mode').onchange=safe(async()=>{
 const choice=$('connection-mode').value;
 const selection=choice==='simulator'?{mode:'simulator'}:{mode:'physical',port:choice};
 pointerDown=false;
 try{await command('set_mode',selection);}catch(error){await refresh();throw error;}
});
$('connection-prompt-dialog').addEventListener('cancel',event=>event.preventDefault());
$('connection-prompt-keep').onclick=safe(()=>respondConnectionPrompt('keep'));
$('connection-prompt-switch').onclick=safe(()=>respondConnectionPrompt('switch'));
$('control-curve').onchange=()=>{syncCurvePicker();renderProgram();};
$('control-curve-label').onclick=event=>{
 const button=$('desktop-curve-button');
 if(button.getClientRects().length){event.preventDefault();button.focus();}
};
$('desktop-curve-button').onclick=()=>{
 if($('desktop-curve-options').hidden)openCurvePicker();
 else closeCurvePicker(true);
};
$('desktop-curve-options').onclick=event=>{
 const option=event.target.closest('[data-curve]');
 if(!option)return;
 $('control-curve').value=option.dataset.curve;
 closeCurvePicker(true);
 $('control-curve').onchange();
};
$('desktop-curve-picker').onkeydown=event=>{
 const list=$('desktop-curve-options');
 if(list.hidden&&['ArrowUp','ArrowDown'].includes(event.key)){
  event.preventDefault();
  openCurvePicker(event.key==='ArrowUp');
 }else if(!list.hidden&&event.key==='Escape'){
  event.preventDefault();
  closeCurvePicker(true);
 }else if(!list.hidden&&['Enter',' '].includes(event.key)&&list.contains(event.target)){
  event.preventDefault();
  event.target.click();
 }else if(!list.hidden&&['ArrowUp','ArrowDown','Home','End'].includes(event.key)){
  event.preventDefault();
  const options=Array.from(list.children),current=options.indexOf(document.activeElement);
  const index=event.key==='Home'?0:event.key==='End'?options.length-1:
   Math.max(0,Math.min(options.length-1,current+(event.key==='ArrowUp'?-1:1)));
  options[index]?.focus();
 }
};
$('desktop-curve-picker').onfocusout=event=>{
 if(!$('desktop-curve-picker').contains(event.relatedTarget))closeCurvePicker();
};
window.addEventListener('resize',()=>{
 if(!$('desktop-curve-options').hidden)closeCurvePicker();
});
for(const [id,limit] of [['start-hour',24],['start-minute',60]]){
 for(let i=0;i<limit;i++){
  const value=String(i).padStart(2,'0');
  $(id).add(new Option(value,value));
 }
}
$('start-date').onchange=renderState;
const startCurveDialog=$('start-curve-dialog');
$('cancel-start-curve').onclick=()=>startCurveDialog.close('cancel');
const scheduleFiringDialog=$('schedule-firing-dialog');
$('cancel-schedule-firing').onclick=()=>scheduleFiringDialog.close('cancel');
const manageScheduleDialog=$('manage-schedule-dialog');
async function scheduleDialogChoice(dialog){
 if(dialog.open)return 'cancel';
 dialog.returnValue='cancel';
 dialog.showModal();
 await new Promise(resolve=>dialog.addEventListener('close',resolve,{once:true}));
 return dialog.returnValue;
}
function scheduledFields(stamp){
 const local=new Date(stamp),pad=value=>String(value).padStart(2,'0');
 return [`${local.getFullYear()}-${pad(local.getMonth()+1)}-${pad(local.getDate())}`,
  pad(local.getHours()),pad(local.getMinutes())];
}
async function chooseFiringTime(current=null){
 if(scheduleFiringDialog.open)return null;
 const form=scheduleFiringDialog.querySelector('form');
 const fields=['start-date','start-hour','start-minute'].map($);
 const original=current?scheduledFields(current.start_at):null;
 form.reset();
 if(original)fields.forEach((field,index)=>field.value=original[index]);
 $('schedule-firing-title').textContent=current?'Modificar hora programada':'Programar cocción';
 $('submit-schedule-firing').textContent=current?'Guardar hora':'Continuar';
 $('cancel-schedule-firing').textContent=current?'Conservar hora':'Cancelar';
 editingSchedule=current;
 renderState();
 try{
  if(await scheduleDialogChoice(scheduleFiringDialog)!=='continue')return null;
  const [day,hour,minute]=fields.map(field=>field.value);
  if(!day||!hour||!minute)throw Error('Selecciona la fecha, la hora y los minutos.');
  if(original&&fields.every((field,index)=>field.value===original[index]))return null;
  const time=new Date(`${day}T${hour}:${minute}`);
  if(!Number.isFinite(time.getTime())||time.getTime()<=Date.now())throw Error('Elige una fecha y hora futura.');
  if(scheduledFields(time).join()!==[day,hour,minute].join())throw Error('Esa hora no existe por el cambio horario. Elige otra.');
  return time;
 }finally{
  editingSchedule=null;
  form.reset();
  renderState();
 }
}
$('cancel-start').onclick=safe(async()=>{
 const current=state.scheduled_start;
 if(!current||$('cancel-start').disabled||manageScheduleDialog.open)return;
 $('manage-schedule-time').textContent=`Memoria ${current.memory} · ${date(current.start_at)}`;
 $('confirm-recovered').hidden=!current.needs_confirmation;
 $('keep-schedule').textContent=current.needs_confirmation?'Decidir más tarde':'Conservar programación';
 if(current.needs_confirmation){
  const overwrite=current.program&&!sameProgram(current.program,state.memories?.[current.memory]||[]);
  $('manage-schedule-time').textContent+=' · '+(current.profile_name||'Programa en memoria')+
   (overwrite?'. Se sustituirá el contenido de esta memoria al arrancar.':'. Comprueba la curva antes de autorizar el inicio.');
 }
 const action=await scheduleDialogChoice(manageScheduleDialog);
 if(action!=='cancel-firing'&&action!=='edit'&&action!=='recover')return;
 if(state.scheduled_start?.id!==current.id)throw Error('La programación ha cambiado. Consulta la hora actual.');
 const selection={schedule_id:current.id};
 if(action==='cancel-firing'){await command('cancel_start',selection);return;}
 const time=action==='recover'?new Date(current.start_at):await chooseFiringTime(current);
 if(time)await command('reschedule_start',{...selection,start_at:time.toISOString()});
});
async function prepareFiring(firing=null){
 const modeKey=lastModeKey;
 const available=()=>lastModeKey===modeKey&&(firing
  ?canStartFiring()&&page==='history'&&detailID===firing.id
  :!$('run').disabled&&!state.completed_firing);
 if(!available()||startCurveDialog.open)return;

 let curve=firing?{id:firing.id,name:firing.name,segments:firing.snapshot}:selectedLibraryCurve();
 if(!curve){
  const choices=$('start-curve-choices');
  choices.innerHTML=profiles.map(p=>radioChoice('start-curve',p.id,p.name,metrics(p.segments))).join('');
  choices.scrollTop=0;
  if(await scheduleDialogChoice(startCurveDialog)!=='continue'||!available())return;
  $('control-curve').value=choices.querySelector('input:checked')?.value??'';
  curve=selectedLibraryCurve();
  if(!curve)return;
  $('control-curve').onchange();
 }
 const memories=state.memories||{};
 const matching=Object.keys(memories).map(Number).filter(id=>sameProgram(curve.segments,memories[id]));
 const existingMemory=matching.includes(state.memory)?state.memory:matching[0];
 const memory=existingMemory??4;
 if(!memories[memory])throw Error('Todavía no se ha confirmado el contenido de la memoria 4.');
 const explanation=existingMemory?'':`Se sustituirá el programa de la memoria 4 (${matchLabel(matches(memories[4]))}). `;
 const source=firing?{firing_id:firing.id}:{profile_id:curve.id};
 const selection={...source,memory,expected_program:curve.segments,
  expected_memory:memories[memory],mode_generation:state.mode_generation};
 const savedProgram=firing?`Se usará el programa guardado en el historial. Destino: ${state.mode==='simulator'?'simulador':'horno físico'}. `:'';
 const action=await confirmAction((firing?'Repetir ':'Iniciar ')+curve.name,
  savedProgram+explanation+'La temperatura inicial se ajustará a la lectura real al arrancar.',{allowSchedule:true});
 if(!action||!available())return;
 if(action==='schedule'){
  const time=await chooseFiringTime();
  if(time&&available()&&await confirmAction('Programar '+curve.name,
   `${explanation}El programador iniciará la curva el ${date(time)}.`)&&available()){
   await command('schedule_start',{...selection,start_at:time.toISOString()});
  }
  return;
 }
 await command(firing?'repeat_firing':'run_library',selection);
}
$('run').onclick=safe(async()=>{
 if($('run').disabled)return;
 const completion=state.completed_firing;
 if(completion){await command('acknowledge_finish',{firing_id:completion.id});return;}
 await prepareFiring();
});
$('pause').onclick=safe(()=>command('pause'));$('resume').onclick=safe(()=>command('resume'));
$('stop').onclick=safe(async()=>{if(await confirmAction('Parar la cocción','Se enviara la orden que detiene la cocción, ¿esta segur@?'))await command('stop');});
for(const button of document.querySelectorAll('[data-curve-help]')){
 button.onclick=()=>{
  const help=$(button.getAttribute('aria-controls'));
  help.hidden=!help.hidden;
  button.setAttribute('aria-expanded',String(!help.hidden));
 };
}
$('new-profile').onclick=safe(()=>editProfile({name:'',notes:'',segments:Array.from({length:20},(_,i)=>({temperature:i?100:state.online?state.pv:0,minutes:i===0?10:0}))}));
function setProfileSearch(open){
 const field=$('profile-search'),toggle=$('toggle-profile-search');
 field.hidden=!open;
 toggle.setAttribute('aria-expanded',String(open));
 if(open){field.focus();return;}
 if(field.value){field.value='';renderProfileList();}
 toggle.focus();
}
$('toggle-profile-search').onclick=()=>setProfileSearch($('profile-search').hidden);
$('profile-search').oninput=renderProfileList;
$('profile-search').onkeydown=event=>{
 if(event.key==='Escape'){event.preventDefault();setProfileSearch(false);}
};
$('profile-list').onclick=safe(async e=>{const b=e.target.closest('[data-profile-action]');if(!b)return;const p=profiles.find(p=>p.id===b.dataset.id);if(!p)throw Error('Curva no disponible.');switch(b.dataset.profileAction){case'favorite':{
 b.disabled=true;
 try{await api('profiles/'+p.id+'/favorite',{method:'PUT',body:{favorite:!p.favorite}});await loadProfiles();
 $('profile-'+p.id)?.querySelector('.favorite-curve')?.focus();}finally{b.disabled=false;}
 break;
 }case'edit':await editProfile(p,p.id);break;case'load':openLoad(p);break;case'duplicate':{const copy=await saveNamedProfile('profiles','POST',{...p});if(!copy)return;await loadProfiles();toast('Curva duplicada: '+copy.name);break;}case'delete':if(await confirmAction('Eliminar '+p.name,'Se eliminará la curva de la biblioteca.')){await api('profiles/'+p.id,{method:'DELETE'});await loadProfiles();toast('Curva eliminada.');}break;}});
// Keep the table header and the focused row inside the area above the keyboard.
function revealSegmentField(){
 const field=document.activeElement;
 if(!field?.matches('#segments input'))return;
 const table=field.closest('.segments-scroll'),bar=document.querySelector('.topbar');
 const viewport=window.visualViewport;
 const top=(viewport?.offsetTop||0)+(getComputedStyle(bar).position==='sticky'?bar.offsetHeight:0)+6;
 const bottom=(viewport?.offsetTop||0)+(viewport?.height||innerHeight)-6;
 const header=table.querySelector('th').offsetHeight;
 table.style.maxHeight=Math.min(450,Math.max(header+field.offsetHeight+12,bottom-top))+'px';
 const bounds=table.getBoundingClientRect(),row=field.getBoundingClientRect();
 const delta=row.top<bounds.top+header+4?row.top-bounds.top-header-4:Math.max(0,row.bottom-bounds.bottom+4);
 if(delta)table.scrollTop+=delta;
 if(row.right>bounds.right-5)table.scrollLeft+=row.right-bounds.right+5;
 else if(row.left<bounds.left+5)table.scrollLeft+=row.left-bounds.left-5;
 if(bounds.top<top)window.scrollBy(0,bounds.top-top);
 else if(bounds.bottom>bottom)window.scrollBy(0,bounds.bottom-bottom);
}
$('segments').addEventListener('focusin',()=>requestAnimationFrame(revealSegmentField));
window.visualViewport?.addEventListener('resize',()=>requestAnimationFrame(revealSegmentField));
$('segments').addEventListener('focusout',event=>{
 if(!event.relatedTarget?.matches('#segments input'))event.target.closest('.segments-scroll').style.maxHeight='';
});
$('segments').onkeydown=event=>{
 if(event.key!=='Enter'||event.isComposing||!event.target.matches('input'))return;
 event.preventDefault();
 const fields=Array.from($('segments').querySelectorAll('input'));
 const next=fields[fields.indexOf(event.target)+(event.shiftKey?-1:1)];
 if(next){next.focus({preventScroll:true});next.select();}
 else if(!event.shiftKey)$('save-profile').focus();
};
$('profile-form').oninput=()=>{dirty=true;previewCurve();};
$('profile-form').onsubmit=safe(saveProfile);
$('back-curves').onclick=safe(leaveEditor);$('cancel-editor').onclick=safe(leaveEditor);
$('export-profile').onclick=safe(()=>download('profiles/'+selected+'/csv','curva.csv'));
$('export-library').onclick=safe(()=>download('profiles/csv','biblioteca-curvas.csv'));
$('memories').onclick=safe(async e=>{
 const button=e.target.closest('[data-copy-memory]');
 if(button&&!button.disabled)await editMemory(Number(button.dataset.copyMemory));
});
$('cancel-load').onclick=()=>$('load-dialog').close();
$('load-form').onsubmit=safe(async e=>{e.preventDefault();const memory=Number(new FormData($('load-form')).get('load-memory'));if(![1,2,3,4].includes(memory))throw Error('Elige una memoria de destino.');$('confirm-load').disabled=true;try{await command('load',{memory,profile_id:loadProfileID});$('load-dialog').close();await loadProfiles();}finally{$('confirm-load').disabled=false;}});
for(const id of ['history-search','history-state','history-from','history-to','history-group','history-order'])$(id).addEventListener(id==='history-search'?'input':'change',renderHistory);
$('refresh-history').onclick=safe(loadHistory);
$('firings').onchange=safe(async e=>{const id=e.target.dataset.compare;if(!id)return;if(e.target.checked){if(selectedFirings.size>=7){e.target.checked=false;throw Error('La comparación admite hasta 7 cocciones.');}selectedFirings.add(id);}else selectedFirings.delete(id);renderHistory();});
$('firings').onclick=safe(async e=>{const b=e.target.closest('[data-firing]');if(b){await showFiring([b.dataset.firing]);return;}if(e.target.closest('input,button,a'))return;const row=e.target.closest('[data-select-firing]');if(row)toggleFiringSelection(row.dataset.selectFiring);});
$('compare-top').onclick=$('compare').onclick=safe(async()=>{if(!selectedFirings.size||selectedFirings.size>7)throw Error('Selecciona entre 1 y 7 cocciones.');if(selectedFirings.size>1&&[...selectedFirings].some(id=>!firings.find(f=>f.id===id)?.ended_at))throw Error('Para comparar, elige cocciones que ya hayan terminado.');await showFiring([...selectedFirings]);});
function toggleFiringSelection(id){if(selectedFirings.has(id))selectedFirings.delete(id);else{if(selectedFirings.size>=7)throw Error('La selección admite hasta 7 cocciones.');selectedFirings.add(id);}renderHistory();}
$('delete-selected').onclick=safe(async()=>{
 const ids=[...selectedFirings];if(!ids.length)return;
 if(ids.some(id=>!firings.find(f=>f.id===id)?.ended_at))throw Error('Solo se pueden eliminar cocciones terminadas.');
 if(!await confirmAction(`Eliminar ${ids.length} cocciones seleccionadas`,`Se eliminarán sus lecturas, eventos y observaciones.${firingDirty?' Se perderán las observaciones sin guardar.':''}`))return;
 let deleted=0;try{for(const id of ids){await api('firings/'+id,{method:'DELETE'});selectedFirings.delete(id);deleted++;if(details.some(f=>f.id===id)){details=[];detailID=null;firingDirty=false;$('history-detail').hidden=true;}}}catch(e){throw Error(`Eliminadas ${deleted} de ${ids.length}. ${e.message}`);}finally{await loadHistory();}toast(`Eliminadas ${deleted} cocciones.`);
});
for(const [button,target] of [['toggle-program-chart','program-chart-panel'],['toggle-program-table','program-table'],['toggle-activity','activity-content']]){
 $(button).onclick=()=>{
  const el=$(target);
  el.hidden=!el.hidden;
  $(button).setAttribute('aria-expanded',String(!el.hidden));
  if(target==='program-chart-panel')renderProgram();
  if(target==='activity-content'&&!el.hidden)void refreshActivity();
 };
}
$('clear-selection').onclick=()=>{selectedFirings.clear();renderHistory();};
for(const id of ['show-sv','show-program','show-segments','show-events'])$(id).onchange=renderHistoryChart;
$('repeat-firing').onclick=safe(async()=>{
 const firing=details[0];
 if(detailID===firing?.id&&canRepeatFiring(firing)&&canStartFiring())await prepareFiring(firing);
});
$('export-firing').onclick=safe(()=>download('firings/'+detailID+'/csv',firingFilename(details[0])));
$('firing-form').oninput=()=>{firingDirty=true;};
$('firing-form').onsubmit=safe(async e=>{e.preventDefault();const id=detailID;await api('firings/'+id,{method:'PUT',body:{name:$('firing-name').value,notes:$('firing-notes').value}});pendingFiringDetails.delete(id);if(detailID===id)firingDirty=false;await loadHistory();if(detailID===id)await showFiring([id]);toast('Nombre y observaciones guardados.');});
$('delete-firing').onclick=safe(async()=>{if(await confirmAction('Eliminar esta cocción','Se eliminarán sus lecturas, eventos y observaciones. Los perfiles y las memorias no se modifican.')){await api('firings/'+detailID,{method:'DELETE'});selectedFirings.delete(detailID);returnToHistory();await loadHistory();toast('Cocción eliminada.');}});
let restoringBackup=false,backupRequest=0;
function storageSize(bytes){
 const units=['B','KiB','MiB','GiB','TiB'];
 let unit=0;
 while(bytes>=1024&&unit<units.length-1){bytes/=1024;unit++;}
 return bytes.toLocaleString('es-ES',{maximumFractionDigits:1})+' '+units[unit];
}
function setBackupFrequency(){
 $('periodic-limit').hidden=$('backup-days').value==='0';
}
$('backup-days').onchange=setBackupFrequency;
async function loadStorage({reset=true}={}){
 const request=++backupRequest;
 $('backup-loading').textContent='Consultando espacio disponible…';
 $('backup-loading').hidden=false;
 if(reset){
  $('backup-storage').hidden=$('backup-result').hidden=true;
  $('backup-options').open=false;
 }
 try{
  const data=await api('backup/settings');
  if(request!==backupRequest)return;
  $('disk-free').textContent=storageSize(data.free)+' de '+storageSize(data.total);
  const lowSpace=data.free<Math.max(data.total*0.1,data.database+128*1024**2);
  $('disk-free').classList.toggle('warning',lowSpace);
  $('backup-low-space').hidden=!lowSpace;
  $('database-size').textContent=storageSize(data.database);
  $('photo-count').textContent=data.photos===1?'1 foto incluida':data.photos+' fotos incluidas';
  $('photos-size').textContent=storageSize(data.photo_bytes);
  for(const kind of ['periodic','updates','other']){
   $(kind+'-size').textContent=data[kind].count+' · '+storageSize(data[kind].bytes);
  }
  $('backup-latest').hidden=!data.latest;
  if(data.latest)$('backup-latest').textContent='Descargar última copia periódica · '+date(data.latest);
  if(reset){
   for(const key of ['keep','updates']){
    const select=$('backup-'+key);
    select.replaceChildren(new Option('Todas','0'),...[3,7,14,30].map(n=>new Option('Últimas '+n,String(n))));
   }
   for(const [key,value] of Object.entries(data.policy))$('backup-'+key).value=String(value);
   setBackupFrequency();
  }
  $('backup-loading').hidden=true;
  $('backup-storage').hidden=false;
 }catch(error){if(request===backupRequest)$('backup-loading').textContent=error.message;}
}
$('backup-save').onclick=safe(async()=>{
 const request=backupRequest;
 const policy={days:Number($('backup-days').value),keep:Number($('backup-keep').value),updates:Number($('backup-updates').value)};
 const limits=[];
 if(policy.days&&policy.keep)limits.push(policy.keep+' periódicas');
 if(policy.updates)limits.push(policy.updates+' previas a actualizaciones');
 const result=$('backup-result');
 result.hidden=true;
 if(limits.length&&!await confirmAction('¿Limitar las copias?',
   'Se conservarán las últimas '+limits.join(' y ')+'. Las más antiguas de cada grupo se eliminarán cuando se verifique una copia nueva de ese grupo. Las demás copias se conservarán.',
   {confirmLabel:'Guardar límites'}))return;
 $('backup-save').disabled=true;
 try{
  await api('backup/settings',{method:'PUT',body:policy});
  if(request!==backupRequest)return;
  result.className='';
  result.textContent='Ajustes de copias guardados.';
  result.hidden=false;
 }catch(error){
  if(request!==backupRequest)return;
  result.className='error';result.textContent=error.message;result.hidden=false;
 }finally{$('backup-save').disabled=false;}
});
function backupsVisible(){
 return $('panel-settings').open&&$('settings-oven-group').open&&$('settings-backups-group').open;
}
function renderBackupAccess(){
 const allowed=!!state.update_idle&&!restoringBackup;
 $('import-backup').disabled=!allowed;
 $('backup-unavailable').hidden=allowed;
 return allowed;
}
$('backup-latest').onclick=safe(()=>download('backup/latest','cjd-auto.sqlite3'));
$('export-backup').onclick=safe(()=>download('backup','cjd-backup.sqlite3'));
$('import-backup').onclick=()=>{
 if(!renderBackupAccess())return;
 $('backup-file').value='';
 $('backup-file').click();
};
$('backup').onclick=()=>{
 openPanelSettings();
 $('settings-oven-group').open=true;
 $('settings-backups-group').open=true;
 $('settings-backups').focus();
};
$('settings-backups-group').addEventListener('toggle',()=>{
 if(backupsVisible()){
  renderBackupAccess();
  void loadStorage({reset:$('backup-storage').hidden});
 }else{
  backupRequest++;
 }
});
$('backup-file').onchange=safe(async()=>{
 const file=$('backup-file').files[0];
 if(!file||restoringBackup)return;
 if(file.size>512*1024*1024)throw Error('La copia supera 512 MiB.');
 if(hasPendingEdits()||editorBusy())throw Error('Guarda o descarta los cambios que tienes abiertos antes de importar.');
 if(!await confirmAction('Restaurar copia de seguridad',
  'La copia sustituirá las curvas, las cocciones, la actividad y las memorias del simulador. Se guardará una copia de la base actual en el servidor. ¿Quieres continuar?'))return;
 restoringBackup=true;
 try{
  await api('backup',{method:'POST',headers:{'Content-Type':'application/vnd.sqlite3'},body:file});
  restoringBackup=false;
  sessionStorage.setItem('cjd-backup-restored','1');
  if(location.hash.startsWith('#history/'))history.replaceState(null,'','#history');
  location.reload();
 }finally{restoringBackup=false;}
});
for(const[id,type]of[['import-profile','profiles'],['import-firing','firings']])$(id).onclick=()=>{importType=type;$('csv-file').value='';$('csv-file').click();};
async function importCurveCsv(csv){
 const button=$('import-profile');
 if(button.disabled||savingProfile)return;
 button.disabled=savingProfile=true;
 try{
  const decisions={},memory_choices={};
  let skip_conflicts=false;
  const submit=()=>api('profiles/import',{method:'POST',body:{csv,decisions,skip_conflicts,memory_choices}});
  let result=await api('profiles/import',{method:'POST',headers:{'Content-Type':'text/csv'},body:csv});
  while(result.conflict||result.memory_offer){
   if(result.memory_offer){
    const offer=result.memory_offer;
    const {action,slots,immediate}=await chooseMemoryTargets(offer);
    memory_choices[offer.id]={token:offer.token,slots,omit:action==='cancel',immediate};
    result=await submit();
    continue;
   }
   const {index,token,incoming,candidates,suggested_name,rejected_name}=result.conflict;
   const name=$('import-profile-copy-name'),warning=$('import-profile-name-warning');
   name.value=suggested_name;
   warning.hidden=!rejected_name;
   warning.textContent=rejected_name?`«${rejected_name}» ya está en la biblioteca. Revisa el nombre propuesto.`:'';
   const targets=$('import-profile-target');
   $('import-profile-incoming').textContent=`CSV · ${incoming.name} · ${metrics(incoming.segments)}${incoming.notes?' · '+incoming.notes:''}`;
   targets.replaceChildren(...candidates.map((p,i)=>new Option(
    `${i+1}. ${p.name} · ${metrics(p.segments)}${p.updated_at?' · '+date(p.updated_at):''}`,p.id)));
   targets.onchange=()=>{
    const saved=candidates.find(p=>p.id===targets.value);
    $('import-profile-existing').textContent=saved?.notes||'Sin descripción.';
   };
   targets.onchange();
   let action=await scheduleDialogChoice($('import-profile-conflict'));
   while(action==='keep'&&!name.value.trim()){
    warning.hidden=false;
    warning.textContent='Introduce un nombre para la copia.';
    action=await scheduleDialogChoice($('import-profile-conflict'));
   }
   skip_conflicts=action!=='replace'&&action!=='keep';
   if(skip_conflicts)delete decisions[index]; // Forget a rejected copy name before skipping this conflict.
   else decisions[index]={token,target:action==='replace'?targets.value:null,name:name.value.trim()};
   result=await submit();
  }
  const summary=[[result.count,'añadida','añadidas'],[result.replaced,'reemplazada','reemplazadas'],
   [result.skipped,'idéntica omitida','idénticas omitidas'],
   [result.conflicts_skipped,'omitida por conflicto','omitidas por conflicto']]
   .filter(([count])=>count).map(([count,singular,plural])=>`${count} ${count===1?singular:plural}`).join(' · ');
  const queued=result.queued_memory_updates||[];
  let verified=0;
  try{
   await loadProfiles();
   for(const proposal of queued){
    if(result.available&&memory_choices[proposal.profile_id]?.immediate){
     await applyMemoryUpdate(proposal,result.generation);
     verified++;
    }
   }
   if(result.replaced)await refresh({events:false});
  }catch(error){
   toast(summary+' · Importación guardada. Revisa las memorias pendientes. '+error.message,true);
   return;
  }
  savingProfile=false;
  if(result.id)await editProfile(result,result.id);
  toast([summary,verified&&`Memorias verificadas: ${verified}`,
   queued.length>verified&&`Memorias pendientes: ${queued.length-verified}`].filter(Boolean).join(' · '));
 }finally{button.disabled=savingProfile=false;}
}
$('csv-file').onchange=safe(async()=>{
 const file=$('csv-file').files[0],type=importType;
 if(!file)return;
 if(file.size>32*1024*1024)throw Error('El archivo supera 32 MiB.');
 const csv=await file.text();
 if(type==='profiles'){
  await importCurveCsv(csv);
 }else{
  const result=await api(type+'/import',{method:'POST',headers:{'Content-Type':'text/csv'},body:csv});
  await loadHistory();await showFiring([result.id]);
  toast('Cocción añadida al historial.');
 }
});
$('auth-form').onsubmit=safe(async e=>{e.preventDefault();token=$('access-token').value;await api(webStatePath);sessionStorage.setItem('cjd-token',token);$('access-token').value='';$('auth-dialog').close();await loadProfiles();await refresh();await openPanelRoute();});
window.addEventListener('beforeunload',e=>{
 if(approvedOvenSwitch){approvedOvenSwitch=false;return;}
 if(hasPendingEdits()||editorBusy()){e.preventDefault();e.returnValue='';}
});
async function openPanelRoute(){
 const route=location.hash.slice(1),firing=route.match(/^history\/([0-9a-f]{32})$/);
 if(firing){
  await navigate('history');
  if(page==='history')await showFiring([firing[1]]);
 }else if(pages.includes(route))await navigate(route);
}
window.addEventListener('hashchange',safe(openPanelRoute));
async function init(){
 if(sessionStorage.getItem('cjd-backup-restored')){
  sessionStorage.removeItem('cjd-backup-restored');
  toast('Copia de seguridad restaurada.');
 }
 await refresh();try{await loadProfiles();await openPanelRoute();}catch(e){if(!$('auth-dialog').open)toast(e.message,true);}let nextEvents=performance.now()+2000,nextHistory=0,lastHistoryFiring=null,refreshingHistory=false;
 function refreshDelay(){
  return !state.server_unavailable&&page==='control'&&state.mode==='simulator'&&state.online&&state.state===1?500:2000;
 }
 async function tick(){
  try{
   if(document.hidden||busy)return;
   const now=performance.now(), events=now>=nextEvents;
   if(events)nextEvents=now+2000;
   await refresh({events});
   if(state.server_unavailable)return;
   if(page==='control'&&$('live-readings').open&&now>=nextLive)void refreshLiveReadings();
   if(page==='history'&&!refreshingHistory&&(now>=nextHistory||state.active_firing!==lastHistoryFiring)){
    lastHistoryFiring=state.active_firing;
    nextHistory=now+(state.active_firing?10000:30000);
    refreshingHistory=true;
    loadHistory({showProgress:false}).then(()=>page==='history'&&refreshOpenFiring()).catch(()=>{}).finally(()=>{refreshingHistory=false;});
   }
  }finally{setTimeout(tick,document.hidden?10000:refreshDelay());}
 }
 setTimeout(tick,refreshDelay());}
setInterval(renderSegmentTime,1000);
init();
