<script lang="ts">
	import type { Snippet } from 'svelte';
	import Modal from './Modal.svelte';
	import Button from './Button.svelte';

	interface Props {
		open?: boolean;
		title: string;
		description?: string;
		confirmLabel: string;
		onconfirm: () => void;
		onclose?: () => void;
		busy?: boolean;
		danger?: boolean;
		children?: Snippet;
		error?: string;
		errorId?: string;
	}

	let {
		open = $bindable(false), title, description, confirmLabel, onconfirm, onclose,
		busy = false, danger = true, children, error, errorId
	}: Props = $props();

	const formId = $props.id();
	function cancel() {
		if (busy) return;
		open = false;
		onclose?.();
	}
</script>

<Modal bind:open {title} {description} {busy} {onclose} maxWidth="400px">
	<form id={formId} aria-label={title} onsubmit={(event) => { event.preventDefault(); if (!busy) onconfirm(); }}>
		{@render children?.()}
		{#if error}<p role="alert" id={errorId}>{error}</p>{/if}
	</form>
	{#snippet footer()}
		<Button variant="secondary" data-initial-focus={danger ? '' : undefined} disabled={busy} onclick={cancel}>취소</Button>
		<Button type="submit" form={formId} variant={danger ? 'danger' : 'signal'} disabled={busy}>
			{busy ? '처리 중…' : confirmLabel}
		</Button>
	{/snippet}
</Modal>

<style>
	form:empty { display: none; }
	form :global(.eh-field), form :global(.eh-input) { min-width: 0; width: 100%; }
	form { display: grid; grid-template-columns: minmax(0, 1fr); gap: var(--sp-2); }
	p { margin: 0; color: var(--danger); font-size: 14px; line-height: 1.5; }
</style>
