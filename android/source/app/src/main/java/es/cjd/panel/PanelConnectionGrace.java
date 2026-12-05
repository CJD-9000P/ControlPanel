package es.cjd.panel;

/** Keeps a rendered page visible during short gaps in the network monitor. */
final class PanelConnectionGrace {
    private static final long GRACE_MS = 8000;
    private long failedSince = -1;

    boolean expired(boolean failed, long now) {
        if (!failed) {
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
