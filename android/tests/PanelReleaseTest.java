package es.cjd.panel;

import com.sun.net.httpserver.HttpServer;
import java.net.InetSocketAddress;
import java.nio.charset.StandardCharsets;
import java.io.IOException;
import java.util.concurrent.atomic.AtomicInteger;
import org.json.JSONObject;

public final class PanelReleaseTest {
    static volatile String version = "0.7.124", target = "0.7.125";
    static volatile boolean idle = true;
    static volatile String offline;
    static volatile boolean unconnected;
    static volatile boolean running = true;
    static volatile int responseCode = 200;
    static AtomicInteger starts = new AtomicInteger();

    public static void main(String[] args) throws Exception {
        HttpServer server = HttpServer.create(new InetSocketAddress("127.0.0.1",0),0);
        server.createContext("/", exchange -> {
            String path = exchange.getRequestURI().getPath();
            int http = 200;
            JSONObject result = new JSONObject();
            switch (path) {
                case "/healthz":
                    result.put("status","ok").put("version",version);
                    break;
                case "/api/update/check":
                    assert exchange.getRequestMethod().equals("POST");
                    assert "1".equals(exchange.getRequestHeaders().getFirst("X-CJD-Request"));
                    http = responseCode;
                    result.put("version",target == null ? JSONObject.NULL : target).put("update_idle",idle);
                    if (offline!=null) {
                        JSONObject offer = new JSONObject().put("id",offline);
                        result.put(unconnected ? "unconnected_update" : "offline_update", unconnected
                                ? offer.put("kind","unconnected")
                                : offer.put("stopped_at","2026-12-29T14:00:00.000+00:00"));
                    }
                    break;
                case "/api/state":
                    result.put("update_idle",idle).put("update",new JSONObject().put("version",target)
                            .put("running",running).put("error","No se pudo instalar la actualización."));
                    break;
                case "/api/update":
                    assert exchange.getRequestMethod().equals("POST");
                    String body = new String(exchange.getRequestBody().readAllBytes(),StandardCharsets.UTF_8);
                    assert target.equals(new JSONObject(body).getString("version"));
                    if (offline==null) assert !new JSONObject(body).has("confirm_offline");
                    else assert offline.equals(new JSONObject(body).getString("confirm_offline"));
                    starts.incrementAndGet();
                    break;
                default: throw new AssertionError(path);
            }
            byte[] data = result.toString().getBytes(StandardCharsets.UTF_8);
            exchange.sendResponseHeaders(http,data.length);
            exchange.getResponseBody().write(data);
            exchange.close();
        });
        String root = "http://127.0.0.1:"+server.getAddress().getPort()+"/";
        server.start();
        try {
            PanelRelease release = PanelRelease.check(root,"",PanelRelease.installed(root));
            assert release.ready();
            idle = false;
            assert !release.request(root,"");
            assert !PanelRelease.check(root,"",version).ready();
            idle = true;
            version = "0.7.123";
            assert !release.request(root,"");
            version = "0.7.124";
            target = "0.7.126";
            assert !release.request(root,"");
            target = "0.7.99";
            assert !PanelRelease.check(root,"",version).ready();
            target = null;
            assert PanelRelease.check(root,"",version).status().equals("Al día");
            assert !release.request(root,"");
            responseCode = 404;
            assert PanelRelease.check(root,"",version).legacy;
            for (int code : new int[]{401,403,503}) {
                responseCode = code;
                try {
                    PanelRelease.check(root,"",version);
                    throw new AssertionError("HTTP "+code);
                } catch (IOException expected) {}
            }
            assert starts.get()==0;
            responseCode = 200;
            target = "0.7.125";
            assert release.request(root,"");
            assert starts.get()==1;
            assert PanelRelease.reportedFailure(root,"").isEmpty();
            running=false;
            assert PanelRelease.reportedFailure(root,"").equals("No se pudo instalar la actualización.");
            assert starts.get()==1;
            idle=false;
            offline="11111111111111111111111111111111";
            PanelRelease manual=PanelRelease.check(root,"",version);
            assert manual.manualOffline() && !manual.ready() && manual.status().contains("PARADO");
            assert !manual.request(root,"");
            assert !release.request(root,"");
            assert !release.request(root,"",true);
            offline="22222222222222222222222222222222";
            assert !manual.request(root,"",true);
            offline=null;
            idle=true;
            assert !manual.request(root,"",true);
            assert starts.get()==1;
            idle=false;
            offline="11111111111111111111111111111111";
            assert manual.request(root,"",true);
            assert starts.get()==2;
            unconnected = true;
            PanelRelease initial = PanelRelease.check(root,"",version);
            assert initial.manualOffline() && initial.unconnected && initial.stoppedAt == null;
            assert initial.manualLabel().equals("Actualizar sin programador");
            assert !initial.request(root,"");
            assert !manual.request(root,"",true);
            assert initial.request(root,"",true);
            assert starts.get()==3;
        } finally { server.stop(0); }
        try {
            PanelRelease.installed(root);
            throw new AssertionError("Sin conexión");
        } catch (IOException expected) {}
        System.out.println("OK · actualización, bloqueo, versión distinta, panel antiguo, errores y desconexión");
    }
}
