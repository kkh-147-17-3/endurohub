<script lang="ts">
	import type { Snapshot } from '@sveltejs/kit';
	import { untrack } from 'svelte';
	import { page } from '$app/state';
	import ToolsShell from '$lib/components/arena/ToolsShell.svelte';
	import PaceCalculator from '$lib/components/Tools/PaceCalculator.svelte';

	let { data } = $props();
	let target = $state(untrack(() => page.state.paceTarget));
	export const snapshot: Snapshot<App.PageState['paceTarget']> = {
		capture: () => target,
		restore: (saved) => { target = saved; },
	};
</script>

<ToolsShell currentPath={page.url.pathname}>
	<div class="v-container tool-page">
		{#key target}
			<PaceCalculator prefill={data.prefill} {target} />
		{/key}
	</div>
</ToolsShell>

<style>
	.tool-page { padding-block: var(--sp-5) var(--sp-8); }
</style>
