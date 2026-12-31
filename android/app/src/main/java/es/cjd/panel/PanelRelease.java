package es.cjd.panel;

import org.json.JSONObject;
import java.io.IOException;
import java.time.Instant;
import java.time.ZoneId;
import java.time.format.DateTimeFormatter;

/** The panel owns the idle check and validates the version again on installation. */
final class PanelRelease {
    final String installed, target;
    final boolean idle, legacy, unconnected;
    private final String offlineId;
    final String stoppedAt;

    private PanelRelease(String installed, JSONObject result, boolean legacy) throws Exception {
        this.installed = installed;
        this.legacy = legacy;
        String version = result.isNull("version") ? "" : result.getString("version");
        if (!version.isEmpty() && !valid(version)) throw new IOException("Versión publicada inválida.");
        target = version;
        idle = result.optBoolean("update_idle", false);
        JSONObject offline = result.optJSONObject("offline_update");
        JSONObject initial = result.optJSONObject("unconnected_update");
        unconnected = offline == null && initial != null && !legacy && !idle
                && "unconnected".equals(initial.optString("kind"));
        if (unconnected) offline = initial;
        if (offline != null && !legacy && !idle) {
            offlineId = offline.getString("id");
            if (!offlineId.matches("[0-9a-f]{32}")) throw new IOException("Confirmación sin Modbus inválida.");
            stoppedAt = unconnected ? null : DateTimeFormatter.ofPattern("dd/MM/yyyy HH:mm:ss").withZone(ZoneId.systemDefault())
                    .format(Instant.parse(offline.getString("stopped_at")));
        } else {
            offlineId = null;
            stoppedAt = null;
        }
    }

    private static boolean valid(String value) {
        return value.matches("[0-9]{1,5}\\.[0-9]{1,5}\\.[0-9]{1,5}");
    }

    static String installed(String root) throws Exception {
        JSONObject health = PanelHttp.json(root+"healthz", "", null);
        String version = health.optString("version");
        if (!"ok".equals(health.optString("status")) || !valid(version))
            throw new IOException("Versión del panel sin confirmar.");
        return version;
    }

    static PanelRelease check(String root, String password, String installed) throws Exception {
        try {
            JSONObject data = PanelHttp.json(root+"api/update/check", password, new JSONObject(), 18000);
            if (!data.has("version") || !data.has("update_idle")) throw new IOException("Consulta incompleta.");
            return new PanelRelease(installed, data, false);
        } catch (PanelHttp.HttpError e) {
            if (e.code != 404) throw e;
            JSONObject state = PanelHttp.json(root+"api/state", password, null);
            JSONObject update = state.optJSONObject("update");
            return new PanelRelease(installed, new JSONObject()
                    .put("version", update == null || update.isNull("version") ? "" : update.optString("version",""))
                    .put("update_idle", state.optBoolean("update_idle")), true);
        }
    }

    boolean available() {
        return newerVersion(installed, target);
    }

    static boolean newerVersion(String installed, String target) {
        if (!valid(installed) || !valid(target)) return false;
        String[] old = installed.split("[.]"), next = target.split("[.]");
        for (int i=0; i<3; i++) {
            int diff = Integer.parseInt(next[i])-Integer.parseInt(old[i]);
            if (diff!=0) return diff>0;
        }
        return false;
    }
    boolean ready() { return available() && idle; }
    boolean manualOffline() { return available() && offlineId != null; }
    String manualLabel() { return unconnected ? "Actualizar sin programador" : "Actualizar sin Modbus"; }

    String status() {
        if (!available()) return legacy ? "Este panel no admite la consulta inmediata." : "Al día";
        if (manualOffline()) return "Disponible "+target+(unconnected ? " · Instalación sin programador."
                : " · Sin Modbus. Último estado confirmado: PARADO.");
        return "Disponible "+target+(idle ? "" :
                " · Bloqueada. El horno debe estar comunicado, parado y sin programación ni otra actualización.");
    }

    static String reportedFailure(String root, String password) throws Exception {
        JSONObject state = PanelHttp.json(root+"api/state?view=web", password, null);
        JSONObject update = state.optJSONObject("update");
        if (update == null || update.optBoolean("running") || update.isNull("error")) return "";
        String error = update.optString("error","").trim();
        return error.length() > 350 ? error.substring(0,350)+"…" : error;
    }

    boolean request(String root, String password) throws Exception {
        return request(root, password, false);
    }

    boolean request(String root, String password, boolean confirmOffline) throws Exception {
        if (confirmOffline ? !manualOffline() : !ready()) return false;
        String current = installed(root);
        if (!installed.equals(current)) return false;
        PanelRelease fresh = check(root, password, current);
        if (!target.equals(fresh.target)) return false;
        JSONObject request = new JSONObject().put("version",target);
        if (confirmOffline) {
            if (!offlineId.equals(fresh.offlineId) || unconnected != fresh.unconnected) return false;
            request.put("confirm_offline",offlineId);
        } else if (!fresh.ready()) return false;
        PanelHttp.json(root+"api/update", password, request, 18000);
        return true;
    }
}
