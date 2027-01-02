<script lang="ts" generics="Field extends string">
	import { tick, type Snippet } from 'svelte';
	import CalendarCaret from '$lib/components/calendar/CalendarCaret.svelte';

	interface Props {
		field: Field;
		label: string;
		value: string;
		active: boolean;
		expanded: Field | null;
		children: Snippet;
	}

	let { field, label, value, active, expanded = $bindable(), children }: Props = $props();
	const id = $props.id();
	let row: HTMLDivElement;

	async function toggle() {
		expanded = expanded === field ? null : field;
		await tick();
		// Keep the options above the fixed footer on short screens.
		if (expanded === field) row?.scrollIntoView({ block: 'nearest' });
	}
</script>

<div class="field" bind:this={row}>
	<button type="button" aria-expanded={expanded === field} aria-controls={id} onclick={toggle}>
		{label}<span class:active>{value}</span><CalendarCaret />
	</button>
	<div {id} hidden={expanded !== field}>
		{@render children()}
	</div>
</div>

<style>
	button {
		display: flex; align-items: center; width: 100%; min-height: 56px; gap: var(--sp-3);
		font-size: 15px; font-weight: 700; color: var(--text-strong); border-top: var(--border-hair);
		white-space: nowrap;
	}
	.field:first-child button { border-top: none; }
	span {
		min-width: 0; margin-left: auto; font-size: 14px; font-weight: 500; color: var(--text-muted);
		overflow: hidden; text-overflow: ellipsis;
	}
	span.active { color: var(--text-accent); }
	button :global(svg) { flex: none; }
	button[aria-expanded=true] :global(svg) { transform: rotate(180deg); }
	button:focus-visible { outline-offset: -3px; }
	.field > div { padding-block: var(--sp-1) var(--sp-4); }
</style>
