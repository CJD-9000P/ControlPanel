package es.cjd.panel;

import android.content.Context;
import android.content.SharedPreferences;
import android.security.keystore.KeyGenParameterSpec;
import android.security.keystore.KeyProperties;
import android.util.Base64;

import java.net.URI;
import java.nio.charset.StandardCharsets;
import java.security.KeyStore;
import java.util.Locale;

import javax.crypto.Cipher;
import javax.crypto.KeyGenerator;
import javax.crypto.SecretKey;
import javax.crypto.spec.GCMParameterSpec;

final class PanelSettings {
    private static final String KEY = "cjd-panel-password";
    static final String DEFAULT_URL = "http://127.0.0.1:8081";
    enum Alert {
        MODBUS("Modbus desconectado o recuperado"),
        PANEL("Panel inaccesible durante dos minutos de cocción"),
        MQTT("MQTT desconectado o recuperado (si está activo en el panel)"),
        HIGH("Temperatura alta"),
        DEVIATION("Desviación entre temperatura leída/objetivo"),
        SCHEDULED("Inicio efectivo de una cocción programada"),
        FINISH("Final del último tramo de una cocción");

        final String label;
        Alert(String label) { this.label = label; }
    }

    static final String PRIMARY = "principal";
    static final String SECONDARY = "segundo";
    final SharedPreferences prefs;
    final String id;

    static SharedPreferences application(Context context) {
        return context.getSharedPreferences("panel", Context.MODE_PRIVATE);
    }

    static PanelSettings selected(Context context) {
        return new PanelSettings(context, application(context).getString("selected_oven", PRIMARY));
    }

    static PanelSettings[] profiles(Context context) {
        return new PanelSettings[]{new PanelSettings(context), new PanelSettings(context, SECONDARY)};
    }

    void select(Context context) {
        application(context).edit().putString("selected_oven", id).apply();
    }

    String name() { return prefs.getString("oven_name", PRIMARY.equals(id) ? "Horno 1" : "Horno 2"); }
    String alias() { return prefs.getString("operator_alias", ""); }

    PanelSettings(Context context) {
        this(context, PRIMARY);
    }

    PanelSettings(Context context, String id) {
        this.id = id;
        prefs = PRIMARY.equals(id) ? application(context)
                : context.getSharedPreferences("panel_segundo", Context.MODE_PRIVATE);
    }

    boolean enabled(Alert alert) { return prefs.getBoolean("alert_" + alert.name(), true); }

    boolean configured() { return prefs.contains("url"); }

    String address() { return origin(URI.create(prefs.getString("url", DEFAULT_URL))); }
    String url() { return address() + "/movil"; }
    String serverUrl() { return address() + "/"; }

    static String serverUrl(String address) {
        return URI.create(address).resolve("/").toString();
    }

    void rememberReading(String server, String display) {
        prefs.edit().putString("last_reading_server", server)
                .putString("last_reading", display).apply();
    }

    String savedReading() {
        return serverUrl().equals(prefs.getString("last_reading_server", ""))
                ? prefs.getString("last_reading", "") : "";
    }

    double max() { return Double.parseDouble(prefs.getString("max", "1250")); }
    double deviation() { return Double.parseDouble(prefs.getString("deviation", "50")); }

    static String normalize(String raw) throws Exception {
        String input = raw.trim();
        URI uri = new URI(input.contains("://") ? input : "http://" + input);
        String path = uri.getPath();
        boolean compact = "/movil".equals(path) || "/movil/".equals(path)
                || "/móvil".equals(path) || "/móvil/".equals(path);
        if (!("http".equalsIgnoreCase(uri.getScheme()) || "https".equalsIgnoreCase(uri.getScheme()))
                || uri.getHost() == null || uri.getRawUserInfo() != null
                || uri.getRawQuery() != null || uri.getRawFragment() != null
                || !(compact || "".equals(path) || "/".equals(path))
                || uri.getPort() == 0 || uri.getPort() > 65535) {
            throw new IllegalArgumentException("Introduce la IP y el puerto del panel. Ejemplo: 192.168.1.10:8081.");
        }
        return origin(uri);
    }

    private static String origin(URI uri) {
        String scheme = uri.getScheme().toLowerCase(Locale.ROOT);
        int port = uri.getPort();
        boolean defaultPort = port < 0 || port == ("https".equals(scheme) ? 443 : 80);
        return scheme + "://" + uri.getHost().toLowerCase(Locale.ROOT) + (defaultPort ? "" : ":" + port);
    }

    private static SecretKey key() throws Exception {
        KeyStore store = KeyStore.getInstance("AndroidKeyStore");
        store.load(null);
        SecretKey existing = (SecretKey) store.getKey(KEY, null);
        if (existing != null) return existing;
        KeyGenerator generator = KeyGenerator.getInstance(KeyProperties.KEY_ALGORITHM_AES, "AndroidKeyStore");
        generator.init(new KeyGenParameterSpec.Builder(KEY,
                KeyProperties.PURPOSE_ENCRYPT | KeyProperties.PURPOSE_DECRYPT)
                .setBlockModes(KeyProperties.BLOCK_MODE_GCM)
                .setEncryptionPaddings(KeyProperties.ENCRYPTION_PADDING_NONE).build());
        return generator.generateKey();
    }

    String password() throws Exception {
        String encrypted = prefs.getString("password", "");
        if (encrypted.isEmpty()) return "";
        Cipher cipher = Cipher.getInstance("AES/GCM/NoPadding");
        cipher.init(Cipher.DECRYPT_MODE, key(), new GCMParameterSpec(128,
                Base64.decode(prefs.getString("iv", ""), Base64.NO_WRAP)));
        return new String(cipher.doFinal(Base64.decode(encrypted, Base64.NO_WRAP)), StandardCharsets.UTF_8);
    }

    void save(String name, String alias, String url, String password, double max, double deviation,
              java.util.Map<Alert, Boolean> alerts) throws Exception {
        if (name.isEmpty() || name.length() > 48 || alias.length() > 64
                || name.codePoints().anyMatch(Character::isISOControl)
                || alias.codePoints().anyMatch(Character::isISOControl)) {
            throw new IllegalArgumentException("Revisa el nombre del horno y el alias.");
        }
        SharedPreferences.Editor changes = prefs.edit().putString("url", url)
                .putString("oven_name", name).putString("operator_alias", alias)
                .putString("max", Double.toString(max)).putString("deviation", Double.toString(deviation));
        alerts.forEach((alert, enabled) -> changes.putBoolean("alert_" + alert.name(), enabled));
        if (password.isEmpty()) {
            changes.remove("password").remove("iv");
        } else {
            Cipher cipher = Cipher.getInstance("AES/GCM/NoPadding");
            cipher.init(Cipher.ENCRYPT_MODE, key());
            changes.putString("iv", Base64.encodeToString(cipher.getIV(), Base64.NO_WRAP));
            changes.putString("password", Base64.encodeToString(
                    cipher.doFinal(password.getBytes(StandardCharsets.UTF_8)), Base64.NO_WRAP));
        }
        if (!url.equals(address())) changes.remove("last_reading").remove("last_reading_server");
        if (!changes.commit()) throw new IllegalStateException("No se pudieron guardar los ajustes.");
    }
}
