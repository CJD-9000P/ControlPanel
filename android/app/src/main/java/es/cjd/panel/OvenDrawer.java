package es.cjd.panel;

import android.app.Activity;
import android.app.Dialog;
import android.graphics.Color;
import android.graphics.Typeface;
import android.graphics.drawable.ColorDrawable;
import android.graphics.drawable.GradientDrawable;
import android.os.SystemClock;
import android.view.Gravity;
import android.view.MotionEvent;
import android.view.View;
import android.view.Window;
import android.view.WindowManager;
import android.widget.FrameLayout;
import android.widget.ImageView;
import android.widget.LinearLayout;
import android.widget.ScrollView;
import android.widget.TextView;
import java.util.ArrayList;
import java.util.List;
import java.util.function.Consumer;
import java.util.function.Function;

/** Modal so the panel underneath cannot receive touches while changing ovens. */
final class OvenDrawer extends Dialog {
    private static final int GREEN=0xff8ee0a9, INK=0xffe8ecea, MUTED=0xffa0aaa5, RED=0xffffaaa2;
    private static final int BLUE=0xff93c5fd, SIMULATOR_BLUE=0xff81b5ff, ORANGE=0xffffad33;
    private static final int MATCH=-1, WRAP=-2;
    private final LinearLayout sheet;
    private final List<Row> rows = new ArrayList<>();
    private final Function<PanelSettings, String> availableUpdate;
    private float startX, startY;
    private boolean tracking;

    OvenDrawer(Activity activity, PanelSettings selected, Consumer<PanelSettings> choose,
               Function<PanelSettings, String> availableUpdate) {
        super(activity, android.R.style.Theme_Material_Dialog_NoActionBar);
        this.availableUpdate = availableUpdate;
        Window window = getWindow();
        window.setBackgroundDrawable(new ColorDrawable(Color.TRANSPARENT));
        window.addFlags(WindowManager.LayoutParams.FLAG_DIM_BEHIND);
        window.setDimAmount(.58f);
        FrameLayout root = new FrameLayout(getContext());
        root.setOnClickListener(v -> dismiss());
        sheet = column();
        sheet.setClickable(true);
        sheet.setBackgroundColor(0xff151918);
        sheet.setPadding(dp(14),dp(10),dp(14),dp(12));
        root.addView(sheet, new FrameLayout.LayoutParams(dp(300), MATCH, Gravity.LEFT));
        root.addOnLayoutChangeListener((v,l,t,r,b,ol,ot,or,ob) -> {
            int width = Math.min(dp(390), Math.round((r-l)*.84f));
            if (width > 0 && width != sheet.getLayoutParams().width) {
                sheet.getLayoutParams().width = width;
                sheet.requestLayout();
            }
        });
        LinearLayout header = line();
        TextView title = text("MIS HORNOS",14,GREEN,true);
        title.setLetterSpacing(.10f);
        header.addView(title,new LinearLayout.LayoutParams(0,WRAP,1));
        TextView close = text("×",26,INK,false);
        close.setGravity(Gravity.CENTER);
        close.setContentDescription("Cerrar menú");
        close.setOnClickListener(v -> dismiss());
        header.addView(close,dp(44),dp(44));
        sheet.addView(header);
        ScrollView scroll = new ScrollView(getContext());
        LinearLayout list = column();
        scroll.addView(list);
        sheet.addView(scroll,new LinearLayout.LayoutParams(MATCH,0,1));
        List<PanelSettings> profiles = PanelSettings.profiles(activity);
        for (PanelSettings profile : profiles) {
            Row row = new Row(profile,profile.id.equals(selected.id));
            rows.add(row);
            row.card.setOnClickListener(v -> { dismiss(); choose.accept(profile); });
            LinearLayout.LayoutParams params = new LinearLayout.LayoutParams(MATCH,WRAP);
            params.bottomMargin=dp(10);
            list.addView(row.card,params);
        }
        setContentView(root);
        window.setLayout(MATCH,MATCH);
        refresh();
    }

    @Override public void show() {
        super.show();
        getWindow().setLayout(MATCH,MATCH);
        sheet.setTranslationX(-dp(390));
        sheet.animate().translationX(0).setDuration(190).start();
    }

    @Override public boolean dispatchTouchEvent(MotionEvent event) {
        switch(event.getActionMasked()) {
            case MotionEvent.ACTION_DOWN:
                tracking=true;
                startX=event.getX(); startY=event.getY();
                break;
            case MotionEvent.ACTION_POINTER_DOWN:
            case MotionEvent.ACTION_CANCEL:
                tracking=false;
                break;
            case MotionEvent.ACTION_MOVE:
                float dx=startX-event.getX(), dy=Math.abs(startY-event.getY());
                if (dy>dp(18) && dy>Math.abs(dx)) tracking=false;
                if (tracking && dx>dp(58) && dx>1.6f*dy) {
                    tracking=false;
                    MotionEvent cancel=MotionEvent.obtain(event);
                    cancel.setAction(MotionEvent.ACTION_CANCEL);
                    super.dispatchTouchEvent(cancel);
                    cancel.recycle();
                    dismiss();
                    return true;
                }
        }
        return super.dispatchTouchEvent(event);
    }

    void refresh() { for (Row row:rows) row.update(); }

    private final class Row {
        final PanelSettings profile;
        final LinearLayout card=column();
        final TextView state=text("",13,MUTED,false), pv=text("",15,INK,true), sv=text("",15,INK,true);
        final TextView previous=text("",12,MUTED,false), schedule=text("Cocción programada",13,ORANGE,true);
        final ImageView bus=new ImageView(getContext()), net=new ImageView(getContext());
        final ImageView mqtt=new ImageView(getContext()), update=new ImageView(getContext());
        MonitorService.Connections last;
        OvenReading.Sample lastReading;
        boolean expired, simulated;
        String version;

        Row(PanelSettings profile, boolean selected) {
            this.profile=profile;
            lastReading=LocalHistory.read(profile).lastConfirmed();
            simulated=lastReading!=null && "simulator".equals(lastReading.mode);
            card.setPadding(dp(12),dp(12),dp(12),dp(12));
            card.setFocusable(true);
            card.setSelected(selected);
            GradientDrawable bg = new GradientDrawable();
            bg.setCornerRadius(dp(12));
            bg.setStroke(dp(1),selected?GREEN:0xff343a37);
            bg.setColor(selected?0xff18382a:0xff202424);
            card.setBackground(bg);
            LinearLayout header=line();
            header.addView(text((selected?"✓  ":"")+profile.name(),16,selected?GREEN:INK,true),
                    new LinearLayout.LayoutParams(0,WRAP,1));
            header.addView(bus,dp(24),dp(22));
            mqtt.setImageResource(R.drawable.ic_mqtt);
            mqtt.setVisibility(View.GONE);
            header.addView(mqtt,dp(24),dp(22));
            header.addView(net,dp(24),dp(22));
            update.setImageResource(R.drawable.menu_update);
            update.setColorFilter(ORANGE);
            update.setVisibility(View.GONE);
            header.addView(update,dp(24),dp(22));
            card.addView(header);
            state.setPadding(0,dp(5),0,dp(4));
            card.addView(state);
            card.addView(schedule);
            previous.setPadding(0,0,0,dp(3));
            card.addView(previous);
            LinearLayout values=line();
            values.addView(pv,new LinearLayout.LayoutParams(0,WRAP,1));
            values.addView(sv,new LinearLayout.LayoutParams(0,WRAP,1));
            card.addView(values);
        }

        void update() {
            MonitorService.Connections links=MonitorService.connections(profile);
            OvenReading reading=links.reading;
            boolean stale=reading!=null && reading.stale(SystemClock.elapsedRealtime());
            String available = availableUpdate.apply(profile);
            if (last==links && stale==expired && java.util.Objects.equals(version, available)) return;
            last=links; expired=stale; version=available;
            if (reading!=null) {
                simulated=reading.simulated;
                if (lastReading!=null && !lastReading.matches(reading)) lastReading=null;
                if (reading.sample!=null) lastReading=reading.sample;
            }
            MonitorService.Link panel=stale?MonitorService.Link.UNKNOWN:links.panel;
            MonitorService.Link modbus=stale?MonitorService.Link.UNKNOWN:links.modbus;
            icon(net,panel,R.drawable.ic_wifi_on,R.drawable.ic_wifi_off,"Red");
            if (panel!=MonitorService.Link.UNKNOWN) net.setContentDescription(
                    panel==MonitorService.Link.CONFIRMED?"Panel accesible":"Panel no accesible");
            if (simulated) {
                bus.setImageResource(R.drawable.ic_cjd_notification);
                bus.setColorFilter(SIMULATOR_BLUE);
                bus.setContentDescription("Simulador");
            } else icon(bus,modbus,R.drawable.ic_modbus_on,R.drawable.ic_modbus_off,"Modbus");
            mqtt.setVisibility(links.mqttStatus == null || stale ? View.GONE : View.VISIBLE);
            if (links.mqttStatus != null) {
                mqtt.setColorFilter(mqttColor(links.mqttStatus));
                mqtt.setContentDescription(links.mqttStatus);
            }
            update.setVisibility(available==null?View.GONE:View.VISIBLE);
            update.setContentDescription(available==null?null:"Actualización disponible: "+available);
            boolean live=reading!=null && reading.online && !stale && panel==MonitorService.Link.CONFIRMED;
            String label=panel==MonitorService.Link.LOST?"Panel no accesible":
                    live?reading.state:
                    reading!=null || modbus==MonitorService.Link.LOST?"Sin lectura Modbus":"Sin confirmar";
            state.setText(label);
            state.setTextColor(statusColor(label));
            schedule.setVisibility(!live && reading!=null && reading.scheduled?View.VISIBLE:View.GONE);
            previous.setVisibility(live?View.GONE:View.VISIBLE);
            previous.setText(lastReading==null?"Sin lecturas previas":"Última lectura: "+LocalHistory.date(lastReading.stamp));
            pv.setText("PV "+(live?reading.pv:lastReading!=null?lastReading.pv:"—"));
            sv.setText("SV "+(live?reading.sv:lastReading!=null?lastReading.sv:"—"));
        }
    }

    static int mqttColor(String status) {
        if ("MQTT conectado".equals(status)) return GREEN;
        if ("MQTT desconectado".equals(status)) return RED;
        return ORANGE;
    }

    private static int statusColor(String status) {
        switch (status) {
            case "Funcionando": case "Finalizado": return GREEN;
            case "Pausado": return BLUE;
            case "Cocción programada": case "Por confirmar": return ORANGE;
            case "Sin lectura Modbus": case "Parado": case "Panel no accesible": return RED;
            default: return MUTED;
        }
    }

    private void icon(ImageView view, MonitorService.Link link,int on,int off,String label) {
        boolean lost=link==MonitorService.Link.LOST, ok=link==MonitorService.Link.CONFIRMED;
        view.setImageResource(lost?off:on);
        view.setColorFilter(ok?GREEN:lost?RED:MUTED);
        view.setContentDescription(label+(ok?" conectada":lost?" desconectada":" sin confirmar"));
    }

    private int dp(int value) { return Math.round(value*getContext().getResources().getDisplayMetrics().density); }
    private LinearLayout column() {
        LinearLayout v=new LinearLayout(getContext());
        v.setOrientation(LinearLayout.VERTICAL);
        return v;
    }
    private LinearLayout line() {
        LinearLayout v=new LinearLayout(getContext());
        v.setGravity(Gravity.CENTER_VERTICAL);
        return v;
    }
    private TextView text(String value,int sp,int color,boolean bold) {
        TextView v=new TextView(getContext());
        v.setText(value);
        v.setTextSize(sp);
        v.setTextColor(color);
        if(bold)v.setTypeface(Typeface.DEFAULT_BOLD);
        return v;
    }
}
