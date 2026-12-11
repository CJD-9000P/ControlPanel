(() => {
    const minimumDistance = 48;
    const edgeInset = 24;
    let tracking;

    // Leave vertical scrolling and pinch zoom to the WebView, and detect horizontal gestures here.
    for (const area of document.querySelectorAll('.topbar, main, main input, main select, main textarea, main [contenteditable]')) {
        area.style.touchAction = 'pan-y pinch-zoom';
    }

    document.addEventListener('touchstart', event => {
        tracking?.abort();
        const target = event.target;
        if (event.touches.length !== 1 || document.querySelector('dialog[open]')) return;

        // Leave handles and drags for an existing text selection to the editable field.
        const editable = target.closest('input, textarea, [contenteditable]');
        const hasSelection = () => editable && editable === document.activeElement
            && (editable.isContentEditable ? window.getSelection()?.isCollapsed === false
                : editable.selectionStart !== editable.selectionEnd);
        if (hasSelection()) return;

        const table = target.closest('.table-scroll');
        if (table && table.scrollWidth > table.clientWidth) return;

        const {clientX: startX, clientY: startY} = event.touches[0];
        if (startX <= edgeInset || startX >= window.innerWidth - edgeInset) return;

        const gesture = new AbortController();
        const {signal} = gesture;
        tracking = gesture;
        const stop = () => gesture.abort();

        let movedSideways = false;
        const finishSwipe = event => {
            stop();
            if (event.touches.length || hasSelection() || document.querySelector('dialog[open]')) return;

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
            if (focused && (tabs.includes(focused) || focused.matches('input, select, textarea, [contenteditable]'))) focused.blur();
            safe(navigate)(next.dataset.page);
        };

        // Keep listening to the original target if a live redraw removes it from the document.
        target.addEventListener('touchcancel', stop, {passive: true, signal});
        target.addEventListener('touchend', () => {
            if (!movedSideways) stop();
        }, {passive: true, signal});
        target.addEventListener('touchmove', event => {
            if (event.touches.length !== 1 || hasSelection()) {
                stop();
                return;
            }
            const {clientX, clientY} = event.touches[0];
            const horizontal = Math.abs(clientX - startX);
            const vertical = Math.abs(clientY - startY);
            if (vertical > 24 && vertical > horizontal) {
                stop();
            } else if (horizontal >= 12 && horizontal >= 1.5 * vertical) {
                // Claim horizontal intent before the field consumes the gesture.
                if (event.cancelable) event.preventDefault();
                if (!movedSideways) {
                    movedSideways = true;
                    target.addEventListener('touchend', finishSwipe, {passive: false, signal});
                }
            }
        }, {passive: false, signal});
    }, {passive: true});
    window.addEventListener('blur', () => tracking?.abort());

    // WebView can retain :hover on the last tab tapped even after a swipe.
    const stylesheet = document.querySelector('link[href="/style.css"]')?.sheet;
    if (stylesheet) {
        const hoverRule = Array.from(stylesheet.cssRules).findIndex(rule => rule.selectorText === '.nav:hover');
        if (hoverRule >= 0) stylesheet.deleteRule(hoverRule);
        // Include fields created later, such as the segment rows.
        stylesheet.insertRule(
            'main :is(input, select, textarea, [contenteditable]) { touch-action: pan-y pinch-zoom; }',
            stylesheet.cssRules.length,
        );
    }
})();
