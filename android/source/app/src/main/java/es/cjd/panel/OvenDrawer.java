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

/** Modal so the panel underneath cannot receive touches while changing ovens. */
final class OvenDrawer extends Dialog {
    private static final int GREEN=0xff29bc6c, INK=0xffe8ecea, MUTED=0xffa0aaa5, RED=0xfff17470;
    private static final int MATCH=-1, WRAP=-2;
    private final LinearLayout sheet;
    private final List<Row> rows = new ArrayList<>();
    private float startX, startY;
    private boolean tracking;

    OvenDrawer(Activity activity, PanelSettings selected, Consumer<PanelSettings> choose,
               Consumer<PanelSettings> edit) {
        super(activity, android.R.style.Theme_Material_Dialog_NoActionBar);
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
        if (profiles.size() < PanelSettings.MAX_PROFILES)
            action("＋  Añadir horno", GREEN, () -> edit.accept(PanelSettings.newProfile(activity)));
        if (!profiles.isEmpty()) action("Gestionar hornos", INK, () -> {
            LinearLayout content = PanelUi.column(activity,18);
            android.app.AlertDialog menu = PanelUi.sheet(activity,"Gestionar hornos",content);
            for (PanelSettings profile:profiles) {
                PanelUi.row(content,menu,R.drawable.menu_settings,profile.name(),
                        profile.id.equals(selected.id) ? "Seleccionado · Editar perfil" : "Editar perfil",
                        () -> edit.accept(profile));
            }
            menu.show();
        });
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
        final ImageView bus=new ImageView(getContext()), net=new ImageView(getContext());
        MonitorService.Connections last;
        boolean expired;

        Row(PanelSettings profile, boolean selected) {
            this.profile=profile;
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
            header.addView(bus,dp(26),dp(22));
            header.addView(net,dp(26),dp(22));
            card.addView(header);
            state.setPadding(0,dp(5),0,dp(10));
            card.addView(state);
            LinearLayout values=line();
            values.addView(pv,new LinearLayout.LayoutParams(0,WRAP,1));
            values.addView(sv,new LinearLayout.LayoutParams(0,WRAP,1));
            card.addView(values);
        }

        void update() {
            MonitorService.Connections links=MonitorService.connections(profile);
            OvenReading reading=links.reading;
            boolean stale=reading!=null && reading.stale(SystemClock.elapsedRealtime());
            if (last==links && stale==expired) return;
            last=links; expired=stale;
            MonitorService.Link panel=stale?MonitorService.Link.UNKNOWN:links.panel;
            MonitorService.Link modbus=stale?MonitorService.Link.UNKNOWN:links.modbus;
            icon(net,panel,R.drawable.ic_wifi_on,R.drawable.ic_wifi_off,"Red");
            if (links.simulated) {
                bus.setImageResource(R.drawable.ic_cjd_notification);
                bus.setColorFilter(modbus==MonitorService.Link.CONFIRMED?0xff81b5ff:MUTED);
                bus.setContentDescription("Simulador");
            } else icon(bus,modbus,R.drawable.ic_modbus_on,R.drawable.ic_modbus_off,"Modbus");
            if (stale) reading=null;
            String label=stale?"Sin lectura reciente":reading!=null?reading.state:
                    panel==MonitorService.Link.LOST?"Sin conexión al servidor":
                    panel==MonitorService.Link.UNKNOWN?"Sin confirmar":links.detail;
            state.setText((links.simulated?"Simulador · ":"")+label);
            state.setTextColor(panel==MonitorService.Link.LOST || modbus==MonitorService.Link.LOST?RED:MUTED);
            pv.setText("PV  "+(reading==null?"—":reading.pv));
            sv.setText("SV  "+(reading==null?"—":reading.sv));
        }
    }

    private void icon(ImageView view, MonitorService.Link link,int on,int off,String label) {
        boolean lost=link==MonitorService.Link.LOST, ok=link==MonitorService.Link.CONFIRMED;
        view.setImageResource(lost?off:on);
        view.setColorFilter(ok?GREEN:lost?RED:MUTED);
        view.setContentDescription(label+(ok?" conectada":lost?" desconectada":" sin confirmar"));
    }

    private void action(String name,int color,Runnable run) {
        TextView button=text(name,15,color,true);
        button.setGravity(Gravity.CENTER_VERTICAL);
        button.setMinHeight(dp(46));
        button.setFocusable(true);
        button.setOnClickListener(v->{dismiss();run.run();});
        sheet.addView(button);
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
