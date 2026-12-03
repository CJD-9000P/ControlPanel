(() => {
    const minimumDistance = 48;
    const edgeInset = 24;
    const controls = 'input, select, textarea, label, summary, [contenteditable]';
    let tracking;

    // Leave vertical scrolling and pinch zoom to the WebView, and detect horizontal gestures here.
    for (const area of document.querySelectorAll('.topbar, main')) {
        area.style.touchAction = 'pan-y pinch-zoom';
    }

    document.addEventListener('touchstart', event => {
        tracking?.abort();
        const target = event.target;
        if (event.touches.length !== 1 || target.closest(controls) || document.querySelector('dialog[open]')) return;

        const table = target.closest('.table-scroll');
        if (table && table.scrollWidth > table.clientWidth) return;

        const {clientX: startX, clientY: startY} = event.touches[0];
        if (startX <= edgeInset || startX >= window.innerWidth - edgeInset) return;

        const gesture = new AbortController();
        const {signal} = gesture;
        tracking = gesture;
        const stop = () => gesture.abort();

        // Touch events keep their original target even if a live redraw removes it from the document.
        target.addEventListener('touchcancel', stop, {passive: true, signal});
        target.addEventListener('touchmove', event => {
            if (event.touches.length !== 1) {
                stop();
                return;
            }
            const {clientX, clientY} = event.touches[0];
            const vertical = Math.abs(clientY - startY);
            if (vertical > 24 && vertical > Math.abs(clientX - startX)) stop();
        }, {passive: true, signal});
        target.addEventListener('touchend', event => {
            stop();
            if (event.touches.length || document.querySelector('dialog[open]')) return;

            const {clientX, clientY} = event.changedTouches[0];
            const horizontal = clientX - startX;
            const vertical = clientY - startY;
            if (Math.abs(horizontal) < minimumDistance || Math.abs(horizontal) < 1.5 * Math.abs(vertical)) return;

            const tabs = Array.from(document.querySelectorAll('.topbar nav [data-page]'));
            const current = tabs.findIndex(tab => tab.classList.contains('active'));
            const next = tabs[current + (horizontal < 0 ? 1 : -1)];
            if (current < 0 || !next) return;
            if (event.cancelable) event.preventDefault();
            const focused = document.activeElement;
            if (tabs.includes(focused)) focused.blur();
            safe(navigate)(next.dataset.page);
        }, {passive: false, signal});
    }, {passive: true});
    window.addEventListener('blur', () => tracking?.abort());

    // WebView can retain :hover on the last tab tapped even after a swipe.
    const stylesheet = document.querySelector('link[href="/style.css"]')?.sheet;
    if (stylesheet) {
        const hoverRule = Array.from(stylesheet.cssRules).findIndex(rule => rule.selectorText === '.nav:hover');
        if (hoverRule >= 0) stylesheet.deleteRule(hoverRule);
    }
})();
