package es.cjd.panel;

import org.json.JSONArray;
import org.json.JSONException;
import org.json.JSONObject;
import java.time.Instant;
import java.time.ZoneId;
import java.time.format.DateTimeFormatter;

/** Private, per-profile snapshot. Never store credentials, commands or complete API replies. */
final class LocalHistory {
    static final String KEY = "offline_history";
    static final int MAX_EVENTS = 150, MAX_POINTS = 2880;
    private static final DateTimeFormatter DATE = DateTimeFormatter.ofPattern("dd/MM/yyyy HH:mm:ss")
            .withZone(ZoneId.systemDefault());
    final JSONObject data;
    final JSONArray events, points;
    boolean dirty;

    LocalHistory(String saved, String server) {
        JSONObject root;
        try { root = new JSONObject(saved); }
        catch (JSONException invalid) { root = new JSONObject(); }
        data = server.equals(root.optString("server")) ? root : new JSONObject();
        events = array("events");
        points = array("points");
        put("server", server);
        dirty = false;
    }

    static LocalHistory read(PanelSettings settings) {
        return new LocalHistory(settings.prefs.getString(KEY, ""), settings.serverUrl());
    }

    OvenReading.Sample lastConfirmed() {
        OvenReading.Sample saved = OvenReading.Sample.from(data.optJSONObject("lastConfirmed"));
        return saved != null ? saved : OvenReading.Sample.fromPreviousDisplay(data.optString("reading"));
    }

    void save(PanelSettings settings) {
        if (dirty && settings.configured() && settings.serverUrl().equals(data.optString("server"))) {
            settings.prefs.edit().putString(KEY, data.toString()).apply();
            dirty = false;
        }
    }

    static String date(long at) { return DATE.format(Instant.ofEpochMilli(at)); }

    private JSONArray array(String name) {
        JSONArray array = data.optJSONArray(name);
        if (array == null) { array = new JSONArray(); put(name, array); }
        return array;
    }

    void put(String key, Object value) {
        try { data.put(key, value); dirty = true; }
        catch (JSONException invalid) { throw new IllegalArgumentException(invalid); }
    }

    void event(String title, String detail) {
        events.put(date(System.currentTimeMillis()) + " · " + title + "\n" + detail);
        if (events.length() > MAX_EVENTS) events.remove(0);
        dirty = true;
    }

    static String readingText(JSONObject state, String display) {
        String id = FiringObservation.active(state);
        return display + (id.isEmpty() ? " · Parado" :
                " · T" + state.optInt("step") + " · " + state.optInt("minutes") + " min"
                + (state.optInt("state") == 2 ? " · En pausa" : " · En marcha"));
    }

    void sample(JSONObject state, String display, long stamp) throws JSONException {
        String id = FiringObservation.active(state);
        String text = readingText(state, display);
        boolean gap = data.optBoolean("gap");
        put("gap", false);
        put("reading", text);
        put("lastPV", state.opt("pv"));
        JSONObject confirmed = new JSONObject().put("timestamp", state.optString("timestamp"))
                .put("pv", state.opt("pv")).put("sv", state.opt("sv"))
                .put("mode", state.optString("mode")).put("port", state.optString("port", ""));
        if (OvenReading.Sample.from(confirmed) != null) put("lastConfirmed", confirmed);
        put("running", !id.isEmpty() && state.optInt("state") == 1);
        if (id.isEmpty()) return;
        if (!id.equals(data.optString("firing"))) {
            while (points.length() > 0) points.remove(points.length()-1);
            put("firing", id);
            event("Cocción observada · Memoria " + state.optInt("memory"), text);
        }
        JSONArray last = points.optJSONArray(points.length()-1);
        if (last != null && stamp <= last.optLong(0)) return;
        points.put(new JSONArray().put(stamp).put(state.getDouble("pv")).put(state.getDouble("sv")).put(gap));
        if (points.length() > MAX_POINTS) points.remove(0);
    }
}
