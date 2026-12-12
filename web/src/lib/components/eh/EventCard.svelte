<script lang="ts">
	import Badge from './Badge.svelte';
	import { SPORT_META, type DsSport, type DsBadgeStatus } from './meta';

	export type Spec = { label: string; value: string; accent?: boolean };

	let {
		variant = 'tile',
		sport = 'run',
		showSport = true,
		title,
		date,
		location = '',
		status = 'open',
		statusLabel = undefined,
		note = undefined,
		image = undefined,
		specs = [],
		href = undefined,
		onclick = undefined
	}: {
		variant?: 'tile' | 'row';
		sport?: DsSport;
		showSport?: boolean;
		title: string;
		date: string;
		location?: string;
		status?: DsBadgeStatus;
		statusLabel?: string;
		note?: string;
		image?: string | null;
		specs?: Spec[];
		href?: string;
		onclick?: (e: MouseEvent) => void;
	} = $props();

	const tag = $derived(href ? 'a' : onclick ? 'button' : 'article');
	const cardImage = $derived(variant === 'tile' ? image : null);
</script>

{#snippet registrationStatus()}
	{#if statusLabel}
		<Badge {status}>{statusLabel}</Badge>
	{:else}
		<Badge {status} />
	{/if}
{/snippet}

<svelte:element
	this={tag}
	class="eh-event {variant === 'row' ? 'eh-event--row' : ''}"
	href={href}
	type={tag === 'button' ? 'button' : undefined}
	{onclick}
>
	{#if cardImage}
		<div class="eh-event__photo">
			{@render registrationStatus()}
			<img src={cardImage} alt="" />
		</div>
	{/if}
	<div class="eh-event__body">
		<div class="eh-event__main">
			<div class="eh-event__headline">
				<h3 class="eh-event__title">{title}</h3>
				{#if !cardImage}{@render registrationStatus()}{/if}
			</div>
			<div class="eh-event__meta">
				<span class="eh-data">{date}</span>
				{#if location}<span>{location}</span>{/if}
				{#if showSport}<span>{(SPORT_META[sport] ?? SPORT_META.run).ko}</span>{/if}
			</div>
			{#if note}<p class="eh-event__note">{note}</p>{/if}
		</div>
		{#if specs.length}
			<div class="eh-event__specs">
				{#each specs as spec}
					<span class="eh-data" class:accent={spec.accent}><span class="sr-only">{spec.label} </span>{spec.value}</span>
				{/each}
			</div>
		{/if}
	</div>
</svelte:element>
