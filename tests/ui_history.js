/* Regresiones ejecutables con V8: runHistoryUITests(codigoApp).
   DOM simulado: comprueba datos y SVG; no sustituye la aceptación visual. */
async function runHistoryUITests(source) {
 const elements=new Map(),resizes=new Map();
 function element(id){if(!elements.has(id))elements.set(id,{id,value:'',hidden:id==='activity-content',checked:true,disabled:false,innerHTML:'',textContent:'',dataset:{},options:[{},{}],parentElement:{},classList:{toggle(){}},add(){},replaceChildren(){},querySelector(){return null;},querySelectorAll(){return [];},addEventListener(){},setAttribute(name,value){this[name]=value;},scrollIntoView(){},focus(){}});return elements.get(id);}
 const document={addEventListener(){},getElementById:element,querySelectorAll:selector=>selector==='#history-detail .history-section'
  ?['temperature-section','deviation-section','segments-section','results-section','photos-section','events-section'].map(element):[],querySelector:()=>element('query')},window={addEventListener(){}};
 const sessionStorage={getItem:()=>''};
 class AbortController{constructor(){this.signal={};}abort(){}}
 let responseData=null,failEvents=false,activityRequests=0;
 let nextHistoryResponse;
 function delayHistoryResponse(){
  let resolve,reject;
  nextHistoryResponse=new Promise((yes,no)=>{resolve=yes;reject=no;});
  return {resolve,reject};
 }
 async function fetch(path){
  if(path.endsWith('/events')){activityRequests++;if(failEvents)throw Error('Eventos no disponibles');}
  if(path.includes('/api/firings')&&nextHistoryResponse){
   const response=nextHistoryResponse;
   nextHistoryResponse=null;
   const data=await response;
   return {ok:true,status:200,json:async()=>data};
  }
  return {ok:true,status:200,json:async()=>responseData};
 }
 const body=source.replace(/\ninit\(\);\s*$/,'\n')+`
 function check(condition,message){if(!condition)throw Error(message);}
 const snapshot=Array.from({length:20},(_,i)=>({temperature:20+i*20,minutes:i<3?10:0}));
 const stats={pv_max:40,duration_seconds:60,mean_abs_deviation:2.5,mean_deviation:-2.5,continuity_percent:80,gaps:1,duplicate_or_reversed:0,segments:[{memory:1,step:1,observed_seconds:3667,mean_abs_deviation:2,mean_deviation:-2,samples:5,pv_min:20,pv_max:40}]};
 const f={id:'f1',name:'Cocción <uno>',notes:'Original',curve_name:'Curva',curve_key:'same',started_at:'2026-11-15T10:00:00Z',ended_at:null,status:'running',memory:1,samples:2,snapshot,statistics:stats,events:[{kind:'state',timestamp:'2026-11-15T10:00:30Z',message:'Estado confirmado: PAUSADO',origin:'observed'}],readings:[{timestamp:'2026-11-15T10:00:00Z',pv:20,sv:20,memory:1,step:1,plot_group:0},{timestamp:'2026-11-15T10:01:00Z',pv:40,sv:45,memory:1,step:2,plot_group:1}],timeline:{segments:[{timestamp:'2026-11-15T10:00:00Z',memory:1,step:1},{timestamp:'2026-11-15T10:00:01Z',memory:1,step:2}],gaps:[{start:'2026-11-15T10:00:00Z',end:'2026-11-15T10:01:00Z',seconds:60}],pauses:[{start:'2026-11-15T10:00:00Z',end:'2026-11-15T10:01:00Z',open:false}]}};
 firings=[{...f,name:'Zeta',pv_max:40},{...f,id:'f2',name:'Ágata',pv_max:200},
  {...f,id:'f3',name:'Otro',pv_max:null}];
 $('history-order').value='temperature-desc';
 check(filteredHistory().map(f=>f.id).join(',')==='f2,f1,f3','Ordena por máxima PV y deja al final los valores ausentes');
 $('history-order').value='name-asc';
 check(filteredHistory().map(f=>f.id).join(',')==='f2,f3,f1','Ordena nombres');
 const metadata={...f,id:'0123456789abcdef',memory:2,samples:544};
 check(!/0123456789|memoria 2|544 lecturas/i.test(historyRow(metadata).replace(/<[^>]+>/g,'')),'La lista omite el ID visible, la memoria y las lecturas');
 details=[metadata];detailID=metadata.id;page='history';renderFiringDetail();
 check($('history-subtitle').textContent.includes('ID 0123456789 · Memoria 2 · 544 lecturas'),'El detalle conserva los datos técnicos');
 details=[metadata,{...metadata,id:'abcdef0123456789',samples:325}];detailID=null;renderFiringDetail();
 check($('history-legend').innerHTML.includes(date(metadata.started_at)),'La leyenda identifica el inicio de la cocción');
 check(firingFilename(metadata).endsWith('-0123456789.csv')&&firingFilename(metadata).includes('2026-'),'El CSV incluye la fecha y una referencia única');
 hiddenSeries.add(0);renderHistoryChart();
 check(!$('history-legend').innerHTML.includes('series-0')&&$('history-legend').innerHTML.includes('series-1')
  &&chartPlots['history-chart'].series.every(line=>line.color===colors[1]),'Ocultar la primera cocción conserva el color de la segunda');
 hiddenSeries.clear();
 const rows=$('history-subtitle').innerHTML.split('\\n');
 check(rows.length===2&&rows.every((row,i)=>row.includes('<strong>'+(i+1)+'-</strong>')&&row.includes('Cocción &lt;uno&gt;')),'La comparación separa y numera cocciones con el mismo nombre');
 check(rows[0].includes('ID 0123456789')&&rows[1].includes('ID abcdef0123')&&rows[1].includes('325 lecturas'),'Los datos siguen el orden de la leyenda');
 details=[f];detailID='f1';renderFiringDetail();
 check(!$('history-chart').innerHTML.includes('history-cursor'),'La gráfica normal no muestra el cursor');
 const viewport=$('firing-chart-viewport'),overlay={innerHTML:''};
 const svg={getScreenCTM:()=>({inverse:()=>({})}),createSVGPoint:()=>({matrixTransform(){return this;}}),setAttribute(){}};
 viewport.clientWidth=860;viewport.clientHeight=440;
 viewport.querySelector=selector=>selector==='svg'?svg:overlay;
 viewport.setPointerCapture=()=>{};
 viewport.getBoundingClientRect=()=>({left:0,top:0});
 chartDialog.open=true;enlargedChart='history-chart';
 renderEnlargedChart();
 check(!$('firing-chart-history').hidden&&overlay.innerHTML.includes('PV · 20 °C'),'La gráfica ampliada muestra el cursor sobre la primera lectura');
 check($('firing-chart-history-cjd').textContent==='—','Los puntos antiguos sin contador muestran un guion');
 details=[{...f,points:[[0,20,20,0,0],[60,40,45,1,7]]}];
 renderHistoryChart();
 check($('firing-chart-history-cjd').textContent==='0 min','El contador CJD de cero minutos es válido');
 const cursorMove={pointerId:1,pointerType:'touch',clientX:42,clientY:100,target:{}};
 viewport.onpointerdown(cursorMove);
 viewport.onpointermove({...cursorMove,clientX:110});
 viewport.onpointerup(cursorMove);
 check(overlay.innerHTML.includes('PV · 40 °C')&&overlay.innerHTML.includes('SV · 45 °C'),'El dedo mueve el punto a una lectura registrada');
 check($('firing-chart-history-step').textContent==='2 / 3'&&$('firing-chart-history-segment-time').textContent==='59 s','Usa el inicio observado del tramo para el tiempo transcurrido');
 check($('firing-chart-history-cjd').textContent==='7 min','Muestra el contador CJD de la misma lectura, separado del reloj');
 details=[f];
 renderEnlargedChart();
 check(historyCursor.seconds===60,'El cursor conserva su tiempo cuando se vuelve a dibujar la gráfica');
 const mouse={...cursorMove,pointerType:'mouse',button:0};
 viewport.onpointerdown({...mouse,clientX:110});
 viewport.onpointermove(mouse);
 viewport.onpointerup(mouse);
 check(historyCursor.seconds===0,'También se puede arrastrar el punto con el ratón');
 enlargedChart='deviation-chart';renderEnlargedChart();
 check(!$('firing-chart-history').hidden&&overlay.innerHTML.includes('PV − SV')&&overlay.innerHTML.includes('>0 °C<'),'La desviación ampliada muestra el cursor en cero si PV y SV coinciden');
 check(!$('deviation-chart').innerHTML.includes('history-cursor'),'El cursor de desviación solo aparece en la gráfica ampliada');
 viewport.onpointerdown(mouse);
 viewport.onpointermove({...mouse,clientX:viewport.clientWidth-28});
 viewport.onpointerup(mouse);
 const deltaY=historyCursor.geometry.y(-5);
 check(historyCursor.seconds===60&&overlay.innerHTML.includes('>-5 °C<')&&overlay.innerHTML.includes('cy="'+deltaY+'"'),'El ratón coloca el punto sobre la desviación con su signo');
 check($('firing-chart-history-time').textContent==='1 min','La cabecera muestra el instante de la lectura de desviación');
 details=[{...f,points:[[0,20,null,0],[30,40,35,0,4],[60,40,45,1,7]]}];
 renderHistoryChart();
 viewport.onpointerdown(cursorMove);
 viewport.onpointerup(cursorMove);
 check(historyCursor.seconds===30&&overlay.innerHTML.includes('>+5 °C<')&&$('firing-chart-history-cjd').textContent==='4 min',
  'El toque selecciona una desviación registrada, omite lecturas sin SV y muestra el signo positivo');
 details=[{...f,points:[[0,20,null,0]]}];renderHistoryChart();
 check($('firing-chart-history').hidden&&!viewport.innerHTML.includes('history-cursor'),'No hay cursor si ninguna lectura permite calcular la desviación');
 details=[f];renderHistoryChart();
 chartDialog.open=false;enlargedChart=null;
 const domain=()=>el=>el.innerHTML.match(/data-time-max="([^"]+)"/)[1];
 check(+domain()($('history-chart'))===30&&+domain()($('deviation-chart'))===1,'La desviación usa tiempo registrado con el programa visible');
 check($('history-chart').innerHTML.includes('>T1<')&&$('history-chart').innerHTML.includes('>T2<'),'etiquetas visibles, incluido tramo inicial/breve');
 check($('deviation-chart').innerHTML.includes('Desviación registrada'),'nombre accesible de desviación');
 check($('deviation-legend').innerHTML.includes('Cocción &lt;uno&gt;'),'leyenda de desviación segura');
 check($('history-chart').innerHTML.includes('PAUSA observada'),'sombreado por estado');
 check($('history-marker-key').innerHTML.includes('1 s'),'tiempo completo del tramo breve');
 check(historyPoints(f,r=>r.pv).some(p=>Number.isNaN(p[0])),'corte en huecos');
 check($('history-segments').innerHTML.includes('<td>10 min</td>')&&$('history-segments').innerHTML.includes('61 min 7 s'),'El observado se expresa en minutos y segundos');
 check($('history-segments').innerHTML.includes('<td>3</td><td>60 → 80 °C</td><td>10 min</td><td>—</td>'),
  'Los tramos programados conservan sus temperaturas y su duración aunque no tengan lecturas');
 check($('history-segments').innerHTML.includes('Media firmada PV − SV: -2'),'desviación firmada');
 $('show-program').checked=false;renderHistoryChart();
 check(domain()($('history-chart'))===domain()($('deviation-chart')),'escala compartida sin programa');
 check(domain()($('history-chart'))<30,'escala cambia con programa oculto');
 const live={...f,snapshot:snapshot.map((s,i)=>({...s,minutes:i===0?636:0})),points:[[0,20,20,0],[44*60,40,45,0]]};
 details=[live];$('show-program').checked=true;
 $('history-chart').clientWidth=$('deviation-chart').clientWidth=1600;
 renderHistoryChart();
 check(+domain()($('history-chart'))===636&&+domain()($('deviation-chart'))===50,'44 minutos se dibujan en una escala de 50 minutos, aun con un programa de 10,6 h');
 check($('deviation-chart').innerHTML.includes('viewBox="0 0 1576 220"'),'El trazado usa todo el ancho disponible');
 $('history-chart').clientWidth=$('deviation-chart').clientWidth=360;
 setWidth('history-detail',360);
 check($('deviation-chart').innerHTML.includes('viewBox="0 0 336 220"'),'El trazado se adapta al cambiar el ancho');
 details=[live,{...live,id:'f2',points:[[0,20,20,0],[90*60,40,45,0]]}];renderHistoryChart();
 check(+domain()($('deviation-chart'))===90,'Una comparación usa la mayor duración registrada en las series superpuestas');
 const starts=$('history-marker-key').innerHTML;
 check(starts.indexOf('Tramo 1</strong>')>=0&&starts.indexOf('series-1')>starts.indexOf('series-0')&&
  starts.indexOf('series-1')<starts.indexOf('Tramo 2</strong>'),'Los inicios de ambas cocciones se agrupan por tramo');
 const closed={...live,ended_at:'2026-11-16T00:02:26Z',points:[[0,20,20,0],[50546,40,45,0]]};
 details=[closed];renderHistoryChart();
 check(Math.abs(+domain()($('history-chart'))-50546/60)<1e-8,'Cocción cerrada termina en la última lectura');
 check($('history-chart').innerHTML.includes('14 h 2 min'),'Límite legible para duraciones largas');
 check($('history-marker-key').innerHTML.includes('Inicios observados de tramo'),'La leyenda identifica inicios de tramo');
 renderLiveReadings(30,[[600,20,22,0],[1800,40,41,1]]);
 check(+domain()($('live-chart'))===30&&$('live-chart').innerHTML.includes('Ahora'),'Ventana en directo fija hasta ahora');
 check(($('live-chart').innerHTML.match(/<polyline/g)||[]).length===4,'Los cortes de comunicación separan cada línea');
 details=[f];
 $('show-segments').checked=false;$('show-events').checked=false;renderHistoryChart();
 check(!$('history-chart').innerHTML.includes('>T1<'),'ocultar segmentos');
 check(!$('history-chart').innerHTML.includes('PAUSA observada'),'ocultar pausa con eventos');
 details=[f,{...f,id:'f2',name:'Segunda',statistics:{...stats,continuity_percent:90}}];renderStatistics();
 check($('history-segments').innerHTML.includes('61 min 7 s'),'La comparación también muestra minutos y segundos');
 check($('history-statistics').innerHTML.includes('width="90"'),'continuidad absoluta 0–100');
 check($('history-statistics').innerHTML.includes('Δ +10 puntos porcentuales'),'diferencias respecto a primera');
 check(!$('history-statistics').innerHTML.includes('style='),'estilos compatibles con CSP');
 details=[f];detailID='f1';firingDirty=true;$('firing-name').value='Nombre editado';$('firing-notes').value='Borrador sin guardar';
 await setData({...f,ended_at:'2026-11-15T10:02:00Z',status:'ended',samples:3});
 await refreshOpenFiring();
 check(details[0].samples===3,'detalle abierto actualizado hasta cierre');
 check($('firing-notes').value==='Borrador sin guardar'&&$('firing-name').value==='Nombre editado','borrador preservado');
 check(!$('delete-firing').disabled,'cierre observado habilita eliminar');
 state={mode:'simulator',online:true,state:0,memory:1,step:1,minutes:0,pv:20,sv:20,memories:{1:snapshot}};$('editor-view').hidden=true;
 await setData(state);await setEventFailure(true);page='control';await refresh();
 check($('activity-content').hidden&&countActivityRequests()===0,'Panel plegado al abrir, sin consultar eventos');
 $('toggle-activity').onclick();
 check(!$('activity-content').hidden&&$('toggle-activity')['aria-expanded']==='true','Vuelve a mostrar los eventos');
 check(countActivityRequests()===1,'Consulta los eventos en cuanto se abre la actividad');
 check(state.online,'fallo de eventos no falsea conexión RTU');
 check($('connection').title.includes('Simulador'),'modo simulado explícito');
 $('toggle-activity').onclick();
 check($('activity-content').hidden&&$('toggle-activity')['aria-expanded']==='false','Oculta el contenido y deja el botón disponible');
 await refresh();
 check(countActivityRequests()===1,'Se omite la consulta de actividad mientras está oculta');
 check(segmentDuration(3660)==='61 min'&&segmentDuration(3667)==='61 min 7 s'&&segmentDuration(35)==='35 s','Duración real en minutos y segundos, incluidas las cocciones largas');
 page='history';firingDirty=false;
 const delayedList=delayHistoryResponse();
 const loadingList=loadHistory();
 check(!$('history-loading').hidden&&$('refresh-history').disabled,'La espera de la lista se anuncia antes de recibir datos');
 delayedList.resolve([f]);
 await loadingList;
 check($('history-loading').hidden&&$('firings').innerHTML.includes('Cocción &lt;uno&gt;'),'Al terminar aparecen las cocciones y se retira el aviso');
 const delayedFailure=delayHistoryResponse();
 const failedList=loadHistory();
 delayedFailure.reject(Error('No disponible'));
 await failedList.catch(()=>{});
 check($('history-loading').hidden&&!$('history-load-error').hidden
   &&$('history-load-error').textContent.includes('Actualizar'),'Tras un fallo se ofrece actualizar en lugar de dejar visible la carga');
 window.scrollY=245;
 window.scrollTo=(x,y)=>{window.scrollY=y;};
 $('history-list').hidden=false;
 const delayedDetail=delayHistoryResponse();
 const loadingDetail=showFiring(['f1']);
 check(!$('firing-loading').hidden&&$('firing-loading-text').textContent.includes('detalle'),'El detalle anuncia su carga');
 delayedDetail.resolve(f);
 await loadingDetail;
 check($('firing-loading').hidden,'El indicador del detalle se retira cuando aparece la gráfica');
 check($('history-list').hidden&&!$('back-history').hidden&&window.scrollY===0,'El detalle individual se abre en una vista propia');
 check($('temperature-section').open&&!$('deviation-section').open&&!$('photos-section').open
  &&!$('results-section').open&&!$('segments-section').open&&!$('events-section').open,'El detalle abre solo la temperatura');
 check(!$('photos-section').hidden&&!$('firing-form').hidden,'La cocción en curso permite editar observaciones sin foto');
 await $('back-history').onclick();
 check(!$('history-list').hidden&&$('history-detail').hidden&&window.scrollY===245,'Volver del detalle recupera la posición');
 await setData(f);
 selectedFirings=new Set(['f1','f2']);
 await showFiring(['f1','f2']);
 check($('history-list').hidden&&!$('back-history').hidden&&$('temperature-section').open
  &&!$('deviation-section').open&&!$('results-section').open&&!$('segments-section').open,'La comparación abre solo la temperatura');
 check(!$('show-segments').checked,'La comparación comienza sin marcas de tramo');
 $('deviation-section').open=true;
 $('deviation-section').ontoggle();
 $('back-history').onclick();
 check(!$('history-list').hidden&&$('history-detail').hidden&&selectedFirings.size===2,'Volver conserva las cocciones seleccionadas');
 await showFiring(['f1','f2']);
 check(!$('deviation-section').open,'Una nueva comparación restablece los desplegables');
 return 'Comprobaciones del historial, escala registrada y ancho adaptable superadas';`;
 const stubs={document,window,sessionStorage,AbortController,fetch,delayHistoryResponse,
  location:{origin:'http://127.0.0.1:8080'},
  ResizeObserver:class{constructor(callback){this.callback=callback;}observe(el){resizes.set(el.id,this.callback);}},
  Option:class{constructor(text,value){this.text=text;this.value=value;}},
  getComputedStyle:()=>({paddingLeft:'12px',paddingRight:'12px'}),
  setWidth:(id,width)=>resizes.get(id)([{contentRect:{width}}]),
  cancelAnimationFrame(){},setInterval(){},setTimeout(){},clearTimeout(){},
  setData:data=>{responseData=data;},setEventFailure:fail=>{failEvents=fail;},countActivityRequests:()=>activityRequests
 };
 return await new Function(...Object.keys(stubs),`return (async()=>{${body}})();`)(...Object.values(stubs));
}
