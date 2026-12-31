package es.cjd.panel;

import java.util.Arrays;
import java.util.List;
import org.json.JSONArray;
import org.json.JSONObject;

public final class OvenCatalogTest {
    public static void main(String[] args) throws Exception {
        List<OvenCatalog> existing = Arrays.asList(new OvenCatalog("Gremio", "http://192.168.1.10:8080"));
        JSONObject directory = new JSONObject().put("peers", new JSONArray()
                .put(entry("Ya añadido", "http://192.168.1.10:8080/movil"))
                .put(entry("Gremio", "https://taller.example:443/"))
                .put(entry("Duplicado", "https://taller.example/"))
                .put(entry("Credenciales", "http://usuario:clave@localhost/"))
                .put(entry("Simulador", "http://192.168.1.10:8090/")));
        List<OvenCatalog> result = OvenCatalog.candidates(directory, existing);
        assert result.size() == 2;
        assert result.get(0).name.equals("Gremio (2)");
        assert result.get(0).address.equals("https://taller.example");
        assert result.get(1).name.equals("Simulador");
        assert PanelRelease.newerVersion("0.7.138", "0.7.139");
        assert !PanelRelease.newerVersion("0.7.139", "0.7.139");
        assert !PanelRelease.newerVersion("0.7.139", "null");
    }

    private static JSONObject entry(String name, String url) throws Exception {
        return new JSONObject().put("name", name).put("url", url);
    }
}
