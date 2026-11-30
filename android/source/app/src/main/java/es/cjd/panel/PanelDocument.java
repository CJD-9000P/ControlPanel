package es.cjd.panel;

import android.webkit.WebResourceRequest;
import android.webkit.WebResourceResponse;

import java.io.ByteArrayInputStream;
import java.io.IOException;
import java.net.HttpURLConnection;
import java.nio.charset.StandardCharsets;
import java.util.Arrays;
import java.util.HashMap;
import java.util.List;
import java.util.Locale;
import java.util.Map;
import java.util.regex.Matcher;
import java.util.regex.Pattern;

final class PanelDocument {
    private static final Pattern SECTIONS = Pattern.compile("<section id=\"page-([a-z-]+)\"([^>]*)>");
    private static final Pattern NAV_BUTTONS = Pattern.compile("<button class=\"nav(?: active)?\" data-page=\"([a-z-]+)\"");
    private static final String HIDDEN_HELP = "<div id=\"help-pages\" hidden>";
    private static final List<String> RESPONSE_HEADERS_TO_REPLACE = Arrays.asList(
            "cache-control", "connection", "content-encoding", "content-length", "etag", "expires",
            "last-modified", "transfer-encoding");

    private PanelDocument() {}

    static WebResourceResponse load(WebResourceRequest request, String tab) {
        if (tab == null || "control".equals(tab)) return null;
        HttpURLConnection connection = null;
        try {
            String url = request.getUrl().buildUpon().fragment(null).build().toString();
            connection = PanelHttp.open(url);
            for (Map.Entry<String, String> header : request.getRequestHeaders().entrySet()) {
                String name = header.getKey();
                if (!"accept-encoding".equalsIgnoreCase(name) && !"if-none-match".equalsIgnoreCase(name)
                        && !"if-modified-since".equalsIgnoreCase(name)) {
                    connection.setRequestProperty(name, header.getValue());
                }
            }
            if (connection.getResponseCode() != 200 || connection.getHeaderField("Set-Cookie") != null) return null;
            String type = connection.getContentType();
            if (type == null || !type.toLowerCase(Locale.ROOT).startsWith("text/html")) return null;
            String html = new String(PanelHttp.read(connection, 512 * 1024), StandardCharsets.UTF_8);
            String document = selectTab(html, tab);
            if (document.equals(html)) return null;

            Map<String, String> headers = new HashMap<>();
            for (Map.Entry<String, List<String>> header : connection.getHeaderFields().entrySet()) {
                String name = header.getKey();
                if (name != null && !RESPONSE_HEADERS_TO_REPLACE.contains(name.toLowerCase(Locale.ROOT))) {
                    headers.put(name, String.join(", ", header.getValue()));
                }
            }
            headers.put("Cache-Control", "no-store");
            return new WebResourceResponse("text/html", "UTF-8", 200, "OK", headers,
                    new ByteArrayInputStream(document.getBytes(StandardCharsets.UTF_8)));
        } catch (IOException error) {
            return null;
        } finally {
            if (connection != null) connection.disconnect();
        }
    }

    static String selectTab(String html, String tab) {
        Matcher sections = SECTIONS.matcher(html);
        StringBuffer document = new StringBuffer();
        boolean foundTab = false;
        boolean foundControl = false;
        while (sections.find()) {
            String section = sections.group(1);
            boolean selected = tab.equals(section);
            foundTab |= selected;
            foundControl |= "control".equals(section);
            String attributes = sections.group(2).replaceFirst(" hidden(?=\\s|$)", "");
            String opening = "<section id=\"page-" + section + "\"" + attributes + (selected ? ">" : " hidden>");
            sections.appendReplacement(document, Matcher.quoteReplacement(opening));
        }
        if (!foundTab || !foundControl) return html;
        sections.appendTail(document);

        String selectedPage = document.toString();
        if (tab.startsWith("ayuda-")) {
            if (!selectedPage.contains(HIDDEN_HELP)) return html;
            selectedPage = selectedPage.replace(HIDDEN_HELP, "<div id=\"help-pages\">");
        }
        Matcher buttons = NAV_BUTTONS.matcher(selectedPage);
        document.setLength(0);
        while (buttons.find()) {
            String destination = buttons.group(1);
            String active = tab.equals(destination) ? " active" : "";
            buttons.appendReplacement(document, "<button class=\"nav" + active + "\" data-page=\"" + destination + "\"");
        }
        buttons.appendTail(document);
        return document.toString();
    }
}
