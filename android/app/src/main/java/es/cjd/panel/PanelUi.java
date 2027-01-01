package es.cjd.panel;

import android.app.AlertDialog;
import android.content.Context;
import android.content.res.ColorStateList;
import android.graphics.Color;
import android.graphics.Typeface;
import android.graphics.drawable.GradientDrawable;
import android.graphics.drawable.RippleDrawable;
import android.view.Gravity;
import android.view.View;
import android.widget.Button;
import android.widget.ImageView;
import android.widget.LinearLayout;
import android.widget.ScrollView;
import android.widget.TextView;

final class PanelUi {
    static final int GREEN=0xff44d88a, WHITE=0xffeff5f1, MUTED=0xffaebbb4, RED=0xffff928a;
    private static final int BORDER=0xff323c37, SURFACE=0xff1e2422;
    static int dp(Context c, int size) {
        return Math.round(c.getResources().getDisplayMetrics().density * size);
    }
    static GradientDrawable box(Context c,int fill,int edge,int radius) {
        GradientDrawable bg=new GradientDrawable();
        bg.setColor(fill);
        bg.setCornerRadius(dp(c,radius));
        bg.setStroke(dp(c,1),edge);
        return bg;
    }
    static TextView text(Context c,String label,int size,int color,boolean bold) {
        TextView t=new TextView(c);
        t.setText(label);
        t.setTextColor(color);
        t.setTextSize(size);
        if (bold) t.setTypeface(Typeface.DEFAULT_BOLD);
        return t;
    }
    static LinearLayout column(Context c,int inset) {
        LinearLayout l=new LinearLayout(c);
        l.setOrientation(LinearLayout.VERTICAL);
        int p=dp(c,inset);
        l.setPadding(p,0,p,0);
        return l;
    }
    static LinearLayout card(LinearLayout parent) {
        Context c=parent.getContext();
        LinearLayout l=column(c,0);
        int p=dp(c,14);
        l.setPadding(p,p,p,p);
        l.setBackground(box(c,SURFACE,BORDER,14));
        LinearLayout.LayoutParams lp=new LinearLayout.LayoutParams(-1,-2);
        lp.bottomMargin=dp(c,9);
        parent.addView(l,lp);
        return l;
    }
    static TextView section(LinearLayout parent,String name) {
        Context c=parent.getContext();
        TextView t=text(c,name,12,GREEN,true);
        t.setLetterSpacing(.08f);
        t.setPadding(0,dp(c,15),0,dp(c,7));
        parent.addView(t);
        return t;
    }
    static TextView action(LinearLayout parent,String label) {
        return action(parent,label,true);
    }
    static TextView action(LinearLayout parent,String label,boolean primary) {
        Context c=parent.getContext();
        TextView button=text(c,label,15,primary?GREEN:WHITE,true);
        button.setGravity(Gravity.CENTER);
        button.setFocusable(true);
        button.setMinHeight(dp(c,46));
        button.setBackground(new RippleDrawable(ColorStateList.valueOf(primary?0x332ac974:0x24ffffff),
                primary?box(c,0xff153629,0xff286347,10):box(c,SURFACE,BORDER,10),null));
        LinearLayout.LayoutParams lp=new LinearLayout.LayoutParams(-1,-2);
        lp.topMargin=dp(c,8);
        parent.addView(button,lp);
        return button;
    }
    static AlertDialog sheet(Context c,String title,LinearLayout content) {
        ScrollView scroll=new ScrollView(c);
        scroll.addView(content);
        return new Builder(c).setTitle(title).setView(scroll).setNegativeButton("Cerrar",null).create();
    }
    static LinearLayout disclosure(LinearLayout parent,int icon,String title) {
        return disclosure(parent,icon,title,false);
    }
    static LinearLayout disclosure(LinearLayout parent,int icon,String title,boolean expanded) {
        return disclosure(parent,icon,title,expanded,null);
    }
    static LinearLayout disclosure(LinearLayout parent,int icon,String title,boolean expanded,Runnable requestToggle) {
        return expandable(parent,icon,title,"",expanded,requestToggle).fields;
    }
    static Expandable expandable(LinearLayout parent,int icon,String title,String detail,boolean expanded,Runnable requestToggle) {
        return new Expandable(parent,icon,title,detail,expanded,requestToggle);
    }
    static final class Expandable {
        final LinearLayout fields;
        private final LinearLayout toggle;
        private final TextView label, arrow;

        Expandable(LinearLayout parent,int icon,String title,String detail,boolean expanded,Runnable requestToggle) {
            Context c=parent.getContext();
            LinearLayout container=card(parent);
            toggle=new LinearLayout(c);
            toggle.setGravity(Gravity.CENTER_VERTICAL);
            toggle.setMinimumHeight(dp(c,44));
            toggle.setFocusable(true);
            toggle.setBackground(new RippleDrawable(ColorStateList.valueOf(0x332ac974),null,
                    box(c,Color.WHITE,Color.WHITE,10)));
            ImageView glyph=new ImageView(c);
            glyph.setImageResource(icon);
            glyph.setColorFilter(GREEN);
            toggle.addView(glyph,dp(c,22),dp(c,22));
            LinearLayout labels=column(c,0);
            labels.setPadding(dp(c,12),0,dp(c,4),0);
            label=text(c,title,16,WHITE,true);
            labels.addView(label);
            if (!detail.isEmpty()) labels.addView(text(c,detail,12,MUTED,false));
            toggle.addView(labels,new LinearLayout.LayoutParams(0,-2,1));
            arrow=text(c,"›",22,MUTED,false);
            toggle.addView(arrow);
            container.addView(toggle);
            fields=column(c,0);
            container.addView(fields);
            setExpanded(expanded);
            toggle.setOnClickListener(v->{
                if (requestToggle != null) requestToggle.run();
                else setExpanded(fields.getVisibility()!=View.VISIBLE);
            });
        }

        void setTitle(String title) {
            label.setText(title);
            describe();
        }

        private void setExpanded(boolean expanded) {
            fields.setVisibility(expanded?View.VISIBLE:View.GONE);
            arrow.setRotation(expanded?90:0);
            describe();
        }

        private void describe() {
            toggle.setContentDescription(label.getText()+(fields.getVisibility()==View.VISIBLE?", expandido":", contraído"));
        }
    }
    static TextView row(LinearLayout parent,AlertDialog dialog,int icon,String title,String detail,Runnable click) {
        return row(parent,icon,title,detail,()->{dialog.dismiss();click.run();});
    }
    static TextView row(LinearLayout parent,int icon,String title,String detail,Runnable click) {
        return row(parent,icon,title,detail,false,click);
    }
    static TextView row(LinearLayout parent,int icon,String title,String detail,boolean expanded,Runnable click) {
        Context c=parent.getContext();
        LinearLayout row=card(parent);
        row.setOrientation(LinearLayout.HORIZONTAL);
        row.setGravity(Gravity.CENTER_VERTICAL);
        row.setForeground(new RippleDrawable(ColorStateList.valueOf(0x332ac974),null,
                box(c,Color.WHITE,Color.WHITE,14)));
        row.setFocusable(true);
        ImageView glyph=new ImageView(c);
        glyph.setImageResource(icon);
        glyph.setColorFilter(GREEN);
        row.addView(glyph,dp(c,23),dp(c,23));
        LinearLayout labels=column(c,12);
        TextView heading=text(c,title,16,WHITE,true);
        labels.addView(heading);
        if (!detail.isEmpty()) labels.addView(text(c,detail,13,MUTED,false));
        row.addView(labels,new LinearLayout.LayoutParams(0,-2,1));
        TextView arrow=text(c,"›",22,MUTED,false);
        if (expanded) arrow.setRotation(90);
        row.addView(arrow);
        row.setOnClickListener(v->click.run());
        return heading;
    }
    static class Builder extends AlertDialog.Builder {
        Builder(Context c) { super(c,android.R.style.Theme_Material_Dialog_Alert); }
        @Override public AlertDialog create() {
            AlertDialog d=super.create();
            Context c=d.getContext();
            d.getWindow().setBackgroundDrawable(box(c,0xff141817,BORDER,20));
            d.getWindow().setDimAmount(.65f);
            d.setOnShowListener(ignore->{
                for(int id:new int[]{-1,-2,-3}) {
                    Button b=d.getButton(id);
                    if (b==null) continue;
                    b.setAllCaps(false);
                    b.setTextColor(id==-3?RED:id==-1?GREEN:MUTED);
                }
                TextView message=d.findViewById(android.R.id.message);
                if (message!=null) {
                    message.setTextColor(WHITE);
                    message.setLinkTextColor(GREEN);
                    message.setLineSpacing(dp(c,3),1);
                }
            });
            return d;
        }
    }
}
