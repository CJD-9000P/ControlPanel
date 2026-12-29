package es.cjd.panel;

import java.io.IOException;
import java.net.HttpURLConnection;
import java.nio.charset.StandardCharsets;
import org.json.JSONObject;

final class PanelOutage {
    private static final long DELAY_MILLIS = 120_000;
    private long firstFailure = -1;
    private boolean notified;

    // A valid offline Modbus report is a working panel. HTTP success alone is insufficient.
    static JSONObject read(HttpURLConnection connection, int code) throws Exception {
        if (code != 200) throw new IOException("HTTP " + code);
        JSONObject state = new JSONObject(new String(PanelHttp.read(connection, 2_000_000), StandardCharsets.UTF_8));
        if (!valid(state)) throw new IOException("Lectura del panel incompleta");
        return state;
    }

    static boolean valid(JSONObject state) {
        if (!(state.opt("online") instanceof Boolean)) return false;
        String link = state.optString("communication_status");
        if (!state.optBoolean("online"))
            return "offline".equals(link) || "connecting".equals(link) || "stale".equals(link);
        int status = state.optInt("state",-1);
        if (!"online".equals(link) || status < 0 || status > 2
                || !Double.isFinite(state.optDouble("pv")) || !Double.isFinite(state.optDouble("sv"))
                || (status > 0 && FiringObservation.active(state).isEmpty())) return false;
        return FiringObservation.instant(state.optString("timestamp")) != null;
    }

    boolean failed(boolean eligible, long attemptStarted, long now) {
        if (!eligible) {
            reset();
            return false;
        }
        if (firstFailure < 0) firstFailure = attemptStarted;
        if (notified || now - firstFailure < DELAY_MILLIS) return false;
        notified = true;
        return true;
    }

    boolean reset() {
        boolean hadNotification = notified;
        firstFailure = -1;
        notified = false;
        return hadNotification;
    }
}
