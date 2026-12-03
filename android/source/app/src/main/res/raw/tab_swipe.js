(() => {
    const minimumDistance = 48;
    const edgeInset = 12;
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
        let direction = 0;
        const trackPosition = ({clientX, clientY}) => {
            if (direction) return;
            const horizontal = clientX - startX;
            const vertical = Math.abs(clientY - startY);
            const distance = Math.abs(horizontal);
            if (vertical > 24 && vertical > distance) {
                stop();
            } else if (distance >= minimumDistance && distance >= 1.15 * vertical) {
                direction = horizontal < 0 ? 1 : -1;
            }
        };

        // Touch events keep their original target even if a live redraw removes it from the document.
        target.addEventListener('touchcancel', stop, {passive: true, signal});
        target.addEventListener('touchmove', event => {
            if (event.touches.length !== 1) {
                stop();
                return;
            }
            trackPosition(event.touches[0]);
        }, {passive: true, signal});
        target.addEventListener('touchend', event => {
            stop();
            if (!event.cancelable || event.touches.length || document.querySelector('dialog[open]')) return;

            const position = event.changedTouches[0];
            trackPosition(position);
            // Keep the intended direction when the finger curves, and cancel a swipe dragged back.
            if (!direction || (startX - position.clientX) * direction < minimumDistance / 2) return;

            const tabs = Array.from(document.querySelectorAll('.topbar nav [data-page]'));
            const current = tabs.findIndex(tab => tab.classList.contains('active'));
            const next = tabs[current + direction];
            if (current < 0 || !next) return;
            event.preventDefault();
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
