<script lang="ts">
	import { page } from '$app/state';
	import { untrack } from 'svelte';
	import RunningRecordInput from '$lib/components/Tools/RunningRecordInput.svelte';
	import ToolsShell from '$lib/components/arena/ToolsShell.svelte';
	import { STD_DISTANCES, fmtPace, fmtTime, parseTime, riegel } from '$lib/tools';

	let { data } = $props();
	const pf = $derived(data.prefill);

	let km = $state(untrack(() => pf?.distKm ?? 21.0975));
	let time = $state(untrack(() => pf?.timeStr ?? '1:42:15'));

	const sec = $derived(parseTime(time));
	const valid = $derived(Number.isFinite(sec) && sec > 0);
	const rows = $derived(
		STD_DISTANCES.map((d) => {
			const pred = valid ? riegel(sec, km, d.km) : NaN;
			return { ...d, pred, pace: d.km > 0 ? pred / d.km : NaN };
		}),
	);
</script>

<ToolsShell currentPath={page.url.pathname}>
	<div class="v-container tool-page tool-layout">
		<RunningRecordInput bind:km bind:time prefill={pf} label="기준 완주 기록"
			hint="시:분:초 또는 분:초로 입력하세요. 숫자만 입력하면 분으로 계산합니다."
			error={!valid ? '0보다 큰 시간을 입력해 주세요. 분과 초는 0–59 사이의 값으로 입력하세요.' : undefined}>
			<p class="tool-note">Riegel 공식(지수 1.06)을 적용합니다. 동일한 훈련 상태에서 평탄한 코스를 달린다고 가정합니다.</p>
		</RunningRecordInput>

		<section class="eh-panel tool-panel" aria-labelledby="prediction-result">
			<h2 id="prediction-result" class="eh-h2">거리별 예상 기록</h2>
			{#if valid}
				<table class="tool-table">
					<thead><tr><th scope="col">거리</th><th scope="col">예상 기록</th><th scope="col">평균 페이스</th></tr></thead>
					<tbody>
						{#each rows as row (row.code)}
							<tr>
								<th scope="row">{row.label}{#if Math.abs(row.km - km) < 0.01}<span class="tool-row-note">기준 거리</span>{/if}</th>
								<td class="eh-data">{fmtTime(row.pred)}</td>
								<td class="eh-data">{fmtPace(row.pace)}/km</td>
							</tr>
						{/each}
					</tbody>
				</table>
				<p class="tool-note">장거리 훈련량, 코스, 날씨에 따라 실제 결과는 달라질 수 있습니다. <a href="/tools/training-plan">공개 훈련 예제 보기</a></p>
			{:else}
				<p class="tool-empty">완주 기록을 입력하면 거리별 예상 기록을 볼 수 있습니다.</p>
			{/if}
		</section>
	</div>
</ToolsShell>
