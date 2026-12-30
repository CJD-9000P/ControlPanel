package es.cjd.panel;

import android.content.Context;
import android.graphics.Canvas;
import android.graphics.Paint;
import android.view.View;
import android.widget.LinearLayout;
import android.widget.ScrollView;
import android.widget.TextView;
import org.json.JSONArray;

final class OfflineView extends LinearLayout {
    private static final int GREEN = 0xff30ca82, WHITE = 0xffe8ecea, GREY = 0xffaebbb4, GOLD = 0xffffb647;
    private final float scale = getResources().getDisplayMetrics().density;

    OfflineView(Context context, PanelSettings settings, boolean full) {
        super(context);
        setOrientation(VERTICAL);
        if (!full) setBackgroundColor(0xff101213);
        setPadding(dp(18), dp(10), dp(18), dp(20));
        LocalHistory log = LocalHistory.read(settings);
        text("Última lectura guardada", GREEN, 16);
        String reading = log.data.optString("reading", MonitorService.lastReading(settings));
        text(reading.isEmpty() ? "Todavía no hay lecturas de este horno en el móvil." : reading, WHITE, 15);
        JSONArray points = log.points;
        if (points.length() > 0) {
            text("Última cocción observada · °C", WHITE, 16);
            text("PV  Temperatura real", GREEN, 13);
            text("SV  Consigna", GOLD, 13);
            addView(new Chart(context, points), new LayoutParams(LayoutParams.MATCH_PARENT, dp(156)));
            text(LocalHistory.date(points.optJSONArray(0).optLong(0)) + "  →  "
                    + LocalHistory.date(points.optJSONArray(points.length()-1).optLong(0)), GREY, 12);
            text("Solo lecturas del móvil. Los huecos indican periodos sin datos.", GREY, 12);
        }
        text("Actividad guardada en el móvil", GREEN, 16);
        if (log.events.length() == 0) text("Todavía no hay avisos.", GREY, 14);
        int limit = full ? 0 : Math.max(0, log.events.length()-3);
        for (int i = log.events.length()-1; i >= limit; i--) {
            TextView item = text(log.events.optString(i), WHITE, 14);
            if (!full) item.setBackgroundColor(0xff1d2121);
            item.setPadding(dp(12), dp(10), dp(12), dp(10));
        }
    }

    static void show(Context context, PanelSettings settings) {
        ScrollView scroll = new ScrollView(context);
        int inset = PanelUi.dp(context, 1);
        scroll.setPadding(inset,0,inset,0);
        scroll.addView(new OfflineView(context, settings, true));
        new PanelUi.Builder(context).setTitle(settings.name() + " · Historial local")
                .setView(scroll).setPositiveButton("Cerrar", null).show();
    }

    private int dp(int value) { return Math.round(scale * value); }

    private TextView text(String value, int color, int size) {
        TextView view = new TextView(getContext());
        view.setText(value);
        view.setTextSize(size);
        view.setTextColor(color);
        LayoutParams params = new LayoutParams(LayoutParams.MATCH_PARENT, LayoutParams.WRAP_CONTENT);
        params.topMargin = dp(size >= 16 ? 14 : 6);
        addView(view, params);
        return view;
    }

    private final class Chart extends View {
        final JSONArray samples;
        final Paint paint = new Paint(Paint.ANTI_ALIAS_FLAG);
        Chart(Context context, JSONArray samples) {
            super(context);
            this.samples = samples;
            setContentDescription("Temperatura real en verde y consigna en naranja, por hora de lectura");
        }

        @Override protected void onDraw(Canvas canvas) {
            float left = dp(38), width = getWidth()-left-dp(6), height = getHeight()-dp(20);
            long start = samples.optJSONArray(0).optLong(0);
            long duration = Math.max(1, samples.optJSONArray(samples.length()-1).optLong(0)-start);
            float min = 0, max = 50;
            for (int i=0; i<samples.length(); i++) {
                JSONArray row = samples.optJSONArray(i);
                for (int j=1; j<=2; j++) {
                    float value = (float)row.optDouble(j);
                    min = Math.min(min, value);
                    max = Math.max(max, value);
                }
            }
            paint.setTextSize(dp(11));
            for (int i=0; i<=2; i++) {
                float y = dp(10)+height*i/2;
                paint.setColor(GREY);
                canvas.drawText(String.valueOf(Math.round(max-(max-min)*i/2)), 0, y+dp(4), paint);
                paint.setStrokeWidth(1);
                paint.setColor(0xff37433c);
                canvas.drawLine(left,y,left+width,y,paint);
            }
            for (int j=2; j>=1; j--) {
                long last = 0;
                float px=0, py=0;
                paint.setColor(j==1 ? GREEN : GOLD);
                paint.setStrokeWidth(dp(j==1 ? 2 : 3));
                for (int i=0; i<samples.length(); i++) {
                    JSONArray row = samples.optJSONArray(i);
                    long stamp = row.optLong(0);
                    float x = left+width*(stamp-start)/duration;
                    float y = dp(10)+height*(max-(float)row.optDouble(j))/(max-min);
                    if (i>0 && stamp-last<=60000 && !row.optBoolean(3)) canvas.drawLine(px,py,x,y,paint);
                    else canvas.drawCircle(x,y,dp(2),paint);
                    px=x; py=y; last=stamp;
                }
            }
        }
    }
}
