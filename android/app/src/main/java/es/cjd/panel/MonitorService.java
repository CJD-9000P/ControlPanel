package es.cjd.panel;

import android.app.Notification;
import android.app.NotificationChannel;
import android.app.NotificationManager;
import android.app.PendingIntent;
import android.app.Service;
import android.content.Context;
import android.content.Intent;
import android.os.IBinder;
import android.os.PowerManager;
import android.os.SystemClock;

import org.json.JSONArray;
import org.json.JSONObject;

import static es.cjd.panel.PanelSettings.Alert.*;

import java.io.IOException;
import java.net.HttpURLConnection;
import java.nio.charset.StandardCharsets;
import java.util.concurrent.Executors;
import java.util.concurrent.ScheduledExecutorService;
import java.util.concurrent.TimeUnit;

public final class MonitorService extends Service {
    static final String STOP = "es.cjd.panel.STOP";
    private static final String MONITOR = "monitor";
    private static final String CONNECTION = "connection_cjd_sound";
    private static final String TEMPERATURE = "temperature_cjd_sound";
    private static final String MODBUS_LOST = "Comunicación Modbus perdida";
    private static final String MQTT_LOST = "Comunicación MQTT perdida";
    private static final int ONGOING_ID = 10;
    private static final int OUTAGE_ID = 20;
    private static final String WATCHING = "Vigilancia de avisos en segundo plano";
    enum Link { CONFIRMED, LOST, UNKNOWN }
    static final class Connections {
        final Link panel, modbus;
        final String detail;
        final boolean simulated;
        final OvenReading reading;
        final String mqttStatus;

        Connections(Link panel, Link modbus, String detail) {
            this(panel, modbus, detail, null);
        }

        Connections(Link panel, Link modbus, String detail, OvenReading reading) {
            this(panel, modbus, detail, reading, null);
        }

        Connections(Link panel, Link modbus, String detail, OvenReading reading, String mqttStatus) {
            this.panel = panel;
            this.modbus = modbus;
            this.detail = detail;
            this.reading = reading;
            this.simulated = reading != null && reading.simulated;
            this.mqttStatus = mqttStatus;
        }
    }

    static final Connections UNCONFIRMED = new Connections(Link.UNKNOWN, Link.UNKNOWN, "Conexión sin confirmar");
    static volatile boolean running;
    private static volatile MonitorService instance;
    private ScheduledExecutorService executor;
    private PowerManager.WakeLock wakeLock;
    private volatile boolean monitoring;
    private String lastStatus = WATCHING;
    private final java.util.concurrent.ConcurrentMap<String, Watch> watches =
            new java.util.concurrent.ConcurrentHashMap<>();

    static Connections connections(PanelSettings settings) {
        Watch watch = watchFor(settings.id);
        return watch == null || !settings.serverUrl().equals(watch.lastUrl) ? UNCONFIRMED : watch.connections;
    }

    static String lastReading(PanelSettings settings) {
        Watch watch = watchFor(settings.id);
        String display = watch == null ? null : watch.latestReading;
        return display != null && settings.serverUrl().equals(watch.lastUrl) ? display : settings.savedReading();
    }

    private static Watch watchFor(String id) {
        MonitorService service = instance;
        return service == null ? null : service.watches.get(id);
    }

    static void channels(Context context, NotificationManager manager) {
        manager.createNotificationChannel(new NotificationChannel(MONITOR, "Vigilancia del panel",
                NotificationManager.IMPORTANCE_LOW));
        alertChannel(context, manager, CONNECTION, "connection", "Alertas de comunicación");
        alertChannel(context, manager, TEMPERATURE, "temperature", "Alertas de temperatura");
    }

    static String mqttStatus(JSONObject broker) {
        if (broker == null || !broker.optBoolean("enabled")) return null;
        if (!broker.optBoolean("connected")) return "MQTT desconectado";
        return broker.optBoolean("subscribed") ? "MQTT conectado" : "MQTT conectando";
    }

    private static void alertChannel(Context context, NotificationManager manager, String id,
                                     String previousId, String name) {
        if (manager.getNotificationChannel(id) != null) return;
        NotificationChannel previous = manager.getNotificationChannel(previousId);
        NotificationChannel channel = new NotificationChannel(id, name, previous == null
                ? NotificationManager.IMPORTANCE_HIGH : previous.getImportance());
        channel.enableVibration(previous == null || previous.shouldVibrate());
        if (previous != null && previous.getVibrationPattern() != null)
            channel.setVibrationPattern(previous.getVibrationPattern());
        android.media.AudioAttributes attributes = new android.media.AudioAttributes.Builder()
                .setUsage(android.media.AudioAttributes.USAGE_NOTIFICATION).build();
        android.net.Uri sound = alertSound(context, "cjd_notice");
        if (previous != null && (previous.getSound() == null
                || (android.os.Build.VERSION.SDK_INT >= 30 && previous.hasUserSetSound()))) {
            sound = previous.getSound();
            if (previous.getAudioAttributes() != null) attributes = previous.getAudioAttributes();
        }
        channel.setSound(sound, attributes);
        manager.createNotificationChannel(channel);
    }

    private static android.net.Uri alertSound(Context context, String resource) {
        return android.net.Uri.parse("android.resource://" + context.getPackageName() + "/raw/" + resource);
    }

    private enum Voice {
        PANEL("Panel inaccesible", "panel"), MODBUS("Modbus inaccesible", "modbus"),
        MQTT("MQTT no disponible", "mqtt"), SCHEDULE("Fallo de inicio programado", "schedule"),
        FINISHED("Cocción finalizada", "finished"), POWER_LOST("Pérdida de alimentación", "power_lost"),
        INTERRUPTION("Interrupción de la cocción", "interruption");

        final String label, resource;
        Voice(String label, String key) {
            this.label = label;
            resource = "cjd_voice_" + key;
        }
    }

    private static Voice voiceFor(int id, String title) {
        switch (id) {
            case OUTAGE_ID: return Voice.PANEL;
            case 21: return MODBUS_LOST.equals(title) ? Voice.MODBUS : null;
            case 22: return MQTT_LOST.equals(title) ? Voice.MQTT : null;
            case 26: return Voice.FINISHED;
            case 27: return PowerAlerts.POWER_RESTORED.equals(title) ? null : Voice.POWER_LOST;
            case 29: return PowerAlerts.FIRING_INTERRUPTED.equals(title) ? Voice.INTERRUPTION : null;
            case ScheduleAlerts.ISSUE: return ScheduleAlerts.START_FAILED.equals(title) ? Voice.SCHEDULE : null;
            default: return null;
        }
    }

    private String notificationChannel(String channel, int id, String title) {
        if (!CONNECTION.equals(channel)) return channel;
        Voice voice = voiceFor(id, title);
        if (voice == null) return channel;

        NotificationManager notifications = manager();
        NotificationChannel general = notifications.getNotificationChannel(channel);
        // Use the system channel for playback so DND and user channel settings apply.
        // Keep the existing route if the user silenced it or picked their own sound.
        if (general == null || general.getImportance() < NotificationManager.IMPORTANCE_DEFAULT
                || !alertSound(this, "cjd_notice").equals(general.getSound())
                || (android.os.Build.VERSION.SDK_INT >= 30 && general.hasUserSetSound())) return channel;

        String voiceId = voice.resource;
        if (notifications.getNotificationChannel(voiceId) == null) {
            NotificationChannel spoken = new NotificationChannel(voiceId, voice.label, general.getImportance());
            if (general.getVibrationPattern() != null) spoken.setVibrationPattern(general.getVibrationPattern());
            spoken.enableVibration(general.shouldVibrate());
            spoken.enableLights(general.shouldShowLights());
            spoken.setLightColor(general.getLightColor());
            spoken.setLockscreenVisibility(general.getLockscreenVisibility());
            spoken.setSound(alertSound(this, voice.resource), general.getAudioAttributes());
            notifications.createNotificationChannel(spoken);
        }
        return voiceId;
    }

    private PendingIntent openApp() {
        return PendingIntent.getActivity(this, 0, new Intent(this, PanelActivity.class),
                PendingIntent.FLAG_IMMUTABLE | PendingIntent.FLAG_UPDATE_CURRENT);
    }

    private Notification ongoing(String message) {
        PendingIntent stop = PendingIntent.getService(this, 1, new Intent(this, MonitorService.class).setAction(STOP),
                PendingIntent.FLAG_IMMUTABLE);
        return new Notification.Builder(this, MONITOR).setSmallIcon(R.drawable.ic_cjd_notification)
                .setContentTitle("Vigilancia CJD activa").setContentText(message).setOngoing(true)
                .setStyle(new Notification.BigTextStyle().bigText(message))
                .setContentIntent(openApp()).addAction(new Notification.Action.Builder(null, "Detener", stop).build())
                .build();
    }

    private synchronized void updateStatus() {
        if (!monitoring) return;
        String message = watches.values().stream().map(Watch::summaryLine)
                .filter(java.util.Objects::nonNull)
                .collect(java.util.stream.Collectors.joining("\n"));
        if (message.isEmpty()) message = WATCHING;
        if (!message.equals(lastStatus)) {
            lastStatus = message;
            manager().notify(ONGOING_ID, ongoing(message));
        }
    }

    private NotificationManager manager() { return getSystemService(NotificationManager.class); }

    @Override public int onStartCommand(Intent intent, int flags, int startId) {
        if (intent != null && STOP.equals(intent.getAction())) {
            stopSelf();
            return START_NOT_STICKY;
        }
        if (executor != null) return START_NOT_STICKY;
        channels(this, manager());
        startForeground(ONGOING_ID, ongoing(WATCHING));
        monitoring = true;
        running = true;
        wakeLock = getSystemService(PowerManager.class).newWakeLock(PowerManager.PARTIAL_WAKE_LOCK, "CJD:Monitor");
        wakeLock.acquire();
        executor = Executors.newScheduledThreadPool(4);
        instance = this;
        executor.scheduleWithFixedDelay(this::reconcileWatches, 0, 3, TimeUnit.SECONDS);
        return START_NOT_STICKY;
    }

    private void reconcileWatches() {
        if (!monitoring) return;
        java.util.Set<String> available = new java.util.HashSet<>();
        for (PanelSettings settings : PanelSettings.profiles(this)) {
            available.add(settings.id);
            if (watches.containsKey(settings.id)) continue;
            Watch watch = new Watch(settings);
            watches.put(settings.id, watch);
            try {
                watch.future = executor.scheduleWithFixedDelay(watch::poll, 0, 3, TimeUnit.SECONDS);
            } catch (java.util.concurrent.RejectedExecutionException stopped) {
                watches.remove(settings.id, watch);
                return;
            }
        }
        for (String id : watches.keySet()) {
            if (available.contains(id)) continue;
            Watch removed = watches.remove(id);
            if (removed == null) continue;
            removed.future.cancel(true);
            for (int notification = OUTAGE_ID; notification <= ScheduleAlerts.UNCERTAIN; notification++) manager().cancel(id, notification);
        }
        updateStatus();
    }

    @Override public IBinder onBind(Intent intent) { return null; }

    @Override public void onDestroy() {
        monitoring = false;
        instance = null;
        running = false;
        if (executor != null) executor.shutdownNow();
        for (String id : watches.keySet()) manager().cancel(id, OUTAGE_ID);
        if (wakeLock != null && wakeLock.isHeld()) wakeLock.release();
        stopForeground(STOP_FOREGROUND_REMOVE);
        super.onDestroy();
    }

    private final class Watch {
        private final PanelSettings settings;
        private java.util.concurrent.ScheduledFuture<?> future;
        private volatile Connections connections = UNCONFIRMED;
        private volatile String lastUrl, latestReading, summary;
        private String lastPassword;
        private long nextReadingSave;
        private Object latestPV;
        private final PanelOutage outage = new PanelOutage();
        private final Alarm modbus = new Alarm(21, CONNECTION, MODBUS_LOST, "Comunicación Modbus recuperada", 1);
        private final Alarm mqtt = new Alarm(22, CONNECTION, MQTT_LOST, "Comunicación MQTT recuperada", 2);
        private final Alarm high = new Alarm(23, TEMPERATURE, "Temperatura alta", null, 1);
        private final Alarm difference = new Alarm(24, TEMPERATURE, "Desviación entre PV y SV", null, 3);
        private LocalHistory history;
        private PowerAlerts power;
        private ScheduleAlerts schedules;
        private JSONObject previousReading;
        private String pendingStart = "";
        private int startChecks;
        private boolean hasReference;

        Watch(PanelSettings settings) { this.settings = settings; }

        private boolean available() {
            return monitoring && settings.configured() && watches.get(settings.id) == this;
        }

        private String summaryLine() {
            String message = summary;
            return message == null ? null : settings.name() + " · " + message;
        }

        private void status(String message) {
            summary = message;
            updateStatus();
        }

        private void poll() {
            if (!available()) return;
            HttpURLConnection connection = null;
            boolean reached = false, denied = false;
            long attemptStarted = SystemClock.elapsedRealtime();
            try {
                String password = settings.password();
                String url = settings.serverUrl();
                if (!url.equals(lastUrl) || !password.equals(lastPassword)) {
                    history = LocalHistory.read(settings);
                    power = new PowerAlerts(history);
                    schedules = new ScheduleAlerts(history);
                    latestReading = null;
                    latestPV = null;
                    connections = UNCONFIRMED;
                    lastUrl = url;
                    lastPassword = password;
                    nextReadingSave = 0;
                    outage.reset();
                    manager().cancel(settings.id, OUTAGE_ID);
                    modbus.forget(); mqtt.forget(); high.forget(); difference.forget();
                    hasReference = false;
                    previousReading = null;
                    pendingStart = "";
                }
                connection = PanelHttp.open(url + "api/state?view=monitor");
                PanelHttp.authenticate(connection, password);
                int code = connection.getResponseCode();
                if (!available() || !url.equals(settings.serverUrl())) return;
                reached = code > 0;
                denied = code == 401 || code == 403;
                JSONObject state = PanelOutage.read(connection, code);
                if (!available() || !url.equals(settings.serverUrl())) return;
                apply(state);
                clearOutage();
            } catch (Exception error) {
                if (!available() || !settings.serverUrl().equals(lastUrl)) return;
                String detail = denied ? "El panel rechazó el acceso. Revisa la contraseña."
                        : reached ? "El panel responde sin datos válidos." : "Panel inaccesible.";
                connections = new Connections(reached ? Link.CONFIRMED : Link.LOST, Link.UNKNOWN, detail);
                if (power != null) {
                    power.unreachable();
                    noteGap();
                    schedules.unavailable(System.currentTimeMillis(), this::scheduleNotice);
                }
                boolean eligible = settings.enabled(PANEL) && (previousReading != null
                        ? previousReading.optInt("state") == 1 && !FiringObservation.active(previousReading).isEmpty()
                        : history != null && history.data.optBoolean("running"));
                status(eligible ? "Comprobando la conexión con el panel…" : null);
                if (outage.failed(eligible, attemptStarted, SystemClock.elapsedRealtime())) {
                    post(OUTAGE_ID, CONNECTION, "Dos minutos sin datos válidos del panel",
                            detail+" La última lectura indicaba una cocción en marcha.");
                }
                modbus.pause(); mqtt.pause(); high.pause(); difference.pause();
            } finally {
                if (connection != null) connection.disconnect();
                if (history != null && available()) history.save(settings);
            }
        }

        private void noteGap() {
            if (history == null || history.data.optBoolean("gap")) return;
            history.put("gap", true);
            nextReadingSave = 0;
            if (latestReading != null) {
                history.put("reading", latestReading);
                history.put("lastPV", latestPV);
            }
        }

        private void clearOutage() {
            if (outage.reset()) {
                manager().cancel(settings.id, OUTAGE_ID);
                if (history != null) history.event("Panel accesible", "El servidor vuelve a enviar datos válidos.");
            }
        }

        private JSONArray events() throws Exception {
            HttpURLConnection connection = PanelHttp.open(lastUrl + "api/events");
            try {
                PanelHttp.authenticate(connection, lastPassword);
                if (connection.getResponseCode() != 200) throw new IOException("No se pudo leer el registro de eventos");
                return new JSONArray(new String(PanelHttp.read(connection, 200_000), StandardCharsets.UTF_8));
            } finally {
                connection.disconnect();
            }
        }

        private void scheduleNotice(int id, String title, String detail) {
            if (settings.enabled(SCHEDULED)) post(id, CONNECTION, title, detail);
            else history.event(title, detail);
        }

        private void firingAlerts(JSONObject state, String device) {
            String firing = FiringObservation.active(state);
            boolean legacy = !state.has("schedule_results");
            if (!legacy || !firing.equals(pendingStart) || !settings.enabled(SCHEDULED)) pendingStart = "";
            if (previousReading != null) {
                if (legacy && settings.enabled(SCHEDULED) && state.optInt("state") == 1 && !firing.isEmpty()
                        && !firing.equals(FiringObservation.active(previousReading))) {
                    pendingStart = firing;
                    startChecks = 0;
                }
            }
            // After a service restart, only the matching ID in the last confirmed sample proves a finish.
            String priorId = previousReading == null ? history.data.optString("sampleId")
                    : FiringObservation.active(previousReading);
            if (settings.enabled(FINISH) && (previousReading == null
                    ? FiringObservation.confirmedFinish(priorId,state)
                    : FiringObservation.finished(previousReading,state))) {
                post(26, CONNECTION, "Cocción finalizada", device + " · Último tramo completado",
                        priorId.matches("[0-9a-f]{32}") ? "history/" + priorId : "history");
            }
            previousReading = state;
            if (pendingStart.isEmpty() || state.optInt("state") != 1) return;
            try {
                if (FiringObservation.scheduledRun(events(), pendingStart, state.optInt("memory"))) {
                    post(25, CONNECTION, "Cocción programada iniciada", device + " · Memoria " + state.optInt("memory"));
                    pendingStart = "";
                } else if (++startChecks >= 3) {
                    pendingStart = "";
                }
            } catch (Exception error) {
                if (++startChecks >= 3) pendingStart = "";
            }
        }

        private void apply(JSONObject state) throws Exception {
            String link = state.getString("communication_status");
            boolean online = state.getBoolean("online");
            boolean simulated = "simulator".equals(state.optString("mode"));
            if (!online) noteGap();
            boolean awaitingStart = schedules.warned();
            schedules.observe(state, this::scheduleNotice);
            if (awaitingStart && !schedules.warned()) manager().cancel(settings.id, ScheduleAlerts.UNCERTAIN);
            power.observe(state, System.currentTimeMillis(), (id, title, detail) -> {
                PanelSettings.Alert option = id == 30 ? RECOVERED : (id == 29 || id == 31 ? INCIDENT : POWER);
                if (settings.enabled(option)) post(id, CONNECTION, title, detail);
                else history.event(title, detail);
            });
            JSONObject broker = state.optJSONObject("mqtt");
            connections = new Connections(Link.CONFIRMED,
                    online ? Link.CONFIRMED : "connecting".equals(link) ? Link.UNKNOWN : Link.LOST,
                    "Panel accesible", new OvenReading(state, SystemClock.elapsedRealtime()), mqttStatus(broker));
            boolean active = !FiringObservation.active(state).isEmpty() && (state.optInt("state") == 1 || state.optInt("state") == 2);
            boolean notify = hasReference && active;
            hasReference = true;
            boolean physical = "physical".equals(state.optString("mode"));
            String device = physical ? "Programador físico" : "Simulador";
            if (simulated) modbus.forget();
            else if ("connecting".equals(link)) modbus.pause();
            else modbus.update(settings.enabled(MODBUS), notify, !online, device + " · " + link);
            if (broker != null && broker.optBoolean("enabled")) {
                mqtt.update(settings.enabled(MQTT), notify, !(broker.optBoolean("connected") && broker.optBoolean("subscribed")),
                        "Estado de la integración MQTT del servidor.");
            } else {
                mqtt.forget();
            }

            if (online) firingAlerts(state, device);
            else pendingStart = "";
            double pv = state.optDouble("pv");
            double sv = state.optDouble("sv");
            if (!online || !Double.isFinite(pv) || !Double.isFinite(sv)) {
                status(active ? device + " · Sin lectura confirmada durante la cocción" : null);
                high.pause(); difference.pause();
                return;
            }
            String values = device + " · PV " + number(pv) + " °C · SV " + number(sv) + " °C";
            String timestamp = state.optString("timestamp");
            try {
                java.time.Instant instant = java.time.OffsetDateTime.parse(timestamp).toInstant();
                String time = java.time.format.DateTimeFormatter.ofPattern("d/M/yyyy HH:mm:ss")
                        .withZone(java.time.ZoneId.systemDefault()).format(instant);
                String display = values + "\nLectura del " + time;
                latestReading = LocalHistory.readingText(state, display);
                latestPV = state.opt("pv");
                long now = SystemClock.elapsedRealtime();
                String firing = FiringObservation.active(state);
                if ((now >= nextReadingSave || !firing.equals(history.data.optString("sampleId"))
                        || state.optInt("state") != history.data.optInt("sampleState",-1)
                        || state.optInt("step") != history.data.optInt("sampleStep",-1))
                        && lastUrl.equals(settings.serverUrl())) {
                    history.sample(state, display, instant.toEpochMilli());
                    history.put("sampleId", firing);
                    history.put("sampleState", state.optInt("state"));
                    history.put("sampleStep", state.optInt("step"));
                    settings.rememberReading(lastUrl, latestReading);
                    nextReadingSave = now + 30000;
                }
            } catch (java.time.format.DateTimeParseException ignored) {
                // Unconfirmed timestamp is unusable as a last reading.
            }
            status(active ? values : null);
            double max = settings.max();
            double deviation = settings.deviation();
            high.update(settings.enabled(HIGH) && max > 0, notify, active && pv > max, values + " · Límite " + number(max) + " °C");
            difference.update(settings.enabled(DEVIATION) && deviation > 0, notify,
                    active && FiringObservation.checksDeviation(state) && Math.abs(pv - sv) > deviation, values + " · Límite de diferencia " + number(deviation) + " °C");
        }

        private String number(double value) {
            return new java.text.DecimalFormat("0.##").format(value);
        }

        private void post(int id, String channel, String title, String detail) {
            post(id, channel, title, detail, "control");
        }

        private void post(int id, String channel, String title, String detail, String route) {
            if (!available() || !settings.serverUrl().equals(lastUrl)) return;
            history.event(title, detail);
            Intent intent = new Intent(MonitorService.this, PanelActivity.class)
                    .addFlags(Intent.FLAG_ACTIVITY_CLEAR_TOP | Intent.FLAG_ACTIVITY_SINGLE_TOP)
                    .setData(android.net.Uri.parse("cjd://alert/" + settings.id + "/" + id))
                    .putExtra(PanelActivity.EXTRA_PROFILE, settings.id)
                    .putExtra(PanelActivity.EXTRA_ROUTE, route).putExtra(PanelActivity.EXTRA_SERVER, lastUrl);
            PendingIntent destination = PendingIntent.getActivity(MonitorService.this, id, intent,
                    PendingIntent.FLAG_IMMUTABLE | PendingIntent.FLAG_UPDATE_CURRENT);
            manager().notify(settings.id, id, new Notification.Builder(MonitorService.this, notificationChannel(channel, id, title))
                    .setSmallIcon(R.drawable.ic_cjd_notification).setContentTitle(settings.name() + " · " + title)
                    .setContentText(detail).setStyle(new Notification.BigTextStyle().bigText(detail))
                    .setContentIntent(destination).setAutoCancel(true).build());
        }

        private final class Alarm {
            private final int id;
            private final String channel, failure, recovery;
            private final int required;
            private int failures;
            private boolean active;

            Alarm(int id, String channel, String failure, String recovery, int required) {
                this.id = id;
                this.channel = channel;
                this.failure = failure;
                this.recovery = recovery;
                this.required = required;
            }

            void pause() { failures = 0; }

            void forget() {
                pause();
                active = false;
            }

            void update(boolean enabled, boolean notify, boolean failed, String detail) {
                if (!monitoring) return;
                if (!enabled) {
                    forget();
                    return;
                }
                if (!notify) {
                    pause();
                    active = failed;
                    return;
                }
                if (!failed) {
                    pause();
                    if (active && recovery != null) post(id, channel, recovery, detail);
                    active = false;
                } else if (!active && ++failures >= required) {
                    active = true;
                    post(id, channel, failure, detail);
                }
            }

        }
    }
}
