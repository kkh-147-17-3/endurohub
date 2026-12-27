(() => {
    const toggle = document.querySelector('.eh-search-toggle');
    const panel = document.querySelector('#eh-search-panel');
    if (toggle) {
        toggle.addEventListener('click', event => {
            if (panel && panel.showModal) {
                event.preventDefault();
                panel.showModal();
                panel.querySelector('input').focus();
            } else if (!panel) {
                const field = document.querySelector('#eh-query');
                if (!field) return;
                event.preventDefault();
                field.focus();
                field.select();
            }
        });
    }
    if (panel) {
        panel.addEventListener('close', () => toggle?.focus());
        panel.addEventListener('click', event => {
            if (event.target === panel || event.target.closest('.eh-search-close')) panel.close();
        });
    }
    document.querySelectorAll('.eh-query-form').forEach(form => {
        const field = form.querySelector('input');
        form.addEventListener('submit', event => {
            field.value = field.value.trim();
            if (!field.value) {
                event.preventDefault();
                field.focus();
            }
        });
    });
})();
