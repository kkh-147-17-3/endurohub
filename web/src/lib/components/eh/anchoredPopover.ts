import { dismissOutside } from './menuButton';

type Options = {
    dismiss: () => void;
    matchWidth?: boolean;
    focus?: string;
};

/** Place the panel beside its preceding trigger, including when the mobile keyboard opens. */
export function anchoredPopover(panel: HTMLElement, { dismiss, matchWidth, focus }: Options) {
    const trigger = panel.previousElementSibling as HTMLElement;
    const wrapper = panel.parentElement!;
    const viewport = window.visualViewport;
    const header = document.querySelector('.eh-nav');
    const tabbar = document.querySelector('.v-tabbar-wrap');
    const gutter = 12;
    const gap = 8;

    function place() {
        const anchor = trigger.getBoundingClientRect();
        const left = (viewport?.offsetLeft ?? 0) + gutter;
        const top = (viewport?.offsetTop ?? 0) + gutter;
        const right = left + (viewport?.width ?? document.documentElement.clientWidth) - 2 * gutter;
        const bottom = top + (viewport?.height ?? window.innerHeight) - 2 * gutter;
        if (anchor.bottom < top || anchor.top > bottom) {
            dismiss();
            return;
        }
        if (matchWidth) panel.style.width = anchor.width + 'px';
        panel.style.maxWidth = right - left + 'px';
        // Keep navigation visible unless the keyboard would leave less than one result.
        const dock = tabbar?.getBoundingClientRect();
        const start = Math.max(top, (header?.getBoundingClientRect().bottom ?? 0) + gap);
        const end = dock?.height ? Math.min(bottom, dock.top - gap) : bottom;
        let above = anchor.top - gap - start;
        let below = end - anchor.bottom - gap;
        if (Math.max(above, below) < 80) {
            above = anchor.top - gap - top;
            below = bottom - anchor.bottom - gap;
        }
        const flip = below < Math.min(panel.scrollHeight + 2, 320) && above > below;
        panel.style.maxHeight = Math.min(320, flip ? above : below) + 'px';
        panel.style.left = Math.max(left, Math.min(anchor.left, right - panel.offsetWidth)) + 'px';
        panel.style.top = (flip ? anchor.top - gap - panel.offsetHeight : anchor.bottom + gap) + 'px';
    }

    function escape(event: KeyboardEvent) {
        if (event.key !== 'Escape' || event.isComposing) return;
        event.preventDefault();
        event.stopPropagation();
        trigger.focus({ preventScroll: true });
        dismiss();
    }

    panel.style.position = 'fixed';
    panel.style.zIndex = '95';
    panel.style.overflowY = 'auto';
    panel.style.overscrollBehavior = 'contain';
    const disconnect = dismissOutside(wrapper, dismiss);
    const resize = new ResizeObserver(place);
    // The editor toolbar can finish loading above an already open race search.
    // Its trigger moves without changing size when the form grows.
    const form = trigger.closest('form');
    if (form) resize.observe(form, { box: 'border-box' });
    resize.observe(trigger);
    resize.observe(panel);
    wrapper.addEventListener('keydown', escape);
    window.addEventListener('scroll', place, true);
    window.addEventListener('resize', place);
    viewport?.addEventListener('resize', place);
    viewport?.addEventListener('scroll', place);
    place();
    if (focus) {
        const current = panel.querySelector<HTMLElement>(focus) ?? panel.querySelector('button');
        current?.focus({ preventScroll: true });
    }

    return {
        destroy() {
            disconnect();
            resize.disconnect();
            wrapper.removeEventListener('keydown', escape);
            window.removeEventListener('scroll', place, true);
            window.removeEventListener('resize', place);
            viewport?.removeEventListener('resize', place);
            viewport?.removeEventListener('scroll', place);
        }
    };
}
