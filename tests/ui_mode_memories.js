/* Pruebas ejecutables con V8: runModeMemoryUITests(codigoApp).
   DOM y HTTP simulados, con el código real de renderizado y cambios de modo. */
async function runModeMemoryUITests(source) {
 const elements=new Map();
 const listeners=new Map();
 const svgViews=new Map();
 function element(id){
  if(!elements.has(id))elements.set(id,{
   id,value:'',hidden:id==='editor-view',open:false,innerHTML:'',textContent:'',dataset:{},
   clientWidth:id==='program-chart'||id.startsWith('mini-')?320:0,
   parentElement:{},attributes:{},classList:{toggle(){}},add(){},append(...children){for(const child of children)child.parentElement=this;},replaceChildren(...options){this.options=options;this.value=options[0]?.value??'';},addEventListener(type,listener){if(id==='oven-draft-dialog'&&type==='close')this.onDraftClose=listener;},setAttribute(name,value){this.attributes[name]=value;},getAttribute(name){return this.attributes[name];},
   querySelector(selector){
    if(selector==='.chart-mini')return element('mini-sim');
    if(selector==='svg'&&this.innerHTML.includes('<svg'))return {setAttribute:(name,value)=>svgViews.set(id,value)};
    return null;
   },querySelectorAll(){return [];},
   focus(){this.focused=true;},
   reportValidity(){return true;},showModal(){this.open=true;},close(value){this.open=false;this.returnValue=value;this.onDraftClose?.();}
  });
  return elements.get(id);
 }
 const rowClasses=new Map();
 const row={dataset:{controlStep:'1'},querySelector:()=>({}),setAttribute(){},removeAttribute(){},
  classList:{toggle:(name,active)=>rowClasses.set(name,active)}};
 const document={addEventListener(){},
  getElementById:element,
  querySelector(selector){return ['.topbar','.brand'].includes(selector)?element(selector):null;},
  querySelectorAll(selector){
   if(selector==='[data-control-step]')return [row];
   return selector==='dialog[open]'?[...elements.values()].filter(e=>e.open):[];
  }
 };
 const window={addEventListener(type,listener){listeners.set(type,listener);}};
 const stored=new Map();
 const sessionStorage={getItem:key=>stored.get(key)||'',setItem:(key,value)=>stored.set(key,value)};
 const calls=[];
 const responses=[];
 function request(path){
  let resolveResponse,rejectResponse;
  const body=new Promise((resolve,reject)=>{resolveResponse=resolve;rejectResponse=reject;});
  responses.push({path,body});
  return {resolve:resolveResponse,reject:rejectResponse};
 }
 const accessBodies=[],ovenBodies=[];
 async function fetch(path,options){
  calls.push(path);
  if(path.startsWith('/api/access/'))accessBodies.push(JSON.parse(options.body));
  if(path==='/api/oven-settings')ovenBodies.push(JSON.parse(options.body));
  const response=responses.shift();
  if(!response||response.path!==path)throw Error('Petición inesperada: '+path);
  const data=await response.body;
  return {ok:true,status:200,json:async()=>data};
 }
 const body=source.replace(/\ninit\(\);\s*$/,'\n')+`
 function check(condition,message){if(!condition)throw Error(message);}
 const curve=(initial,target,minutes)=>Array.from({length:20},(_,i)=>({
  temperature:i===0?initial:target,minutes:i===0?minutes:0
 }));
 const simCurve=curve(25,130,18), physicalCurve=curve(88,780,42);
 const simProfile={id:'sim',name:'Curva del simulador',notes:'',segments:simCurve};
 const physicalProfile={id:'physical',name:'Curva del programador',notes:'',segments:physicalCurve};
 const simulator={mode:'simulator',mode_generation:0,port:null,online:true,memory:4,state:0,step:1,pv:34,sv:34,
  physical_usb_supported:true,serial_ports:['/dev/ttyUSB0'],memories:{4:simCurve},version:'test'};
 const physical={...simulator,mode:'physical',mode_generation:1,port:'/dev/ttyUSB0',pv:88,sv:88,memories:{4:physicalCurve}};
 const awaitingUSB={...physical,online:false,memory:null,state:null,step:null,pv:null,sv:null,memories:{}};
 const gridIds=['memories'];
 function checkGrids(present,absent){
  for(const id of gridIds){
   const html=$(id).innerHTML;
   check(html.includes(present)&&!html.includes(absent),'Origen incorrecto en '+id);
  }
 }
 function startsAt(id,temperature){
  return new RegExp('Inicio C01[^<]* · 0 min · '+temperature+' °C').test($(id).innerHTML);
 }
 async function receiveState(snapshot){
  request('/api/state?view=web').resolve(snapshot);
  await refresh({events:false});
 }

 await receiveState({...simulator,dedicated_oven:true});
 check($('control-empty-library').hidden&&$('run').disabled,'El aviso espera a que se cargue la biblioteca');
 request('/api/profiles').resolve([]);
 await loadProfiles();
 check(!$('control-empty-library').hidden&&$('run').disabled,'La biblioteca vacía indica cómo habilitar Iniciar');
 request('/api/profiles').resolve([simProfile]);
 await loadProfiles();
 check($('control-empty-library').hidden&&!$('run').disabled,'Un simulador dedicado permite iniciar al tener una curva');
 await receiveState({...awaitingUSB,dedicated_oven:true});
 check($('run').disabled,'Sin lectura física confirmada, Iniciar permanece bloqueado');
 check($('modbus-last-reading').textContent==='Sin lecturas previas','El aviso distingue un horno que todavía no ha comunicado');
 await receiveState({...physical,dedicated_oven:true,timestamp:'2027-01-01T10:00:00Z'});
 check(!$('run').disabled,'Iniciar se habilita cuando se recupera la lectura física');
 page='curves';
 profiles=[simProfile,physicalProfile];state=simulator;renderProfileList();renderCurveSelect();
 checkGrids('Curva del simulador','Curva del programador');
 function checkProgramEmpty(){
  check($('program-card').hidden&&$('program-table-card').hidden&&!$('program-chart').innerHTML
   &&!$('control-segments').innerHTML&&!$('program-metrics').innerHTML,'Sin curva seleccionada, la vista de programa está vacía');
 }
 checkProgramEmpty();
 check($('step').textContent==='—','Sin una cocción ni un programa seleccionado, no se muestra un tramo activo');
 check($('control-library').dataset.awaitingCurve==='true','El selector vacío queda resaltado');
 check(startsAt('mini-sim',34),'PV inicial confirmada en la biblioteca');
 const savedLibrary=$('profile-list').innerHTML;
 check(!savedLibrary.includes('Sin descripción'),'Las descripciones vacías se omiten');
 check($('profile-count').textContent==='2 curvas en la biblioteca','El contador indica el total de la biblioteca');
 $('profile-search').hidden=true;
 $('toggle-profile-search').onclick();
 check(!$('profile-search').hidden&&$('profile-search').focused&&$('toggle-profile-search').getAttribute('aria-expanded')==='true',
  'Buscar muestra y enfoca el filtro');
 $('profile-search').value='SIMULADOR';
 $('profile-search').oninput();
 check(!$('profile-list').innerHTML.includes(physicalProfile.name)&&$('profile-list').innerHTML.includes(simProfile.name),'Buscar filtra la biblioteca');
 $('toggle-profile-search').onclick();
 check($('profile-search').hidden&&!$('profile-search').value&&$('profile-list').innerHTML===savedLibrary,'Cerrar Buscar restaura todas las curvas');

 check($('control-curve').options.map(o=>o.value).join(',')===',sim,physical','Ofrece toda la biblioteca incluso si todavía no está cargada');
 $('control-curve').value='physical';$('control-curve').onchange();
 check($('program-chart').innerHTML.includes('780 °C')&&$('desktop-curve-value').textContent==='Curva del programador','Previsualiza una curva sin cargarla');
 openLoad(simProfile);
 await receiveState({...simulator,scheduled_start:{id:'s',memory:4,start_at:'2030-01-01T10:00:00Z'}});
 check($('load-choices').innerHTML.includes('Reservada para')&&$('load-choices').innerHTML.includes('value="4" required disabled')
   &&!$('load-choices').innerHTML.includes('value="3" required disabled'),'Proteger M4 en el diálogo ya abierto');
 await receiveState(simulator);
 check(!$('load-choices').innerHTML.includes('Reservada para'),'Liberar memoria al cancelar');
 windowPointer('pointerdown',$('connection-mode'));
 const pollBeforeSwitch=request('/api/state?view=web');
 const stalePoll=refresh({events:false});
 request('/api/commands').resolve({state:awaitingUSB,message:'Modo físico seleccionado'});
 request('/api/state?view=web').resolve(awaitingUSB);
 await command('set_mode',{mode:'physical',port:'/dev/ttyUSB0'});
 pollBeforeSwitch.resolve(simulator);
 await stalePoll;
 check($('connection-mode').value==='/dev/ttyUSB0','Una lectura anterior no deshace el cambio de origen');
 checkGrids('Esperando lectura','Curva del simulador');
 check($('control-curve').value==='','Se borra la selección de arranque del otro origen');
 check(!$('load-dialog').open,'Se cierra la carga de memoria del origen anterior');
 check(!$('program-title').textContent,'Se retira el título anterior mientras se lee USB');
 check(!$('program-summary').textContent.includes('130 °C'),'Se retira el resumen anterior mientras se lee USB');
 check(!$('program-chart').innerHTML.includes('130 °C')&&!$('control-segments').innerHTML,'Se retiran la gráfica y la tabla anteriores');
 check(startsAt('mini-sim',25)&&!startsAt('mini-sim',34),'La miniatura vuelve a una referencia de 25 °C mientras espera USB');
 check(/referencia/i.test($('mini-sim').innerHTML),'La miniatura identifica el inicio de 25 °C como referencia');

 await receiveState(physical);
 checkGrids('Curva del programador','Curva del simulador');
 checkProgramEmpty();
 $('control-curve').value='physical';$('control-curve').onchange();
 check(!$('program-card').hidden&&!$('program-table-card').hidden,'La selección hace visible la vista de programa');
 check($('control-library').dataset.awaitingCurve==='false','El resaltado se retira al seleccionar');
 check($('program-title').textContent===physicalProfile.name&&!$('control-segments').innerHTML.includes('C01 ·'),'El título identifica la curva y el primer tramo solo muestra temperatura');
 $('toggle-program-chart').onclick();
 check($('program-chart-panel').hidden&&!$('program-table').hidden&&$('toggle-program-chart').getAttribute('aria-expanded')==='false',
  'Ocultar la gráfica mantiene la tabla visible');
 $('toggle-program-table').onclick();
 check($('program-table').hidden&&$('program-chart-panel').hidden&&$('program-metrics').innerHTML.includes('780 °C'),
  'Las métricas siguen visibles con las dos secciones cerradas');
 $('toggle-program-chart').onclick();
 check(!$('program-chart-panel').hidden&&$('program-table').hidden&&$('toggle-program-chart').getAttribute('aria-expanded')==='true',
  'La gráfica se vuelve a abrir por separado');
 $('toggle-program-table').onclick();
 check($('program-metrics').innerHTML.includes('♨︎')&&$('program-metrics').innerHTML.includes('◷')
  &&$('program-metrics').innerHTML.includes('780 °C máx.')&&$('program-metrics').innerHTML.includes('42 min'),
 'Usa las mismas píldoras de temperatura y duración que Mis curvas');
 check(/viewBox="0 0 [0-9]+ 200"/.test($('program-chart').innerHTML),'La gráfica de control usa la altura de Mis curvas');
 check($('program-chart').innerHTML.includes('780 °C')&&!$('program-chart').innerHTML.includes('130 °C'),'La gráfica contiene el programa físico');
 check($('control-segments').innerHTML.includes('42 min')&&!$('control-segments').innerHTML.includes('18 min'),'Se muestran los tramos del programa físico');
 const shortProgram=Array.from({length:20},(_,i)=>({
  temperature:i===0?25:i<=17?200:0,minutes:i<17&&i!==8?5:0
 }));
 state={...physical,state:1,active_firing:'termoformado',active_program:shortProgram,step:1};
 renderProgram();
 check($('step').textContent==='1 / 17','El tramo actual usa el total del programa activo');
 state={...state,step:17};renderProgram();
 check($('step').textContent==='17 / 17','El último tramo coincide con el total');
 const programmedRows=$('control-segments').innerHTML;
 check((programmedRows.match(/data-control-step=/g)||[]).length===17
  &&programmedRows.includes('data-control-step="17"')
  &&programmedRows.includes('data-control-step="9"'),'La tabla termina en el último tramo de la gráfica y conserva la numeración');
 state={...physical,step:20,completed_firing:{memory:4,program:shortProgram}};
 renderProgram();
 check($('step').textContent==='—','Una cocción finalizada carece de tramo activo');
 state={...physical,step:2};renderProgram();
 check($('step').textContent==='—','Parado ignora el último tramo leído incluso con una curva seleccionada');
 state=physical;renderProgram();
 check(startsAt('mini-sim',88),'La miniatura recalcula C01 con la PV del programador');
 check($('profile-list').innerHTML===savedLibrary,'La biblioteca común conserva sus curvas');

 await receiveState({...physical,online:false});
 check(startsAt('program-chart',25)&&!startsAt('program-chart',88),'Con memoria conocida y sin conexión, Control parte de 25 °C');
 check($('program-summary').hidden&&!$('program-summary').textContent,'Control omite la etiqueta de referencia');
 check(!$('modbus-info').hidden&&$('connection-message').textContent==='Sin comunicación con el programador','Aviso breve de Modbus');
 $('modbus-help').hidden=false;
 await receiveState({...physical,online:false,error:'Sincronizando',modbus_diagnosis:{reason:'usb_missing',detail:'Puerto ausente'}});
 check(!$('modbus-help').hidden&&$('modbus-detail').textContent==='Puerto ausente'&&$('modbus-causes').textContent.includes('USB'),
  'Los reintentos mantienen el diagnóstico abierto');
 await receiveState({...physical,online:false,modbus_diagnosis:{reason:'no_response',detail:'Sin respuesta'}});
 check($('connection-message').textContent==='Sin comunicación con el programador'&&$('modbus-causes').textContent.includes('RS485'),
  'Si cambia la causa se actualiza solo el detalle');
 check($('pv').textContent==='—','La referencia no se muestra como lectura de PV');
 await receiveState({...physical,online:false,timestamp:'2027-01-01T10:00:00Z'});
 check($('modbus-last-reading').textContent.includes('PV 88 °C · SV 88 °C · Tramo 1')&&
       $('modbus-last-reading').textContent===$('transport-last-reading').textContent,
  'El icono y el aviso comparten la última lectura válida, separada de los datos en directo');
 await receiveState({...physical,pv:0,sv:0});
 check($('connection-error').hidden&&$('modbus-help').hidden,'La reconexión cierra el aviso y el detalle');
 check(startsAt('program-chart',0)&&startsAt('mini-sim',0),'Una lectura confirmada de 0 °C sustituye la referencia');
 await receiveState({...physical,pv:73,sv:73});
 check(startsAt('program-chart',73)&&startsAt('mini-sim',73),'Una nueva PV actualiza ambas vistas en la misma conexión');
 check(!$('run').hidden&&$('pause').hidden&&$('resume').hidden&&$('stop').hidden,'Parado solo muestra Iniciar');
 const running={...physical,state:1,active_firing:'ensayo',active_program:physicalCurve,pv:89,sv:130};
 await receiveState(running);
 check($('control-library').hidden&&$('program-title').textContent==='Curva del programador'
  &&$('program-metrics').innerHTML.includes('780 °C'),'Al ocultar el selector se conserva el nombre de la curva activa con sus métricas');
 check($('run').hidden&&!$('pause').hidden&&$('resume').hidden&&!$('stop').hidden,'En marcha solo muestra Pausar y Parar');
 check(startsAt('program-chart',88)&&!startsAt('program-chart',89),'La cocción activa mantiene la C01 registrada');
 check(startsAt('mini-physical',88)&&$('mini-physical').innerHTML.includes('C01 registrada'),'La biblioteca muestra la C01 guardada en la sesión');
 check(startsAt('mini-sim',25)&&$('mini-sim').innerHTML.includes('referencia'),'Un perfil ajeno no hereda la PV de la cocción activa');
 const viewer=$('firing-chart-viewport');
 viewer.clientWidth=360;viewer.clientHeight=600;
 await receiveState({...running,minutes:3,segment_run_seconds:{4:{1:241}}});
 $('program-chart').onclick();
 check($('firing-chart-dialog').open&&!$('firing-chart-live').hidden,'La gráfica activa se amplía con los indicadores en directo');
 check($('firing-chart-step').textContent==='1 / 1'&&$('firing-chart-state-label').textContent==='FUNCIONANDO',
  'El visor refleja el tramo y estado del horno');
 check($('firing-chart-time').textContent==='4 min 1 s'&&$('firing-chart-cjd').textContent==='3 min'&&!$('firing-chart-progress').hidden,
  'El visor distingue el reloj del servidor del contador CJD y conserva el progreso');
 check(viewer.innerHTML.includes('PV 89 °C')&&viewer.innerHTML.includes('SV 130 °C'),
  'Junto al punto se muestran PV y SV');
 setChartView(2,20,25);
 await receiveState({...running,minutes:4,pv:99,sv:140,segment_run_seconds:{4:{1:302}}});
 check(viewer.innerHTML.includes('PV 99 °C')&&viewer.innerHTML.includes('SV 140 °C')
  &&$('firing-chart-time').textContent==='5 min 2 s'&&$('firing-chart-cjd').textContent==='4 min',
  'El punto y el reloj se actualizan con una nueva lectura');
 check(svgViews.get(viewer.id)==='20 25 180 300','Una lectura conserva el zoom y el desplazamiento');
 await receiveState({...running,state:2,pv:240,minutes:4,segment_run_seconds:{4:{1:302}},memories:{4:curve(200,780,42)}});
 check($('run').hidden&&$('pause').hidden&&!$('resume').hidden&&!$('stop').hidden,'En pausa solo muestra Reanudar y Parar');
 check($('step').textContent==='1 / 1','Una pausa conserva el tramo activo');
 check($('firing-chart-state-label').textContent==='PAUSADO'&&$('firing-chart-time').textContent==='5 min 2 s'
  &&$('firing-chart-cjd').textContent==='4 min','El visor conserva la última duración acumulada y el contador en pausa');
 check(startsAt('mini-physical',88),'Una pausa y una lectura posterior no cambian la C01 registrada');
 await receiveState({...running,online:false,minutes:4,segment_run_seconds:{4:{1:302}}});
 check($('pause').disabled&&$('stop').disabled,'Un corte bloquea los mandos visibles');
 check(startsAt('program-chart',88)&&!startsAt('program-chart',25),'Un corte durante la cocción conserva la C01 observada');
 check($('firing-chart-state-label').textContent==='SIN COMUNICACIÓN'&&!viewer.innerHTML.includes('chart-point-label')
  &&$('firing-chart-time').textContent==='—'&&$('firing-chart-cjd').textContent==='—',
  'Sin conexión se retira la etiqueta de lectura y se informa del estado');
 check(startsAt('mini-physical',88),'Mis curvas conserva la C01 registrada durante un corte');
 await receiveState(physical);
 check(!$('firing-chart-dialog').open,'Al parar se cierra la vista en directo');
 check(startsAt('mini-sim',88),'En reposo la biblioteca vuelve a mostrar la vista previa con PV');

 const staleUSB=request('/api/state?view=web');
 const usbPoll=refresh({events:false});
 const resumedSimulator={...simulator,mode_generation:2,pv:31,sv:31};
 $('schedule-firing-dialog').showModal();
 windowPointer('pointerdown',$('connection-mode'));
 request('/api/commands').resolve({state:resumedSimulator,message:'Simulador activado'});
 request('/api/state?view=web').resolve(resumedSimulator);
 await command('set_mode',{mode:'simulator'});
 staleUSB.reject(Error('Fallo de la consulta del origen anterior'));
 await usbPoll;
 check(state.online&&$('connection-mode').value==='simulator','Un fallo HTTP anterior no oculta el nuevo estado conectado');
 checkGrids('Curva del simulador','Curva del programador');
 check(!$('schedule-firing-dialog').open,'Se cierra la programación del origen anterior');
 checkProgramEmpty();
 check(startsAt('mini-sim',31),'Se recupera C01 con la PV del simulador');
 check(calls.filter(path=>path==='/api/commands').length===2,'No se enviaron otras órdenes al cambiar de modo');
 const stablePort='/dev/serial/by-id/usb-ftdi-identificador-largo-para-prueba';
 const startAt=new Date(2099,11,3,0,0).toISOString();
 const scheduled={id:'inicio',source:stablePort,memory:4,start_at:startAt};
 await receiveState({...resumedSimulator,serial_ports:[stablePort],inactive_scheduled_starts:[scheduled],
  connection_prompt:{id:'usb-disponible',kind:'physical_available',port:stablePort}});
 check($('inactive-schedules').textContent.includes('USB 1')&&!$('inactive-schedules').textContent.includes('/dev/'),'Aviso inactivo con etiqueta corta');
 check($('connection-prompt-switch').className==='button accent'&&$('connection-prompt-switch').textContent==='Pasar a USB 1','Verde al pasar del simulador a USB');
 await receiveState({...physical,port:stablePort,serial_ports:[stablePort],connection_prompt:{id:'usb-no-disponible',kind:'physical_unavailable',port:stablePort}});
 check($('connection-prompt-keep').className!=='button accent'&&$('connection-prompt-switch').className==='button secondary','Neutral al pasar de USB al simulador');
 await receiveState({...physical,port:stablePort,serial_ports:[stablePort],scheduled_start:scheduled});
 check(!$('scheduled-start').hidden&&$('start-summary').textContent.includes('USB 1 · Memoria 4')&&$('start-summary').textContent.endsWith('00:00'),'Fecha y hora en el resumen de programación');
 check($('program-chart').innerHTML.includes('780 °C'),'Una cocción programada conserva la gráfica sin seleccionar una curva');
 check(!$('start-summary').textContent.includes('/dev/')&&$('start-countdown').textContent.startsWith('Faltan'),'Resumen corto y cuenta atrás en su propia línea');
 await receiveState({...physical,scheduled_start:{...scheduled,start_at:new Date(Date.now()+45000).toISOString()}});
 check($('start-countdown').textContent==='Faltan 1 min','Cuenta atrás sin cero horas');
 await receiveState({...physical,scheduled_start:{...scheduled,needs_confirmation:true}});
 check($('state-text').textContent==='POR CONFIRMAR'&&$('start-countdown').textContent.includes('Confirma'),'Reinicio pendiente de confirmación, sin cuenta atrás');
 const completion={id:'ensayo',memory:4,program:physicalCurve};
 await receiveState(running);
 $('program-chart').onclick();
 await receiveState({...physical,step:20,completed_memory:4,completed_firing:completion});
 check($('firing-chart-dialog').open&&$('firing-chart-state-label').textContent==='FINALIZADO'
  &&$('firing-chart-step').textContent==='—','Una finalización mantiene el gráfico completo con el estado final');
 check($('state-text').textContent==='FINALIZADO'&&$('run').textContent==='OK'&&!$('run').disabled,'Fin confirmado con botón OK');
 check($('program-chart').innerHTML.includes('stroke="#11a77c"')&&rowClasses.get('segment-completed'),'Gráfica y tramo en verde');
 request('/api/commands').resolve({state:physical,message:'Fin de cocción confirmado.'});
 request('/api/state?view=web').resolve(physical);
 await $('run').onclick();
 check($('state-text').textContent==='PARADO'&&$('run').textContent==='▶ Iniciar','OK devuelve el panel a reposo');
 checkProgramEmpty();
 let sent,confirmation='';
 command=async(operation,payload)=>{sent={operation,payload};};
 confirmAction=async(title,message)=>{confirmation=message;return true;};
 const otherCurve=curve(25,700,25);
 await receiveState({...physical,memories:{2:physicalCurve,4:otherCurve}});
 $('control-curve').value='physical';
 await prepareFiring();
 check(sent.operation==='run_library'&&sent.payload.memory===2&&!confirmation.includes('Se sustituirá'),
 'Reutiliza otra memoria si la curva ya está cargada');
 $('control-curve').value='sim';
 await prepareFiring();
 check(sent.payload.profile_id==='sim'&&sent.payload.memory===4&&sent.payload.expected_memory===otherCurve,
 'El arranque usa la memoria 4 si hace falta cargar y verifica su contenido');
 check(confirmation.includes('Se sustituirá el programa de la memoria 4'),'Advierte qué memoria se sustituirá');
 confirmAction=async(title,message,options)=>options?.allowSchedule?'schedule':true;
 chooseFiringTime=async()=>new Date(2099,11,5,10,0);
 await prepareFiring();
 check(sent.operation==='schedule_start'&&sent.payload.memory===4,'La programación usa la misma memoria de destino');

 $('control-curve').value='';
 sent=null;
 scheduleDialogChoice=async dialog=>{
  check(dialog===$('start-curve-dialog'),'Iniciar sin selección abre la ventana de curvas');
  const tiles=$('start-curve-choices').innerHTML;
  check((tiles.match(/class="radio-memory"/g)||[]).length===2&&tiles.includes('value="sim"')&&tiles.includes('value="physical"')
   &&tiles.includes('780 °C máx. · 42 min'),'La ventana ofrece toda la biblioteca con temperatura y duración');
  return 'cancel';
 };
 await $('run').onclick();
 check(!sent&&!$('control-curve').value,'Cancelar deja la selección vacía y no envía una orden');

 confirmAction=async()=>true;
 scheduleDialogChoice=async()=>{
  $('start-curve-choices').querySelector=selector=>selector==='input:checked'?{value:'sim'}:null;
  return 'continue';
 };
 await $('run').onclick();
 check($('control-curve').value==='sim'&&sent.operation==='run_library'&&sent.payload.memory===4,
 'La elección de la ventana se refleja en Control y continúa al arranque');
 page='history';
 const historic={id:'old-firing',name:'Hornada anterior',ended_at:'2026-12-01T10:00:00Z',snapshot:otherCurve};
 detailID=historic.id;details=[historic];
 await receiveState({...physical,memories:{2:physicalCurve,4:otherCurve}});
 sent=null;
 confirmAction=async(title,message)=>{
  check(title==='Repetir Hornada anterior'&&message.includes('programa guardado'),'Pide confirmación con el origen');
  return false;
 };
 await $('repeat-firing').onclick();
 check(!sent,'Cancelar la repetición no envía ninguna orden');
 confirmAction=async()=>true;
 await $('repeat-firing').onclick();
 check(sent.operation==='repeat_firing'&&sent.payload.firing_id===historic.id&&sent.payload.expected_program===otherCurve,
 'Repite la instantánea del historial y reutiliza su memoria');
 const previousOrder=sent;
 details=[{...historic,ended_at:null}];
 await $('repeat-firing').onclick();
 check(sent===previousOrder,'Una cocción abierta no se puede repetir');
 page='control';
 const firstPoll=request('/api/state?view=web');
 const retry=request('/api/state?view=web');
 const pendingEvents=request('/api/events');
 const polling=refresh();
 firstPoll.reject(new TypeError('conexión restablecida'));
 retry.resolve(physical);
 await polling;
 check(state.online&&activityPending,'El estado se recupera y no espera a una consulta lenta de eventos');
 await receiveState({...physical,pv:91});
 check(state.pv===91,'El estado sigue actualizándose con la actividad pendiente');
 pendingEvents.resolve([]);
 const broken=request('/api/state?view=web'),brokenRetry=request('/api/state?view=web');
 const brokenPoll=refresh({events:false});
 broken.reject(new TypeError('conexión interrumpida'));
 brokenRetry.reject(new TypeError('conexión interrumpida'));
 await brokenPoll;
 check($('connection').className==='header-connection unknown'&&$('mqtt-connection').className==='header-connection unknown'
  &&$('panel-connection').className==='header-connection offline'&&$('panel-last-contact').textContent.startsWith('Última comunicación:')
  &&$('run').disabled,'Un fallo HTTP deja ambos transportes sin confirmar, señala la caída del panel y bloquea los mandos');
 await receiveState({...physical,online:false,communication_status:'offline',mqtt:{enabled:true,connected:true,subscribed:true}});
 check($('connection').className==='header-connection offline'&&$('mqtt-connection').className==='header-connection online'
  &&$('panel-connection').className==='header-connection online',
  'Una pérdida Modbus confirmada se muestra independientemente de MQTT');
 await receiveState({...physical,mqtt:{enabled:true,connected:true,subscribed:true}});
 check($('connection').className==='header-connection online'&&$('mqtt-connection').className==='header-connection online',
  'Los indicadores se recuperan con una lectura válida');
 check(!calls.some(path=>path.startsWith('/api/access/')),'Una conexión local del navegador no genera accesos');
 window.crypto={getRandomValues:bytes=>bytes.fill(10)};
 request('/api/state?view=web').resolve({...physical,tailscale_client:true});
 request('/api/access/browser').resolve({registered:true});
 await refresh({events:false});
 await receiveState({...physical,tailscale_client:true});
 check(calls.filter(path=>path==='/api/access/browser').length===1,'El refresco no duplica el acceso web');
 check(accessBodies[0].session===sessionStorage.getItem('cjd-browser-session')&&accessBodies[0].session.length===32,
  'El navegador conserva el identificador de sesión aunque se recargue la página');
 reportedPanelAccess=false;nextPanelAccessAttempt=0;
 window.cjdAndroidSession='b'.repeat(32);
 request('/api/state?view=web').resolve({...physical,tailscale_client:true});
 request('/api/access/android').resolve({registered:true});
 await refresh({events:false});
 check(calls.filter(path=>path==='/api/access/browser').length===1&&accessBodies[1].session===window.cjdAndroidSession,
  'Android registra solo el acceso de la app');
 check(['connection','mqtt-connection','panel-connection'].every(id=>$(id).hidden),
  'El WebView conserva los indicadores de conexión nativos');
 const interrupted=request('/api/state?view=web'),retryFailed=request('/api/state?view=web');
 const lost=refresh({events:false});
 interrupted.reject(new TypeError('sin red'));
 retryFailed.reject(new TypeError('sin red'));
 await lost;
 check(state.server_unavailable&&$('pv').textContent==88&&$('run').disabled&&!canStartFiring(),
  'Android conserva la última lectura sin habilitar órdenes');
 const beforeWrite=calls.length;
 await api('profiles',{method:'POST',body:{}}).then(()=>{throw Error('Debía bloquear el envío');},()=>{});
 check(calls.length===beforeWrite,'Sin conexión no se envían cambios al servidor');
 await receiveState({...physical,pv:94});
 check(!state.server_unavailable&&$('pv').textContent==94&&!$('run').disabled,'La siguiente lectura desbloquea el panel');
 page='curves';
 window.cjdAndroidSession='';
 // The same editor opens from a saved reading, including slots without a library profile.
 {
  const oldEdit=editProfile,oldChoose=chooseMemoryTargets;
  state={...awaitingUSB,memory_source:'USB',last_memory_reads:{2:{segments:physicalCurve},3:{segments:simCurve}}};
  profiles=[physicalProfile];
  const tiles=memoryMarkup();
  check(tiles.includes('Editar curva')&&tiles.includes('Editar como nueva curva'),'Las lecturas guardadas se pueden editar');
  editProfile=async(p,id,origin)=>{selected=id;draft={...p,memoryOrigin:origin};};
  await editMemory(1);
  check(!draft,'Sin lectura guardada no se abre el editor');
  await editMemory(2);
  check(selected===physicalProfile.id&&draft.memoryOrigin.offline,'Se abre la curva vinculada sin Modbus');
  await editMemory(3);
  check(!selected&&draft.segments===simCurve,'Se abre una copia cuando la memoria no tiene perfil');
  state={...physical,memory_source:'USB',memory_updates_available:true,memories:{3:physicalCurve}};
  chooseMemoryTargets=async offer=>{
   check(!offer.available&&offer.targets.length===1,'Una copia sin conexión sigue requiriendo confirmación');
   const target=offer.targets[0];
   check(target.memory===3&&target.baseline===simCurve&&target.program===physicalCurve,'Conserva la referencia al reconectar');
   return {action:'sync',slots:[3]};
  };
  const modified={segments:curve(25,240,20)};
  await chooseProfileMemorySync(modified);
  check(modified.memory_origin.memory===3&&modified.memory_updates[0]===3,'Solo se propone la memoria abierta');
  editProfile=oldEdit;chooseMemoryTargets=oldChoose;showCurvesList();
 }
 const saved={...simProfile,name:'Guardada'};
 formProfile=()=>saved;
 chooseProfileMemorySync=async()=>({action:'library'});
 function beginEditing(){
  selected=saved.id;draft=simProfile;dirty=true;
  $('curves-list-view').hidden=true;$('editor-view').hidden=false;
 }
 beginEditing();
 request('/api/profiles/'+saved.id).resolve(saved);
 const pendingList=request('/api/profiles');
 const saving=saveProfile({preventDefault(){}});
 while(calls.at(-1)!=='/api/profiles')await Promise.resolve();
 check($('editor-view').hidden&&!$('curves-list-view').hidden&&$('new-profile').focused,
  'Al confirmar el guardado se vuelve a Mis curvas antes de que responda el listado');
 pendingList.resolve([saved]);
 await saving;
 beginEditing();
 request('/api/profiles/'+saved.id).reject(Error('Guardado interrumpido'));
 await saveProfile({preventDefault(){}}).then(()=>{throw Error('Debía fallar el guardado');},()=>{});
 check(!$('editor-view').hidden&&$('curves-list-view').hidden&&dirty,'Si falla el guardado se conserva el editor');
 const editorDraft=draft;
 $('profile-name').value='Nombre sin guardar';
 $('profile-notes').value='Descripción sin guardar';
 let editorPreviews=0;
 const renderEditorPreview=previewCurve;
 previewCurve=()=>editorPreviews++;
 await navigate('control');
 renderState();
 check(page==='control'&&$('page-curves').hidden&&editorPreviews===0,'Control no redibuja el editor oculto');
 await navigate('curves');
 check(page==='curves'&&!$('editor-view').hidden&&$('curves-list-view').hidden&&selected===saved.id&&editorPreviews===1,
  'Al volver a Mis curvas se muestra el mismo editor');
 check(draft===editorDraft&&dirty&&$('profile-name').value==='Nombre sin guardar'
  &&$('profile-notes').value==='Descripción sin guardar','Cambiar de pestaña conserva los cambios sin guardar');
 confirmAction=async()=>true;
 request('/api/profiles').resolve([saved]);
 await leaveEditor();
 await navigate('control');
 request('/api/profiles').resolve([saved]);
 await navigate('curves');
 check($('editor-view').hidden&&!$('curves-list-view').hidden&&!dirty,'Cerrar el editor vuelve a mostrar la lista');
 const configuredOven={name:'Casa',peers:[{name:'Taller',url:'http://192.168.1.10:8081'}]};
 await receiveState({...simulator,oven:{name:'',peer_name:'',peer_url:''},oven_settings_allowed:true});
 check(!$('oven-switcher').hidden&&$('oven-list').innerHTML.includes('aria-current="true"'),
  'El menú permite cambiar de horno antes de dar nombre al primer panel');
 function openOvenOption(){
  if(!$('panel-settings').open)$('configuration-link').onclick();
  check($('panel-settings').open&&$('settings-ovens').getAttribute('aria-disabled')==='false'&&page!=='configuration',
   'Ajustes permite gestionar un panel sin nombre sin abrir el CJD');
  if(!$('oven-settings-dialog').open)$('settings-ovens').onclick();
 }
 openOvenOption();
 $('oven-settings-add').onclick({preventDefault(){}});
 check($('oven-settings-editor').open&&$('oven-add-name').value==='',
  'El alta solo pide los datos del nuevo horno en Ajustes');
 $('oven-add-name').value='Taller';
 $('oven-add-address').value='192.168.1.1';
 await $('oven-add-form').onsubmit({preventDefault(){}});
 check(!$('oven-add-error').hidden&&ovenBodies.length===0,'No se puede enlazar el propio panel');
 $('oven-add-address').value='192.168.1.10:8081';
 request('/api/oven-settings').resolve({...configuredOven,name:'Este horno'});
 await $('oven-add-form').onsubmit({preventDefault(){}});
 check(ovenBodies[0].name==='Este horno'&&ovenBodies[0].peers[0].url===configuredOven.peers[0].url
   &&$('oven-settings-dialog').open&&!visited.length,'Añadir conserva Ajustes y el horno actual');
 check(newOvenAddress('192.168.1.10')==='http://192.168.1.10:8080'
  &&newOvenAddress('192.168.1.10:8090')==='http://192.168.1.10:8090'
  &&newOvenAddress('https://horno.example/')==='https://horno.example'
  &&!newOvenAddress('http://otro/privado'),'Direcciones físicas, simuladas y personalizadas');
 await receiveState({...simulator,oven:{name:'',peers:[]},oven_settings_allowed:true});
 openOvenOption();
 function ovenAction(data){
  return $('oven-settings-list').onclick({target:{closest:()=>({dataset:data})}});
 }
 check($('oven-settings-dialog').open&&$('oven-settings-list').innerHTML.includes('Actual')
  &&!$('oven-settings-list').innerHTML.includes('data-remove'),'El horno actual se puede editar, pero no eliminar');
 await ovenAction({edit:'0'});
 check($('oven-add-address').readOnly,'En un panel independiente, la dirección local la determina el navegador');
 $('oven-add-name').value='Casa';
 request('/api/oven-settings').resolve({name:'Casa',peers:[]});
 await $('oven-add-form').onsubmit({preventDefault(){}});
 check(ovenBodies.at(-1).name==='Casa'&&!ovenBodies.at(-1).peers.length,'Se puede dar nombre a este horno por separado');
 $('oven-settings-add').onclick({preventDefault(){}});
 check($('oven-settings-editor').open,'El formulario de alta se despliega dentro de Ajustes');
 $('oven-add-name').value='Taller';
 $('oven-add-address').value='192.168.1.10:8081';
 request('/api/oven-settings').resolve(configuredOven);
 await $('oven-add-form').onsubmit({preventDefault(){}});
 check($('oven-settings-dialog').open&&$('oven-settings-list').innerHTML.includes('Taller')
    &&!visited.length,'Añadir desde ajustes mantiene el panel actual y actualiza la lista');
 const beforeCancel=ovenBodies.length;
 confirmAction=async()=>false;
 await ovenAction({remove:'1'});
 check(beforeCancel===ovenBodies.length,'Cancelar la eliminación no modifica la lista');
 confirmAction=async()=>true;
 request('/api/oven-settings').resolve({name:'Casa',peers:[]});
 await ovenAction({remove:'1'});
 check(!ovenBodies.at(-1).peers.length&&ovenBodies.at(-1).name==='Casa','Quitar solo el horno seleccionado');
 $('settings-close').onclick();
 location.hash='#enlazar-hornos?origen=http%3A%2F%2F192.168.1.8%3A8080&horno=Otro';
 await receiveState({...simulator,oven:configuredOven,oven_settings_allowed:true});
 check($('oven-settings-editor').open&&$('oven-add-name').value==='Otro'&&ovenBodies.length===beforeCancel+1,
  'Una solicitud antigua solo rellena el formulario individual en Ajustes');
 await $('oven-add-cancel').onclick();
 await $('settings-close').onclick();
 await receiveState({...awaitingUSB,dedicated_oven:true,communication_status:'offline'});
 check($('connection-mode-label').hidden&&$('connection').title==='Modbus · Sin comunicación',
   'Un horno físico dedicado sin respuesta no permite cambiar a simulador');
 await receiveState({...simulator,dedicated_oven:true});
 check($('connection-mode-label').hidden&&$('connection').title==='Simulador · Activo',
   'Un simulador dedicado responde sin mostrar conexión Modbus');
 check($('mqtt-connection').hidden&&$('mqtt-connection').textContent==='','MQTT desactivado no añade texto a la cabecera');
 await receiveState({...physical,mqtt:{enabled:true,connected:false,subscribed:false}});
 check(!$('mqtt-connection').hidden&&$('mqtt-connection').title.includes('Desconectado'),
   'Si MQTT está habilitado, una desconexión sigue apareciendo');
 const sharedEntries=[
  {id:'a',name:'Horno casa',url:'http://192.168.1.50:8080/'},
  {id:'b',name:'Simulador casa',url:'http://192.168.1.50:8090/'},
  {id:'c',name:'Horno taller',url:'http://192.168.1.51:8080/'},
  {id:'d',name:'Simulador taller',url:'http://192.168.1.51:8090/'},
  {id:'e',name:'Personalizado',url:'https://horno.example/'}
 ];
 const catalog={...sharedEntries[0],shared:true,revision:'initial',peers:sharedEntries.slice(1,4)};
 await receiveState({...simulator,oven:catalog,oven_settings_allowed:false});
 check($('settings-ovens').getAttribute('aria-disabled')==='true'&&!$('oven-switcher').hidden,
  'Sin permiso de edición se puede cambiar de horno');
 await receiveState({...simulator,oven:catalog,oven_settings_allowed:true});
 openOvenOption();
 $('oven-settings-add').onclick({preventDefault(){}});
 check(!$('oven-add-address').readOnly&&$('oven-add-name').value==='','El alta compartida solo pide el nuevo horno');
 $('oven-add-name').value=sharedEntries[4].name;
 $('oven-add-address').value=sharedEntries[4].url;
 request('/api/oven-settings').resolve({...catalog,revision:'next',peers:sharedEntries.slice(1)});
 await $('oven-add-form').onsubmit({preventDefault(){}});
 const submitted=ovenBodies.at(-1);
 check(submitted.revision==='initial'&&submitted.name===catalog.name&&submitted.url===catalog.url
   &&submitted.peers.length===4&&submitted.peers[3].id.length===32
   &&catalog.peers.every((p,i)=>p.id===submitted.peers[i].id&&p.url===submitted.peers[i].url)
   &&$('oven-list').innerHTML.includes('Personalizado'),'El alta conserva la revisión y las identidades del catálogo');
 openOvenOption();
 check(($('oven-settings-list').innerHTML.match(/data-edit=/g)||[]).length===5,'Hay una ficha independiente por horno');
 check($('oven-settings-list').innerHTML.includes('<article class="oven-item">')
   &&$('oven-settings-list').innerHTML.includes('class="settings-entry oven-item-toggle"'),
   'La cabecera de la propia ficha es el control para desplegarla');
 await ovenAction({edit:'1'});
 check($('oven-add-form').parentElement===$('oven-edit-1')&&!$('oven-settings-editor').open,
  'El formulario está justo debajo del horno seleccionado');
 $('oven-add-name').value='Borrador';
 const stay=ovenAction({edit:'2'});
 check($('oven-draft-dialog').open,'Cambiar de horno confirma los cambios sin guardar');
 $('oven-draft-dialog').close('cancel');
 await stay;
 check($('oven-add-form').parentElement===$('oven-edit-1')&&$('oven-add-name').value==='Borrador',
  'Seguir editando conserva el borrador');
 const discard=ovenAction({edit:'2'});
 $('oven-draft-dialog').close('discard');
 await discard;
 check($('oven-add-form').parentElement===$('oven-edit-2')&&$('oven-add-name').value===sharedEntries[2].name,
  'Descartar abre el otro horno sin tocar el catálogo');
 await ovenAction({edit:'1'});
 const moved={...sharedEntries[1],name:'Simulador nuevo',url:'http://192.168.1.52:8090'};
 $('oven-add-name').value=moved.name;
 $('oven-add-address').value='192.168.1.52:8090';
 const changed={...catalog,revision:'changed',peers:[moved,...sharedEntries.slice(2)]};
 request('/api/oven-settings').resolve(changed);
 const saveAndSwitch=ovenAction({edit:'0'});
 $('oven-draft-dialog').close('save');
 await saveAndSwitch;
 const edited=ovenBodies.at(-1);
 check(edited.revision==='next'&&edited.url===sharedEntries[0].url&&edited.peers[0].id==='b'
   &&edited.peers[0].url===moved.url&&edited.peers[3].id==='e','Editar el simulador conserva el horno de la misma IP y sus identificadores');
 check($('oven-add-form').parentElement===$('oven-edit-0')&&$('oven-add-name').value===catalog.name,
  'Guardar el borrador abre el horno solicitado tras confirmarse la actualización');
 $('oven-add-name').value='Casa nueva';
 $('oven-add-address').value='192.168.1.53';
 request('/api/oven-settings').resolve({...changed,revision:'newer',name:'Casa nueva',url:'http://192.168.1.53:8080/'});
 await $('oven-add-form').onsubmit({preventDefault(){}});
 check(ovenBodies.at(-1).url==='http://192.168.1.53:8080'&&ovenBodies.at(-1).peers[0].url===moved.url,'Editar el horno actual no mueve el simulador');
 await ovenAction({edit:'2'});
 const beforeConflict=ovenBodies.length;
 await receiveState({...simulator,oven:changed,oven_settings_allowed:true});
 await $('oven-add-form').onsubmit({preventDefault(){}});
 check(!$('oven-add-error').hidden&&ovenBodies.length===beforeConflict,'Una edición antigua no sobrescribe cambios de otro panel');
 $('oven-add-cancel').onclick();
 request('/api/oven-settings').resolve({...changed,revision:'deleted',peers:[moved,sharedEntries[3],sharedEntries[4]]});
 await ovenAction({remove:'2'});
 check(ovenBodies.at(-1).peers.map(p=>p.id).join(',')==='b,d,e'&&ovenBodies.at(-1).revision==='changed',
  'Eliminar un horno mantiene el simulador del mismo servidor');
 $('settings-close').onclick();
 page='curves';
 function chooseOven(url){
  $('oven-switcher').onclick();
  return $('oven-list').onclick({target:{closest:()=>({dataset:{oven:url}})}});
 }
 chooseOven('');
 check(!$('oven-drawer').open&&!visited.length,'La tarjeta activa cierra el menú sin navegar');
 chooseOven(sharedEntries[2].url);
 check(visited.at(-1)==='http://192.168.1.51:8080/#curves','Al cambiar de horno sigue abierta la pestaña Mis curvas');
 page='history';location.pathname='/movil';
 chooseOven(sharedEntries[2].url);
 check(visited.at(-1)==='http://192.168.1.51:8080/movil#history','La vista móvil conserva su ruta y la pestaña de historial');
 location.pathname='/';
 const remoteOrigin=location.origin;
 location.origin='http://localhost:8080';
 state.local_oven_switch=true;
 state.oven={shared:true,url:sharedEntries[0].url};
 chooseOven(sharedEntries[1].url);
 check(visited.at(-1)==='http://localhost:8090/#history','El simulador local conserva localhost y la pestaña');
 location.origin='http://127.0.0.1:8090';
 state.oven.url=sharedEntries[1].url;
 check(ovenSwitchOrigin(sharedEntries[0].url)==='http://127.0.0.1:8080','El regreso local conserva la dirección de bucle');
 check(ovenSwitchOrigin(sharedEntries[2].url)===sharedEntries[2].url.slice(0,-1),'Otro servidor conserva el enlace de catálogo');
 location.origin=remoteOrigin;
 check(ovenSwitchOrigin(sharedEntries[0].url)===sharedEntries[0].url.slice(0,-1),'Un navegador remoto usa la URL de catálogo');
 location.origin='http://localhost:8090';
 state.local_oven_switch=false;
 check(ovenSwitchOrigin(sharedEntries[0].url)===sharedEntries[0].url.slice(0,-1),'Los demás servidores conservan la navegación de catálogo');
 location.origin=remoteOrigin;
 location.pathname='/';
 const draftWithLastTemperature=curve(25,100,10);
 draftWithLastTemperature[19].temperature=810;
 const labels=Array.from({length:19},()=>({hidden:true}));
 document.querySelectorAll=selector=>selector==='#segments [data-unprogrammed]'?labels:[];
 formProfile=()=>({segments:draftWithLastTemperature});
 renderEditorPreview();
 check(labels[0].hidden&&!labels[18].hidden&&!$('editor-last-programmed').hidden
    &&$('editor-last-programmed').textContent.includes('programado: 1'),
   'Un último tramo de 0 min queda marcado como sin programar');
 check(curveMetrics(draftWithLastTemperature).maximum===100,'La temperatura de una fila final sin tiempo queda fuera de las métricas');
 draftWithLastTemperature[18].minutes=5;
 renderEditorPreview();
 check(labels[18].hidden&&$('editor-last-programmed').hidden&&curveMetrics(draftWithLastTemperature).maximum===810,
   'Al dar tiempo al tramo 19, se incluye su temperatura en la gráfica y en las métricas');
  for(const [,fields] of configurationGroups)for(const [key] of fields){
   check(settingGuide(key,0).includes('setting-'+key)&&settingHelp[key].length>=2,'Ayuda y rango para '+key);
  }
  check((runGuide('3111').match(/guide-selected/g)||[]).length===4&&runGuide('0000').includes('0000'),'Guía de run');
  check(al4Example(4,'3').includes('supera')&&al4Example(10,'3').includes('igualdad')&&al4Example(12,'4').includes('primer tramo')&&al4Example(0,'2').includes('tolerancia')&&al4Example(4,'1').includes('desactivada'),'Ayuda contextual de AL4');
  page='configuration';
  state={mode:'physical',mode_generation:0,online:false,update_idle:false};
  const cachedSettings={mode:'physical',confirmed:false,reconstructed:true,timestamp:'2026-01-02T03:04:05Z',
   registers:{C2:2110,B7:4,AF:20,C3:712},presets:[],limits:{C2:['run',0,4212],B7:['AL4',0,9999],AF:['P',1,9999]},
   digits:{C2:[4,2,1,2]}};
  renderConfiguration(cachedSettings);
  check($('configuration-values').innerHTML.includes('<details class="card" id="configuration-transfer"')
    &&$('configuration-values').innerHTML.includes('<details class="card" id="configuration-profile-group"'),
   'La transferencia y los perfiles se muestran en secciones desplegables independientes');
  check(!$('configuration-unconfirmed').hidden&&$('configuration-apply').hidden&&$('configuration-backup').disabled,
   'La copia sin lectura nunca se envía al CJD');
  $('setting-al4').value='8';
  updateConfigurationControls();
  check(hasConfigurationEdits()&&!$('configuration-queue').disabled,'La edición sin Modbus admite una propuesta');
  const visits=visited.length;
  confirmAction=async()=>false;
  await chooseOven(sharedEntries[2].url);
  check(unloadBlocked()&&visited.length===visits&&$('setting-al4').value==='8','Cancelar el cambio de horno o recargar protege el borrador de AL4');
  confirmAction=async()=>true;
  await chooseOven(sharedEntries[2].url);
  check(visited.length===visits+1&&!unloadBlocked()&&unloadBlocked(),'El cambio confirmado no pide permiso dos veces');
  state.online=state.update_idle=true;
  state.update={version:'nueva'};
  const previousApi=api;
  let installs=0;
  api=async()=>{installs++;return {};};
  await requestPanelUpdate('nueva');
  api=previousApi;
  check(!installs&&!requestedUpdate,'No se instala una actualización mientras se edita AL4');
  updateConfigurationControls();
  check($('setting-al4').value==='8'&&$('configuration-apply').hidden&&!$('configuration-retry').hidden,
   'Vuelve la comunicación sin perder el borrador ni activar el envío');
  const reviewSettings={...cachedSettings,confirmed:true,reconstructed:false,registers:{...cachedSettings.registers,AF:25,B7:6},
   proposal:{baseline:cachedSettings.registers,settings:{B7:8}}};
  renderConfiguration(reviewSettings);
  check($('configuration-values').innerHTML.includes('El CJD también ha cambiado')&&Number($('config-AF').value)===25
   &&Number($('setting-al4').value)===8&&!$('configuration-apply').disabled,'Se conservan los cambios ajenos al preparar el envío');
  configuration=null;
  state={};
  let reads=0,displayed=0;
  renderConfiguration=()=>{displayed++;};
  api=async(path,options)=>{
   check(path==='commands'&&options.body.operation==='read_configuration','Solo se repite la lectura');
   reads++;
   if(reads<=2)throw Object.assign(Error('Sin respuesta'),{status:503});
   return {};
  };
  await showConfiguration();
  check(reads===0&&pendingConfigurationRead,'La apertura temprana espera a la conexión');
  state={online:true,mode_generation:0};
  await Promise.all([readConfigurationWhenReady(),readConfigurationWhenReady()]);
  check(reads===1&&pendingConfigurationRead,'Un fallo temporal deja una sola lectura pendiente');
  await readConfigurationWhenReady();
  await readConfigurationWhenReady();
  check(reads===2&&!pendingConfigurationRead&&!$('configuration-retry').hidden,'Se limita el reintento automático');
  await $('configuration-retry').onclick();
  await readConfigurationWhenReady();
  check(reads===3&&displayed===1,'Una lectura correcta no se repite');
  return 'Selección desde biblioteca, modificación de modo, referencia de C01 y confirmación de fin verificadas';`;
 class URL {
  constructor(value){
   const parts=/^(https?:)\/\/([^/?#]+)([^?#]*)(\?[^#]*)?(#.*)?$/.exec(value);
   if(!parts)throw Error('URL de prueba no válida');
   this.protocol=parts[1];this.origin=parts[1]+'//'+parts[2];
   const port=parts[2].match(/:(\d+)$/);
   this.port=port?.[1]||'';this.hostname=port?parts[2].slice(0,port.index):parts[2];
   this.pathname=parts[3]||'/';this.search=parts[4]||'';this.hash=parts[5]||'';
  }
 }
 class URLSearchParams {
  constructor(value){
   this.fields=typeof value==='string'?Object.fromEntries(value.split('&').map(field=>field.split('=')
    .map(decodeURIComponent))):value;
  }
  get(key){return this.fields[key]??null;}
  toString(){return Object.entries(this.fields)
   .map(([key,value])=>encodeURIComponent(key)+'='+encodeURIComponent(value)).join('&');}
 }
 const visited=[];
 const location={hash:'',origin:'http://192.168.1.1:8080',pathname:'/',search:'',assign:url=>visited.push(url)};
 const stubs={
  document,window,sessionStorage,fetch,request,calls,accessBodies,ovenBodies,rowClasses,svgViews,performance:{now:()=>0},
  URL,URLSearchParams,visited,location,history:{state:null,replaceState(){location.hash='';}},
  crypto:{getRandomValues:bytes=>bytes.fill(42)},
  windowPointer:(type,target)=>listeners.get(type)?.({target}),
  unloadBlocked:()=>{let blocked=false;listeners.get('beforeunload')?.({preventDefault(){blocked=true;}});return blocked;},
  AbortController:class{constructor(){this.signal={};}abort(){}},
  ResizeObserver:class{observe(){}},
  Option:class{constructor(text,value){this.text=text;this.value=value;}},
  getComputedStyle:()=>({paddingLeft:'0',paddingRight:'0'}),
  cancelAnimationFrame(){},setInterval(){},setTimeout(){},clearTimeout(){}
 };
 return await new Function(...Object.keys(stubs),`return (async()=>{${body}})();`)(...Object.values(stubs));
}
