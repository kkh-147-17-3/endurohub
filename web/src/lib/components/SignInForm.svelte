<script lang="ts">
	import type { Snippet } from 'svelte';
	import { authReturnPath } from '$lib/auth-return';

	let { returnTo, children }: { returnTo: string; children: Snippet } = $props();
	const next = $derived(authReturnPath(returnTo));
</script>

<!-- Only construct the return URL on submission, including when JavaScript is unavailable. -->
<form method="GET" action="/auth/login">
	{#if next !== '/'}
		<input type="hidden" name="next" value={next} />
	{/if}
	{@render children()}
</form>
