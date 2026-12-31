package es.cjd.panel;

import java.util.ArrayList;
import java.util.HashSet;
import java.util.List;
import java.util.Locale;
import java.util.Set;
import org.json.JSONArray;
import org.json.JSONObject;

final class OvenCatalog {
    final String name, address;

    OvenCatalog(String name, String address) {
        this.name = name;
        this.address = address;
    }

    static List<OvenCatalog> candidates(JSONObject oven, List<OvenCatalog> existing) {
        List<OvenCatalog> result = new ArrayList<>();
        if (oven == null) return result;
        JSONArray peers = oven.optJSONArray("peers");
        if (peers == null) return result;
        Set<String> addresses = new HashSet<>(), names = new HashSet<>();
        for (OvenCatalog entry : existing) {
            addresses.add(entry.address);
            names.add(entry.name.toLowerCase(Locale.ROOT));
        }
        for (int i = 0; i < Math.min(peers.length(), 32); i++) {
            JSONObject raw = peers.optJSONObject(i);
            if (raw == null) continue;
            String name = raw.optString("name", "").trim();
            if (name.isEmpty() || name.length() > 48 || name.codePoints().anyMatch(Character::isISOControl)) continue;
            String address;
            try {
                address = PanelSettings.normalize(raw.optString("url", ""));
            } catch (Exception error) {
                continue;
            }
            if (!addresses.add(address)) continue;
            String proposed = name;
            for (int number = 2; !names.add(proposed.toLowerCase(Locale.ROOT)); number++) {
                String suffix = " (" + number + ")";
                proposed = name.substring(0, Math.min(name.length(), 48 - suffix.length())) + suffix;
            }
            result.add(new OvenCatalog(proposed, address));
        }
        return result;
    }
}
