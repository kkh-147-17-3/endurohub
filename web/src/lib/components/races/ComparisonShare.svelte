<script lang="ts">
	import { onMount, tick } from 'svelte';
	import { trackRaceAction } from '$lib/analytics';
	import Button from '$lib/components/eh/Button.svelte';

	interface Props {
		path: string;
	}

	let { path }: Props = $props();
	let native = $state(false);
	let busy = $state(false);
	let message = $state('');
	let manual = $state('');
	let fallback = $state<HTMLInputElement>();

	onMount(() => { native = typeof navigator.share === 'function'; });

	async function send(sharing: boolean) {
		if (busy) return;
		const url = new URL(path, window.location.origin).href;
		busy = true;
		manual = message = '';
		try {
			if (sharing) {
				await navigator.share({ title: '대회 비교표', text: '같이 나갈 대회를 골라 봐요.', url });
				trackRaceAction('compare_share');
			} else {
				await navigator.clipboard.writeText(url);
				message = '비교표 링크를 복사했습니다.';
				trackRaceAction('compare_copy');
			}
		} catch (error) {
			if (sharing && error instanceof Error && error.name === 'AbortError') return;
			manual = url;
			message = '아래 링크를 직접 복사하세요.';
			await tick();
			fallback?.focus();
			fallback?.select();
		} finally {
			busy = false;
		}
	}
</script>

<div class="share">
	<span role="status">{message || '선택한 대회와 코스만 공유합니다.'}</span>
	<div class="actions">
		<Button size="sm" variant={native ? 'secondary' : 'signal'} disabled={busy} onclick={() => send(false)}>
			<svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" aria-hidden="true">
				<rect x="8" y="8" width="13" height="13" rx="2" /><path d="M16 5V4a2 2 0 0 0-2-2H4a2 2 0 0 0-2 2v10a2 2 0 0 0 2 2h1" />
			</svg>
			링크 복사
		</Button>
		{#if native}
			<Button size="sm" variant="signal" disabled={busy} onclick={() => send(true)}>공유하기</Button>
		{/if}
	</div>
	{#if manual}
		<input bind:this={fallback} aria-label="비교표 링크" type="text" readonly value={manual} onfocus={e => e.currentTarget.select()} />
	{/if}
</div>

<style>
	.share, .actions { display: flex; align-items: center; gap: var(--sp-2); }
	.share { flex-wrap: wrap; justify-content: space-between; padding: 12px 20px; border-top: var(--border-hair); }
	span { color: var(--text-muted); font-size: 13px; }
	input { width: 100%; min-width: 0; padding: 8px; font: inherit; color: var(--text-strong); border: var(--border-hair); border-radius: var(--r-2); }
	@media (max-width: 600px) {
		.share { padding: 10px 14px; }
		.actions { flex: 1 0 100%; }
		.actions :global(.eh-btn) { flex: 1; height: 40px; }
	}
</style>
