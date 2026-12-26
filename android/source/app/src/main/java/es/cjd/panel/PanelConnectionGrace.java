package es.cjd.panel;

/** Only the initial load may need the retry screen. A rendered panel polls in place. */
final class PanelConnectionGrace {
    private static final long GRACE_MS = 8000;
    private long failedSince = -1;

    boolean showRetryScreen(boolean rendered, boolean failed, long now) {
        if (rendered || !failed) {
            reset();
            return false;
        }
        if (failedSince < 0) failedSince = now;
        return now - failedSince >= GRACE_MS;
    }

    void reset() {
        failedSince = -1;
    }
}
