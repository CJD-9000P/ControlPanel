package es.cjd.panel;

import org.json.JSONObject;

/** Evaluate telemetry independently of WebView and never send commands. */
final class PowerAlerts {
    static final String POWER_RESTORED = "Alimentación del servidor recuperada";
    static final String FIRING_INTERRUPTED = "Cocción interrumpida o detenida";
    interface Sink { void send(int id, String title, String detail); }
    private final LocalHistory history;
    private final JSONObject data;
    private long lostAt, offlineAt;
    private boolean combined;
    private String previousFiring = "";
    private int step, minute;
    private boolean disconnected;

    PowerAlerts(LocalHistory history) {
        this.history = history;
        data = history.data;
        lostAt = data.optLong("lostAt");
        combined = data.optBoolean("combined");
        disconnected = data.optBoolean("gap");
        previousFiring = data.optString("observedFiring");
        step = data.optInt("step");
        minute = data.optInt("minute");
    }

    private String reading() {
        String last = data.optString("reading");
        return last.isEmpty() ? "" : "\nÚltima lectura guardada · " + last;
    }

    void observe(JSONObject state, long now, Sink sink) {
        boolean online = state.optBoolean("online");
        String id = FiringObservation.active(state);
        JSONObject schedule = state.optJSONObject("scheduled_start");
        String pending = schedule != null && schedule.optBoolean("needs_confirmation") ? schedule.optString("id") : "";
        if (!pending.equals(data.optString("pending"))) {
            history.put("pending", pending);
            if (!pending.isEmpty()) sink.send(30, "Inicio pendiente de confirmación",
                    "Memoria " + schedule.optInt("memory") + " · Revisa la hora en Gestionar programación.");
        }
        if (!"physical".equals(state.optString("mode"))) return;
        if (!online) {
            if (offlineAt == 0) offlineAt = now;
            disconnected = true;
        } else {
            int currentStep = state.optInt("step"), currentMinute = state.optInt("minutes");
            boolean gap = disconnected;
            if (!previousFiring.isEmpty() && gap) {
                if (id.isEmpty() && state.optInt("state",-1) == 0 && !state.optBoolean("finish_pending")
                        && !FiringObservation.confirmedFinish(previousFiring,state)) {
                    sink.send(29, FIRING_INTERRUPTED,
                            "El programador está parado · PV " + state.optString("pv") + " °C" + reading());
                } else if (!id.isEmpty() && (!previousFiring.equals(id) || currentStep < step
                        || (currentStep == step && currentMinute < minute))) {
                    sink.send(31, "Posible reinicio del programador",
                            "Antes T" + step + " · Ahora T" + currentStep + ". Comprueba la cocción.");
                }
            }
            if (!id.equals(previousFiring) || currentStep != step || currentMinute != minute) {
                history.put("observedFiring", id);
                history.put("step", currentStep);
                history.put("minute", currentMinute);
            }
            previousFiring = id;
            step = currentStep;
            minute = currentMinute;
            offlineAt = 0;
            disconnected = false;
        }
        JSONObject power = state.optJSONObject("server_power");
        if (power == null || power.isNull("external")) return;
        int battery = power.optInt("battery_percent",-1);
        String level = battery < 0 ? "" : " · Batería " + battery + " %";
        if (power.optBoolean("external")) {
            if (lostAt > 0) {
                long seconds = Math.max(0, now-lostAt)/1000;
                String detail = " · Modbus sin respuesta";
                if (online) {
                    int status = state.optInt("state",-1);
                    String label = status == 0 ? "Parado" : status == 1 ? "En marcha" : status == 2 ? "En pausa" : "Estado desconocido";
                    detail = " · " + label + " · PV " + state.optString("pv") + " °C";
                    if (!data.isNull("cutPV") && !state.isNull("pv")) {
                        int delta = state.optInt("pv")-data.optInt("cutPV");
                        detail += " · Variación " + (delta>0 ? "+" : "") + delta + " °C";
                    }
                }
                sink.send(27, POWER_RESTORED,
                        "Desde el primer aviso · " + seconds/60 + " min " + seconds%60 + " s"
                        + detail);
                history.put("lostAt", lostAt = 0);
                history.put("combined", combined = false);
                history.put("warning", 0);
            }
            return;
        }
        if (lostAt == 0) {
            history.put("lostAt", lostAt = now);
            history.put("cutPV", online ? state.opt("pv") : data.opt("lastPV"));
            sink.send(27, "Servidor sin alimentación externa", "Comprueba el suministro del portátil" + level + reading());
        }
        if (!combined && offlineAt > 0 && Math.abs(offlineAt-lostAt) <= 15000
                && now-Math.max(lostAt,offlineAt) >= 10000) {
            history.put("combined", combined = true);
            sink.send(27, "Posible corte eléctrico", "Sin alimentación externa ni comunicación Modbus" + level + reading());
        }
        int threshold = battery < 0 || battery > 20 ? 0 : battery <= 10 ? 10 : 20;
        int warned = data.optInt("warning", 0);
        if (threshold > 0 && (warned == 0 || threshold < warned)) {
            history.put("warning", threshold);
            sink.send(28, "Batería baja del servidor", "Queda un " + battery + " %. El panel podría apagarse.");
        }
    }

    void unreachable() { disconnected = true; }
}
