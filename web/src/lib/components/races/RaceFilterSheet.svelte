<script lang="ts">
	import type { Snippet } from 'svelte';
	import { Modal } from '$lib/components/eh';

	interface Props {
		element?: HTMLDivElement;
		onclose: () => void;
		children: Snippet;
		footer: Snippet;
	}

	let { element = $bindable(), onclose, children, footer }: Props = $props();
</script>

<div class="conditions-sheet" bind:this={element}>
	<Modal title="대회 필터" closeLabel="필터 닫기" maxWidth="480px"
		bind:open={() => true, (open) => { if (!open) onclose(); }} {children} {footer} />
</div>

<style>
	.conditions-sheet :global(.eh-dialog__header) { padding-bottom: var(--sp-3); border-bottom: var(--border-hair); }
	.conditions-sheet :global(.eh-dialog__body) { padding-block: 0 var(--sp-4); }
	.conditions-sheet :global(.eh-dialog__footer) { flex-wrap: nowrap; padding-block: var(--sp-4); border-top: var(--border-hair); }
	.conditions-sheet :global(.eh-btn--signal) { flex: 1; }
	@media (max-width: 600px) {
		.conditions-sheet :global(.eh-dialog) {
			--pad: var(--sp-4);
			width: 100%; margin: auto 0 0; max-height: calc(100dvh - env(safe-area-inset-top) - 16px);
			border: none; border-radius: var(--sp-5) var(--sp-5) 0 0;
		}
		.conditions-sheet :global(.eh-dialog)::before {
			content: ''; width: 44px; height: 5px; margin: 11px auto 6px; flex: none;
			border-radius: var(--r-pill); background: var(--line);
		}
		.conditions-sheet :global(.eh-dialog__footer) { padding-bottom: calc(var(--sp-5) + env(safe-area-inset-bottom, 0px)); }
	}
	@media (prefers-reduced-motion: no-preference) {
		.conditions-sheet :global(.eh-dialog[open])::backdrop {
			animation: dim var(--dur-base, 200ms) var(--ease-out, ease-out);
		}
		@keyframes dim { from { opacity: 0; } }
	}
	@media (max-width: 600px) and (prefers-reduced-motion: no-preference) {
		.conditions-sheet :global(.eh-dialog[open]) { animation: rise var(--dur-base) var(--ease-out) both; }
		.conditions-sheet :global(.eh-dialog[open])::backdrop { animation-fill-mode: both; }
		@keyframes rise { from { transform: translateY(100%); } to { transform: translateY(0); } }
	}
</style>
