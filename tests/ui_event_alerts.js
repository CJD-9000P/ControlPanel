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
 events=[{id:2,kind:'battery_low',message:'Batería baja'},{id:3,kind:'power_restored',message:'Recuperación'},
  {id:4,kind:'power_lost',message:'Alimentación perdida'},{id:5,kind:'possible_restart',message:'Reinicio'}];
 fail=true;
 await poll();
 fail=false;
 await poll();
 check(requests.slice(-2).every(path=>path==='events?after=1'),'La consulta fallida conserva el cursor');
 check(notices.length===1&&notices[0].text==='Alimentación perdida'&&notices[0].sound==='power',
  'Solo la pérdida de alimentación activa la locución de alimentación');
 preferences.incident=true;
 events=[{id:6,kind:'interrupted',message:'Interrupción'},{id:7,kind:'possible_restart',message:'Reinicio'}];
 await poll();
 check(requests.at(-1)==='events?after=5'&&notices[1].sound==='incident'&&notices[2].sound==='notice',
  'Distingue una interrupción de un posible reinicio');
 window.cjdAndroidSession='app';
 events=[{id:8,kind:'power_lost',message:'Pérdida'}];
 await poll();
 check(notices.length===3,'La app utiliza sus notificaciones nativas');
 await runNotificationSoundTests(source,check);
 return 'Avisos web verificados: cursor, reconexión, preferencias y exclusión de Android';
}

async function runNotificationSoundTests(source, check) {
 const code = source.slice(source.indexOf(' const pendingSounds ='),source.indexOf(" alertForm.addEventListener('toggle'"));
 const played = [], reads = [], controls = {};
 const audio = {
  play() {
   played.push(this.src);
   if (this.src.endsWith('mqtt.mp3')) return Promise.reject(Error('No se pudo cargar'));
   return Promise.resolve();
  },
  pause() { this.paused = true; }
 };
 // Object URLs let the playback assertions distinguish preloaded clips from network URLs.
 const fetch = async path => {
  reads.push(path);
  return {ok:true,headers:{get:()=> 'audio/mpeg'},blob:async()=>path};
 };
 const URL = {createObjectURL:path=>'blob:'+path};
 const $ = id => controls[id] ||= {setAttribute(name,value) { this[name]=value; }};
 const player = new Function('$','audio','fetch','URL',`
  let audioEnabled = false, playing = null, playback = 0;
  ${code}
  return {toggleNotificationSound,enqueueSounds,stopSound,clips:clipURLs};
 `)($,audio,fetch,URL);
 player.enqueueSounds(['server']);
 check(played.length===0,'Requiere activar el sonido');
 await player.toggleNotificationSound();
 check(controls['alert-audio']['aria-pressed']==='true','El altavoz de la cabecera refleja el sonido activo');
 await Promise.resolve();
 await Promise.resolve();
 check(reads.includes('/cjd-voice-panel.mp3')&&player.clips.has('server'),
  'La locución de panel caído queda en memoria antes de perder la conexión');
 audio.onended();
 player.enqueueSounds(['server','modbus','server','finished']);
 check(played.at(-1)==='blob:/cjd-voice-panel.mp3','El fallo de panel usa el archivo disponible sin conexión');
 player.enqueueSounds(['high']);
 check(played.at(-1)==='blob:/cjd-temperature.mp3','La temperatura alta interrumpe la cola');
 audio.onended();
 audio.onended();
 audio.onended();
 check(played.slice(-3).join(',')==='blob:/cjd-voice-panel.mp3,blob:/cjd-voice-modbus.mp3,blob:/cjd-voice-finished.mp3',
  'Se reanuda la cola en orden y sin duplicados');
 audio.onended();
 player.enqueueSounds(['mqtt','scheduled','incident']);
 await Promise.resolve();
 await Promise.resolve();
 check(played.at(-1)==='blob:/cjd-notice.mp3','Una locución fallida conserva el aviso general');
 audio.onended();
 check(played.at(-1)==='blob:/cjd-voice-schedule.mp3','Continúa con la siguiente locución');
 const endBeforeStop = audio.onended;
 const count = played.length;
 player.stopSound();
 endBeforeStop();
 check(audio.paused&&played.length===count,'Cerrar o silenciar elimina la cola y la reproducción en curso');
}
