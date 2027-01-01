package es.cjd.panel;

import java.time.Instant;
import org.json.JSONArray;
import org.json.JSONObject;

/** Read-only reconciliation. The panel alone decides whether to issue a start. */
final class ScheduleAlerts {
    static final String START_FAILED = "Inicio programado cancelado";
    static final int STARTED = 25, ISSUE = 32, UNCERTAIN = 33;
    private static final long GRACE = 30_000;
    private final LocalHistory history;
    private final JSONObject data;

    ScheduleAlerts(LocalHistory history) {
        this.history = history;
        data = history.data;
    }

    private static long due(JSONObject row) {
        Instant value = FiringObservation.instant(row.optString("start_at"));
        return value == null ? 0 : value.toEpochMilli();
    }

    private static String label(int memory,long time) {
        return "Memoria " + memory + " · " + LocalHistory.date(time);
    }

    private void remember(JSONObject next) {
        String id = next == null ? "" : next.optString("id");
        if (id.equals(data.optString("watchStart"))) return;
        history.put("watchStart",id);
        history.put("watchDue",next == null ? 0L : due(next));
        history.put("watchMemory",next == null ? 0 : next.optInt("memory"));
        history.put("watchWarned",false);
    }

    void unavailable(long now, PowerAlerts.Sink sink) {
        long time = data.optLong("watchDue");
        if (time <= 0 || now-time < GRACE || data.optBoolean("watchWarned")) return;
        history.put("watchWarned",true);
        sink.send(UNCERTAIN, "No se ha podido confirmar el inicio",
                label(data.optInt("watchMemory"),time) + " · Sin datos del panel. Comprueba el programador.");
    }

    boolean warned() { return data.optBoolean("watchWarned"); }

    void observe(JSONObject state, PowerAlerts.Sink sink) {
        JSONArray results = state.optJSONArray("schedule_results");
        if (results == null) return; // Older panels use the event log.
        JSONObject pending = state.optJSONObject("scheduled_start");
        String watched = data.optString("watchStart");
        String seen = data.optString("startResults");
        boolean first = !data.has("startResults");
        StringBuilder nextSeen = new StringBuilder("|");
        for (int i=0; i<results.length(); i++) {
            JSONObject row = results.optJSONObject(i);
            if (row == null) continue;
            String id = row.optString("id");
            if (id.isEmpty()) continue;
            // The authorization has been consumed but Modbus may still be confirming RUN.
            if ("attempting".equals(row.optString("result"))) {
                if (pending == null) pending = row;
                continue;
            }
            if (pending != null && id.equals(pending.optString("id"))) pending = null;
            nextSeen.append(id).append('|');
            // On first enrolment do not replay events from earlier firings.
            if (seen.contains("|"+id+"|") || (first && !id.equals(watched))) continue;
            boolean resolving = id.equals(watched) && data.optBoolean("watchWarned");
            String detail = label(row.optInt("memory"),due(row));
            String reason;
            switch (row.optString("result")) {
                case "started":
                    if (row.isNull("firing_id") || row.optString("firing_id").isEmpty()) {
                        sink.send(ISSUE,"Inicio sin confirmar",detail);
                        continue;
                    }
                    sink.send(STARTED,"Cocción programada iniciada",detail);
                    continue;
                case "cancelled":
                    if (resolving) sink.send(ISSUE,"Programación cancelada desde el panel",detail);
                    continue;
                case "no_modbus": reason="Sin comunicación Modbus a la hora prevista."; break;
                case "memory_changed": reason="Cambió el contenido de la memoria."; break;
                case "state_changed": reason="Cambió el estado del programador."; break;
                case "inactive": reason="La conexión programada estaba inactiva."; break;
                case "restart_expired": reason="La hora ya había pasado al reiniciar el servidor."; break;
                case "not_confirmed": reason="Faltó confirmar la programación tras el reinicio."; break;
                case "expired": reason="Se superó la hora de inicio."; break;
                default:
                    sink.send(ISSUE,"Inicio sin confirmar",
                            detail+" · El servidor no pudo verificar el arranque. Comprueba el programador.");
                    continue;
            }
            sink.send(ISSUE,START_FAILED,detail+" · "+reason);
        }
        if (!seen.contentEquals(nextSeen)) history.put("startResults",nextSeen.toString());
        remember(pending);
    }
}
