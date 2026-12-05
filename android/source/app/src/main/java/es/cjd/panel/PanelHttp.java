package es.cjd.panel;

import android.util.Base64;

import org.json.JSONException;
import org.json.JSONObject;

import java.io.ByteArrayOutputStream;
import java.io.IOException;
import java.io.InputStream;
import java.net.HttpURLConnection;
import java.net.URL;
import java.nio.charset.StandardCharsets;

final class PanelHttp {
    private PanelHttp() {}

    static HttpURLConnection open(String address) throws IOException {
        HttpURLConnection connection = (HttpURLConnection) new URL(address).openConnection();
        connection.setConnectTimeout(3000);
        connection.setReadTimeout(3000);
        connection.setInstanceFollowRedirects(false);
        connection.setUseCaches(false);
        return connection;
    }

    static void authenticate(HttpURLConnection connection, String password) {
        if (!password.isEmpty()) {
            String credentials = Base64.encodeToString((":" + password).getBytes(StandardCharsets.UTF_8), Base64.NO_WRAP);
            connection.setRequestProperty("Authorization", "Basic " + credentials);
        }
    }

    static final class HttpError extends IOException {
        final int code;
        HttpError(int code, String message) { super(message); this.code = code; }
    }

    static JSONObject json(String address, String password, JSONObject data) throws Exception {
        return json(address, password, data, 3000);
    }

    static JSONObject json(String address, String password, JSONObject data, int readTimeout) throws Exception {
        HttpURLConnection connection = open(address);
        connection.setReadTimeout(readTimeout);
        try {
            authenticate(connection, password);
            if (data != null) {
                connection.setRequestMethod("POST");
                connection.setRequestProperty("Content-Type", "application/json");
                connection.setRequestProperty("X-CJD-Request", "1");
                connection.setDoOutput(true);
                try (java.io.OutputStream output = connection.getOutputStream()) {
                    output.write(data.toString().getBytes(StandardCharsets.UTF_8));
                }
            }
            int code = connection.getResponseCode();
            if (code == 401) throw new IOException("Revisa la contraseña del panel.");
            if (code != 200) {
                try (InputStream error = connection.getErrorStream()) {
                    if (error != null) {
                        JSONObject payload = new JSONObject(new String(readStream(error, 8192), StandardCharsets.UTF_8));
                        if (payload.has("error")) throw new HttpError(code, payload.optString("error"));
                    }
                } catch (JSONException ignored) {
                    // Fall back to the HTTP status when the server does not return JSON.
                }
                throw new HttpError(code, "El panel ha respondido con un error (" + code + ").");
            }
            return new JSONObject(new String(read(connection, 512000), StandardCharsets.UTF_8));
        } finally {
            connection.disconnect();
        }
    }

    static boolean panelReady(String root) {
        HttpURLConnection connection = null;
        try {
            connection = open(root + "healthz");
            if (connection.getResponseCode() != 200) return false;
            JSONObject health = new JSONObject(new String(read(connection, 8192), StandardCharsets.UTF_8));
            return "ok".equals(health.optString("status"))
                    && health.optString("version").matches("[0-9]+\\.[0-9]+\\.[0-9]+");
        } catch (IOException | JSONException error) {
            return false;
        } finally {
            if (connection != null) connection.disconnect();
        }
    }

    static byte[] read(HttpURLConnection connection, int limit) throws IOException {
        try (InputStream input = connection.getInputStream()) {
            return readStream(input, limit);
        }
    }

    private static byte[] readStream(InputStream input, int limit) throws IOException {
        try (ByteArrayOutputStream output = new ByteArrayOutputStream()) {
            byte[] chunk = new byte[8192];
            int length;
            while ((length = input.read(chunk)) != -1) {
                if (output.size() + length > limit) throw new IOException("Respuesta demasiado grande");
                output.write(chunk, 0, length);
            }
            return output.toByteArray();
        }
    }
}
