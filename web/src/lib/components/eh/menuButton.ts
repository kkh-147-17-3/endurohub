import { tick } from 'svelte';

export function dismissOutside(container: HTMLElement, dismiss: () => void) {
    function check(event: Event) {
        if (!event.composedPath().includes(container)) dismiss();
    }

    document.addEventListener('pointerdown', check, true);
    document.addEventListener('focusin', check, true);
    return () => {
        document.removeEventListener('pointerdown', check, true);
        document.removeEventListener('focusin', check, true);
    };
}

/** For a menu button and its conditional menu within the same wrapper. */
export function menuButton(container: HTMLElement, setOpen: (open: boolean) => void) {
    const trigger = container.querySelector<HTMLButtonElement>('button[aria-haspopup="menu"]')!;
    const expanded = () => trigger.getAttribute('aria-expanded') === 'true';
    const items = () => Array.from(container.querySelectorAll<HTMLElement>('[role="menuitem"]'));

    async function focusOnOpen(last = false) {
        await tick();
        if (!expanded()) return;
        const list = items();
        list[last ? list.length - 1 : 0]?.focus({ preventScroll: true });
    }

    function onClick(event: Event) {
        // Wait for the component's click handler to render the menu.
        if (event.composedPath().includes(trigger)) void focusOnOpen();
    }

    function onKey(event: KeyboardEvent) {
        if (event.isComposing || event.altKey || event.ctrlKey || event.metaKey) return;
        const { key } = event;
        if (event.target === trigger && (key === 'ArrowDown' || key === 'ArrowUp')) {
            event.preventDefault();
            setOpen(true);
            void focusOnOpen(key === 'ArrowUp');
            return;
        }
        if (!expanded()) return;
        if (key === 'Escape') {
            event.preventDefault();
            event.stopPropagation();
            setOpen(false);
            trigger.focus({ preventScroll: true });
            return;
        }
        const list = items();
        const at = list.indexOf(event.target as HTMLElement);
        if (at < 0) return;
        let next: number;
        switch (key) {
            case 'Home': next = 0; break;
            case 'End': next = list.length - 1; break;
            case 'ArrowDown': next = (at + 1) % list.length; break;
            case 'ArrowUp': next = (at + list.length - 1) % list.length; break;
            default: return;
        }
        event.preventDefault();
        list[next].focus();
    }

    const disconnect = dismissOutside(container, () => {
        if (expanded()) setOpen(false);
    });
    document.addEventListener('click', onClick);
    container.addEventListener('keydown', onKey);
    return {
        destroy() {
            disconnect();
            document.removeEventListener('click', onClick);
            container.removeEventListener('keydown', onKey);
        }
    };
}
