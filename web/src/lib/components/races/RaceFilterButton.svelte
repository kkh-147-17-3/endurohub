<script lang="ts">
	let { element = $bindable(), onclick }: {
		element?: HTMLButtonElement;
		onclick: () => void;
	} = $props();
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
		min-height: 44px; padding-inline: 4px; border-radius: var(--r-2); white-space: nowrap;
		color: var(--text-body); font-weight: 600; font-size: 15px;
	}
	button:hover, button:focus-visible { color: var(--text-accent); }
</style>
