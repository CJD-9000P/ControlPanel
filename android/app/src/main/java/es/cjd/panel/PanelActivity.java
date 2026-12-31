package es.cjd.panel;

import android.Manifest;
import android.app.Activity;
import android.app.AlertDialog;
import android.app.NotificationManager;
import android.content.Intent;
import android.content.pm.PackageManager;
import android.content.res.ColorStateList;
import android.content.res.Configuration;
import android.graphics.Bitmap;
import android.graphics.Color;
import android.graphics.drawable.GradientDrawable;
import android.graphics.drawable.RippleDrawable;
import android.net.Uri;
import android.os.Build;
import android.os.Bundle;
import android.os.Handler;
import android.os.Looper;
import android.os.SystemClock;
import android.text.Html;
import android.text.InputType;
import android.text.method.LinkMovementMethod;
import android.util.Base64;
import android.view.Gravity;
import android.view.View;
import android.view.ViewGroup;
import android.view.WindowInsets;
import android.view.WindowInsetsController;
import android.webkit.WebResourceError;
import android.webkit.WebResourceRequest;
import android.webkit.WebResourceResponse;
import android.webkit.ValueCallback;
import android.webkit.WebChromeClient;
import android.webkit.WebView;
import android.webkit.WebViewClient;
import android.widget.Button;
import android.widget.CheckBox;
import android.widget.EditText;
import android.widget.FrameLayout;
import android.widget.ImageButton;
import android.widget.ImageView;
import android.widget.LinearLayout;
import android.widget.ScrollView;
import android.widget.TextView;
import android.widget.Toast;

import java.io.BufferedReader;
import java.io.ByteArrayInputStream;
import java.io.IOException;
import java.io.InputStream;
import java.io.InputStreamReader;
import java.io.OutputStream;
import java.net.HttpURLConnection;
import java.nio.charset.StandardCharsets;
import java.util.Collections;
import java.util.EnumMap;
import java.util.UUID;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;

import org.json.JSONObject;
import org.json.JSONArray;
import java.util.stream.Collectors;

public final class PanelActivity extends Activity {
    static final String EXTRA_ROUTE = "cjd.open.route";
    static final String EXTRA_PROFILE = "cjd.open.profile";
    static final String EXTRA_SERVER = "cjd.open.server";
    private static final int NOTIFICATIONS_REQUEST = 11;
    private static final int EXPORT_REQUEST = 12;
    private static final int UPDATE_PERMISSION_REQUEST = 13;
    private static final int CSV_PICK_REQUEST = 14;
    private static final long PANEL_RETRY_DELAY_MS = 3000;
    private ValueCallback<Uri[]> pendingCsv;
    private boolean updateBusy;
    private static final java.util.regex.Pattern CSV_EXPORT =
            java.util.regex.Pattern.compile("/api/(firings|profiles)/([A-Za-z0-9_-]+)/csv");
    private static final java.util.regex.Pattern UTF8_EXPORT_NAME =
            java.util.regex.Pattern.compile(";\\s*filename\\*=UTF-8''([^;]+)", java.util.regex.Pattern.CASE_INSENSITIVE);
    private String pendingExport;
    private boolean lookingUpExportName;
    private static final String NOTICE_SEEN = "remote_use_notice_seen";
    private static final String USE_NOTICE = "CJD Control Panel es una aplicación que permite consultar "
            + "el estado del horno remotamente. Las notificaciones pueden retrasarse o perderse. "
            + "Comprueba siempre el estado del horno directamente en su programador."
            + "\n\nLa aplicación Android y el servidor Python se proporcionan tal cual y su instalación "
            + "y uso son responsabilidad de quien los utilice. El autor no asume responsabilidad por daños "
            + "derivados de su instalación o uso.";
    private PanelSettings settings;
    private LinearLayout layout;
    private String androidSession = UUID.randomUUID().toString().replace("-", "");
    private OvenDrawer ovenDrawer;
    private AlertDialog settingsSheet;
    private View fullscreenView;
    private WebChromeClient.CustomViewCallback fullscreenCallback;
    private int previousSystemUi;
    private FrameLayout panelContent;
    private TextView panelMessage;
    private LinearLayout offlinePanel;
    private ScrollView offlineScroll;
    private OfflineView localSummary;
    private UpdateCenter updates;
    private WebView page;
    private TextView switchCover;
    private final Runnable finishSwitch = this::finishOvenSwitch;
    private String panelAddress;
    private volatile String panelTab;
    private int panelLoad;
    private boolean panelRendered;
    private final PanelConnectionGrace panelGrace = new PanelConnectionGrace();
    private boolean resumed, panelUnavailable, panelProbeRunning;
    private final Handler panelHandler = new Handler(Looper.getMainLooper());
    private final ExecutorService panelProbe = Executors.newSingleThreadExecutor();
    private final ExecutorService updateProbe = Executors.newSingleThreadExecutor();
    private TextView updatesEntry;
    private long nextUpdateProbe;
    private boolean updateProbeRunning, updateAvailable;
    private final Runnable retryPanel = this::checkPanelConnection;
    private ImageButton modbusIndicator, panelIndicator;
    private MonitorService.Connections lastConnections;
    private final Runnable indicators = new Runnable() {
        @Override public void run() {
            refreshIndicators();
            layout.postDelayed(this, 650);
        }
    };

    @Override public void onCreate(Bundle state) {
        super.onCreate(state);
        settings = PanelSettings.selected(this);
        if (state != null) {
            pendingExport = state.getString("pendingExport");
            panelAddress = state.getString("panelAddress");
            panelTab = knownTab(state.getString("panelTab"));
        }
        acceptNotificationRoute(getIntent());
        MonitorService.channels(this, getSystemService(NotificationManager.class));

        layout = new LinearLayout(this);
        layout.setOrientation(LinearLayout.VERTICAL);
        getWindow().setStatusBarColor(0xff101213);
        getWindow().setNavigationBarColor(0xff101213);
        LinearLayout bar = new LinearLayout(this);
        bar.setBackgroundColor(0xff151718);
        bar.setGravity(Gravity.CENTER_VERTICAL);
        bar.setPadding(dp(4), 0, dp(4), 0);
        ImageView brand = new ImageView(this);
        brand.setImageResource(R.drawable.cjd_wordmark);
        brand.setContentDescription("CJD Control Panel · Abrir Mis hornos");
        brand.setOnClickListener(v -> chooseOven());
        brand.setPadding(0, dp(10), 0, dp(10));
        brand.setScaleType(ImageView.ScaleType.FIT_START);
        LinearLayout.LayoutParams brandSize = new LinearLayout.LayoutParams(0, dp(48), 1);
        brandSize.setMargins(dp(6), 0, dp(4), 0);
        bar.addView(brand, brandSize);
        modbusIndicator = icon(R.drawable.ic_modbus_on, "Modbus sin confirmar",
                () -> showStatus(modbusIndicator.getContentDescription()));
        panelIndicator = icon(R.drawable.ic_wifi_on, "Conexión con el PC sin confirmar",
                () -> showStatus(panelIndicator.getContentDescription()));
        bar.addView(modbusIndicator, new LinearLayout.LayoutParams(dp(42), dp(48)));
        bar.addView(panelIndicator, new LinearLayout.LayoutParams(dp(42), dp(48)));
        bar.addView(icon(R.drawable.ic_refresh, "Recargar panel", this::reloadFromToolbar),
                new LinearLayout.LayoutParams(dp(48), dp(48)));
        bar.addView(icon(R.drawable.ic_more, "Menú del panel", this::showMenu),
                new LinearLayout.LayoutParams(dp(48), dp(48)));
        layout.addView(bar, new LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, dp(48)));
        panelContent = new FrameLayout(this);
        panelMessage = new TextView(this);
        panelMessage.setGravity(Gravity.CENTER);
        panelMessage.setTextSize(16);
        panelMessage.setTextColor(0xffe8ecea);
        panelMessage.setBackgroundColor(0xff101213);
        panelMessage.setClickable(true);
        panelMessage.setAccessibilityLiveRegion(View.ACCESSIBILITY_LIVE_REGION_POLITE);
        panelMessage.setPadding(dp(24), dp(24), dp(24), dp(24));
        Button retry = new Button(this);
        retry.setText("Reintentar");
        retry.setOnClickListener(view -> refreshPanel());
        offlinePanel = new LinearLayout(this);
        offlinePanel.setOrientation(LinearLayout.VERTICAL);
        offlinePanel.setGravity(Gravity.CENTER);
        offlinePanel.setBackgroundColor(0xff101213);
        offlinePanel.addView(panelMessage, new LinearLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT));
        offlinePanel.addView(retry);
        Button history = new Button(this);
        history.setText("Historial local");
        history.setOnClickListener(v -> OfflineView.show(this, settings));
        offlinePanel.addView(history);
        offlineScroll = new ScrollView(this);
        offlineScroll.setBackgroundColor(0xff101213);
        offlineScroll.addView(offlinePanel);
        offlineScroll.setVisibility(View.GONE);
        panelContent.addView(offlineScroll, new FrameLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.MATCH_PARENT));
        layout.addView(panelContent, new LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, 0, 1));
        setContentView(layout);
        refreshIndicators();
        if (!PanelSettings.application(this).getBoolean(NOTICE_SEEN, false)) {
            layout.post(() -> showUseNotice(true));
        } else {
            openConfiguredPanel(state == null);
        }
    }

    private PanelSettings notificationProfile(Intent intent) {
        if (intent == null || knownTab(intent.getStringExtra(EXTRA_ROUTE)) == null) return null;
        String id = intent.getStringExtra(EXTRA_PROFILE);
        for (PanelSettings profile : PanelSettings.profiles(this)) {
            if ((id == null || profile.id.equals(id)) && profile.configured()
                    && profile.serverUrl().equals(intent.getStringExtra(EXTRA_SERVER))) return profile;
        }
        return null;
    }

    private boolean acceptNotificationRoute(Intent intent) {
        PanelSettings profile = notificationProfile(intent);
        if (profile == null) return false;
        settings = profile;
        settings.select(this);
        panelAddress = profile.url();
        panelTab = knownTab(intent.getStringExtra(EXTRA_ROUTE));
        intent.removeExtra(EXTRA_ROUTE);
        return true;
    }

    @Override protected void onNewIntent(Intent intent) {
        super.onNewIntent(intent);
        PanelSettings profile = notificationProfile(intent);
        if (profile == null) return;
        if (ovenDrawer != null) ovenDrawer.dismiss();
        if (settingsSheet != null) settingsSheet.dismiss();
        String route = knownTab(intent.getStringExtra(EXTRA_ROUTE));
        intent.removeExtra(EXTRA_ROUTE);
        switchOven(profile, route);
    }

    private void updateOvenLabel() {
        if (page != null && panelRendered) {
            page.evaluateJavascript("window.cjdSetOvenName?.(" + JSONObject.quote(settings.name()) + ")", null);
        }
    }

    private void chooseOven() {
        if (isFinishing() || isDestroyed() || fullscreenView != null || ovenDrawer != null) return;
        if (!settings.configured()) { editSettings(); return; }
        ovenDrawer = new OvenDrawer(this, settings, profile -> switchOven(profile, null),
                () -> editSettings(PanelSettings.newProfile(this)));
        ovenDrawer.setOnDismissListener(dialog -> { if (ovenDrawer == dialog) ovenDrawer = null; });
        ovenDrawer.show();
    }

    private void switchOven(PanelSettings profile, String route) {
        switchOven(profile, route, () -> {});
    }

    private void switchOven(PanelSettings profile, String route, Runnable afterSwitch) {
        if (profile.id.equals(settings.id)) {
            if (route != null) {
                panelTab = route;
                if (page == null) loadPanel();
                else page.loadUrl(panelUrl());
            }
            return;
        }
        if (page != null) rememberTab(page.getUrl());
        String currentTab = panelTab != null && panelTab.startsWith("history/") ? "history" : panelTab;
        String destinationTab = route == null ? currentTab : route;
        Runnable change = () -> {
            coverOvenSwitch(profile.name());
            settings = profile;
            settings.select(this);
            if (page != null) {
                panelContent.removeView(page);
                page.destroy();
                page = null;
            }
            panelAddress = profile.url();
            panelTab = destinationTab;
            androidSession = UUID.randomUUID().toString().replace("-", "");
            updateOvenLabel();
            loadPanel();
            afterSwitch.run();
        };
        if (page == null) {
            change.run();
            return;
        }
        WebView currentPage = page;
        currentPage.evaluateJavascript("typeof busy !== 'undefined' && (busy || savingProfile) ? 2 : "
                + "(typeof configurationBusy !== 'undefined' && configurationBusy) ? 2 : "
                + "(typeof hasConfigurationEdits === 'function' && hasConfigurationEdits()) || (typeof dirty !== 'undefined' && (dirty || firingDirty)) ? 1 : 0", result -> {
            if (currentPage != page || isFinishing() || isDestroyed()) return;
            if ("2".equals(result)) showStatus("Espera a que termine la operación en el horno actual.");
            else if ("1".equals(result)) new PanelUi.Builder(this)
                    .setMessage("Tienes cambios sin guardar. ¿Quieres cambiar de horno?")
                    .setNegativeButton("Cancelar", null)
                    .setPositiveButton("Cambiar", (dialog, which) -> change.run()).show();
            else change.run();
        });
    }

    private void openConfiguredPanel(boolean openSettingsIfNeeded) {
        if (settings.configured()) {
            loadPanel();
            layout.post(this::enableMonitoring);
        } else if (openSettingsIfNeeded) {
            layout.post(this::editSettings);
        }
    }

    private void showMenu() {
        LinearLayout body = PanelUi.column(this, 18);
        AlertDialog menu = PanelUi.sheet(this, "CJD Control Panel", body);
        PanelUi.row(body, menu, R.drawable.menu_settings, "Ajustes",
                settings.configured() ? settings.name() + " · Perfil, avisos y CJD" : "Configurar el primer horno", this::editSettings);
        updatesEntry = PanelUi.row(body, menu, R.drawable.menu_update, updateEntryTitle(),
                "Android y todos los paneles web", this::showUpdates);
        PanelUi.row(body, menu, R.drawable.menu_history, "Historial local",
                "Lecturas y avisos de este horno", () -> OfflineView.show(this, settings));
        PanelUi.section(body, "INFORMACIÓN");
        PanelUi.row(body, menu, R.drawable.menu_help, "Ayuda", "Guía de uso y conexión", this::showHelp);
        PanelUi.row(body, menu, R.drawable.menu_about, "Acerca de",
                "Android " + AppUpdates.installed(this).versionName, () -> showUseNotice(false));
        menu.setOnDismissListener(d -> updatesEntry = null);
        menu.show();
        refreshUpdateBadge();
    }

    private String updateEntryTitle() {
        return updateAvailable ? "Actualizaciones · Disponible" : "Actualizaciones";
    }

    private void refreshUpdateBadge() {
        if (updateProbeRunning || SystemClock.elapsedRealtime() < nextUpdateProbe) return;
        nextUpdateProbe = SystemClock.elapsedRealtime() + 300_000;
        updateProbeRunning = true;
        int installed = AppUpdates.installed(this).versionCode;
        java.util.List<PanelSettings> profiles = PanelSettings.profiles(this);
        updateProbe.execute(() -> {
            boolean available = false;
            try {
                available = AppUpdates.check().code > installed;
            } catch (Exception ignored) {
                // Panels remain independently reachable.
            }
            for (PanelSettings profile : profiles) {
                if (available || Thread.currentThread().isInterrupted()) break;
                try {
                    JSONObject summary = PanelHttp.json(profile.serverUrl()+"api/oven-summary", profile.password(), null);
                    JSONObject update = summary.optJSONObject("update");
                    available = update != null && PanelRelease.newerVersion(
                            summary.optString("version"), update.optString("version"));
                } catch (Exception ignored) {
                    // The update center shows a separate result for each panel.
                }
            }
            boolean found = available;
            runOnUiThread(() -> {
                updateProbeRunning = false;
                updateAvailable = found;
                if (updatesEntry != null) updatesEntry.setText(updateEntryTitle());
            });
        });
    }

    private void showUpdates() {
        if (updateBusy || (updates != null && updates.busy())) {
            showStatus("Hay una actualización en curso. Espera a que termine.");
            return;
        }
        updates = new UpdateCenter(this);
    }

    void panelUpdated(String root) {
        nextUpdateProbe = 0;
        if (!settings.configured() || !root.equals(settings.serverUrl())) return;
        WebView current = page;
        if (current == null) return;
        current.evaluateJavascript("(typeof busy !== 'undefined' && busy) || (typeof savingProfile !== 'undefined' && savingProfile)"
                + " || (typeof hasConfigurationEdits === 'function' && hasConfigurationEdits())"
                + " || (typeof configurationBusy !== 'undefined' && configurationBusy) || (typeof dirty !== 'undefined' && dirty) || (typeof firingDirty !== 'undefined' && firingDirty)", result -> {
            if (page != current || isDestroyed() || isFinishing() || !root.equals(settings.serverUrl())) return;
            if ("false".equals(result)) refreshPanel();
            else showStatus("Panel actualizado. Guarda los cambios antes de recargar.");
        });
    }

    private void showHelp() {
        LinearLayout body = PanelUi.column(this, 18);
        helpCard(body, "Conectar con el panel",
                "Necesitas un CJD‑9000P, un adaptador RS485–USB y el servidor CJD Control Panel en Linux. "
                + "Puedes probar primero el simulador sin conectar el horno.<br><br>"
                + "Conecta el móvil y el servidor a la misma red o a una red privada como Tailscale. "
                + "En «Ajustes → Gestión de hornos», pulsa «Añadir horno» o elige un perfil y escribe la IP del servidor. La app buscará el horno en 8080 y el simulador en 8090. "
                + "Si usas otro puerto, escríbelo junto a la IP.<br><br>"
                + "Si el icono de red se pone rojo, verás los últimos datos recibidos. "
                + "Espera a que se recupere la conexión para guardar o enviar órdenes. "
                + "Mantén el editor abierto para conservar los cambios sin guardar.");
        helpCard(body, "Historial local",
                "En el menú puedes ver las últimas 150 entradas y la gráfica de la última cocción observada de cada horno. "
                + "El móvil guarda muestras mientras la vigilancia recibe lecturas. Son datos históricos. "
                + "Un posible corte eléctrico combina pérdida de alimentación del servidor y de Modbus. "
                + "Si el móvil no llega al servidor no puede comprobar la causa.");
        helpCard(body, "Hornos y avisos",
                "Pulsa el logotipo o el nombre del horno, o desliza desde el borde izquierdo para ver Mis hornos. Allí puedes consultar las lecturas, cambiar de horno o pulsar Añadir horno. En ⋮ → Ajustes → Gestión de hornos puedes editar o quitar el horno seleccionado. "
                + "Cada perfil guarda su propia dirección, contraseña y avisos. "
                + "Permite las notificaciones en Android para recibir los avisos de una cocción activa.");
        helpCard(body, "Pestañas y actualizaciones",
                "En una comparativa, Atrás cierra primero las opciones o la gráfica ampliada y después vuelve a Mis cocciones.<br><br>"
                + "Desliza hacia un lado para cambiar de pestaña. En «Actualizaciones» puedes consultar Android y todos tus paneles. "
                + "Instala cada versión por separado o actualiza los paneles disponibles por turnos.<br><br>"
                + "<a href=\"https://github.com/CJD-9000P/ControlPanel/blob/main/docs/ANDROID.md\">"
                + "Guía de Android y solución de problemas</a>.");
        PanelUi.sheet(this, "Ayuda", body).show();
    }

    private void helpCard(LinearLayout body, String title, String html) {
        LinearLayout card = PanelUi.card(body);
        card.addView(PanelUi.text(this, title, 16, PanelUi.GREEN, true));
        TextView content = PanelUi.text(this, "", 15, PanelUi.WHITE, false);
        content.setPadding(0,dp(6),0,0);
        content.setLineSpacing(dp(2),1);
        content.setText(Html.fromHtml(html, Html.FROM_HTML_MODE_COMPACT));
        content.setLinkTextColor(PanelUi.GREEN);
        content.setMovementMethod(LinkMovementMethod.getInstance());
        card.addView(content);
    }

    private void showUseNotice(boolean firstOpen) {
        if (!firstOpen) {
            LinearLayout body = PanelUi.column(this,18);
            LinearLayout brand = PanelUi.card(body);
            ImageView logo = new ImageView(this);
            logo.setImageResource(R.drawable.cjd_wordmark);
            logo.setContentDescription("CJD Control Panel");
            brand.addView(logo, -1, dp(36));
            TextView version = PanelUi.text(this, "Android · " + AppUpdates.installed(this).versionName, 14, PanelUi.MUTED, false);
            version.setGravity(Gravity.CENTER);
            version.setPadding(0,dp(10),0,0);
            brand.addView(version);
            PanelUi.section(body,"USO Y LIMITACIONES");
            body.addView(PanelUi.text(this,USE_NOTICE,15,PanelUi.WHITE,false));
            PanelUi.sheet(this,"Acerca de",body).show();
            return;
        }
        new PanelUi.Builder(this).setTitle("Uso y limitaciones").setMessage(USE_NOTICE)
                .setCancelable(false).setPositiveButton("Continuar", (window, which) -> {
                    PanelSettings.application(this).edit().putBoolean(NOTICE_SEEN, true).apply();
                    openConfiguredPanel(true);
                }).show();
    }

    void downloadUpdate(AppUpdates.Release release) {
        if (updateBusy) return;
        updateBusy = true;
        showStatus("Descargando actualización…");
        new Thread(() -> {
            try {
                AppUpdates.download(this, release);
                runOnUiThread(() -> {
                    updateBusy = false;
                    if (!isFinishing() && !isDestroyed()) installUpdate();
                });
            } catch (Exception error) {
                runOnUiThread(() -> {
                    updateBusy = false;
                    if (!isDestroyed()) showStatus("No se pudo descargar o verificar la actualización.");
                });
            }
        }, "cjd-update-download").start();
    }

    private void installUpdate() {
        if (!getPackageManager().canRequestPackageInstalls()) {
            new PanelUi.Builder(this).setTitle("Permiso de instalación")
                    .setMessage("Para continuar, permite que CJD Control Panel solicite la instalación de la actualización.")
                    .setNegativeButton("Cancelar", null)
                    .setPositiveButton("Abrir ajustes", (dialog, button) -> {
                        Intent settings = new Intent(android.provider.Settings.ACTION_MANAGE_UNKNOWN_APP_SOURCES,
                                Uri.parse("package:" + getPackageName()));
                        try {
                            startActivityForResult(settings, UPDATE_PERMISSION_REQUEST);
                        } catch (android.content.ActivityNotFoundException error) {
                            showStatus("Android no permite cambiar este permiso desde la app.");
                        }
                    }).show();
            return;
        }
        Uri content = Uri.parse("content://" + getPackageName() + ".updates" + UpdateFileProvider.PATH);
        Intent install = new Intent(Intent.ACTION_VIEW).setDataAndType(content, UpdateFileProvider.MIME)
                .addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION);
        try {
            startActivity(install);
        } catch (android.content.ActivityNotFoundException error) {
            showStatus("Android no tiene disponible el instalador de aplicaciones.");
        }
    }

    @Override public void onResume() {
        super.onResume();
        resumed = true;
        layout.post(indicators);
        schedulePanelCheck(0);
    }

    @Override public void onPause() {
        panelGrace.reset();
        resumed = false;
        panelHandler.removeCallbacks(retryPanel);
        layout.removeCallbacks(indicators);
        super.onPause();
    }

    private void showStatus(CharSequence message) {
        Toast.makeText(this, message, Toast.LENGTH_SHORT).show();
    }

    private void refreshIndicators() {
        if (ovenDrawer != null) ovenDrawer.refresh();
        MonitorService.Connections current = MonitorService.connections(settings);
        boolean lost = current.panel == MonitorService.Link.LOST;
        if (page != null && panelGrace.showRetryScreen(panelRendered, lost, SystemClock.elapsedRealtime())) {
            showPanelUnavailable();
        }
        if (current == lastConnections) return;
        if (page != null && panelRendered && lost
                && (lastConnections == null || lastConnections.panel != MonitorService.Link.LOST)) {
            // Lock the controls even if a WebView request is still waiting for its timeout.
            page.evaluateJavascript("if (typeof retainPanelView === 'function') retainPanelView();", null);
        }
        lastConnections = current;
        drawLink(panelIndicator, current.panel, R.drawable.ic_wifi_on, R.drawable.ic_wifi_off,
                lost && panelRendered ? "Sin conexión con el panel. Se muestran los últimos datos recibidos." : current.detail);
        if (current.simulated) {
            String description = current.modbus == MonitorService.Link.CONFIRMED
                    ? "Simulador activo · Sin horno físico" : "Simulador sin lectura";
            modbusIndicator.setImageResource(R.drawable.ic_cjd_notification);
            modbusIndicator.setColorFilter(current.modbus == MonitorService.Link.CONFIRMED ? 0xff81b5ff : 0xffa0aaa5);
            modbusIndicator.setContentDescription(description);
            modbusIndicator.setTooltipText(description);
            return;
        }
        String modbus = "Modbus " + (current.modbus == MonitorService.Link.CONFIRMED ? "conectado"
                : current.modbus == MonitorService.Link.LOST ? "desconectado" : "sin confirmar");
        drawLink(modbusIndicator, current.modbus, R.drawable.ic_modbus_on, R.drawable.ic_modbus_off, modbus);
    }

    private void drawLink(ImageButton view, MonitorService.Link state, int on, int off, String description) {
        view.setImageResource(state == MonitorService.Link.LOST ? off : on);
        view.setColorFilter(state == MonitorService.Link.CONFIRMED ? 0xff29bc6c
                : state == MonitorService.Link.LOST ? 0xfff17470 : 0xffa0aaa5);
        view.setContentDescription(description);
        view.setTooltipText(description);
    }

    private int dp(int value) {
        return Math.round(value * getResources().getDisplayMetrics().density);
    }

    private RippleDrawable ripple(int background) {
        GradientDrawable shape = new GradientDrawable();
        shape.setColor(background);
        shape.setCornerRadius(dp(9));
        return new RippleDrawable(ColorStateList.valueOf(0x4029bc6c), shape, null);
    }

    private ImageButton icon(int drawable, String label, Runnable action) {
        ImageButton button = new ImageButton(this);
        button.setImageResource(drawable);
        button.setContentDescription(label);
        button.setTooltipText(label);
        button.setBackground(ripple(Color.TRANSPARENT));
        button.setOnClickListener(view -> action.run());
        return button;
    }

    private void enableMonitoring() {
        if (MonitorService.running) return;
        if (Build.VERSION.SDK_INT >= 33 && !PanelSettings.application(this).getBoolean("notifications_requested", false) &&
                checkSelfPermission(Manifest.permission.POST_NOTIFICATIONS) != PackageManager.PERMISSION_GRANTED) {
            PanelSettings.application(this).edit().putBoolean("notifications_requested", true).apply();
            requestPermissions(new String[]{Manifest.permission.POST_NOTIFICATIONS}, NOTIFICATIONS_REQUEST);
            return;
        }
        startMonitoring();
    }

    private void startMonitoring() {
        startForegroundService(new Intent(this, MonitorService.class));
    }

    @Override public void onRequestPermissionsResult(int request, String[] permissions, int[] results) {
        super.onRequestPermissionsResult(request, permissions, results);
        if (request == NOTIFICATIONS_REQUEST && settings.configured() && !MonitorService.running) {
            startMonitoring();
        }
    }

    private void reloadFromToolbar() {
        if (panelRendered && MonitorService.connections(settings).panel == MonitorService.Link.LOST) {
            showStatus("Sin conexión. El panel se actualizará al reconectar.");
            return;
        }
        refreshPanel();
    }

    private void refreshPanel() {
        if (page == null) {
            loadPanel();
            return;
        }
        String url = page.getUrl();
        Uri current = url == null ? null : Uri.parse(url);
        boolean atPanel = current != null && isPanelPage(current);
        String currentTab = atPanel ? knownTab(current.getFragment()) : null;
        boolean restoreTab = panelUnavailable && panelTab != null && !panelTab.equals(currentTab);
        if (atPanel && !restoreTab) panelTab = currentTab;
        beginPanelLoad();
        if (!atPanel) {
            // Some WebView errors replace the current URL with a local error page.
            page.loadUrl(panelUrl());
        } else if (restoreTab) {
            page.loadUrl(current.buildUpon().fragment(panelTab).build().toString());
        } else {
            page.reload();
        }
    }

    private String panelUrl() {
        return panelTab == null ? panelAddress : panelAddress + "#" + panelTab;
    }

    static String knownTab(String fragment) {
        if (fragment == null) return null;
        if (fragment.matches("history/[0-9a-f]{32}")) return fragment;
        switch (fragment) {
            case "curves": case "control": case "history":
            case "ayuda-curvas": case "ayuda-control": case "ayuda-cocciones":
                return fragment;
            default:
                return null;
        }
    }

    private boolean isPanelPage(Uri current) {
        return panelAddress != null && isPanelPage(Uri.parse(panelAddress), current);
    }

    private static boolean isPanelPage(Uri configured, Uri current) {
        String path = configured.getPath();
        return sameOrigin(configured, current) && (path.equals(current.getPath())
                || ("/movil".equals(path) && "/movil/".equals(current.getPath())));
    }

    private void rememberTab(String url) {
        if (url == null) return;
        Uri loaded = Uri.parse(url);
        String fragment = knownTab(loaded.getFragment());
        if (fragment != null && isPanelPage(loaded)) panelTab = fragment;
    }

    // Keep only a non-interactive preview. The previous WebView is destroyed immediately.
    private void coverOvenSwitch(String target) {
        int w = panelContent.getWidth(), h = panelContent.getHeight();
        if (w <= 0 || h <= 0) return;
        panelHandler.removeCallbacks(finishSwitch);
        if (switchCover == null) {
            float scale = Math.min(1f, 1200f / Math.max(w, h));
            Bitmap preview = Bitmap.createBitmap(Math.max(1, Math.round(w * scale)),
                    Math.max(1, Math.round(h * scale)), Bitmap.Config.RGB_565);
            android.graphics.Canvas canvas = new android.graphics.Canvas(preview);
            canvas.scale(scale, scale);
            panelContent.draw(canvas);
            canvas.drawColor(0x99101213);
            switchCover = new TextView(this);
            switchCover.setBackground(new android.graphics.drawable.BitmapDrawable(getResources(), preview));
            switchCover.setGravity(Gravity.CENTER);
            switchCover.setTextColor(0xffe8ecea);
            switchCover.setTextSize(18);
            switchCover.setShadowLayer(6, 0, 1, 0xff000000);
            switchCover.setClickable(true);
            switchCover.setAccessibilityLiveRegion(View.ACCESSIBILITY_LIVE_REGION_POLITE);
            panelContent.addView(switchCover, new FrameLayout.LayoutParams(
                    ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.MATCH_PARENT));
        }
        switchCover.setText("Cambiando a " + target + "…");
        panelHandler.postDelayed(finishSwitch, 2000);
    }

    private void finishOvenSwitch() {
        panelHandler.removeCallbacks(finishSwitch);
        if (switchCover == null) return;
        panelContent.removeView(switchCover);
        switchCover = null;
        if (page == null || isDestroyed() || isFinishing()) return;
        if (panelUnavailable) displayOfflineMessage();
        else if (!panelRendered) showPanelMessage("Conectando con " + settings.name() + "…");
    }

    private void beginPanelLoad() {
        final int request = ++panelLoad;
        panelHandler.postDelayed(() -> {
            if (request == panelLoad && !panelRendered && !panelUnavailable && page != null
                    && !isDestroyed() && !isFinishing()) showPanelUnavailable();
        }, 15000);
        panelRendered = false;
        panelGrace.reset();
        panelUnavailable = false;
        panelHandler.removeCallbacks(retryPanel);
    }

    private void showPanelUnavailable() {
        if (panelUnavailable) return;
        panelUnavailable = true;
        if (switchCover == null) displayOfflineMessage();
        schedulePanelCheck(PANEL_RETRY_DELAY_MS);
    }

    private void displayOfflineMessage() {
        showPanelMessage("No se puede conectar con el panel. Comprueba tu conexión, la VPN si la usas "
                + "y que el equipo del panel esté encendido y accesible."
                + "\n\nLa app volverá a intentarlo automáticamente.");
    }

    private void showPanelMessage(String message) {
        page.setVisibility(View.INVISIBLE);
        if (localSummary != null) offlinePanel.removeView(localSummary);
        localSummary = new OfflineView(this, settings, false);
        offlinePanel.addView(localSummary);
        panelMessage.setText(message);
        offlineScroll.scrollTo(0,0);
        offlineScroll.setVisibility(View.VISIBLE);
    }

    private void showPanelContent() {
        updateOvenLabel();
        panelGrace.reset();
        panelUnavailable = false;
        panelHandler.removeCallbacks(retryPanel);
        page.setVisibility(View.VISIBLE);
        offlineScroll.setVisibility(View.GONE);
        finishOvenSwitch();
    }

    private void panelLoadFailed() {
        panelRendered = false;
        showPanelUnavailable();
    }

    private void schedulePanelCheck(long delay) {
        panelHandler.removeCallbacks(retryPanel);
        if (resumed && panelUnavailable && !panelProbeRunning) {
            panelHandler.postDelayed(retryPanel, delay);
        }
    }

    private void checkPanelConnection() {
        if (!resumed || !panelUnavailable || panelProbeRunning) return;
        final int load = panelLoad;
        final String root = PanelSettings.serverUrl(panelAddress);
        panelProbeRunning = true;
        panelProbe.execute(() -> {
            boolean ready = PanelHttp.panelReady(root);
            panelHandler.post(() -> {
                panelProbeRunning = false;
                if (isFinishing() || isDestroyed()) return;
                if (resumed && panelUnavailable && load == panelLoad && ready) {
                    if (panelRendered) showPanelContent();
                    else refreshPanel();
                } else {
                    schedulePanelCheck(PANEL_RETRY_DELAY_MS);
                }
            });
        });
    }

    private void showFullscreen(View view, WebChromeClient.CustomViewCallback callback) {
        if (fullscreenView != null) {
            callback.onCustomViewHidden();
            return;
        }
        fullscreenView = view;
        fullscreenCallback = callback;
        layout.setVisibility(View.INVISIBLE);
        getWindow().addContentView(view, new FrameLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.MATCH_PARENT));
        if (Build.VERSION.SDK_INT >= 30 && getWindow().getInsetsController() != null) {
            WindowInsetsController insets = getWindow().getInsetsController();
            insets.setSystemBarsBehavior(WindowInsetsController.BEHAVIOR_SHOW_TRANSIENT_BARS_BY_SWIPE);
            insets.hide(WindowInsets.Type.systemBars());
        } else {
            View decor = getWindow().getDecorView();
            previousSystemUi = decor.getSystemUiVisibility();
            decor.setSystemUiVisibility(previousSystemUi | View.SYSTEM_UI_FLAG_FULLSCREEN
                    | View.SYSTEM_UI_FLAG_HIDE_NAVIGATION | View.SYSTEM_UI_FLAG_IMMERSIVE_STICKY);
        }
    }

    private void hideFullscreen(boolean notifyPage) {
        View view = fullscreenView;
        if (view == null) return;
        fullscreenView = null;
        WebChromeClient.CustomViewCallback callback = fullscreenCallback;
        fullscreenCallback = null;
        if (view.getParent() instanceof ViewGroup) ((ViewGroup) view.getParent()).removeView(view);
        layout.setVisibility(View.VISIBLE);
        if (Build.VERSION.SDK_INT >= 30 && getWindow().getInsetsController() != null) {
            WindowInsetsController insets = getWindow().getInsetsController();
            insets.show(WindowInsets.Type.systemBars());
            insets.setSystemBarsBehavior(WindowInsetsController.BEHAVIOR_DEFAULT);
        } else {
            getWindow().getDecorView().setSystemUiVisibility(previousSystemUi);
        }
        if (notifyPage) callback.onCustomViewHidden();
    }

    @Override public void onBackPressed() {
        WebView current = page;
        if (current == null || !panelRendered) {
            finishBackAction();
            return;
        }
        // Give the open comparison or chart the first opportunity to handle Back.
        current.evaluateJavascript("typeof handlePanelBack === 'function' && handlePanelBack()", handled -> {
            if (page == current && !isFinishing() && !"true".equals(handled)) finishBackAction();
        });
    }

    private void finishBackAction() {
        if (fullscreenView != null) hideFullscreen(true);
        else super.onBackPressed();
    }

    private void loadPanel() {
        hideFullscreen(true);
        if (!settings.configured()) {
            editSettings();
            return;
        }
        if (pendingCsv != null) {
            pendingCsv.onReceiveValue(null);
            pendingCsv = null;
        }
        if (page != null) {
            rememberTab(page.getUrl());
            panelContent.removeView(page);
            page.destroy();
        }
        final String address = settings.url();
        final String root = PanelSettings.serverUrl(address);
        final Uri panelUri = Uri.parse(address);
        if (panelAddress != null && !root.equals(PanelSettings.serverUrl(panelAddress))) panelTab = null;
        panelAddress = address;
        beginPanelLoad();
        String savedPassword;
        try {
            savedPassword = settings.password();
        } catch (Exception error) {
            savedPassword = "";
            Toast.makeText(this, "Vuelve a guardar la contraseña en Ajustes.", Toast.LENGTH_LONG).show();
        }
        final String password = savedPassword;
        final String alias = settings.alias();
        final String session = androidSession;
        page = new WebView(this);
        page.setBackgroundColor(0xff101213);
        page.getSettings().setJavaScriptEnabled(true);
        page.getSettings().setDomStorageEnabled(true);
        page.getSettings().setAllowFileAccess(false);
        page.getSettings().setAllowContentAccess(false);
        page.setWebChromeClient(new WebChromeClient() {
            @Override public void onShowCustomView(View view, CustomViewCallback callback) {
                showFullscreen(view, callback);
            }

            @Override public void onHideCustomView() {
                hideFullscreen(false);
            }
            @Override public boolean onShowFileChooser(WebView view, ValueCallback<Uri[]> callback,
                                                        FileChooserParams params) {
                if (pendingCsv != null) {
                    callback.onReceiveValue(null);
                    return true;
                }
                pendingCsv = callback;
                String type = "*/*";
                for (String accepted : params.getAcceptTypes()) {
                    if ("image/*".equals(accepted)) type = accepted;
                }
                Intent picker = new Intent(Intent.ACTION_OPEN_DOCUMENT)
                        .addCategory(Intent.CATEGORY_OPENABLE).setType(type);
                try {
                    startActivityForResult(picker, CSV_PICK_REQUEST);
                } catch (android.content.ActivityNotFoundException error) {
                    pendingCsv = null;
                    callback.onReceiveValue(null);
                    showStatus("Android no tiene disponible el selector de archivos.");
                }
                return true;
            }
        });
        page.setWebViewClient(new WebViewClient() {
            @Override public void doUpdateVisitedHistory(WebView view, String url, boolean isReload) {
                if (view == page) rememberTab(url);
            }

            @Override public void onPageStarted(WebView view, String url, Bitmap icon) {
                if (view != page) return;
                panelRendered = false;
                panelGrace.reset();
                rememberTab(url);
            }

            @Override public void onPageFinished(WebView view, String url) {
                if (view != page || panelUnavailable || !isPanelPage(Uri.parse(url))) return;
                final int request = panelLoad;
                view.evaluateJavascript("typeof renderState==='function' && !!document.getElementById('page-control')", ready -> {
                    if (view != page || request != panelLoad || panelUnavailable) return;
                    if (!"true".equals(ready)) {
                        panelLoadFailed();
                        return;
                    }
                    if (switchCover == null) {
                        panelRendered = true;
                        showPanelContent();
                        return;
                    }
                    view.postVisualStateCallback(request, new WebView.VisualStateCallback() {
                        @Override public void onComplete(long id) {
                            if (view != page || id != panelLoad || panelUnavailable || isDestroyed()) return;
                            panelRendered = true;
                            showPanelContent();
                        }
                    });
                });
            }

            @Override public boolean shouldOverrideUrlLoading(WebView view, WebResourceRequest request) {
                Uri url = request.getUrl();
                if (!sameOrigin(Uri.parse(root), url)) return true;
                if (request.isForMainFrame() && "GET".equals(request.getMethod())) {
                    if ("/__cjd_android_ovens".equals(url.getPath())) {
                        if (view == page) chooseOven();
                        return true;
                    }
                    String filename = exportFilename(url.getPath());
                    if (filename != null) {
                        String dated = url.getFragment();
                        if (filename.startsWith("coccion-") && dated != null
                                && dated.matches("coccion-[0-9]{4}-[0-9]{2}-[0-9]{2}_[0-9]{2}-[0-9]{2}-[0-9]{2}-[a-f0-9]{10}[.]csv")) {
                            filename = dated;
                        }
                        prepareExport(url, filename);
                        return true;
                    }
                }
                return false;
            }

            @Override public WebResourceResponse shouldInterceptRequest(WebView view, WebResourceRequest request) {
                Uri url = request.getUrl();
                if (!"GET".equals(request.getMethod())) return null;
                if (request.isForMainFrame() && isPanelPage(panelUri, url)) {
                    // The WebView's network request may omit the page fragment.
                    String requestedTab = knownTab(url.getFragment());
                    String tab = requestedTab == null ? panelTab : requestedTab;
                    return PanelDocument.load(request, tab != null && tab.startsWith("history/") ? "history" : tab);
                }
                if (sameOrigin(panelUri, url) && "/app.js".equals(url.getPath())) {
                    return loadPanelScript(root, password, alias, session);
                }
                return null;
            }

            @Override public void onReceivedError(WebView view, WebResourceRequest request, WebResourceError error) {
                if (view != page || !isPanelResource(request)) return;
                panelLoadFailed();
            }

            @Override public void onReceivedHttpError(WebView view, WebResourceRequest request,
                                                      WebResourceResponse error) {
                if (view == page && isPanelResource(request) && error.getStatusCode() >= 400) {
                    panelLoadFailed();
                }
            }

            private boolean isPanelResource(WebResourceRequest request) {
                Uri url = request.getUrl();
                if (request.isForMainFrame()) return isPanelPage(url);
                return sameOrigin(Uri.parse(root), url)
                        && ("/app.js".equals(url.getPath()) || "/style.css".equals(url.getPath()));
            }
        });
        panelContent.addView(page, 0, new FrameLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.MATCH_PARENT));
        if (switchCover == null) showPanelMessage("Conectando con " + settings.name() + "…");
        else offlineScroll.setVisibility(View.GONE);
        page.loadUrl(panelUrl());
    }

    private static boolean sameOrigin(Uri first, Uri second) {
        return first.getScheme() != null && first.getScheme().equalsIgnoreCase(second.getScheme())
                && first.getHost() != null && first.getHost().equalsIgnoreCase(second.getHost())
                && port(first) == port(second);
    }

    private static int port(Uri uri) {
        if (uri.getPort() != -1) return uri.getPort();
        return "https".equalsIgnoreCase(uri.getScheme()) ? 443 : 80;
    }

    private WebResourceResponse loadPanelScript(String root, String password, String alias, String session) {
        HttpURLConnection connection = null;
        try {
            connection = PanelHttp.open(root + "app.js");
            if (connection.getResponseCode() != 200) throw new IllegalStateException("No se pudo cargar app.js");
            String encoded = Base64.encodeToString(password.getBytes(StandardCharsets.UTF_8), Base64.NO_WRAP);
            String encodedAlias = Base64.encodeToString(alias.getBytes(StandardCharsets.UTF_8), Base64.NO_WRAP);
            // Seed the login session before app.js reads it, keeping it on manual refresh.
            String script = "'use strict';\nwindow.cjdAndroidSettings=true;window.cjdAndroidSession='" + session + "';\n"
                    + "window.cjdAndroidAlias=new TextDecoder().decode(Uint8Array.from(atob('"
                    + encodedAlias + "'),c=>c.charCodeAt(0)));\n"
                    + "if(sessionStorage.getItem('cjd-token')===null) "
                    + "sessionStorage.setItem('cjd-token',new TextDecoder().decode(Uint8Array.from(atob('"
                    + encoded + "'),c=>c.charCodeAt(0))));\n"
                    + new String(PanelHttp.read(connection, 2_000_000), StandardCharsets.UTF_8)
                    + "\ndocument.getElementById('configuration-link')?.style.setProperty('display','none','important');\n"
                    + "if (typeof download === 'function') download = (path,name) => { location.assign('/api/' + path + (path.startsWith('firings/') && name ? '#' + encodeURIComponent(name) : '')); };\n"
                    + "if (typeof navigate === 'function' && typeof pages !== 'undefined') {\n"
                    + "    const initialTab = location.hash.slice(1);\n"
                    + "    if (pages.includes(initialTab)) safe(navigate)(initialTab);\n"
                    + "    else if (initialTab.startsWith('history/') && typeof openPanelRoute !== 'function') "
                    + "safe(navigate)('history');\n}\n";
            try (BufferedReader swipe = new BufferedReader(new InputStreamReader(
                    getResources().openRawResource(R.raw.tab_swipe), StandardCharsets.UTF_8))) {
                script += "\n;" + swipe.lines().collect(Collectors.joining("\n"));
            }
            return new WebResourceResponse("application/javascript", "UTF-8", 200, "OK",
                    Collections.singletonMap("Cache-Control", "no-store"),
                    new ByteArrayInputStream(script.getBytes(StandardCharsets.UTF_8)));
        } catch (Exception error) {
            return new WebResourceResponse("text/plain", "UTF-8", 503, "Unavailable", Collections.emptyMap(),
                    new ByteArrayInputStream(new byte[0]));
        } finally {
            if (connection != null) connection.disconnect();
        }
    }

    static String exportFilename(String path) {
        if ("/api/backup".equals(path)) return "cjd-backup.sqlite3";
        if ("/api/backup/latest".equals(path)) return "cjd-auto.sqlite3";
        if ("/api/profiles/csv".equals(path)) return "biblioteca-curvas.csv";
        if (path == null) return null;
        java.util.regex.Matcher csv = CSV_EXPORT.matcher(path);
        if (!csv.matches()) return null;
        return "firings".equals(csv.group(1)) ? "coccion-" + csv.group(2) + ".csv" : "curva.csv";
    }

    private void prepareExport(Uri url, String filename) {
        if (pendingExport != null || lookingUpExportName) return;
        if (!"curva.csv".equals(filename)) {
            chooseExportDestination(url, filename);
            return;
        }
        lookingUpExportName = true;
        PanelSettings profile = settings;
        new Thread(() -> {
            HttpURLConnection connection = null;
            String suggestedName = filename;
            try {
                connection = PanelHttp.open(url.toString());
                PanelHttp.authenticate(connection, profile.password());
                if (connection.getResponseCode() == 200) {
                    String disposition = connection.getHeaderField("Content-Disposition");
                    if (disposition != null) {
                        java.util.regex.Matcher match = UTF8_EXPORT_NAME.matcher(disposition);
                        if (match.find()) {
                            String name = Uri.decode(match.group(1).trim());
                            if (name.endsWith(".csv") && name.codePoints().noneMatch(
                                    ch -> ch == '/' || ch == '\\' || Character.isISOControl(ch))) {
                                suggestedName = name;
                            }
                        }
                    }
                }
            } catch (Exception ignored) {
                // Use the default name if the panel cannot provide download metadata.
            } finally {
                if (connection != null) connection.disconnect();
            }
            String proposedName = suggestedName;
            runOnUiThread(() -> {
                lookingUpExportName = false;
                if (profile == settings && !isFinishing() && !isDestroyed()) {
                    chooseExportDestination(url, proposedName);
                }
            });
        }, "cjd-export-name").start();
    }

    private void chooseExportDestination(Uri url, String filename) {
        pendingExport = url.toString();
        Intent picker = new Intent(Intent.ACTION_CREATE_DOCUMENT).addCategory(Intent.CATEGORY_OPENABLE)
                .setType(filename.endsWith(".csv") ? "text/csv" : "application/octet-stream")
                .putExtra(Intent.EXTRA_TITLE, filename);
        try {
            startActivityForResult(picker, EXPORT_REQUEST);
        } catch (android.content.ActivityNotFoundException error) {
            pendingExport = null;
            showStatus("Android no tiene disponible el selector de archivos.");
        }
    }

    @Override public void onConfigurationChanged(Configuration configuration) {
        super.onConfigurationChanged(configuration);
        // Keep the loaded page and its comparison while the WebView resizes.
        if (page != null) page.invalidate();
    }

    @Override protected void onSaveInstanceState(Bundle state) {
        super.onSaveInstanceState(state);
        state.putString("pendingExport", pendingExport);
        if (page != null) rememberTab(page.getUrl());
        state.putString("panelAddress", panelAddress);
        state.putString("panelTab", panelTab);
    }

    @Override protected void onActivityResult(int request, int result, Intent data) {
        super.onActivityResult(request, result, data);
        if (request == UPDATE_PERMISSION_REQUEST) {
            if (getPackageManager().canRequestPackageInstalls() && AppUpdates.apk(this).isFile()) installUpdate();
            return;
        }
        if (request == CSV_PICK_REQUEST) {
            ValueCallback<Uri[]> callback = pendingCsv;
            pendingCsv = null;
            if (callback != null) callback.onReceiveValue(WebChromeClient.FileChooserParams.parseResult(result, data));
            return;
        }
        if (request != EXPORT_REQUEST) return;
        String address = pendingExport;
        pendingExport = null;
        if (result != RESULT_OK || data == null || data.getData() == null || address == null) return;
        Uri origin = Uri.parse(address);
        if (!sameOrigin(Uri.parse(settings.serverUrl()), origin) || exportFilename(origin.getPath()) == null) {
            showStatus("La dirección del panel ha cambiado. Vuelve a iniciar la exportación.");
            return;
        }
        Uri destination = data.getData();
        PanelSettings sourceProfile = settings;
        new Thread(() -> saveExport(sourceProfile, address, destination), "cjd-export").start();
    }

    private void saveExport(PanelSettings sourceProfile, String address, Uri destination) {
        HttpURLConnection connection = null;
        try {
            connection = PanelHttp.open(address);
            if (!sameOrigin(Uri.parse(sourceProfile.serverUrl()), Uri.parse(address)))
                throw new IOException("La dirección del perfil ha cambiado.");
            PanelHttp.authenticate(connection, sourceProfile.password());
            connection.setReadTimeout(20_000);
            int code = connection.getResponseCode();
            if (code != 200) throw new IOException(code == 401 ? "Revisa la contraseña del panel." : "Error HTTP " + code);
            try (InputStream source = connection.getInputStream();
                 OutputStream file = getContentResolver().openOutputStream(destination, "wt")) {
                if (file == null) throw new IOException("Android no pudo abrir el archivo.");
                byte[] buffer = new byte[8192];
                int bytes;
                while ((bytes = source.read(buffer)) != -1) file.write(buffer, 0, bytes);
            }
            runOnUiThread(() -> showStatus("Archivo guardado."));
        } catch (Exception error) {
            String detail = error.getMessage();
            runOnUiThread(() -> showStatus("No se pudo guardar la exportación."
                    + (detail == null ? "" : " " + detail)));
        } finally {
            if (connection != null) connection.disconnect();
        }
    }

    private void openController(PanelSettings profile, AlertDialog dialog) {
        openWebSettings(profile, dialog, "(() => { if(typeof navigate!=='function'||typeof pages==='undefined'"
                + "||!pages.includes('configuration'))return false;"
                + "if(page!=='configuration')safe(navigate)('configuration');return true; })()",
                "Actualiza el panel web para abrir la configuración del CJD.");
    }

    private void openPanelBackups(PanelSettings profile, AlertDialog dialog) {
        openWebSettings(profile, dialog, "(() => { const backup=document.getElementById('backup');"
                + "if(!backup||!document.getElementById('backup-dialog'))return false;backup.click();return true; })()",
                "Actualiza el panel web para gestionar sus copias de seguridad.");
    }

    private void openWebSettings(PanelSettings profile, AlertDialog dialog, String script, String unavailable) {
        WebView current = page;
        if (!profile.id.equals(settings.id) || current == null || !panelRendered || panelUnavailable
                || current.getUrl() == null || !isPanelPage(Uri.parse(current.getUrl()))
                || !profile.url().equals(panelAddress)) {
            showStatus("Espera a que se conecte el panel de " + profile.name() + ".");
            return;
        }
        current.evaluateJavascript(script, result -> {
            if (page != current || settingsSheet != dialog) return;
            if ("true".equals(result)) dialog.dismiss();
            else showStatus(unavailable);
        });
    }

    private AlertDialog settingsDialog(String title, LinearLayout body) {
        if (settingsSheet != null) settingsSheet.dismiss();
        AlertDialog dialog = PanelUi.sheet(this, title, body);
        settingsSheet = dialog;
        dialog.setOnDismissListener(d -> { if (settingsSheet == dialog) settingsSheet = null; });
        return dialog;
    }

    private void editSettings() {
        PanelSettings active = settings;
        if (!active.configured()) {
            editSettings(active);
            return;
        }

        LinearLayout body = PanelUi.column(this, 16);
        AlertDialog dialog = settingsDialog("Ajustes", body);
        TextView ovenTitle = PanelUi.section(body, active.name());
        LinearLayout ovens = PanelUi.disclosure(body, R.drawable.menu_settings, "Gestión de hornos");
        LinearLayout controller = PanelUi.column(this, 0);
        body.addView(controller);
        LinearLayout backups = PanelUi.disclosure(body, R.drawable.menu_backup, "Copias de seguridad");
        LinearLayout connections = PanelUi.disclosure(body, R.drawable.menu_settings, "Conexiones");
        java.util.function.BooleanSupplier pendingAlerts = addAlertSettings(body, active);

        class OvenList {
            java.util.function.BooleanSupplier pendingForm = () -> false;

            void render(PanelSettings editing) {
                ovenTitle.setText(settings.name());
                ovens.removeAllViews();
                java.util.List<PanelSettings> profiles = PanelSettings.profiles(PanelActivity.this);
                for (PanelSettings profile : profiles) {
                    String detail = profile.address() + (profile.id.equals(settings.id) ? " · Activo" : "");
                    PanelUi.row(ovens, R.drawable.menu_profile, profile.name(), detail, () -> {
                        if (!pendingForm.getAsBoolean()) render(profile);
                    });
                }
                if (editing == null && profiles.size() >= PanelSettings.MAX_PROFILES) {
                    pendingForm = () -> false;
                    return;
                }
                if (editing == null) {
                    PanelUi.action(ovens, "Importar hornos del panel", false).setOnClickListener(v -> {
                        if (!hasPendingChanges()) importOvens(active, dialog, this::hasPendingChanges, () -> render(null));
                    });
                }
                PanelSettings target = editing == null ? PanelSettings.newProfile(PanelActivity.this) : editing;
                LinearLayout form = PanelUi.disclosure(ovens, R.drawable.menu_profile,
                        editing == null ? "Añadir horno" : "Editar " + editing.name(), editing != null);
                pendingForm = addConnectionForm(form, target, dialog, false, pendingAlerts, () -> render(null));
                PanelUi.action(form, "Cancelar", false).setOnClickListener(v -> render(null));
                if (editing != null && profiles.size() > 1)
                    addRemoveOven(form, editing, profiles, dialog, () -> render(null));
            }

            boolean hasPendingChanges() {
                if (pendingForm.getAsBoolean()) {
                    showStatus("Guarda el perfil antes de continuar.");
                    return true;
                }
                return pendingAlerts.getAsBoolean();
            }
        }

        OvenList list = new OvenList();
        list.render(null);
        PanelUi.row(controller, R.drawable.menu_controller, "Programador CJD-9000P",
                "Parámetros, perfiles y copias", () -> {
                    if (!list.hasPendingChanges()) openController(active, dialog);
                });
        PanelUi.action(backups, "Abrir copias del panel", false).setOnClickListener(v -> {
            if (!list.hasPendingChanges()) openPanelBackups(active, dialog);
        });
        dialog.show();
        loadConnections(active, dialog, connections, list::hasPendingChanges);
    }

    private java.util.List<OvenCatalog> localOvens() {
        java.util.List<OvenCatalog> entries = new java.util.ArrayList<>();
        for (PanelSettings profile : PanelSettings.profiles(this))
            entries.add(new OvenCatalog(profile.name(), profile.address()));
        return entries;
    }

    private void importOvens(PanelSettings active, AlertDialog settingsDialog,
                             java.util.function.BooleanSupplier pendingChanges, Runnable refresh) {
        showStatus("Consultando el catálogo del panel…");
        String root = active.serverUrl();
        panelProbe.execute(() -> {
            try {
                JSONObject oven = PanelHttp.json(root+"api/state?view=web", active.password(), null).optJSONObject("oven");
                runOnUiThread(() -> {
                    if (!settingsDialog.isShowing() || !root.equals(settings.serverUrl())) return;
                    java.util.List<OvenCatalog> candidates = OvenCatalog.candidates(oven, localOvens());
                    if (candidates.isEmpty()) {
                        showStatus("El panel no tiene otros hornos que se puedan importar.");
                        return;
                    }
                    boolean[] selected = new boolean[candidates.size()];
                    String[] labels = candidates.stream().map(ovenEntry -> ovenEntry.name + " · " + ovenEntry.address)
                            .toArray(String[]::new);
                    new PanelUi.Builder(this).setTitle("Importar hornos del panel")
                            .setMultiChoiceItems(labels, selected, (dialog, index, checked) -> selected[index] = checked)
                            .setNegativeButton("Cancelar", null)
                            .setPositiveButton("Importar", (dialog, which) -> {
                                if (settingsDialog.isShowing() && root.equals(settings.serverUrl())
                                        && !pendingChanges.getAsBoolean())
                                    saveImportedOvens(candidates, selected, refresh);
                            }).show();
                });
            } catch (Exception error) {
                runOnUiThread(() -> {
                    if (settingsDialog.isShowing()) showStatus("No se pudo consultar el catálogo. Revisa la conexión y la contraseña.");
                });
            }
        });
    }

    private void saveImportedOvens(java.util.List<OvenCatalog> candidates, boolean[] selected, Runnable refresh) {
        java.util.List<OvenCatalog> existing = localOvens();
        long count = 0;
        for (boolean include : selected) if (include) count++;
        if (count == 0) return;
        if (count > PanelSettings.MAX_PROFILES - existing.size()) {
            showStatus("Selecciona menos hornos. Hay un máximo de " + PanelSettings.MAX_PROFILES + " perfiles.");
            return;
        }
        int added = 0;
        try {
            for (int i = 0; i < candidates.size(); i++) {
                if (!selected[i]) continue;
                OvenCatalog candidate = candidates.get(i);
                if (existing.stream().anyMatch(oven -> oven.address.equals(candidate.address)
                        || oven.name.equalsIgnoreCase(candidate.name))) continue;
                PanelSettings profile = PanelSettings.newProfile(this);
                profile.saveConnection(candidate.name, "", candidate.address, "");
                profile.enroll(this);
                existing.add(candidate);
                added++;
            }
            showStatus("Hornos añadidos: " + added + ". Configura su contraseña si la necesitan.");
        } catch (Exception error) {
            showStatus("Se añadieron " + added + " hornos. No se pudo completar la importación.");
        } finally {
            refresh.run();
        }
    }

    private void loadConnections(PanelSettings profile, AlertDialog dialog, LinearLayout section,
                                 java.util.function.BooleanSupplier pendingChanges) {
        TextView detail = PanelUi.text(this, "Consultando el panel…", 14, PanelUi.MUTED, false);
        section.addView(detail);
        String root = profile.serverUrl();
        panelProbe.execute(() -> {
            try {
                JSONObject snapshot = PanelHttp.json(root+"api/state?view=web", profile.password(), null);
                runOnUiThread(() -> {
                    if (!dialog.isShowing() || !root.equals(settings.serverUrl())) return;
                    JSONObject broker = snapshot.optJSONObject("mqtt");
                    String status = MonitorService.mqttStatus(broker);
                    if (status == null) detail.setText("Panel accesible");
                    else detail.setText(status + "\nServidor: " + broker.optString("host", "—")
                            + ":" + broker.optString("port", "—")
                            + "\nPrefijo: " + broker.optString("topic_prefix", "—")
                            + "\nHistorial pendiente: " + broker.optString("history_pending", "—")
                            + (broker.isNull("error") ? "" : "\n" + broker.optString("error")));
                    if (snapshot.has("dedicated_oven") && !snapshot.optBoolean("dedicated_oven")
                            && snapshot.optBoolean("physical_usb_supported")) {
                        PanelUi.action(section, "Elegir USB o simulador", false).setOnClickListener(v -> {
                            if (!pendingChanges.getAsBoolean()) chooseConnectionMode(dialog, root);
                        });
                    }
                });
            } catch (Exception error) {
                runOnUiThread(() -> detail.setText("No se pudo consultar la conexión del panel."));
            }
        });
    }

    private void chooseConnectionMode(AlertDialog settingsDialog, String root) {
        WebView current = page;
        if (current == null || !panelRendered || panelUnavailable) {
            showStatus("Espera a que se conecte el panel.");
            return;
        }
        current.evaluateJavascript("(() => {const e=document.getElementById('connection-mode');"
                + "if(!e||e.disabled||state.dedicated_oven||hasPendingEdits())return null;"
                + "return Array.from(e.options).filter(o=>o.value!==e.value).map(o=>[o.value,o.text]);})()", result -> {
            if (page != current || !settingsDialog.isShowing() || !root.equals(settings.serverUrl())) return;
            try {
                JSONArray choices = new JSONArray(result);
                String[] labels = new String[choices.length()];
                for (int i = 0; i < choices.length(); i++) labels[i] = choices.getJSONArray(i).optString(1);
                if (labels.length == 0) throw new IllegalStateException();
                new PanelUi.Builder(this).setTitle("Cambiar conexión")
                        .setItems(labels, (ignored, which) -> new PanelUi.Builder(this)
                                .setMessage("¿Cambiar la conexión a " + labels[which] + "?")
                                .setNegativeButton("Cancelar", null).setPositiveButton("Cambiar", (confirm, action) -> {
                                    if (page != current || !settingsDialog.isShowing()
                                            || !root.equals(settings.serverUrl())) return;
                                    JSONArray option = choices.optJSONArray(which);
                                    if (option == null) return;
                                    current.evaluateJavascript("(() => {const e=document.getElementById('connection-mode'),"
                                            + "value=" + JSONObject.quote(option.optString(0)) + ";"
                                            + "if(!e||e.disabled||state.dedicated_oven||hasPendingEdits()"
                                            + "||!Array.from(e.options).some(o=>o.value===value))return false;"
                                            + "e.value=value;e.dispatchEvent(new Event('change'));return true;})()", changed -> {
                                        if ("true".equals(changed)) settingsDialog.dismiss();
                                        else showStatus("La conexión o el estado del horno han cambiado.");
                                    });
                                }).show())
                        .setNegativeButton("Cancelar", null).show();
            } catch (Exception error) {
                showStatus("El cambio de conexión no está disponible. Guarda los cambios y comprueba el estado del horno.");
            }
        });
    }

    private void editSettings(PanelSettings profile) {
        LinearLayout body = PanelUi.column(this, 16);
        AlertDialog dialog = settingsDialog("Añadir horno", body);
        addConnectionForm(body, profile, dialog, true, () -> false, dialog::dismiss);
        dialog.show();
    }

    private void addRemoveOven(LinearLayout form, PanelSettings profile, java.util.List<PanelSettings> profiles,
                               AlertDialog dialog, Runnable removed) {
        TextView remove = PanelUi.action(form, "Quitar este horno", false);
        remove.setTextColor(PanelUi.RED);
        remove.setBackground(PanelUi.box(this, 0xff291c1d, 0xff563237, 10));
        remove.setOnClickListener(v -> {
            boolean active = profile.id.equals(settings.id);
            PanelSettings next = profiles.stream().filter(p -> !profile.id.equals(p.id)).findFirst().get();
            String message = "¿Quitar " + profile.name() + " de Android y de sus avisos?"
                    + (active ? " Se abrirá " + next.name() + "." : "");
            new PanelUi.Builder(this).setMessage(message)
                    .setNegativeButton("Cancelar", null).setPositiveButton("Quitar", (confirm, action) -> {
                        if (!dialog.isShowing() || !form.isAttachedToWindow()) return;
                        if (profile.id.equals(settings.id)) {
                            switchOven(next, null, () -> {
                                profile.forget(this);
                                dialog.dismiss();
                            });
                        } else {
                            profile.forget(this);
                            removed.run();
                        }
                    }).show();
        });
    }

    private java.util.function.BooleanSupplier addConnectionForm(
            LinearLayout form, PanelSettings profile, AlertDialog dialog, boolean selectNew,
            java.util.function.BooleanSupplier pendingAlerts, Runnable saved) {
        boolean existingProfile = profile.configured();
        EditText name = field(form, "Nombre del horno", profile.configured() ? profile.name() : "", InputType.TYPE_CLASS_TEXT);
        EditText alias = field(form, "Alias para Actividad reciente", profile.alias(), InputType.TYPE_CLASS_TEXT);
        EditText url = field(form, "IP o dirección del panel", profile.configured() ? profile.address() : "", InputType.TYPE_CLASS_TEXT | InputType.TYPE_TEXT_VARIATION_URI);
        url.setHint("192.168.1.10");
        EditText password = field(form, "Contraseña del panel", "", InputType.TYPE_CLASS_TEXT | InputType.TYPE_TEXT_VARIATION_PASSWORD);
        try {
            password.setText(profile.password());
        } catch (Exception ignored) {
            password.setHint("Introduce la contraseña de nuevo");
        }
        TextView validation = PanelUi.text(this, "", 13, PanelUi.RED, false);
        validation.setVisibility(View.GONE);
        form.addView(validation);
        TextView saveProfile = PanelUi.action(form, selectNew ? "Guardar y seleccionar" : "Guardar");
        String initialName = name.getText().toString();
        String initialAddress = url.getText().toString();
        String initialAlias = alias.getText().toString();
        String initialPassword = password.getText().toString();
        java.util.function.Consumer<String> save = address -> {
            try {
                String ovenName = name.getText().toString().trim();
                if (ovenName.isEmpty()) {
                    String suggested = PanelSettings.addressRole(address) + " · " + java.net.URI.create(address).getHost();
                    ovenName = suggested.substring(0, Math.min(48, suggested.length()));
                }
                for (PanelSettings other : PanelSettings.profiles(this)) {
                    if (!other.id.equals(profile.id) && other.configured()) {
                        if (other.address().equals(address))
                            throw new IllegalArgumentException("Esta dirección ya está asignada al otro horno.");
                        if (other.name().equalsIgnoreCase(ovenName))
                            throw new IllegalArgumentException("Usa un nombre distinto para identificar cada horno.");
                    }
                }
                if (!dialog.isShowing() || !form.isAttachedToWindow()) return;
                if (pendingAlerts.getAsBoolean()) return;
                String previousPassword;
                try {
                    previousPassword = profile.password();
                } catch (Exception ignored) {
                    previousPassword = null;
                }
                boolean reconnect = !address.equals(profile.address()) || !password.getText().toString().equals(previousPassword);
                boolean aliasChanged = !profile.alias().equals(alias.getText().toString().trim());
                profile.saveConnection(ovenName, alias.getText().toString().trim(), address, password.getText().toString());
                profile.enroll(this);
                if (profile.id.equals(settings.id)) {
                    profile.select(this);
                    updateOvenLabel();
                    if (reconnect || aliasChanged || page == null) {
                        androidSession = UUID.randomUUID().toString().replace("-", "");
                        loadPanel();
                    }
                } else if (selectNew && !existingProfile) {
                    switchOven(profile, null);
                }
                if (!MonitorService.running) enableMonitoring();
                saved.run();
            } catch (Exception error) {
                validation.setText(error instanceof IllegalArgumentException && !(error instanceof NumberFormatException)
                        ? error.getMessage() : "No se pudo guardar el perfil. Revisa la conexión y la contraseña.");
            }
        };
        saveProfile.setOnClickListener(view -> {
            validation.setVisibility(View.VISIBLE);
            try {
                String raw = url.getText().toString();
                java.net.URI input = PanelSettings.parseAddress(raw);
                String address = PanelSettings.normalize(raw);
                if (input.getPort() >= 0 || (profile.configured() && address.equals(profile.address()))) {
                    save.accept(address);
                    return;
                }
                String physical = PanelSettings.standardAddress(input, PanelSettings.PHYSICAL_PORT);
                String simulator = PanelSettings.standardAddress(input, PanelSettings.SIMULATOR_PORT);
                validation.setText("Buscando paneles en los puertos 8080 y 8090…");
                view.setEnabled(false);
                url.setEnabled(false);
                panelProbe.execute(() -> {
                    java.util.List<String> found = new java.util.ArrayList<>();
                    for (String candidate : new String[]{physical, simulator}) {
                        if (PanelHttp.panelReady(PanelSettings.serverUrl(candidate))) found.add(candidate);
                    }
                    if (found.isEmpty() && raw.contains("://")
                            && PanelHttp.panelReady(PanelSettings.serverUrl(address))) found.add(address);
                    runOnUiThread(() -> {
                        if (!dialog.isShowing() || !form.isAttachedToWindow() || isFinishing() || isDestroyed()) return;
                        view.setEnabled(true);
                        url.setEnabled(true);
                        if (found.isEmpty()) {
                            validation.setText("No se encontró un panel en esa IP. Revisa la conexión o indica el puerto.");
                            return;
                        }
                        validation.setText("");
                        String[] labels = found.stream().map(candidate ->
                                PanelSettings.addressRole(candidate) + " · " + candidate).toArray(String[]::new);
                        new PanelUi.Builder(this).setTitle("Elige el panel")
                                .setItems(labels, (ignored, index) -> save.accept(found.get(index)))
                                .setNegativeButton("Cancelar", null).show();
                    });
                });
            } catch (Exception error) {
                validation.setText("Introduce una IP o una dirección de panel válida.");
            }
        });
        return () -> !initialName.equals(name.getText().toString())
                || !initialAlias.equals(alias.getText().toString())
                || !initialAddress.equals(url.getText().toString())
                || !initialPassword.equals(password.getText().toString());
    }

    private java.util.function.BooleanSupplier addAlertSettings(LinearLayout body, PanelSettings profile) {
        LinearLayout limits = PanelUi.disclosure(body, R.drawable.menu_limits, "Límites de aviso");
        int decimal = InputType.TYPE_CLASS_NUMBER | InputType.TYPE_NUMBER_FLAG_DECIMAL;
        EditText max = field(limits, "Temperatura máxima (°C)", formatTemperature(profile.max()), decimal);
        EditText deviation = field(limits, "Diferencia máxima PV/SV (°C)", formatTemperature(profile.deviation()), decimal);
        TextView note = PanelUi.text(this, "La desviación solo se avisa en rampas de subida. El cero desactiva ese límite.",
                13, PanelUi.MUTED, false);
        note.setPadding(0, dp(8), 0, 0);
        limits.addView(note);
        PanelUi.action(limits, "Guardar límites").setOnClickListener(v -> {
            if (!settings.id.equals(profile.id)) return;
            try {
                profile.saveLimits(value(max), value(deviation));
                showStatus("Límites guardados para " + profile.name() + ".");
            } catch (IllegalArgumentException error) {
                showStatus("Revisa los dos límites. Usa números positivos o cero.");
            }
        });
        LinearLayout alerts = PanelUi.disclosure(body, R.drawable.menu_alerts, "Notificaciones");
        alerts.addView(PanelUi.text(this, "Elige qué avisos quieres recibir de este horno en el móvil.",
                13, PanelUi.MUTED, false));
        EnumMap<PanelSettings.Alert, CheckBox> boxes = new EnumMap<>(PanelSettings.Alert.class);
        for (PanelSettings.Alert alert : PanelSettings.Alert.values()) {
            CheckBox box = new CheckBox(this);
            box.setText(alert.label);
            box.setMinHeight(dp(46));
            box.setTextColor(PanelUi.WHITE);
            box.setChecked(profile.enabled(alert));
            box.setButtonTintList(ColorStateList.valueOf(0xff29bc6c));
            alerts.addView(box);
            boxes.put(alert, box);
        }
        PanelUi.action(alerts, "Guardar").setOnClickListener(v -> {
            if (!settings.id.equals(profile.id)) return;
            EnumMap<PanelSettings.Alert, Boolean> chosen = new EnumMap<>(PanelSettings.Alert.class);
            boxes.forEach((alert, box) -> chosen.put(alert, box.isChecked()));
            profile.saveAlerts(chosen);
            showStatus("Notificaciones guardadas para " + profile.name() + ".");
        });
        PanelUi.action(alerts, "Probar aviso de temperatura", false).setOnClickListener(v -> testAlert(true));
        PanelUi.action(alerts, "Probar aviso general", false).setOnClickListener(v -> testAlert(false));
        return () -> {
            boolean changed;
            try {
                changed = value(max) != profile.max() || value(deviation) != profile.deviation();
            } catch (NumberFormatException invalid) {
                changed = true;
            }
            if (changed) {
                showStatus("Revisa y guarda los límites de aviso antes de continuar.");
                return true;
            }
            if (boxes.entrySet().stream().anyMatch(e -> e.getValue().isChecked() != profile.enabled(e.getKey()))) {
                showStatus("Guarda las notificaciones antes de continuar.");
                return true;
            }
            return false;
        };
    }

    private void testAlert(boolean temperature) {
        try {
            MonitorService.testAlert(this, temperature);
        } catch (IllegalStateException | SecurityException error) {
            showStatus("Activa el permiso y el canal de notificaciones para probar el aviso.");
        }
    }

    private static String formatTemperature(double value) {
        return java.math.BigDecimal.valueOf(value).stripTrailingZeros().toPlainString().replace('.', ',');
    }

    private static double value(EditText input) {
        double number = Double.parseDouble(input.getText().toString().trim().replace(',', '.'));
        if (!Double.isFinite(number)) throw new NumberFormatException();
        return number;
    }

    private EditText field(LinearLayout layout, String label, String value, int inputType) {
        TextView title = new TextView(this);
        title.setText(label);
        EditText input = new EditText(this);
        input.setId(android.view.View.generateViewId());
        title.setLabelFor(input.getId());
        input.setInputType(inputType);
        input.setSingleLine(true);
        if ((inputType & InputType.TYPE_MASK_CLASS) == InputType.TYPE_CLASS_NUMBER) {
            input.setKeyListener(android.text.method.DigitsKeyListener.getInstance("0123456789.,-"));
            input.setRawInputType(inputType);
        }
        input.setText(value);
        title.setIncludeFontPadding(false);
        LinearLayout.LayoutParams labelParams = new LinearLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT);
        labelParams.topMargin = dp(16);
        layout.addView(title, labelParams);
        title.setTextColor(PanelUi.MUTED);
        input.setBackground(PanelUi.box(this, 0xff101413, 0xff37433e, 10));
        input.setTextColor(PanelUi.WHITE);
        input.setHintTextColor(PanelUi.MUTED);
        input.setMinHeight(dp(46));
        input.setPadding(dp(12), dp(7), dp(12), dp(7));
        input.setOnFocusChangeListener((v, focused) -> input.setBackground(
                PanelUi.box(this, 0xff101413, focused ? PanelUi.GREEN : 0xff37433e, 10)));
        layout.addView(input);
        return input;
    }

    @Override public void onDestroy() {
        if (ovenDrawer != null) ovenDrawer.dismiss();
        if (settingsSheet != null) settingsSheet.dismiss();
        if (updates != null) updates.destroy();
        hideFullscreen(true);
        panelHandler.removeCallbacks(retryPanel);
        panelHandler.removeCallbacks(finishSwitch);
        panelProbe.shutdownNow();
        updateProbe.shutdownNow();
        if (pendingCsv != null) {
            pendingCsv.onReceiveValue(null);
            pendingCsv = null;
        }
        if (page != null) {
            panelContent.removeView(page);
            page.destroy();
            page = null;
        }
        super.onDestroy();
    }
}
