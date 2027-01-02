<script lang="ts">
	interface Props {
		label: string;
		ariaLabel?: string;
		onremove: () => Promise<void>;
		fallback: HTMLElement | undefined;
	}

	let { label, ariaLabel, onremove, fallback }: Props = $props();

	async function remove(event: MouseEvent & { currentTarget: HTMLButtonElement }) {
		const button = event.currentTarget;
		const group = button.parentElement;
		if (event.detail || !group) return onremove();

		// A sport and its distance may disappear together. Pick a surviving chip after navigation.
		const index = Array.from(group.children).indexOf(button);
		await onremove();
		if (document.activeElement !== document.body) return;
		const next = group.children.item(index) ?? group.lastElementChild;
		(next instanceof HTMLButtonElement && next.isConnected ? next : fallback)?.focus();
	}
</script>

<button type="button" aria-label={ariaLabel ?? `${label} 해제`} onclick={remove}>
	<span>{label}</span>
	<svg aria-hidden="true" width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"><path d="m6 6 12 12M18 6 6 18" /></svg>
</button>

<style>
	button {
		display: inline-flex; align-items: center; gap: 5px; max-width: 100%; min-height: 36px;
		padding: 5px 9px 5px 11px; font-size: 13px; font-weight: 600; color: var(--text-body);
		background: var(--paper-100); border-radius: var(--r-pill);
	}
	button:hover, button:focus-visible { color: var(--text-accent); background: var(--accent-tint); }
	span { white-space: normal; overflow-wrap: anywhere; text-align: left; }
	svg { flex: none; color: var(--text-muted); }
</style>
