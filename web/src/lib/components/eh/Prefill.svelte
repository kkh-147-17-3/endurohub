<script lang="ts">
	import Button from '$lib/components/eh/Button.svelte';

	// Interactive "auto-fill from most recent record" bar (v2 Tools design).
	// Shows the signed-in user's latest running record and restores the tool
	// inputs to it on demand via the "적용" action.
	interface Props {
		label: string;
		onApply: () => void;
	}

	let {
		label,
		onApply,
	}: Props = $props();
</script>

<div class="prefill">
	<div class="prefill-text"><span>최근 기록</span><strong>{label}</strong></div>
	<Button variant="secondary" size="sm" onclick={onApply}>적용</Button>
</div>

<style>
	.prefill {
		display: flex; flex-wrap: wrap; justify-content: space-between; align-items: center; gap: var(--sp-2);
		padding: var(--sp-3); background: var(--bg-section); border-radius: var(--r-2);
		font-size: var(--text-caption); color: var(--text-muted);
	}
	.prefill-text { display: grid; gap: var(--value-gap); min-width: 0; }
	.prefill-text strong { color: var(--text-strong); overflow-wrap: anywhere; font-weight: var(--w-strong); }
</style>
