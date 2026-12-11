<script lang="ts">
	import { untrack } from 'svelte';
	import '$lib/styles/tools.css';
	import { Button, Field, FilterChip, StatBlock } from '$lib/components/eh';
	import Prefill from '$lib/components/eh/Prefill.svelte';
	import { STD_DISTANCES, fmtPace, fmtTime, parseTime, type RecordPrefill } from '$lib/tools';

	let { prefill = null, compact = false }: {
		prefill?: RecordPrefill | null;
		compact?: boolean;
	} = $props();

	let km = $state(untrack(() => prefill?.distKm ?? (compact ? 10 : 21.0975)));
	let time = $state(untrack(() => prefill?.timeStr ?? (compact ? '50:00' : '1:42:15')));
	let submitted = $state(false);
	const showResult = $derived(!compact || submitted);
	const sec = $derived(parseTime(time));
	const valid = $derived(Number.isFinite(sec) && sec > 0 && Number.isFinite(km) && km > 0);
	const showError = $derived(showResult && !valid);
	const pace = $derived(valid ? sec / km : NaN);
	const speed = $derived(valid ? km / (sec / 3600) : NaN);
	const distanceLabel = $derived(STD_DISTANCES.find((distance) => Math.abs(distance.km - km) < 0.01)?.label ?? km + 'km');
	const splits = $derived(
		valid ? [5, 10, 15, 20, 21.0975, 25, 30, 35, 40, 42.195]
			.filter((mark) => mark <= km + 0.01)
			.map((mark) => ({ at: mark, clock: pace * mark })) : []
	);
	const formId = $props.id();
</script>

<section class="pace-calculator" class:compact aria-label="페이스 계산기">
	<form class="eh-panel tool-panel" onsubmit={(event) => {
		event.preventDefault();
		submitted = true;
	}}>
		<h2 class="eh-h2">{compact ? '페이스 계산기' : '목표 기록'}</h2>
		<fieldset>
			<legend class="eh-field__label">거리</legend>
			<div class="tool-options">
				{#each STD_DISTANCES as distance (distance.code)}
					<FilterChip selected={Math.abs(km - distance.km) < 0.01} onclick={() => { km = distance.km; submitted = false; }}>{distance.label}</FilterChip>
				{/each}
			</div>
		</fieldset>
		<div class="time-field">
			<div class="time-row">
				<Field label="목표 완주 시간" placeholder="예: 1:45:00" bind:value={time} aria-describedby={formId + '-hint' + (showError ? ' ' + formId + '-error' : '')} aria-invalid={showError} error={showError} oninput={() => (submitted = false)} />
				{#if compact}<Button type="submit" variant="signal">페이스 계산</Button>{/if}
			</div>
			<p class="tool-note" id={formId + '-hint'}>50분은 50:00, 1시간 45분은 1:45:00으로 입력하세요.</p>
			{#if showError}<p class="tool-error" id={formId + '-error'} role="status">0보다 큰 시간을 입력해 주세요. 분·초 칸은 0–59까지 사용할 수 있습니다.</p>{/if}
		</div>
		{#if prefill}
			<Prefill label={prefill.label} onApply={() => { km = prefill.distKm; time = prefill.timeStr; }} />
		{/if}
	</form>

	{#if showResult}
		<section class="eh-panel tool-panel" aria-label="페이스 계산 결과" aria-live="polite">
			<h2 class="eh-h2">계산 결과</h2>
			{#if valid}
				<div class="metrics">
					<StatBlock label="목표 페이스 / km" value={fmtPace(pace)} size="lg" accent />
					<StatBlock label="평균 속도" value={speed.toFixed(1)} unit="km/h" size="md" />
					<StatBlock label="거리" value={distanceLabel} size="md" />
				</div>
				{#if splits.length}
					<table class="tool-table">
						<thead><tr><th scope="col">거리</th><th scope="col">누적 통과 시간</th></tr></thead>
						<tbody>
							{#each splits as split (split.at)}
								<tr>
									<th scope="row">{split.at === 21.0975 ? '하프' : split.at === 42.195 ? '풀코스' : split.at + ' km'}</th>
									<td class="eh-data">{fmtTime(split.clock)}</td>
								</tr>
							{/each}
						</tbody>
					</table>
				{/if}
			{:else}
				<p class="tool-empty">목표 시간을 입력하면 페이스와 통과 시간을 확인할 수 있습니다.</p>
			{/if}
		</section>
	{/if}
</section>

<style>
	.pace-calculator { display: grid; gap: var(--sp-5); align-items: start; }
	fieldset { min-width: 0; }
	legend { margin-bottom: var(--field-gap); }
	.metrics { display: flex; flex-wrap: wrap; align-items: flex-end; gap: var(--sp-4) var(--sp-6); }
	.time-row { display: grid; gap: var(--sp-2); }
	.compact .time-row { grid-template-columns: minmax(0, 300px) auto; justify-content: start; align-items: end; }
	.time-row :global(.eh-input) { min-width: 0; }
	.time-field { display: grid; gap: var(--value-gap); }
	@media (min-width: 900px) {
		.pace-calculator:not(.compact) { grid-template-columns: minmax(0, 1fr) minmax(0, 1.55fr); }
	}
	@media (max-width: 440px) {
		.compact .time-row { grid-template-columns: minmax(0, 1fr) auto; }
		.time-row :global(.eh-btn) { padding-inline: 12px; }
	}
</style>
