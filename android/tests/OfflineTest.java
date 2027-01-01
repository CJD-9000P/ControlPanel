package es.cjd.panel;

import org.json.JSONObject;
import java.util.ArrayList;
import java.util.List;

public final class OfflineTest {
    public static void main(String[] args) throws Exception {
        LocalHistory log = new LocalHistory("", "A");
        JSONObject power = new JSONObject().put("external", true).put("battery_percent", 95);
        JSONObject state = new JSONObject().put("mode","physical").put("online",true).put("state",1)
                .put("active_firing","a").put("step",10).put("memory",1).put("minutes",15)
                .put("pv",550).put("sv",555).put("server_power", power)
                .put("timestamp","2026-12-31T12:34:56+01:00").put("port","/dev/ttyUSB0");
        JSONObject snapshot = new JSONObject(state.toString());
        OvenReading running = new OvenReading(snapshot, 1000);
        assert !running.simulated && running.state.equals("Funcionando");
        assert running.pv.equals("550 °C") && running.sv.equals("555 °C");
        assert !running.stale(16000) && running.stale(16001);
        assert running.sample != null && running.sample.stamp == java.time.Instant.parse("2026-12-31T11:34:56Z").toEpochMilli();
        OvenReading paused = new OvenReading(snapshot.put("mode","simulator").put("state",2), 0);
        assert paused.simulated && paused.state.equals("Pausado");
        assert !running.sample.matches(paused);
        assert new OvenReading(snapshot.put("state",0),0).state.equals("Parado");
        JSONObject schedule = new JSONObject();
        assert new OvenReading(snapshot.put("scheduled_start",schedule),0).state.equals("Cocción programada");
        schedule.put("needs_confirmation",true);
        assert new OvenReading(snapshot,0).state.equals("Por confirmar");
        assert new OvenReading(snapshot.put("finish_pending",true),0).state.equals("Finalizado");
        OvenReading offline = new OvenReading(snapshot.put("online",false).put("mode","physical"),0);
        assert offline.state.equals("Sin lectura Modbus") && offline.pv.equals("—") && offline.sv.equals("—");
        assert offline.sample != null && offline.sample.pv.equals("550 °C") && offline.sample.matches(running);
        assert !offline.sample.matches(new OvenReading(snapshot.put("port","/dev/ttyUSB1"),0));
        assert new OvenReading(snapshot.put("timestamp","inválida"),0).sample == null;
        assert new OvenReading(new JSONObject().put("online",true),0).sv.equals("—");
        log.sample(state, "550 °C", 100000);
        List<Integer> ids = new ArrayList<>();
        PowerAlerts.Sink sink = (id,title,body) -> { ids.add(id); log.event(title,body); };
        PowerAlerts alerts = new PowerAlerts(log);
        alerts.observe(state,100000,sink);
        state.put("online",false);
        alerts.observe(state,103000,sink);
        alerts.observe(state,116000,sink);
        assert ids.isEmpty();
        state.put("online",true);
        alerts.observe(state,119000,sink);
        power.put("external",false);
        alerts.observe(state,120000,sink);
        assert ids.toString().equals("[27]");
        state.put("online",false);
        alerts.observe(state,125000,sink);
        alerts.observe(state,134000,sink);
        assert ids.size()==1;
        alerts.observe(state,135000,sink);
        assert ids.toString().equals("[27, 27]") && log.events.toString().contains("Posible corte");
        for (int n : new int[]{20,19,10,9,10}) {
            power.put("battery_percent",n);
            alerts.observe(state,150000,sink);
        }
        assert ids.toString().equals("[27, 27, 28, 28]");
        LocalHistory restored = new LocalHistory(log.data.toString(),"A");
        assert restored.points.length()==1 && restored.events.length()==5;
        OvenReading.Sample last = restored.lastConfirmed();
        assert last != null && last.stamp == running.sample.stamp && last.sv.equals("555 °C");
        assert new LocalHistory(log.data.toString(),"B").lastConfirmed() == null;
        LocalHistory legacy = new LocalHistory("", "A");
        legacy.put("reading", "Programador físico · PV 19,5 °C · SV 20 °C\nLectura del 31/12/2026 12:34:56 · Parado");
        assert legacy.lastConfirmed() != null && legacy.lastConfirmed().sv.equals("20 °C");
        assert new LocalHistory(log.data.toString(),"B").events.length()==0;
        alerts = new PowerAlerts(restored);
        alerts.observe(state,155000,sink);
        assert ids.size()==4;
        state.put("online",true).put("state",0).put("active_firing",JSONObject.NULL);
        power.put("external",true);
        alerts.observe(state,160000,sink);
        assert ids.toString().equals("[27, 27, 28, 28, 29, 27]");
        state.put("scheduled_start",new JSONObject().put("id","future").put("needs_confirmation",true));
        alerts.observe(state,163000,sink);
        alerts.observe(state,166000,sink);
        assert ids.size()==7 && ids.get(6)==30;
        state.put("active_firing","b").put("state",1);
        alerts.observe(state,170000,sink);
        alerts.unreachable();
        state.put("step",1);
        alerts.observe(state,180000,sink);
        assert ids.get(7)==31;
        log.put("gap",true);
        log.sample(state,"new",200000);
        assert log.points.length()==1 && log.points.getJSONArray(0).getBoolean(3);
        for (int i=1;i<=3000;i++) log.sample(state,"sample",200000+i*30000L);
        assert log.points.length()==2880;
        for (int i=0;i<200;i++) log.event("Title",""+i);
        assert log.events.length()==150 && log.events.getString(149).endsWith("199");
        PanelOutage outage = new PanelOutage();
        assert !outage.failed(true,0,500) && !outage.failed(true,115000,119999);
        assert outage.failed(true,120000,120001) && !outage.failed(true,123000,124000);
        assert outage.reset();
        PanelConnectionGrace grace = new PanelConnectionGrace();
        assert !grace.showRetryScreen(false,true,1) && grace.showRetryScreen(false,true,8001);
        assert !grace.showRetryScreen(true,true,99999);
        System.out.println("OK · pérdida y recuperación, batería, Modbus, programación, reinicio, límites e independencia de perfiles");
    }
}
