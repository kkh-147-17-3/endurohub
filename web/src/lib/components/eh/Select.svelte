<script lang="ts">
	type Option = string | { value: string; label: string };

	let {
		label = undefined,
		options = [],
		value = $bindable(''),
		disabled = false,
		name = undefined,
		ariaLabel = undefined,
		accent = false,
		onchange = undefined
	}: {
		label?: string;
		options?: Option[];
		value?: string;
		disabled?: boolean;
		name?: string;
		ariaLabel?: string;
		accent?: boolean;
		onchange?: (e: Event) => void;
	} = $props();

	const selectId = $props.id();
	const normalized = $derived(
		options.map((o) => (typeof o === 'string' ? { value: o, label: o } : o))
	);
</script>

<div class="eh-select-wrap">
	{#if label}<label class="eh-field__label" for={selectId}>{label}</label>{/if}
	<span class="eh-select-control">
		<select id={selectId} class="eh-select" class:eh-select--accent={accent} aria-label={ariaLabel} {name} {disabled} bind:value {onchange}>
			{#each normalized as opt}
				<option value={opt.value}>{opt.label}</option>
			{/each}
		</select>
		<svg class="eh-select-wrap__chev" aria-hidden="true" width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round">
			<path d="m6 9 6 6 6-6" />
		</svg>
	</span>
</div>
