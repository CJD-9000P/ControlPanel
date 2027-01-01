'use strict';

(() => {
 const peerCache = new Map(), peerPasswords = new Map();
 const drawer = $('oven-drawer'), settings = $('panel-settings'), updates = $('settings-updates');
 const updateItems = new Map();
 let drawerBusy = false, batchBusy = false, checking = false, updateListKey = null;

 async function peerAPI(origin, route, body) {
  const headers = {};
  if (peerPasswords.has(origin)) {
   headers.Authorization = 'Basic ' + btoa(String.fromCharCode(...new TextEncoder().encode(':' + peerPasswords.get(origin))));
  }
  if (body !== undefined) {
   headers['Content-Type'] = 'application/json';
   headers['X-CJD-Request'] = '1';
  }
  const controller = new AbortController();
  const timeout = setTimeout(() => controller.abort(), body === undefined ? 5000 : 18000);
  try {
   const response = await fetch(origin + '/api/' + route, {
    headers, method: body === undefined ? 'GET' : 'POST',
    body: body === undefined ? undefined : JSON.stringify(body),
    cache: 'no-store', credentials: 'omit', redirect: 'error', signal: controller.signal
   });
   const data = await response.json().catch(() => ({}));
   if (!response.ok) throw Object.assign(Error(data.error || 'Solicitud rechazada.'), {status: response.status});
   return data;
  } finally { clearTimeout(timeout); }
 }

 async function parallel(items, job) {
  let index = 0;
  await Promise.all(Array.from({length: Math.min(items.length, 4)}, async () => {
   while (index < items.length) await job(items[index++]);
  }));
 }

 const paths = {
  network: '<path d="M3 9a14 14 0 0 1 18 0 M6 13a9 9 0 0 1 12 0 M9 17a4 4 0 0 1 6 0 M12 21h.01"/>',
  modbus: '<path d="M2 12h5m10 0h5M7 8h10v8H7z M10 8v8"/>',
  simulator: '<path d="M6 2.5H18Q21.5 2.5 21.5 6V18Q21.5 21.5 18 21.5H6Q2.5 21.5 2.5 18V6Q2.5 2.5 6 2.5ZM3 16H7l4-5h3l3-3h4"/>',
  mqtt: '<path d="M4 20a16 16 0 0 0 16-16 M4 14a10 10 0 0 0 10-10 M4 8a4 4 0 0 0 4-4 M4 4h.01"/>',
  update: '<path d="M12 3v12m-5-5 5 5 5-5M4 16v4h16v-4"/>'
 };
 function linkIcon(kind, label, available) {
  return `<span class="oven-link oven-link-${kind} ${available == null ? 'unknown' : available ? 'online' : 'offline'}" role="img" aria-label="${escapeHTML(label)}" title="${escapeHTML(label)}"><svg aria-hidden="true" viewBox="0 0 24 24">${paths[kind]}</svg></span>`;
 }
 function ovenStatus(reading, error) {
  if (error === 'auth') return ['Requiere contraseña',''];
  if (error) return ['Panel sin confirmar',''];
  if (!reading?.version) return ['Consultando…',''];
  if (!reading.online) return ['Sin lectura Modbus','stopped'];
  if (reading.finish_pending) return ['Finalizado','finished'];
  if (reading.scheduled || reading.scheduled_start) return ['Cocción programada','scheduled'];
  return ({0:['Parado','stopped'],1:['Funcionando','running'],2:['Pausado','paused']})[reading.state] || ['Sin estado',''];
 }
 function ovenReadingMarkup(current, saved) {
  const data = current || saved;
  if (!data) return '<span class="oven-drawer-last-reading">Sin lecturas previas</span>';
  const values = `<span class="oven-drawer-values">PV ${fmt(data.pv)} °C · SV ${fmt(data.sv)} °C</span>`;
  if (current) return values;
  return `<span class="oven-drawer-last-reading">Última lectura: <time datetime="${escapeHTML(saved.timestamp)}">${escapeHTML(date(saved.timestamp))}</time></span>${values}`;
 }
 function renderDrawer() {
  if (!drawer.open) return;
  for (const card of $('oven-list').querySelectorAll('[data-oven]')) {
   const origin = card.dataset.oven && ovenSwitchOrigin(card.dataset.oven);
   const item = origin ? peerCache.get(origin) : {data:state, error: state.server_unavailable ? 'offline' : null};
   const reading = item?.data, error = item?.error;
   const details = card.querySelector('.oven-drawer-summary'), links = card.querySelector('.oven-drawer-links');
   if (!details || !links) continue;
   const connected = !!reading?.version && !error;
   const network = linkIcon('network', error === 'auth' ? 'Red disponible · requiere contraseña' :
    connected ? 'Panel accesible' : error ? 'Panel sin confirmar' : 'Consultando el panel',
    error === 'auth' || connected ? true : error ? false : null);
   const transport = connected && (reading.mode === 'simulator'
    ? linkIcon('simulator', 'Simulador', reading.online || null)
    : reading.mode === 'physical' && linkIcon('modbus', reading.online ? 'Modbus conectado' : 'Sin lectura Modbus', reading.online));
   const mqtt = connected && reading.mqtt?.enabled && linkIcon('mqtt',
    reading.mqtt.connected && reading.mqtt.subscribed ? 'MQTT conectado' : 'MQTT sin conexión',
    reading.mqtt.connected && reading.mqtt.subscribed);
   const update = reading?.update;
   const version = update?.available_version || update?.version;
   const release = connected && version && !update.running &&
    linkIcon('update', `Actualización disponible · ${version}`, true);
   const [label, status] = ovenStatus(reading, error);
   const current = connected && reading.online && Number.isFinite(reading.pv) && Number.isFinite(reading.sv) ? reading : null;
   const dataMarkup = error === 'auth' || (!error && !connected) ? '' :
    ovenReadingMarkup(current, lastConfirmedOvenReading(origin || location.origin, reading));
   const scheduled = connected && !reading.online && (reading.scheduled || reading.scheduled_start)
    ? '<span class="oven-drawer-state scheduled">Cocción programada</span>' : '';
   const icons = network+(transport||'')+(mqtt||'')+(release||'');
   const markup = `<span class="oven-drawer-state ${status}">${label}</span>${scheduled}${dataMarkup}`;
   for (const [container, content] of [[links,icons],[details,markup]]) {
    if (container.dataset.markup === content) continue;
    container.dataset.markup = content;
    container.innerHTML = content;
   }
  }
 }
 async function refreshDrawer() {
  renderDrawer();
  if (drawerBusy || !drawer.open || document.hidden) return;
  drawerBusy = true;
  try {
   const targets = ovenPeers(state.oven).map(item => ovenSwitchOrigin(item.url)).filter(Boolean);
   await parallel(targets, async origin => {
    if (!drawer.open) return;
    try { peerCache.set(origin,{data:await peerAPI(origin,'oven-summary')}); }
    catch (error) { peerCache.set(origin,{error:error.status===401 ? 'auth' : 'offline'}); }
    renderDrawer();
   });
  } finally { drawerBusy = false; }
 }
 function updateCards() {
  const items = ovenPeers(state.oven).map(item => ({name:item.name, url:item.url, origin:ovenSwitchOrigin(item.url)}))
   .filter(item => item.origin);
  const key = JSON.stringify(items);
  if (key === updateListKey) return;
  updateListKey = key;
  updateItems.clear();
  $('update-peers').replaceChildren();
  for (const item of items) {
   const card = document.createElement('div');
   card.className = 'update-card';
   card.innerHTML = '<strong></strong><p class="helper"></p><p class="helper" role="status"></p><button class="button secondary" type="button" hidden>Actualizar</button>';
   const [title, installed, status, button] = card.children;
   title.textContent = item.name;
   showUpdateVersion(installed);
   Object.assign(item,{installed,status,button,offer:null});
   updateItems.set(item.origin,item);
   $('update-peers').append(card);
  }
  controls();
 }
 function controls() {
  const ready = [...updateItems.values()].filter(item => item.offer?.ready).length;
  const local = localReady() ? 1 : 0;
  $('update-batch').hidden = batchBusy || checking || !ready || ready + local < 2;
  for (const item of updateItems.values()) item.button.disabled = batchBusy || checking;
  if (batchBusy || checking) {
   $('settings-check').disabled = true;
   $('settings-install').disabled = true;
  }
 }
 function localReady() {
  return !!(state.update_idle && state.update?.version && !state.update.running && !requestedUpdate && !state.server_unavailable);
 }
 function peerOffer(item, data, check) {
  const update = data.update || {};
  const offline = manualUpdateOffer(update) || manualUpdateOffer(check);
  const available = update.version || check?.version;
  const ready = !!(available && data.update_idle && !update.running);
  showUpdateVersion(item.installed,data.version);
  const message = update.error || (!data.can_update ? 'El panel no admite actualizar desde aquí.' :
   update.running ? 'Actualización en curso…' : null);
  if (message) item.status.textContent = message;
  else if (available || check) showAvailableUpdate(item.status,available,
   !available || ready ? '' : offline ? (offline.kind === 'unconnected'
    ? 'Instalación sin programador.' : 'Sin Modbus. Último estado confirmado: PARADO.')
    : 'Espera a que el horno esté comunicado, parado y sin programación.');
  else item.status.textContent = 'Pulsa Buscar actualizaciones para comprobar GitHub.';
  item.offer = (ready || (offline && available && !update.running)) ? {ready,version:available,offline} : null;
  item.button.hidden = !item.offer;
  item.button.className = 'button release-action';
  item.button.textContent = offline && !ready ? manualUpdateLabel(offline) : 'Actualizar';
  item.button.onclick = safe(() => install([item],false));
 }
 function failedLookup(item, error) {
  item.offer = null;
  item.status.textContent = error.status === 401 ? 'Este panel requiere contraseña.' :
   error.status ? error.message : 'Sin respuesta compatible. Abre este panel para conectarte o actualizarlo.';
  item.button.hidden = false;
  item.button.className = 'button secondary';
  if (error.status !== 401) {
   item.button.textContent = 'Abrir panel';
   item.button.onclick = safe(async () => {
    if (batchBusy || checking || !ovenPeers(state.oven).some(entry => entry.url === item.url)) return;
    await openOvenPanel(item.url);
   });
   return;
  }
  item.button.textContent = 'Introducir contraseña';
  item.button.onclick = safe(async () => {
   $('peer-auth-name').textContent = item.name;
   const input = $('peer-auth-secret');
   input.value = '';
   const result = await scheduleDialogChoice($('peer-auth-dialog'));
   if (result === 'access' && input.value) {
    peerPasswords.set(item.origin,input.value);
    input.value = '';
    await loadPeer(item,true);
    controls();
   }
   input.value = '';
  });
 }
 async function loadPeer(item, check) {
  item.button.hidden = true;
  item.status.textContent = 'Consultando…';
  try {
   let data = await peerAPI(item.origin,'oven-summary');
   showUpdateVersion(item.installed,data.version);
   const release = check && data.can_update ? await peerAPI(item.origin,'update/check',{}) : null;
   if (release) data = await peerAPI(item.origin,'oven-summary');
   peerOffer(item,data,release);
  } catch (error) {
   if (error.status === 401) peerPasswords.delete(item.origin);
   failedLookup(item,error);
  }
 }
 async function checkUpdates(check) {
  if (checking || batchBusy) return;
  checking = true;
  updateCards();
  controls();
  try {
   const tasks = parallel([...updateItems.values()], item => loadPeer(item,check));
   if (check) await checkLocal();
   await tasks;
  } finally {
   checking = false;
   renderSettingsUpdate();
   controls();
  }
 }
 const checkLocal = $('settings-check').onclick;
 $('settings-check').onclick = safe(() => checkUpdates(true));
 updates.addEventListener('toggle', () => {
  if (updates.open && $('settings-app-group').open && settings.open) {
   $('update-local-name').textContent = state.oven?.name || 'Este panel';
   void checkUpdates(true);
  }
 });
 async function installPeer(item, offer) {
  item.button.hidden = true;
  item.offer = null;
  if (!ovenPeers(state.oven).some(entry => ovenSwitchOrigin(entry.url) === item.origin)) {
   item.status.textContent = 'Omitido · El horno cambió en la lista.';
   return;
  }
  item.status.textContent = 'Comprobando disponibilidad…';
  try {
   const {update, update_idle} = await peerAPI(item.origin,'oven-summary');
   if (update.version !== offer.version || update.running || (!offer.ready
    ? manualUpdateOffer(update)?.id !== offer.offline?.id : !update_idle)) {
    item.status.textContent = 'Omitido · Cambió el estado. Vuelve a buscar.';
    return;
   }
   const body = {version:offer.version};
   if (!offer.ready) body.confirm_offline = offer.offline.id;
   await peerAPI(item.origin,'update',body);
   item.status.textContent = 'Esperando el reinicio…';
   for (let attempt = 0; attempt < 50 && settings.open; attempt++) {
    await new Promise(resolve => setTimeout(resolve,3000));
    try {
     const next = await peerAPI(item.origin,'oven-summary');
     if (next.version === offer.version) {
      showUpdateVersion(item.installed,next.version);
      item.status.textContent = 'Actualización confirmada.';
      return;
     }
     if (next.update?.error) { item.status.textContent = next.update.error; return; }
    } catch { /* The service may be restarting. */ }
   }
   item.status.textContent = 'Reinicio sin confirmar. Comprueba la versión antes de reintentar.';
  } catch (error) {
   item.status.textContent = (error.status ? error.message : 'Se perdió la conexión.') + ' Comprueba la versión antes de reintentar.';
  }
 }
 async function install(items, includeLocal) {
  if (batchBusy || checking || !allowPanelUpdate()) return;
  const jobs = items.filter(item => item.offer).map(item => [item,item.offer]);
  const localVersion = includeLocal && localReady() ? state.update.version : null;
  const names = jobs.map(([item,offer]) => item.name + ' · ' + offer.version);
  if (localVersion) names.push((state.oven?.name || 'Este panel') + ' · ' + localVersion);
  if (!names.length) return;
  const offline = jobs.length === 1 && !includeLocal && !jobs[0][1].ready ? jobs[0][1].offline : null;
  const message = names.join('\n') + (offline
   ? '\n\n' + manualUpdateMessage(offline)
   : '\n\nSe actualizarán por turno. Si un horno pasa a estar ocupado, se omitirá. Deja abierto el menú para completar la tanda.');
  if (!await confirmAction(offline ? manualUpdateLabel(offline) : 'Actualizar paneles',message,
   {confirmLabel:'Actualizar'})) return;
  if (!allowPanelUpdate()) return;
  batchBusy = true;
  controls();
  try {
   for (const [item,offer] of jobs) {
    if (!settings.open) return;
    await installPeer(item,offer);
   }
   if (localVersion && settings.open) {
    if (localReady() && state.update.version === localVersion) await requestPanelUpdate(localVersion);
    else toast('Este panel se omitió porque cambió su estado.');
   }
  } finally {
   batchBusy = false;
   renderSettingsUpdate();
   controls();
  }
 }
 $('update-batch').onclick = safe(() => install(
  [...updateItems.values()].filter(item => item.offer?.ready),localReady()));
 const openDrawer = $('oven-switcher').onclick;
 $('oven-switcher').onclick = () => { openDrawer(); void refreshDrawer(); };
 setInterval(() => { if (drawer.open) void refreshDrawer(); },10000);

 window.cjdOvenToolsState = () => {
  if (!window.cjdAndroidSession && state.version) lastConfirmedOvenReading(location.origin,state);
  renderDrawer();
  if (updates.open && $('settings-app-group').open && settings.open) controls();
  alertObservation(state);
 };

 const backupManagement = $('backup-management');
 const backupFiles = $('backup-files'), backupFilesStatus = $('backup-files-status');
 const backupDelete = $('backup-delete'), backupSelectAll = $('backup-select-all');
 let fileRequest = 0;
 const kindLabels = {periodic:'Periódica',updates:'Antes de actualizar',other:'Copia de seguridad del panel'};
 const selectedFiles = () => [...backupFiles.querySelectorAll('input:checked')].map(input => input.value);
 function updateBackupSelection() {
  const inputs = [...backupFiles.querySelectorAll('input[type="checkbox"]')];
  backupDelete.disabled = !inputs.some(input => input.checked);
  backupSelectAll.disabled = !inputs.some(input => !input.checked);
 }
 async function listBackups() {
  const request = ++fileRequest;
  backupFiles.replaceChildren();
  updateBackupSelection();
  backupFilesStatus.textContent = 'Consultando copias…';
  try {
   const files = await api('backup/files');
   if (request !== fileRequest || !backupManagement.open || !backupsVisible()) return;
   backupFilesStatus.textContent = files.length ? '' : 'Todavía no hay copias en este panel.';
   for (const file of files) {
    const row = document.createElement('label');
    row.className = 'backup-file-row';
    const item = document.createElement('input');
    item.type = 'checkbox';
    item.value = file.name;
    const label = document.createElement('span');
    const title = document.createElement('strong');
    title.textContent = kindLabels[file.group] + ' · ' + date(file.modified);
    const description = document.createElement('small');
    description.textContent = storageSize(file.bytes) + ' · ' + file.name;
    label.append(title,description);
    row.append(item,label);
    backupFiles.append(row);
   }
   updateBackupSelection();
  } catch (error) {
   if (request === fileRequest && backupManagement.open && backupsVisible()) backupFilesStatus.textContent = error.message;
  }
 }
 backupManagement.addEventListener('toggle',() => {
  if (backupManagement.open && backupsVisible()) void listBackups();
 });
 $('settings-backups-group').addEventListener('toggle',() => {
  if (!backupsVisible()) fileRequest++;
  else if (backupManagement.open) void listBackups();
 });
 backupFiles.onchange = updateBackupSelection;
 backupSelectAll.onclick = () => {
  for (const input of backupFiles.querySelectorAll('input[type="checkbox"]')) input.checked = true;
  updateBackupSelection();
 };
 backupDelete.onclick = safe(async () => {
  const files = selectedFiles();
  if (!files.length || backupDelete.disabled) return;
  if (!await confirmAction('Eliminar copias de seguridad',
   `¿Eliminar ${files.length === 1 ? 'la copia seleccionada' : 'las ' + files.length + ' copias seleccionadas'}? Esta acción no se puede deshacer.`,
   {confirmLabel:'Eliminar'})) return;
  backupDelete.disabled = backupSelectAll.disabled = true;
  try {
   const result = await api('backup/files',{method:'DELETE',body:{files}});
   toast(`Copias eliminadas · ${result.removed.length}${result.failed.length ? ' · No se pudieron eliminar ' + result.failed.length : ''}`,!!result.failed.length);
  } finally {
   if (backupsVisible()) {
    await loadStorage({reset:false});
    if (backupManagement.open && backupsVisible()) await listBackups();
   }
  }
 });

 const alertForm = $('web-alerts');
 let alertDraftReady = false;
 const switches = ['high','deviation','server','modbus','mqtt','scheduled','finished','power','incident'];
 const defaults = Object.fromEntries([...switches.map(key => [key,false]),['limit',''],['difference','']]);
 const alertKey = 'cjd-web-alerts-v1';
 let preferences = {...defaults};
 try { preferences = {...defaults,...JSON.parse(localStorage.getItem(alertKey))}; }
 catch { /* Browser storage is optional. */ }
 const audio = new Audio();
 audio.preload = 'none';
 let audioEnabled = false, playing = null, playback = 0;
 let alertList = [];
 const pendingSounds = [];
 const audioPaths = {
  high:'/cjd-temperature.mp3',
  notice:'/cjd-notice.mp3',
  server:'/cjd-voice-panel.mp3',
  modbus:'/cjd-voice-modbus.mp3',
  mqtt:'/cjd-voice-mqtt.mp3',
  scheduled:'/cjd-voice-schedule.mp3',
  finished:'/cjd-voice-finished.mp3',
  power:'/cjd-voice-power-lost.mp3',
  incident:'/cjd-voice-interruption.mp3'
 };
 const clipURLs = new Map(), clipLoads = new Set();
 let nextAudioPreload = 0;

 function prepareAudio(now = Date.now()) {
  if (now < nextAudioPreload) return;
  nextAudioPreload = now + 30000;
  // Keep the clips available even if this panel stops answering requests.
  for (const [kind,path] of Object.entries(audioPaths)) {
   if (clipURLs.has(kind) || clipLoads.has(kind)) continue;
   clipLoads.add(kind);
   fetch(path).then(response => {
    if (!response.ok || response.headers.get('content-type')?.split(';')[0] !== 'audio/mpeg') return;
    return response.blob().then(blob => clipURLs.set(kind,URL.createObjectURL(blob)));
   }).catch(() => { /* Keep the direct URL available while the panel is online. */ })
    .finally(() => clipLoads.delete(kind));
  }
 }

 function audioStatus(message) {
  $('alert-audio-status').textContent = message;
  const toggle = $('alert-audio');
  toggle.setAttribute('aria-pressed',String(audioEnabled));
  toggle.title = audioEnabled ? 'Silenciar sonido' : 'Activar sonido';
 }
 function stopSound() {
  pendingSounds.length = 0;
  playback++;
  playing = null;
  audio.pause();
 }
 function playNextSound() {
  if (!playing && pendingSounds.length) void sound(pendingSounds.shift());
 }
 function enqueueSounds(kinds) {
  if (!audioEnabled) return;
  for (const kind of kinds) {
   if (kind === playing || pendingSounds.includes(kind)) continue;
   if (kind === 'high') pendingSounds.unshift(kind);
   else pendingSounds.push(kind);
  }
  if (pendingSounds[0] === 'high' && playing) {
   // Let the temperature alarm through, then finish the interrupted queue.
   pendingSounds.splice(1,0,playing);
   playing = null;
  }
  playNextSound();
 }
 async function sound(kind, fallback = false) {
  const request = ++playback;
  playing = kind;
  const failed = error => {
   if (request !== playback) return;
   if (kind !== 'high' && kind !== 'notice' && !fallback && error?.name !== 'NotAllowedError') {
    void sound(kind,true);
    return;
   }
   stopSound();
   audioEnabled = false;
   audioStatus('No se pudo reproducir el sonido. Pulsa el altavoz de la cabecera y revisa el audio del navegador.');
  };
  audio.onended = () => {
   if (request !== playback) return;
   playing = null;
   playNextSound();
  };
  audio.onerror = () => failed(audio.error);
  const clip = fallback ? 'notice' : kind;
  audio.src = clipURLs.get(clip) || audioPaths[clip];
  try {
   await audio.play();
   if (request === playback) {
    audioEnabled = true;
    prepareAudio();
    audioStatus('Sonido activo en esta pestaña.');
   }
  } catch (error) { failed(error); }
 }
 function toggleNotificationSound() {
  if (!audioEnabled) {
   stopSound();
   return sound('notice');
  }
  audioEnabled = false;
  stopSound();
  audioStatus('Sonido desactivado en esta pestaña.');
 }
 alertForm.addEventListener('toggle', () => {
  if (!settings.open || !$('settings-oven-group').open || !alertForm.open) return;
  if (!alertDraftReady) {
   for (const key of switches) $('alert-'+key).checked = preferences[key] === true;
   $('alert-limit').value = preferences.limit;
   $('alert-difference').value = preferences.difference;
   audioStatus(audioEnabled ? 'Sonido activo en esta pestaña.' : 'Sonido desactivado en esta pestaña.');
   alertDraftReady = true;
  }
 });
 settings.addEventListener('close', () => { alertDraftReady = false; });
 $('alert-audio').hidden = !!window.cjdAndroidSession;
 $('alert-audio').onclick = toggleNotificationSound;
 $('alert-save').onclick = safe(() => {
  const values = {};
  for (const key of switches) values[key] = $('alert-'+key).checked;
  for (const [field, option] of [['limit','high'],['difference','deviation']]) {
   const input = $('alert-'+field);
   input.required = values[option];
   if (!input.reportValidity()) return;
   values[field] = input.value ? input.valueAsNumber : '';
  }
  localStorage.setItem(alertKey,JSON.stringify(values));
  preferences = values;
  audioStatus('Preferencias guardadas.' + (audioEnabled ? '' : ' Usa el altavoz de la cabecera para activar el sonido.'));
  alertObservation(state);
 });
 $('web-alert-dismiss').onclick = () => {
  alertList = [];
  $('web-alert-banner').hidden = true;
  $('web-alert-banner').classList.remove('temperature-warning');
  stopSound();
 };

 let highActive = false, deviationActive = false, deviationSamples = 0, lastSample = null;
 let sampleSource = null, lastFinish = null, lastFiring = null, haveScheduleReference = false;
 const seenSchedules = new Set(), connectionAlerts = new Map();

 function connectionIncident(key, problem, after, now) {
  if (!preferences[key] || !problem) {
   connectionAlerts.delete(key);
   return false;
  }
  const alert = connectionAlerts.get(key) || {since:now,shown:false};
  connectionAlerts.set(key,alert);
  if (!alert.shown && now - alert.since >= after) { alert.shown = true; return true; }
  return false;
 }

 function alertObservation(reading, now = Date.now()) {
  if (!reading.version || window.cjdAndroidSession) return;
  const alerts = [];
  const addNotice = (text, sound = 'notice') => alerts.push({text, sound});
  const confirmed = !reading.server_unavailable && reading.online;
  const active = !!reading.active_firing && [1,2].includes(reading.state);
  if (confirmed && active) lastFiring = reading.active_firing;
  if (confirmed && !active && !reading.finish_pending) lastFiring = null;
  if (connectionIncident('server', reading.server_unavailable && !!lastFiring,120000,now)) {
   addNotice('El panel lleva dos minutos sin responder durante la cocción.', 'server');
  }
  const connectedToPanel = !reading.server_unavailable;
  if (connectedToPanel && audioEnabled) prepareAudio();
  if (connectedToPanel && connectionIncident('modbus',reading.mode === 'physical' && active &&
      reading.communication_status !== 'connecting' && !reading.online,10000,now)) {
   addNotice('Se ha perdido la comunicación Modbus.', 'modbus');
  }
  if (connectedToPanel && connectionIncident('mqtt',active && reading.mqtt?.enabled &&
      !(reading.mqtt.connected && reading.mqtt.subscribed),10000,now)) {
   addNotice('Se ha perdido la conexión MQTT.', 'mqtt');
  }

  const source = reading.mode + ':' + reading.mode_generation;
  if (sampleSource !== source) {
   sampleSource = source;
   lastSample = null;
   highActive = deviationActive = false;
   deviationSamples = 0;
  }
  let temperatureWarning = '';
  if (preferences.high && preferences.limit > 0 && confirmed && Number.isFinite(reading.pv)) {
   if (reading.pv < preferences.limit - 3) highActive = false;
   if (!highActive && reading.pv > preferences.limit) {
    highActive = true;
    temperatureWarning = 'Temperatura elevada · PV ' + fmt(reading.pv) + ' °C · Límite ' + preferences.limit + ' °C';
   }
  } else if (!preferences.high) {
   highActive = false;
  }

  const program = reading.active_program;
  const rising = reading.state === 1 && Number.isInteger(reading.step) && reading.step > 0 &&
   program?.[reading.step]?.temperature > program?.[reading.step-1]?.temperature;
  const badDeviation = preferences.deviation && preferences.difference > 0 && confirmed &&
   active && rising && Number.isFinite(reading.pv) && Number.isFinite(reading.sv) &&
   Math.abs(reading.pv-reading.sv) > preferences.difference;
  if (!badDeviation) {
   deviationSamples = 0;
   if (confirmed || !preferences.deviation) deviationActive = false;
  } else if (reading.timestamp && reading.timestamp !== lastSample && !deviationActive && ++deviationSamples >= 3) {
   deviationActive = true;
   addNotice('Desviación en subida · PV ' + fmt(reading.pv) + ' °C · SV ' + fmt(reading.sv) + ' °C');
  }
  if (confirmed) lastSample = reading.timestamp;

  if (connectedToPanel) {
   if (reading.finish_pending && reading.completed_firing_id && reading.completed_firing_id !== lastFinish) {
    if (preferences.finished && lastFiring === reading.completed_firing_id) addNotice('Cocción finalizada.', 'finished');
    lastFinish = reading.completed_firing_id;
   }
   for (const result of reading.schedule_results || []) {
    if (result.result === 'attempting' || seenSchedules.has(result.id)) continue;
    seenSchedules.add(result.id);
    if (seenSchedules.size > 64) seenSchedules.delete(seenSchedules.values().next().value);
    if (haveScheduleReference && preferences.scheduled && !['started','cancelled'].includes(result.result)) {
     const reasons = {no_modbus:'Sin Modbus',memory_changed:'Cambió la memoria',state_changed:'Cambió el estado',
      unconfirmed:'Inicio sin confirmar',not_confirmed:'Pendiente de confirmación',expired:'Venció el horario',
      inactive:'Origen inactivo'};
     addNotice('Fallo de inicio programado · ' + (reasons[result.result] || 'Consulta el estado del horno'), 'scheduled');
    }
   }
   haveScheduleReference = true;
  }
  showAlerts(alerts, temperatureWarning);
 }

 function showAlerts(alerts, temperatureWarning = '') {
  if (!temperatureWarning && !alerts.length) return;
  const notices = alerts.map(({text}) => ({text, temperature: false}));
  if (temperatureWarning) notices.unshift({text: temperatureWarning, temperature: true});
  const unique = new Map();
  for (const notice of [...notices, ...alertList]) {
   if (!unique.has(notice.text)) unique.set(notice.text, notice);
  }
  alertList = [...unique.values()].sort((a,b) => Number(b.temperature) - Number(a.temperature)).slice(0,5);
  $('web-alert-message').textContent = alertList.map(notice => notice.text).join(' • ');
  const banner = $('web-alert-banner');
  banner.classList.toggle('temperature-warning',alertList.some(notice => notice.temperature));
  banner.hidden = false;
  enqueueSounds([...(temperatureWarning ? ['high'] : []), ...alerts.map(notice => notice.sound)]);
 }

 const eventAlerts = {
  power_lost:{option:'power',sound:'power'},
  interrupted:{option:'incident',sound:'incident'},
  possible_restart:{option:'incident',sound:'notice'}
 };
 let eventCursor = null, eventPending = false;
 async function watchEventAlerts() {
  if (window.cjdAndroidSession) return;
  if (!preferences.power && !preferences.incident) {
   eventCursor = null;
   return;
  }
  if (!state.version || state.server_unavailable || eventPending) return;
  eventPending = true;
  try {
   const since = eventCursor;
   const events = await api(since === null ? 'events' : 'events?after=' + since);
   if (!preferences.power && !preferences.incident) return;
   eventCursor = Math.max(since ?? 0, ...events.map(event => event.id));
   if (since !== null) showAlerts(events.filter(event => preferences[eventAlerts[event.kind]?.option])
    .map(event => ({text:event.message, sound:eventAlerts[event.kind].sound})));
  } catch {
   // Keep the cursor and retry when the panel answers again.
  } finally { eventPending = false; }
 }

 setInterval(() => { alertObservation(state); void watchEventAlerts(); },2500);
 alertObservation(state);
})();
