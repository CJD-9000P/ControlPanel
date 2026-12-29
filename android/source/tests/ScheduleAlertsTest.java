package es.cjd.panel;

import com.sun.net.httpserver.HttpServer;
import java.net.InetSocketAddress;
import java.net.HttpURLConnection;
import java.nio.charset.StandardCharsets;
import java.time.Instant;
import java.util.ArrayList;
import java.util.List;
import org.json.JSONArray;
import org.json.JSONObject;

public final class ScheduleAlertsTest {
    private static final String due = "2026-12-01T21:01:00+00:00";
    private static final long millis = Instant.parse("2026-12-01T21:01:00Z").toEpochMilli();

    private static JSONObject plan(String id) throws Exception {
        return new JSONObject().put("id",id).put("memory",4).put("start_at",due);
    }

    private static void outcomes() throws Exception {
        LocalHistory log = new LocalHistory("", "A");
        List<Integer> ids = new ArrayList<>();
        PowerAlerts.Sink sink = (id,title,detail) -> {
            assert detail.contains("Memoria 4");
            ids.add(id);
            log.event(title,detail);
        };
        ScheduleAlerts alerts = new ScheduleAlerts(log);
        JSONArray results = new JSONArray().put(plan("past").put("result","no_modbus"));
        JSONObject state = new JSONObject().put("scheduled_start",plan("a")).put("schedule_results",results);
        alerts.observe(state,sink);
        state.remove("scheduled_start");
        results.put(plan("a").put("result","attempting"));
        alerts.observe(state,sink);
        results.remove(1);
        alerts.unavailable(millis+29999,sink);
        assert ids.isEmpty();
        alerts.unavailable(millis+30000,sink);
        alerts.unavailable(millis+60000,sink);
        assert ids.toString().equals("[33]");
        LocalHistory reopened = new LocalHistory(log.data.toString(),"A");
        alerts = new ScheduleAlerts(reopened);
        alerts.unavailable(millis+90000,sink);
        state.remove("scheduled_start");
        results.put(plan("a").put("result","started").put("firing_id","f"));
        alerts.observe(state,sink);
        alerts.observe(state,sink);
        assert !alerts.warned() && ids.toString().equals("[33, 25]");
        results.put(plan("b").put("result","cancelled"));
        alerts.observe(state,sink);
        assert ids.size()==2;
        for (String reason : new String[]{"no_modbus","memory_changed","state_changed","not_confirmed",
                "inactive","restart_expired","expired","unconfirmed"}) {
            results.put(plan(reason).put("result",reason));
            if (results.length()>8) results.remove(0);
            alerts.observe(state,sink);
            alerts.observe(state,sink);
            assert ids.get(ids.size()-1)==32;
        }
        assert ids.size()==10;
        assert log.events.toString().contains("Modbus") && log.events.toString().contains("Inicio sin confirmar");
        ScheduleAlerts other = new ScheduleAlerts(new LocalHistory(log.data.toString(),"B"));
        other.observe(state,sink);
        assert ids.size()==10;
        state.put("scheduled_start",plan("second"));
        other.observe(state,sink);
        other.observe(state.put("scheduled_start",plan("later").put("start_at","2026-12-02T21:01:00Z")),sink);
        other.unavailable(millis+120000,sink);
        assert ids.size()==10;
    }

    private static void compatibility() throws Exception {
        JSONObject scheduled = new JSONObject().put("kind","scheduled_start");
        JSONArray events = new JSONArray()
                .put(new JSONObject().put("kind","command").put("firing_id","f").put("message","RUN confirmada por relectura."))
                .put(new JSONObject().put("kind","started").put("firing_id","f").put("timestamp",due))
                .put(scheduled);
        for (String text : new String[]{"programado","programado en /dev/ttyUSB1",
                "reprogramado en Simulador","programado en /dev/serial/by-id/usb-FTDI_A0"}) {
            scheduled.put("message","Inicio "+text+" para memoria 4 ("+due+").");
            assert FiringObservation.scheduledRun(events,"f",4);
            assert !FiringObservation.scheduledRun(events,"f",1);
        }
        scheduled.put("kind","schedule_cancelled");
        assert !FiringObservation.scheduledRun(events,"f",4);
        JSONObject before = new JSONObject().put("state",2).put("active_firing","f").put("memory",4);
        JSONObject after = new JSONObject().put("state",0).put("completed_memory",4).put("memory",4)
                .put("completed_firing_id","f");
        assert FiringObservation.finished(before,after);
        assert FiringObservation.confirmedFinish("f",after);
        assert !FiringObservation.confirmedFinish("",after);
        LocalHistory log = new LocalHistory("", "A");
        PowerAlerts power = new PowerAlerts(log);
        PowerAlerts.Sink noIncident = (id,title,detail) -> {throw new AssertionError(title);};
        power.observe(before.put("mode","physical").put("online",true),millis,noIncident);
        power.unreachable();
        power.observe(after.put("mode","physical").put("online",true).put("finish_pending",false),millis+60000,noIncident);
        assert !FiringObservation.finished(before.put("state",1), after.put("completed_firing_id","older"));
    }

    private static void http() throws Exception {
        HttpServer server = HttpServer.create(new InetSocketAddress("127.0.0.1",0),0);
        server.createContext("/", exchange -> {
            int code = Integer.parseInt(exchange.getRequestURI().getPath().substring(1));
            String body = code==1 ? "{" : code==2 ? "{\"online\":true,\"communication_status\":\"online\"}" :
                    "{\"online\":false,\"communication_status\":\"offline\"}";
            byte[] data = body.getBytes(StandardCharsets.UTF_8);
            exchange.sendResponseHeaders(code<100?200:code,data.length);
            exchange.getResponseBody().write(data);
            exchange.close();
        });
        server.start();
        try {
            PanelOutage outage = new PanelOutage();
            int count=0;
            long time=0;
            for (int code : new int[]{401,403,503,1,2,503,200}) {
                HttpURLConnection c = PanelHttp.open("http://127.0.0.1:"+server.getAddress().getPort()+"/"+code);
                try {
                    PanelOutage.read(c,c.getResponseCode());
                    assert code==200 && outage.reset();
                } catch (Exception failure) {
                    assert code!=200;
                    if (outage.failed(true,time,time)) {
                        assert time==120000;
                        count++;
                    }
                } finally { c.disconnect(); }
                time+=30000;
            }
            assert count==1 && !outage.failed(true,time,time);
        } finally { server.stop(0); }
    }

    public static void main(String[] args) throws Exception {
        outcomes();
        compatibility();
        http();
        System.out.println("OK · inicios, cancelaciones, avisos únicos, fin, 401/403/503, JSON incompleto y recuperación");
    }
}
