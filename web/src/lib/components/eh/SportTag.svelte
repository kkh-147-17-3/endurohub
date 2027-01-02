<script lang="ts">
	import type { Snippet } from 'svelte';
	import { SPORT_META, type DsSport } from './meta';

	interface Props {
		sport?: DsSport;
		muted?: boolean;
		children?: Snippet;
	}

	let {
		sport = 'run',
		muted = false,
		children
	}: Props = $props();

	const meta = $derived(SPORT_META[sport] ?? SPORT_META.run);
</script>

<span class="eh-sport {muted ? 'eh-sport--muted' : ''}">
	{#if children}{@render children()}{:else}{meta.label}{/if}
</span>
