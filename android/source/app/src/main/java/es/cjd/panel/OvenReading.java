package es.cjd.panel;

import org.json.JSONObject;
import java.text.DecimalFormat;

/** Immutable summary from one monitor response, never from the saved offline samples. */
final class OvenReading {
    final String state, pv, sv;
    final boolean simulated;
    final long received;

    OvenReading(JSONObject data, long now) {
        received = now;
        simulated = "simulator".equals(data.optString("mode"));
        boolean online = data.optBoolean("online");
        if (!online) state = "connecting".equals(data.optString("communication_status"))
                ? "Conectando…" : simulated ? "Sin lectura" : "Sin Modbus";
        else if (data.optInt("state", -1) == 1) state = "Funcionando";
        else if (data.optInt("state", -1) == 2) state = "En pausa";
        else if (data.optBoolean("finish_pending")) state = "Finalizado";
        else if (data.optInt("state", -1) == 0 && data.optJSONObject("scheduled_start") != null)
            state = data.optJSONObject("scheduled_start").optBoolean("needs_confirmation")
                    ? "Por confirmar" : "Inicio programado";
        else state = data.optInt("state", -1) == 0 ? "Parado" : "Sin confirmar";
        pv = temperature(online ? data.optDouble("pv") : Double.NaN);
        sv = temperature(online ? data.optDouble("sv") : Double.NaN);
    }

    boolean stale(long now) { return now - received > 15000; }

    private static String temperature(double value) {
        return Double.isFinite(value) ? new DecimalFormat("0.##").format(value) + " °C" : "—";
    }
}
