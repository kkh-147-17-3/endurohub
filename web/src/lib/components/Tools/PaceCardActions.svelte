<script lang="ts">
	import Button from '$lib/components/eh/Button.svelte';
	import { trackRaceAction } from '$lib/analytics';
	import { planText, type PaceCard } from '$lib/tools/race-pace';
	import { imageName, resultPng, shareResult, supportsImageShare } from '$lib/tools/pace-export';

	interface Props {
		card: PaceCard;
	}

	let { card }: Props = $props();
	const snapshot = $derived({ ...card, rows: card.rows.map(row => ({ ...row })) });
	let busy = $state(false);
	let message = $state('');
	let manual = $state(false);
	let prepared: Blob | undefined;
	let revision = 0;

	$effect(() => {
		const current = snapshot;
		const id = ++revision;
		busy = manual = false;
		message = '';
		prepared = undefined;
		// Only prepare artwork eagerly on devices with native PNG sharing.
		const timer = supportsImageShare() ? setTimeout(async () => {
			const png = await resultPng(current).catch(() => undefined);
			if (id === revision) prepared = png;
		}, 250) : undefined;
		return () => {
			clearTimeout(timer);
			revision++;
		};
	});

	async function act(action: 'save' | 'share') {
		if (busy) return;
		const current = snapshot;
		const id = revision;
		busy = true;
		message = '';
		manual = false;
		try {
			if (action === 'save') {
				const png = prepared ?? await resultPng(current);
				if (id !== revision) return;
				prepared = png;
				const href = URL.createObjectURL(png);
				try {
					const link = document.createElement('a');
					link.href = href;
					link.download = imageName;
					link.click();
					trackRaceAction('plan_save');
					message = '이미지 다운로드를 시작했습니다.';
				} finally {
					// Allow the browser to finish opening the local download.
					setTimeout(() => URL.revokeObjectURL(href), 30000);
				}
			} else {
				const outcome = await shareResult(current, prepared);
				if (id !== revision) return;
				if (outcome === 'shared') trackRaceAction('plan_share');
				if (outcome === 'copied') {
					trackRaceAction('plan_copy');
					message = '구간표를 복사했습니다. 원하는 곳에 붙여넣으세요.';
				}
				if (outcome === 'manual') {
					message = '아래 구간표를 선택해 직접 복사하세요.';
					manual = true;
				}
			}
		} catch {
			if (id !== revision) return;
			message = '이미지를 저장하지 못했습니다. 다시 시도하거나 아래 구간표를 복사하세요.';
			manual = true;
		} finally {
			if (id === revision) busy = false;
		}
	}
</script>

<div class="result-actions">
	<div class="actions" aria-busy={busy}>
		<Button variant="secondary" disabled={busy} onclick={() => act('share')}>
			<svg aria-hidden="true" width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round">
				<path d="M12 15V3m-5 5 5-5 5 5M4 12v7a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2v-7" />
			</svg>
			구간표 공유
		</Button>
		<Button variant="signal" disabled={busy} onclick={() => act('save')}>
			<svg aria-hidden="true" width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round">
				<path d="M12 3v12m-5-5 5 5 5-5M4 15v4a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2v-4" />
			</svg>
			이미지 저장
		</Button>
	</div>
	<p role="status">{message}</p>
	{#if manual}
		<textarea aria-label="복사할 구간표" rows="6" readonly value={planText(snapshot)}
			onfocus={event => event.currentTarget.select()}></textarea>
	{/if}
</div>

<style>
	.result-actions { min-width: 0; }
	.actions { display: flex; flex-wrap: wrap; gap: var(--sp-2); }
	.actions :global(.eh-btn) {
		flex: 1 1 7rem;
		padding-inline: 8px;
		min-height: 44px;
		height: auto;
		white-space: normal;
		word-break: keep-all;
	}
	.actions :global(.eh-btn--signal) { background: var(--plan-accent); color: var(--text-inverse); }
	.actions :global(.eh-btn--signal:hover) { filter: brightness(0.92); }
	@container (min-width: 740px) {
		.actions { justify-content: flex-end; gap: 12px; margin-top: 12px; }
		.actions :global(.eh-btn) { flex: 0 1 152px; min-height: 48px; }
	}
	.actions :global(.eh-btn:focus-visible), textarea:focus-visible { box-shadow: var(--focus-ring); }
	p { margin: 0; color: var(--text-muted); font-size: var(--text-body-sm); line-height: var(--leading-body); }
	p:not(:empty) { margin-top: var(--sp-2); }
	textarea {
		display: block;
		width: 100%;
		margin-top: var(--sp-2);
		padding: var(--sp-3);
		border: 1px solid var(--line-control);
		border-radius: var(--r-2);
		color: var(--text-body);
		background: var(--bg-section);
		font-size: var(--font-size-body);
		line-height: var(--leading-body);
		resize: vertical;
	}
</style>
