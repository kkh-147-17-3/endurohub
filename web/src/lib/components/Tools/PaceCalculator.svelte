<script lang="ts">
	import '$lib/styles/tools.css';
	import { goto } from '$app/navigation';
	import Button from '$lib/components/eh/Button.svelte';
	import { FilterChip, StatBlock } from '$lib/components/eh';
	import RunningTimeField from './RunningTimeField.svelte';
	import Prefill from '$lib/components/eh/Prefill.svelte';
	import { STD_DISTANCES, fmtPace, fmtTime, readPaceTime, durationLabel, type PaceTarget, type RecordPrefill } from '$lib/tools';

	interface Props {
		km?: number;
		time?: string;
		target?: PaceTarget;
		prefill?: RecordPrefill | null;
		compact?: boolean;
	}

	let { prefill = null, compact = false, target, km = $bindable(10), time = $bindable('50:00') }: Props = $props();

	let submitted = $state(false);
	const reading = $derived(readPaceTime(time, km, target));
	const sec = $derived(reading.seconds);
	const valid = $derived(Number.isFinite(sec));
	const showResult = $derived(!compact || valid);
	const fromPrediction = $derived(target && target.km === km && target.seconds === sec);
	const pace = $derived(valid ? sec / km : NaN);
	const speed = $derived(valid ? km / (sec / 3600) : NaN);
	const distanceLabel = $derived(STD_DISTANCES.find((distance) => Math.abs(distance.km - km) < 0.01)?.label ?? `${km}km`);
	const splits = $derived(
		valid ? [5, 10, 15, 20, 21.0975, 25, 30, 35, 40, 42.195]
			.filter((mark) => mark <= km + 0.01)
			.map((mark) => ({ at: mark, clock: pace * mark })) : []
	);
</script>

<section class="pace-calculator" class:compact aria-label="페이스 계산기">
	<form class="eh-panel tool-panel" onsubmit={(event) => {
		event.preventDefault();
		submitted = true;
	}}>
		<h2 class="eh-h2">{compact ? '페이스 계산기' : '목표 기록'}</h2>
		{#if target}
			<p class="tool-note">
				{target.sourceKm === target.km ? '기준 기록' : '예측 기준'}
				{STD_DISTANCES.find((d) => d.km === target.sourceKm)?.label ?? `${target.sourceKm}km`}
				{durationLabel(target.sourceSeconds)}
				{#if !fromPrediction}
					<button type="button" class="restore" onclick={() => {
						km = target.km;
						time = fmtTime(target.seconds);
					}}>원래 목표로 복원</button>
				{/if}
			</p>
		{/if}
		<fieldset>
			<legend class="eh-field__label">거리</legend>
			<div class="tool-options distances">
				{#each STD_DISTANCES as distance (distance.code)}
					<FilterChip selected={Math.abs(km - distance.km) < 0.01} onclick={() => { km = distance.km; submitted = false; }}>{distance.label}</FilterChip>
				{/each}
			</div>
		</fieldset>
		<RunningTimeField label="목표 완주 시간" bind:time {reading} {compact} bind:submitted />
		{#if prefill}
			<Prefill label={prefill.label} onApply={() => { km = prefill.distKm; time = prefill.timeStr; }} />
		{/if}
	</form>

	{#if showResult}
		<section class="eh-panel tool-panel" aria-label="페이스 계산 결과" aria-live="polite">
			<div class="result-heading">
				<h2 class="eh-h2">계산 결과</h2>
				{#if valid}<p class="tool-note">{distanceLabel} 목표 기록 {durationLabel(sec)}</p>{/if}
			</div>
			{#if valid}
				<div class="metrics">
					<StatBlock label="목표 페이스 / km" value={fmtPace(pace)} size="lg" accent />
					<StatBlock label="평균 속도" value={speed.toFixed(1)} unit="km/h" size="md" />
				</div>
				{#if splits.length}
					<table class="tool-table">
						<thead><tr><th scope="col">거리</th><th scope="col">누적 통과 시간</th></tr></thead>
						<tbody>
							{#each splits as split (split.at)}
								<tr class:finish={Math.abs(split.at - km) < 0.01}>
									<th scope="row">{split.at === 21.0975 ? '하프' : split.at === 42.195 ? '풀코스' : `${split.at} km`}</th>
									<td class="eh-data">{fmtTime(split.clock)}</td>
								</tr>
							{/each}
						</tbody>
					</table>
				{/if}
				<Button variant="secondary" onclick={() => goto('/tools/race-plan', {
					state: { planGoal: { km, seconds: sec } }
				})}>이 기록으로 구간표 만들기</Button>
			{:else}
				<p class="tool-empty">목표 시간을 입력하면 페이스와 통과 시간을 확인할 수 있습니다.</p>
			{/if}
		</section>
	{/if}
</section>

<style>
	.pace-calculator { display: grid; gap: var(--sp-5); align-items: start; }
	fieldset { min-width: 0; }
	.restore { margin-left: 6px; color: var(--text-accent); text-decoration: underline; cursor: pointer; }
	legend { margin-bottom: var(--field-gap); }
	.result-heading { display: flex; flex-wrap: wrap; align-items: baseline; gap: var(--field-gap) var(--sp-3); }
	.metrics { display: flex; flex-wrap: wrap; align-items: flex-end; gap: var(--sp-4) var(--sp-6); }
	@media (min-width: 900px) {
		.pace-calculator { grid-template-columns: minmax(0, 1fr) minmax(0, 1.55fr); }
	}
</style>
