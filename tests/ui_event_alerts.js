async function runEventAlertTests(source) {
 const code = source.slice(source.indexOf(' const eventAlerts ='), source.indexOf(' setInterval(() => { alertObservation'));
 const notices = [], requests = [];
 const preferences = {power:true, incident:false};
 const state = {version:'test',server_unavailable:false};
 const window = {};
 let events = [{id:1,kind:'power_lost',message:'Antiguo'}], fail = false;
 const api = async path => {
  requests.push(path);
  if (fail) throw Error('Sin conexión');
  return events;
 };
 const poll = new Function('api','preferences','state','window','showAlerts',code+'\nreturn watchEventAlerts;')(
  api,preferences,state,window,items=>notices.push(...items));
 function check(condition, message) { if (!condition) throw Error(message); }
 await poll();
 check(notices.length===0,'Los eventos anteriores sirven como referencia inicial');
 events=[{id:2,kind:'battery_low',message:'Batería baja'},{id:3,kind:'possible_restart',message:'Reinicio'}];
 fail=true;
 await poll();
 fail=false;
 await poll();
 check(requests.slice(-2).every(path=>path==='events?after=1'),'La consulta fallida conserva el cursor');
 check(notices.join(',')==='Batería baja','Aplica las preferencias sin repetir alertas');
 preferences.incident=true;
 events=[{id:4,kind:'interrupted',message:'Interrupción'}];
 await poll();
 check(requests.at(-1)==='events?after=3'&&notices.at(-1)==='Interrupción','Muestra los incidentes nuevos');
 window.cjdAndroidSession='app';
 events=[{id:5,kind:'power_restored',message:'Recuperación'}];
 await poll();
 check(!notices.includes('Recuperación'),'La app utiliza sus notificaciones nativas');
 return 'Avisos web verificados: cursor, reconexión, preferencias y exclusión de Android';
}
