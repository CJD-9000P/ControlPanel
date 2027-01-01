package es.cjd.panel;

import org.json.JSONObject;
import java.text.DecimalFormat;
import java.time.OffsetDateTime;
import java.time.format.DateTimeParseException;

/** Immutable summary from one monitor response. */
final class OvenReading {
    final String state, pv, sv, mode, port;
    final boolean simulated, online, scheduled;
    final long received;
    final Sample sample;

    OvenReading(JSONObject data, long now) {
        received = now;
        mode = data.optString("mode");
        port = data.optString("port", "");
        simulated = "simulator".equals(mode);
        online = data.optBoolean("online");
        JSONObject schedule = data.optJSONObject("scheduled_start");
        scheduled = schedule != null || data.optBoolean("scheduled");
        if (!online) state = "Sin lectura Modbus";
        else if (data.optInt("state", -1) == 1) state = "Funcionando";
        else if (data.optInt("state", -1) == 2) state = "Pausado";
        else if (data.optBoolean("finish_pending")) state = "Finalizado";
        else if (scheduled) state = schedule != null && schedule.optBoolean("needs_confirmation")
                ? "Por confirmar" : "Cocción programada";
        else state = data.optInt("state", -1) == 0 ? "Parado" : "Sin confirmar";
        pv = temperature(online ? data.optDouble("pv") : Double.NaN);
        sv = temperature(online ? data.optDouble("sv") : Double.NaN);
        sample = Sample.from(data);
    }

    boolean stale(long now) { return now - received > 15000; }

    private static String temperature(double value) {
        return Double.isFinite(value) ? new DecimalFormat("0.##").format(value) + " °C" : "—";
    }

    static final class Sample {
        final String pv, sv, mode, port;
        final long stamp;

        private Sample(JSONObject data, long stamp) {
            this.stamp = stamp;
            pv = temperature(data.optDouble("pv"));
            sv = temperature(data.optDouble("sv"));
            mode = data.optString("mode");
            port = data.optString("port", "");
        }

        static Sample from(JSONObject data) {
            if (data == null || !Double.isFinite(data.optDouble("pv"))
                    || !Double.isFinite(data.optDouble("sv"))) return null;
            try {
                long stamp = OffsetDateTime.parse(data.optString("timestamp")).toInstant().toEpochMilli();
                return new Sample(data, stamp);
            } catch (DateTimeParseException invalid) {
                return null;
            }
        }

        static Sample fromPreviousDisplay(String display) {
            java.util.regex.Matcher parts = java.util.regex.Pattern.compile(
                    "^(Programador físico|Simulador) · PV (-?[0-9]+(?:[.,][0-9]+)?) °C · SV (-?[0-9]+(?:[.,][0-9]+)?) °C\\nLectura del ([0-9/]+ [0-9:]+)")
                    .matcher(display);
            if (!parts.find()) return null;
            try {
                long stamp = java.time.LocalDateTime.parse(parts.group(4),
                        java.time.format.DateTimeFormatter.ofPattern("d/M/yyyy HH:mm:ss"))
                        .atZone(java.time.ZoneId.systemDefault()).toInstant().toEpochMilli();
                JSONObject values = new JSONObject()
                        .put("mode","Simulador".equals(parts.group(1))?"simulator":"physical")
                        .put("pv",Double.parseDouble(parts.group(2).replace(',','.')))
                        .put("sv",Double.parseDouble(parts.group(3).replace(',','.')));
                return new Sample(values, stamp);
            } catch (DateTimeParseException | NumberFormatException | org.json.JSONException invalid) {
                return null;
            }
        }

        boolean matches(OvenReading reading) {
            return reading == null || reading.mode.isEmpty()
                    || reading.mode.equals(mode) && (reading.port.isEmpty() || port.isEmpty() || reading.port.equals(port));
        }
    }
}
