<script lang="ts">
	import type { Snapshot } from '@sveltejs/kit';
	import { page } from '$app/state';
	import { untrack } from 'svelte';
	import RunningRecordInput from '$lib/components/Tools/RunningRecordInput.svelte';
	import ToolsShell from '$lib/components/arena/ToolsShell.svelte';
	import StatBlock from '$lib/components/eh/StatBlock.svelte';
	import { STD_DISTANCES, fmtPace, fmtTime, readRunningTime, timeFromVdot, vdot } from '$lib/tools';

	let { data } = $props();
	const pf = $derived(data.prefill);

	let km = $state(untrack(() => pf?.distKm ?? 21.0975));
	let time = $state(untrack(() => pf?.timeStr ?? '1:42:15'));

	let edited = $state(false);
	export const snapshot: Snapshot<{ km: number; time: string; edited: boolean }> = {
		capture: () => ({ km, time, edited }),
		restore: (saved) => { ({ km, time, edited } = saved); },
	};

	const reading = $derived(readRunningTime(time, km));
	const v = $derived(vdot(km, reading.seconds));
	const valid = $derived(Number.isFinite(v) && v > 0);
	const equivalents = $derived(valid ? STD_DISTANCES.map((d) => ({ ...d, sec: timeFromVdot(v, d.km) })) : []);
</script>

<ToolsShell currentPath={page.url.pathname}>
	<div class="v-container tool-page tool-layout">
		<RunningRecordInput bind:km bind:time bind:edited prefill={pf} label="최근 완주 기록"
			{reading} error={!valid ? '이 기록으로는 VDOT를 계산할 수 없습니다. 거리와 시간을 확인해 주세요.' : undefined}>
			<p class="tool-note">Daniels &amp; Gilbert 근사식을 적용합니다. <a href="https://support.vdoto2.com/v-o2-faq/" target="_blank" rel="noopener noreferrer">VDOT 공식 설명</a></p>
		</RunningRecordInput>

		<section class="eh-panel tool-panel" aria-labelledby="vdot-result">
			<h2 id="vdot-result" class="eh-h2">계산 결과</h2>
			{#if valid}
				<StatBlock label="VDOT" value={v.toFixed(1)} size="lg" accent />
				<p class="tool-note">입력한 {STD_DISTANCES.find((distance) => Math.abs(distance.km - km) < 0.01)?.label ?? `${km}km`} 완주 기록으로 계산한 수행 지수입니다.</p>
				<table class="tool-table">
					<caption class="eh-h3">같은 VDOT의 거리별 참고 기록</caption>
					<thead><tr><th scope="col">거리</th><th scope="col">동등 기록</th><th scope="col">평균 페이스</th></tr></thead>
					<tbody>
						{#each equivalents as result (result.code)}
							<tr class:basis={Math.abs(result.km - km) < 0.01}>
								<th scope="row">{result.label}</th>
								<td class="eh-data">{fmtTime(result.sec)}</td>
								<td class="eh-data">{fmtPace(result.sec / result.km)}/km</td>
							</tr>
						{/each}
					</tbody>
				</table>
				<p class="tool-note">동일한 지수가 나오는 기록을 역산한 참고값입니다. 거리별 훈련량, 코스, 날씨에 따라 실제 기록은 달라질 수 있습니다.</p>
			{:else}
				<p class="tool-empty">유효한 거리와 시간을 입력하면 VDOT와 참고 기록을 볼 수 있습니다.</p>
			{/if}
		</section>
	</div>
</ToolsShell>
