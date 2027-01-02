<script lang="ts">
	import type { Snippet } from 'svelte';
	import { BADGE_LABELS, type DsBadgeStatus } from './meta';

	interface Props {
		status?: DsBadgeStatus;
		children?: Snippet;
	}

	let {
		status = 'open',
		children
	}: Props = $props();
</script>

<span class="eh-badge eh-badge--{status}">
	{#if children}{@render children()}{:else}{BADGE_LABELS[status]}{/if}
</span>
