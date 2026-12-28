<script lang="ts">
	import type { Snapshot } from '@sveltejs/kit';
	import { goto } from '$app/navigation';
	import { page } from '$app/state';
	import { untrack } from 'svelte';
	import RunningRecordInput from '$lib/components/Tools/RunningRecordInput.svelte';
	import ToolsShell from '$lib/components/arena/ToolsShell.svelte';
	import Button from '$lib/components/eh/Button.svelte';
	import { STD_DISTANCES, fmtPace, fmtTime, paceTarget, readRunningTime, type PaceTarget } from '$lib/tools';

	let { data } = $props();
	const pf = $derived(data.prefill);

	let km = $state(untrack(() => pf?.distKm ?? 21.0975));
	let time = $state(untrack(() => pf?.timeStr ?? '1:42:15'));

	let edited = $state(false);
	const reading = $derived(readRunningTime(time, km));
	const rows = $derived(reading.error ? [] : STD_DISTANCES.map((distance) => ({
		...distance, target: paceTarget(km, reading.seconds, distance.km),
	})));

	// Keep the original input with this history entry, separate from any goal edits.
	export const snapshot: Snapshot<{ km: number; time: string; edited: boolean }> = {
		capture: () => ({ km, time, edited }),
		restore: (saved) => { ({ km, time, edited } = saved); },
	};

	function showSplits(target: PaceTarget) {
		// Avoid sending a personal record in the URL or analytics.
		void goto('/tools/pace-calculator', { state: { paceTarget: target } });
	}
</script>

<ToolsShell currentPath={page.url.pathname} showPlanLink={false}>
	<div class="v-container tool-page tool-layout">
		<RunningRecordInput bind:km bind:time bind:edited {reading} prefill={pf} label="기준 완주 기록">
			<p class="tool-note">Riegel 공식(지수 1.06)을 적용합니다. 동일한 훈련 상태에서 평탄한 코스를 달린다고 가정합니다.</p>
		</RunningRecordInput>

		<section class="eh-panel tool-panel" aria-labelledby="prediction-result">
			<div class="result-head">
				<h2 id="prediction-result" class="eh-h2">거리별 예상 기록</h2>
				{#if rows.length}
					<Button href="/tools/race-plan" size="sm" variant="secondary">구간표 만들기</Button>
				{/if}
			</div>
			{#if rows.length}
				<table class="tool-table">
					<thead><tr><th scope="col">거리</th><th scope="col">예상 기록</th><th scope="col">페이스/km</th><th scope="col">구간표</th></tr></thead>
					<tbody>
						{#each rows as row (row.code)}
							{@const basis = Math.abs(row.km - km) < 0.01}
							<tr class:basis>
								<th scope="row">{row.label}{#if basis}<span class="tool-row-note">기준 거리</span>{/if}</th>
								<td class="eh-data">{fmtTime(row.target.seconds)}</td>
								<td class="eh-data">{fmtPace(row.target.seconds / row.km)}</td>
								<td><button class="splits" type="button" aria-label={row.label + ' 구간표 보기'}
									onclick={() => showSplits(row.target)}>보기</button></td>
							</tr>
						{/each}
					</tbody>
				</table>
				<p class="tool-note">장거리 훈련량, 코스, 날씨에 따라 실제 결과는 달라질 수 있습니다. <a href="/tools/training-plan">훈련 플랜 보기</a></p>
			{:else}
				<p class="tool-empty">완주 기록을 입력하면 거리별 예상 기록을 볼 수 있습니다.</p>
			{/if}
		</section>
	</div>
</ToolsShell>

<style>
	.result-head { display: flex; align-items: center; justify-content: space-between; gap: var(--sp-2); flex-wrap: wrap; }
	.result-head h2 { margin: 0; }
	.result-head :global(.eh-btn) { min-height: 40px; }
	.splits {
		min-height: 36px;
		min-width: 46px;
		padding-inline: var(--sp-2);
		font-size: var(--text-body-sm);
		font-weight: var(--w-strong);
		color: var(--text-accent);
		background: var(--accent-tint);
		border-radius: var(--r-2);
		cursor: pointer;
	}
	.splits:hover { text-decoration: underline; }
	.tool-table td { padding-block: var(--sp-2); }
	@media (max-width: 400px) {
		.tool-table :is(th, td) { padding-inline: var(--sp-1); }
		.tool-table th:first-child { padding-left: 0; }
		.tool-table :is(th, td):last-child { padding-right: 0; }
	}
</style>
