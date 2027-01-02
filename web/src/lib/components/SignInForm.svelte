<script lang="ts">
	import type { Snippet } from 'svelte';
	import { authReturnPath } from '$lib/auth-return';

	interface Props {
		returnTo: string;
		children: Snippet;
	}

	let { returnTo, children }: Props = $props();
	const next = $derived(authReturnPath(returnTo));
</script>

<!-- Only construct the return URL on submission, including when JavaScript is unavailable. -->
<form method="GET" action="/auth/login">
	{#if next !== '/'}
		<input type="hidden" name="next" value={next} />
	{/if}
	{@render children()}
</form>
