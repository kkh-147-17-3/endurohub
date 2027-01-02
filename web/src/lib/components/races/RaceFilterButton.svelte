<script lang="ts">
	interface Props {
		element?: HTMLButtonElement;
		onclick: () => void;
	}

	let { element = $bindable(), onclick }: Props = $props();
</script>

<button type="button" bind:this={element} aria-haspopup="dialog" {onclick}>
	<svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" aria-hidden="true">
		<path d="M3 7h4m5 0h9M3 17h9m5 0h4" /><circle cx="9.5" cy="7" r="2.5" /><circle cx="14.5" cy="17" r="2.5" />
	</svg>
	필터
</button>

<style>
	button {
		display: inline-flex; flex: none; align-items: center; justify-content: center; gap: 6px;
		min-height: 36px; padding: 0 12px;
		background: var(--surface-card); border: var(--border-hair); border-radius: var(--r-2);
		white-space: nowrap; color: var(--text-strong); font-weight: 700; font-size: var(--text-xs);
		cursor: pointer; transition: border-color var(--dur-fast) var(--ease-out), color var(--dur-fast) var(--ease-out);
	}
	button:hover, button:focus-visible { border-color: var(--accent-border); color: var(--text-accent); }
</style>
