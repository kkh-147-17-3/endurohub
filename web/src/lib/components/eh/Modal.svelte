<script lang="ts">
	import type { Snippet } from 'svelte';
	import { modalKeys } from './modalKeys';

	interface Props {
		open?: boolean;
		title: string;
		labelledby?: string;
		description?: string;
		eyebrow?: string;
		maxWidth?: string;
		closeLabel?: string;
		variant?: 'dialog' | 'form' | 'viewer';
		busy?: boolean;
		children?: Snippet;
		footer?: Snippet;
		onclose?: () => void;
	}

	let {
		open = $bindable(false), title, labelledby, description, eyebrow, maxWidth = '440px',
		closeLabel = '닫기', variant = 'dialog', busy = false, children, footer, onclose
	}: Props = $props();

	const id = $props.id();

	function dismiss() {
		if (busy || !open) return;
		open = false;
		onclose?.();
	}

	function mount(node: HTMLDialogElement) {
		const trigger = document.activeElement;
		node.showModal();
		// Confirmations start on Cancel, never on the destructive action.
		node.querySelector<HTMLElement>('[data-initial-focus]')?.focus({ preventScroll: true });
		return {
			destroy() {
				node.close();
				if (trigger instanceof HTMLElement && trigger.isConnected && document.activeElement === document.body) {
					trigger.focus({ preventScroll: true });
				}
			}
		};
	}
</script>

{#if open}
	<dialog
		class="eh-dialog eh-dialog--{variant}"
		style:--dialog-width={maxWidth}
		aria-labelledby={labelledby || id}
		aria-describedby={description ? `${id}-description` : undefined}
		aria-busy={busy}
		use:mount
		use:modalKeys={dismiss}
		oncancel={(e) => { e.preventDefault(); dismiss(); }}
	>
		<header class="eh-dialog__header">
			<div>
				{#if eyebrow}<p class="eyebrow">{eyebrow}</p>{/if}
				{#if title}<h2 {id}>{title}</h2>{/if}
			</div>
			<button type="button" class="eh-iconbtn" aria-label={closeLabel} disabled={busy} onclick={dismiss}>
				<svg width="20" height="20" viewBox="0 0 24 24" aria-hidden="true" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"><path d="m6 6 12 12M18 6 6 18"/></svg>
			</button>
		</header>
		{#if description || children}
			<div class="eh-dialog__body">
				{#if description}<p class="description" id={`${id}-description`}>{description}</p>{/if}
				{@render children?.()}
			</div>
		{/if}
		{#if footer}
			<footer class="eh-dialog__footer">{@render footer()}</footer>
		{/if}
	</dialog>
{/if}

<style>
	.eh-dialog {
		--pad: var(--sp-6);
		position: fixed;
		inset: 0;
		margin: auto;
		padding: 0;
		width: min(var(--dialog-width), 100% - 32px);
		max-width: none;
		max-height: calc(100dvh - 32px);
		overflow: hidden;
		overscroll-behavior: contain;
		border: var(--border-hair);
		border-radius: var(--r-panel);
		background: var(--surface-card);
		box-shadow: var(--shadow-pop);
		color: var(--text-strong);
		font: inherit;
		text-align: left;
		overflow-wrap: anywhere;
	}
	.eh-dialog[open] { display: flex; flex-direction: column; }
	.eh-dialog::backdrop { background: var(--overlay-backdrop); }
	.eh-dialog__header {
		flex: none; display: flex; gap: var(--sp-3); align-items: flex-start; justify-content: space-between;
		padding: calc(var(--pad) - 6px) calc(var(--pad) - 8px) 0 var(--pad);
	}
	.eh-dialog__header > div { min-width: 0; padding-block: 6px; }
	.eh-dialog__header button { flex: none; }
	h2 { margin: 0; font-size: 20px; line-height: 1.4; font-weight: 700; letter-spacing: var(--track-heading); text-wrap: balance; white-space: pre-line; }
	.eyebrow { margin: 0 0 6px; font-size: 13px; font-weight: 600; color: var(--text-accent); }
	.eh-dialog__body {
		min-width: 0; min-height: 0; overflow-y: auto; overscroll-behavior: contain;
		padding: 10px var(--pad) var(--pad); scroll-padding-block: var(--sp-4);
	}
	.description { margin: 0; font-size: 15px; line-height: 1.6; color: var(--text-muted); }
	.description + :global(:has(> *)) { margin-top: 18px; }
	.eh-dialog__footer {
		display: flex; justify-content: flex-end; align-items: center; gap: var(--sp-2);
		padding: 4px var(--pad) var(--pad); flex-wrap: wrap; flex: none;
	}
	.eh-dialog--form .eh-dialog__body { padding-bottom: var(--sp-4); }
	.eh-dialog--form .eh-dialog__footer { border-top: var(--border-hair); padding-block: 14px 16px; }
	.eh-dialog--viewer {
		width: 100%; height: 100dvh; max-height: none; border-radius: 0;
		border: none; box-shadow: none; background: transparent; color: white;
	}
	.eh-dialog--viewer::backdrop { background: var(--viewer-backdrop); }
	.eh-dialog--viewer .eh-dialog__header {
		position: relative; align-items: center; padding: max(12px, env(safe-area-inset-top)) 16px 8px;
	}
	.eh-dialog--viewer h2 {
		display: -webkit-box; line-clamp: 2; -webkit-line-clamp: 2; -webkit-box-orient: vertical;
		overflow: hidden; font-size: 15px; color: white;
	}
	.eh-dialog--viewer .eh-dialog__header button { color: #fff; background: rgb(255 255 255 / 14%); }
	.eh-dialog--viewer .eh-dialog__body { flex: 1; padding: 0; overflow: hidden; }
	@media (max-width: 600px) {
		.eh-dialog { --pad: var(--sp-5); }
		.eh-dialog--form {
			width: 100%; height: 100dvh; max-height: none; border: none; border-radius: 0;
			padding-top: env(safe-area-inset-top);
		}
		.eh-dialog--form .eh-dialog__body { flex: 1; }
		.eh-dialog--form .eh-dialog__footer {
			padding-bottom: calc(16px + env(safe-area-inset-bottom));
		}
	}
	@media (max-height: 480px) {
		.eh-dialog:not(.eh-dialog--viewer) { --pad: 16px; max-height: calc(100dvh - 16px); }
		.eh-dialog:not(.eh-dialog--viewer) .eh-dialog__header { padding-top: 6px; }
		.eh-dialog:not(.eh-dialog--viewer) .eh-dialog__footer { padding-block: 8px; }
		.eh-dialog__header > div { max-height: 25dvh; overflow: auto; }
	}
	@media (prefers-reduced-motion: no-preference) {
		.eh-dialog[open] { animation: reveal var(--dur-fast) var(--ease-out); }
		@keyframes reveal { from { opacity: 0; } }
	}
</style>
