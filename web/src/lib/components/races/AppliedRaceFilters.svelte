<script lang="ts">
	import { filterFields, optionLabel, type FilterOptions, type Selection } from '$lib/race-filter-options';
	import RemoveFilter from './RemoveFilter.svelte';

	interface Props {
		options: FilterOptions;
		selected: Selection;
		fallback: HTMLElement | undefined;
		onchange: (changes: Partial<Selection>) => Promise<void>;
	}

	let { options, selected, fallback, onchange }: Props = $props();
	const fields = $derived(filterFields(options, selected));
</script>

{#each fields as field (field.key)}
	{@const values = selected[field.key] ?? []}
	{#each new Set(values) as value (value)}
		<RemoveFilter label={optionLabel(field.options, value)} {fallback}
			onremove={() => onchange({ [field.key]: values.filter(item => item !== value) })} />
	{/each}
{/each}
