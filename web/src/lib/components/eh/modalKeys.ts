// Native modal dialogs make the rest of the document inert. Keep Tab cycling in
// the dialog too, including in an iframe where Tab could leave the preview.
export function modalKeys(node: HTMLDialogElement, dismiss = () => node.close()) {
	function onKey(event: KeyboardEvent) {
		if (event.key !== 'Tab' || event.defaultPrevented) return;
		const controls = Array.from(node.querySelectorAll<HTMLElement>(
			'a[href], button, input, textarea, select, [tabindex], [contenteditable="true"]'
		)).filter(el => el.tabIndex >= 0 && !el.matches(':disabled') && !el.closest('[inert]') &&
			el.getClientRects().length && getComputedStyle(el).visibility === 'visible');
		const first = controls[0];
		const last = controls[controls.length - 1];
		const current = document.activeElement;
		if (!first || current === node || current === (event.shiftKey ? first : last)) {
			event.preventDefault();
			(event.shiftKey ? last : first)?.focus();
		}
	}

	// A drag from inside to outside (e.g. selecting text) must not dismiss.
	let outside = false;
	function isBackdrop(event: MouseEvent) {
		const box = node.getBoundingClientRect();
		return event.target === node && (event.clientX < box.left || event.clientX >= box.right ||
			event.clientY < box.top || event.clientY >= box.bottom);
	}
	function start(event: PointerEvent) { outside = isBackdrop(event); }
	function click(event: MouseEvent) {
		if (outside && isBackdrop(event)) dismiss();
		outside = false;
	}
	node.addEventListener('keydown', onKey);
	node.addEventListener('pointerdown', start);
	node.addEventListener('click', click);
	return {
		destroy() {
			node.removeEventListener('keydown', onKey);
			node.removeEventListener('pointerdown', start);
			node.removeEventListener('click', click);
		}
	};
}
