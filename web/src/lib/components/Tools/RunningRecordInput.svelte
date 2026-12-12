<script lang="ts">
	import { Field, FilterChip } from '$lib/components/eh';
	import Prefill from '$lib/components/eh/Prefill.svelte';
	import { STD_DISTANCES, type RecordPrefill } from '$lib/tools';
	import type { Snippet } from 'svelte';

	let {
		km = $bindable(),
		time = $bindable(),
		heading = '기준 기록',
		label,
		hint,
		error,
		prefill,
		children
	}: {
		km: number;
		time: string;
		heading?: string;
		label: string;
		hint: string;
		error?: string;
		prefill: RecordPrefill | null;
		children?: Snippet;
	} = $props();

	const id = $props.id();
</script>

<section class="eh-panel tool-panel" aria-labelledby={id + '-title'}>
	<div class="tool-stack">
		<h2 id={id + '-title'} class="eh-h2">{heading}</h2>
		{#if !prefill}<p class="tool-note">예시 값입니다. 내 거리와 시간으로 바꿔보세요.</p>{/if}
	</div>

	<fieldset class="tool-stack">
		<legend class="eh-field__label">거리</legend>
		<div class="tool-options">
			{#each STD_DISTANCES as distance (distance.code)}
				<FilterChip selected={Math.abs(km - distance.km) < 0.01} onclick={() => (km = distance.km)}>{distance.label}</FilterChip>
			{/each}
		</div>
	</fieldset>

	<div class="time-field">
		<Field {label} placeholder="예: 1:42:15" bind:value={time} error={!!error}
			aria-invalid={!!error} aria-describedby={id + '-hint' + (error ? ' ' + id + '-error' : '')} />
		<p class="tool-note" id={id + '-hint'}>{hint}</p>
		{#if error}<p class="tool-error" id={id + '-error'} role="status">{error}</p>{/if}
	</div>
	{#if prefill}
		<Prefill label={prefill.label} onApply={() => { km = prefill.distKm; time = prefill.timeStr; }} />
	{/if}
	{@render children?.()}
</section>

<style>
	fieldset { min-width: 0; }
	legend { margin-bottom: var(--field-gap); }
	.time-field { display: grid; gap: var(--value-gap); min-width: 0; }
</style>
