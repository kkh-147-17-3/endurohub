<script lang="ts">
	import type { Snippet } from 'svelte';
	import { FilterChip } from '$lib/components/eh';
	import { filterFields, optionLabel, type FilterOptions, type Selection } from '$lib/race-filter-options';
	import RaceFilterField from './RaceFilterField.svelte';

	interface Props {
		options: FilterOptions;
		selected: Selection;
		period: string;
		periodActive: boolean;
		expanded: string | null;
		onchange: (changes: Partial<Selection>) => void;
		children: Snippet;
	}

	let { options, selected, period, periodActive, expanded = $bindable(), onchange, children }: Props = $props();
	const fields = $derived(filterFields(options, selected));

	function toggle(values: string[], value: string) {
		return values.includes(value) ? values.filter(item => item !== value) : [...values, value];
	}
</script>

<RaceFilterField field="period" label="개최 기간" value={period} active={periodActive} bind:expanded>
	{@render children()}
</RaceFilterField>
{#each fields as field (field.key)}
	{#if field.key !== 'distanceCategory' || field.options.length}
		{@const values = selected[field.key] ?? []}
		<RaceFilterField field={field.key} label={field.label} active={values.length > 0} bind:expanded
			value={values.map(value => optionLabel(field.options, value)).join(', ') || field.empty}>
			<div class="choices" class:regions={field.key === 'region'} role="group" aria-label={`${field.label} 복수 선택`}>
				<FilterChip selected={!values.length} onclick={() => onchange({ [field.key]: [] })}>{field.empty}</FilterChip>
				{#each field.options as option (option.value)}
					<FilterChip selected={values.includes(option.value)}
						onclick={() => onchange({ [field.key]: toggle(values, option.value) })}>{option.label}</FilterChip>
				{/each}
			</div>
		</RaceFilterField>
	{/if}
{/each}

<style>
	.choices { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: var(--sp-2); }
	.regions { grid-template-columns: repeat(4, minmax(0, 1fr)); }
	.choices :global(.eh-chip) {
		min-height: 44px; min-width: 0; justify-content: center; padding-inline: 4px;
		font-size: 14px; white-space: normal; word-break: keep-all;
	}
	@media (max-width: 359px) {
		.choices :global(.eh-chip) { font-size: 13px; }
	}
</style>
