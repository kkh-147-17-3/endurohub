<script lang="ts">
	import { FilterChip } from '$lib/components/eh';
	import RunningTimeField from './RunningTimeField.svelte';
	import Prefill from '$lib/components/eh/Prefill.svelte';
	import { STD_DISTANCES, type RunningTime, type RecordPrefill } from '$lib/tools';
	import type { Snippet } from 'svelte';

	interface Props {
		km: number;
		time: string;
		heading?: string;
		label: string;
		reading: RunningTime;
		edited?: boolean;
		error?: string;
		prefill: RecordPrefill | null;
		children?: Snippet;
	}

	let {
		km = $bindable(),
		time = $bindable(),
		heading = '기준 기록',
		label,
		reading,
		edited = $bindable(false),
		error,
		prefill,
		children
	}: Props = $props();

	const id = $props.id();
</script>

<section class="eh-panel tool-panel" aria-labelledby={`${id}-title`}>
	<div class="tool-stack">
		<h2 id={`${id}-title`} class="eh-h2">{heading}</h2>
		{#if edited}
			<p class="tool-note">직접 입력한 기록입니다.</p>
		{:else if !prefill}
			<p class="tool-note">예시 값입니다. 내 거리와 시간으로 바꿔보세요.</p>
		{/if}
	</div>

	<fieldset class="tool-stack">
		<legend class="eh-field__label">거리</legend>
		<div class="tool-options distances">
			{#each STD_DISTANCES as distance (distance.code)}
				<FilterChip selected={Math.abs(km - distance.km) < 0.01} onclick={() => { km = distance.km; edited = true; }}>{distance.label}</FilterChip>
			{/each}
		</div>
	</fieldset>

	<RunningTimeField {label} bind:time {reading} {error} onedit={() => (edited = true)} />
	{#if prefill}
		<Prefill label={prefill.label} onApply={() => { km = prefill.distKm; time = prefill.timeStr; edited = false; }} />
	{/if}
	{@render children?.()}
</section>

<style>
	fieldset { min-width: 0; }
	legend { margin-bottom: var(--field-gap); }
</style>
