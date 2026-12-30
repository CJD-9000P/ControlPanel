package es.cjd.panel;

import android.app.AlertDialog;
import android.content.pm.PackageInfo;
import android.view.View;
import android.widget.LinearLayout;
import android.widget.TextView;
import java.util.ArrayList;
import java.util.List;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;
import static es.cjd.panel.PanelUi.*;

final class UpdateCenter {
    private final PanelActivity host;
    private final List<Item> panels = new ArrayList<>();
    private final ExecutorService pool = Executors.newFixedThreadPool(4);
    private final AlertDialog dialog;
    private final Item android;
    private final TextView retry, batch;
    private int pending;
    private boolean installing;
    private volatile boolean closed;

    UpdateCenter(PanelActivity host) {
        this.host = host;
        LinearLayout body = column(host,18);
        body.setPadding(body.getPaddingLeft(),dp(host,7),body.getPaddingRight(),body.getPaddingBottom());
        dialog = sheet(host,"Actualizaciones",body);
        android = new Item(body,null);
        List<PanelSettings> profiles = PanelSettings.profiles(host);
        if (!profiles.isEmpty()) section(body,"PANELES WEB");
        for (PanelSettings profile:profiles) panels.add(new Item(body,profile));
        batch = action(body,"Actualizar paneles disponibles");
        batch.setOnClickListener(v -> confirm(ready()));
        retry = action(body,"Buscar actualizaciones",false);
        retry.setOnClickListener(v -> search());
        dialog.setOnDismissListener(d -> {
            closed = true;
            if (installing) pool.shutdown();
            else pool.shutdownNow();
        });
        dialog.show();
        search();
    }

    boolean busy() { return installing; }
    void destroy() {
        closed = true;
        dialog.dismiss();
        pool.shutdownNow();
    }
    private void post(Runnable action) {
        host.runOnUiThread(() -> {
            if (!host.isDestroyed() && !host.isFinishing()) action.run();
        });
    }

    private final class Item {
        final PanelSettings profile;
        final String root, name;
        final TextView version, message, button;
        PanelRelease offer;
        Item(LinearLayout parent, PanelSettings profile) {
            this.profile = profile;
            root = profile == null ? "" : profile.serverUrl();
            name = profile == null ? "Aplicación Android" : profile.name();
            LinearLayout card = card(parent);
            card.addView(text(host,name,17,WHITE,true));
            version = text(host,"",14,MUTED,false);
            version.setPadding(0,dp(host,4),0,dp(host,4));
            card.addView(version);
            message = text(host,"",14,MUTED,false);
            card.addView(message);
            button = action(card,"Actualizar");
            button.setVisibility(View.GONE);
        }
        void status(String label,int color) {
            message.setText(label);
            message.setTextColor(color);
        }
        void search() {
            offer = null;
            button.setVisibility(View.GONE);
            version.setText("");
            status("Buscando…",MUTED);
            pool.execute(() -> {
                try {
                    if (profile == null) {
                        PackageInfo info = AppUpdates.installed(host);
                        post(() -> version.setText("Instalada · "+info.versionName));
                        AppUpdates.Release release = AppUpdates.check();
                        post(() -> {
                            if (release.code <= info.versionCode) status("Al día",GREEN);
                            else {
                                status("Disponible "+release.version,GREEN);
                                button.setText("Descargar Android "+release.version);
                                button.setVisibility(View.VISIBLE);
                                button.setOnClickListener(v -> {
                                    dialog.dismiss();
                                    host.downloadUpdate(release);
                                });
                            }
                        });
                    } else {
                        String current = PanelRelease.installed(root);
                        post(() -> version.setText("Instalada · "+current));
                        PanelRelease result = PanelRelease.check(root,profile.password(),current);
                        post(() -> {
                            offer = result;
                            status(result.status(),result.ready() || (!result.available() && !result.legacy) ? GREEN : MUTED);
                            if (result.ready() || result.manualOffline()) {
                                button.setText(result.manualOffline() ? result.manualLabel() : "Actualizar");
                                button.setVisibility(View.VISIBLE);
                                button.setOnClickListener(v -> confirm(java.util.Collections.singletonList(this)));
                            }
                        });
                    }
                } catch (Exception e) {
                    post(() -> status(profile==null ? "No se pudo consultar GitHub." : failure(e),RED));
                } finally {
                    post(() -> { pending--; controls(); });
                }
            });
        }
    }

    private static String failure(Exception e) {
        if (e instanceof PanelHttp.HttpError) return e.getMessage();
        if ("Revisa la contraseña del panel.".equals(e.getMessage())) return e.getMessage();
        return "Sin respuesta válida del panel. Revisa la conexión.";
    }

    private List<Item> ready() {
        List<Item> targets = new ArrayList<>();
        for (Item item:panels) if (item.offer!=null && item.offer.ready()) targets.add(item);
        return targets;
    }
    private void search() {
        pending = panels.size()+1;
        android.search();
        for (Item item:panels) item.search();
        controls();
    }
    private void controls() {
        boolean idle = !installing && pending==0;
        batch.setVisibility(idle && ready().size()>1 ? View.VISIBLE : View.GONE);
        retry.setEnabled(idle);
        retry.setText(installing ? "Actualizando paneles…" : idle ? "Buscar actualizaciones" :
                "Consultando · "+(panels.size()+1-pending)+" de "+(panels.size()+1));
        for (Item item:panels) item.button.setEnabled(!installing);
        android.button.setEnabled(!installing);
    }
    private void confirm(List<Item> items) {
        if (installing || items.isEmpty() || closed) return;
        PanelRelease single = items.size()==1 ? items.get(0).offer : null;
        boolean offline = single!=null && single.manualOffline();
        if (!offline && items.stream().anyMatch(item -> item.offer==null || !item.offer.ready())) return;
        StringBuilder names = new StringBuilder();
        for (Item item:items) names.append(item.name).append("  ·  ").append(item.offer.target).append("\n");
        String message = offline ? (single.unconnected
                ? names+"\nEsta instalación aún no tiene una lectura del programador físico y el puerto USB configurado está ausente. "
                  +"Confirma que no hay ningún programador conectado. El panel se reiniciará."
                : names+"\nÚltima lectura confirmada: PARADO · "+single.stoppedAt
                  +". No hay cocciones abiertas ni programadas en el panel.\n\n"
                  +"Sin Modbus no se puede comprobar el estado actual. No actualices durante una cocción, "
                  +"aunque esté en pausa. Confirma que el horno está apagado. El panel se reiniciará.")
                : names+"\nCada panel se reiniciará por turno. Se omitirá si deja de estar disponible. "
                  +"Si cierras el centro se cancelarán los turnos pendientes.";
        new Builder(host).setTitle(offline ? single.manualLabel() : items.size()==1 ? "Actualizar panel" : "Actualizar paneles")
                .setMessage(message)
                .setNegativeButton("Cancelar",null)
                .setPositiveButton(offline ? "Confirmar y actualizar" : "Actualizar",(d,w) -> {
                    if (closed || installing) return;
                    installing=true;
                    controls();
                    for (Item item:items) item.status("En espera",MUTED);
                    pool.execute(() -> {
                        for (Item item:items) {
                            if (closed || Thread.currentThread().isInterrupted()) break;
                            install(item,offline);
                        }
                        post(() -> { installing=false; controls(); });
                    });
                }).show();
    }

    private void install(Item item, boolean confirmOffline) {
        PanelRelease release=item.offer;
        post(() -> {
            item.offer=null;
            item.button.setVisibility(View.GONE);
            item.status("Comprobando disponibilidad…",MUTED);
        });
        try {
            if (!item.root.equals(item.profile.serverUrl()) ||
                    !release.request(item.root,item.profile.password(),confirmOffline)) {
                post(() -> item.status("Omitida por cambios en el panel. Vuelve a buscar.",MUTED));
                return;
            }
            post(() -> item.status("Esperando el reinicio del panel…",MUTED));
            long end=System.nanoTime()+150_000_000_000L;
            long nextErrorCheck=System.nanoTime();
            while (System.nanoTime()<end) {
                Thread.sleep(3000);
                try {
                    if (!release.target.equals(PanelRelease.installed(item.root))) {
                        if (System.nanoTime() >= nextErrorCheck && item.root.equals(item.profile.serverUrl())) {
                            nextErrorCheck=System.nanoTime()+15_000_000_000L;
                            String reason=PanelRelease.reportedFailure(item.root,item.profile.password());
                            if (!reason.isEmpty()) {
                                post(() -> item.status(reason,RED));
                                return;
                            }
                        }
                        continue;
                    }
                    post(() -> {
                        item.version.setText("Instalada · "+release.target);
                        item.status("Actualización confirmada",GREEN);
                        host.panelUpdated(item.root);
                    });
                    return;
                } catch (Exception restarting) { /* El servicio se reinicia. */ }
            }
            post(() -> item.status("Reinicio sin confirmar. Vuelve a buscar.",RED));
        } catch (InterruptedException stopped) {
            Thread.currentThread().interrupt();
        } catch (Exception error) {
            post(() -> item.status(failure(error)+" Comprueba la versión antes de reintentar.",RED));
        }
    }
}
