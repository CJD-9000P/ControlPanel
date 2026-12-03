(() => {
    const minimumDistance = 48;
    const edgeInset = 24;
    const controls = 'input, select, textarea, label, summary, [contenteditable]';
    let start = null;

    // Leave vertical scrolling and pinch zoom to the WebView, and detect horizontal gestures here.
    for (const area of document.querySelectorAll('.topbar, main')) {
        area.style.touchAction = 'pan-y pinch-zoom';
    }

    document.addEventListener('touchstart', event => {
        start = null;
        if (event.touches.length !== 1 || event.target.closest(controls) || document.querySelector('dialog[open]')) return;

        const table = event.target.closest('.table-scroll');
        if (table && table.scrollWidth > table.clientWidth) return;

        const {clientX, clientY} = event.touches[0];
        if (clientX <= edgeInset || clientX >= window.innerWidth - edgeInset) return;
        start = {x: clientX, y: clientY};
    }, {passive: true});

    document.addEventListener('touchmove', event => {
        if (!start) return;
        if (event.touches.length !== 1) {
            start = null;
            return;
        }
        const {clientX, clientY} = event.touches[0];
        const vertical = Math.abs(clientY - start.y);
        if (vertical > 24 && vertical > Math.abs(clientX - start.x)) start = null;
    }, {passive: true});

    document.addEventListener('touchcancel', () => { start = null; }, {passive: true});

    document.addEventListener('touchend', event => {
        const origin = start;
        start = null;
        if (!origin || event.touches.length || document.querySelector('dialog[open]')) return;

        const {clientX, clientY} = event.changedTouches[0];
        const horizontal = clientX - origin.x;
        const vertical = clientY - origin.y;
        if (Math.abs(horizontal) < minimumDistance || Math.abs(horizontal) < 1.5 * Math.abs(vertical)) return;

        const tabs = Array.from(document.querySelectorAll('.topbar nav [data-page]'));
        const current = tabs.findIndex(tab => tab.classList.contains('active'));
        const next = tabs[current + (horizontal < 0 ? 1 : -1)];
        if (current < 0 || !next) return;
        if (event.cancelable) event.preventDefault();
        const focused = document.activeElement;
        if (tabs.includes(focused)) focused.blur();
        safe(navigate)(next.dataset.page);
    }, {passive: false});

    // WebView can retain :hover on the last tab tapped even after a swipe.
    const stylesheet = document.querySelector('link[href="/style.css"]')?.sheet;
    if (stylesheet) {
        const hoverRule = Array.from(stylesheet.cssRules).findIndex(rule => rule.selectorText === '.nav:hover');
        if (hoverRule >= 0) stylesheet.deleteRule(hoverRule);
    }
})();
