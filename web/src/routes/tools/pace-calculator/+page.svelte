<script lang="ts">
	import type { Snapshot } from '@sveltejs/kit';
	import { untrack } from 'svelte';
	import { fmtTime } from '$lib/tools';
	import { page } from '$app/state';
	import ToolsShell from '$lib/components/arena/ToolsShell.svelte';
	import PaceCalculator from '$lib/components/Tools/PaceCalculator.svelte';

	let { data } = $props();
	let target = $state(untrack(() => page.state.paceTarget));
	let km = $state(untrack(() => target?.km ?? data.prefill?.distKm ?? 21.0975));
	let time = $state(untrack(() => target ? fmtTime(target.seconds) : data.prefill?.timeStr ?? '1:42:15'));

	export const snapshot: Snapshot<{ target?: App.PageState['paceTarget']; km: number; time: string }> = {
		capture: () => ({ target, km, time }),
		restore: (saved) => { ({ target, km, time } = saved); },
	};
</script>

<ToolsShell currentPath={page.url.pathname}>
	<div class="v-container tool-page">
		<PaceCalculator prefill={data.prefill} {target} bind:km bind:time />
	</div>
</ToolsShell>

<style>
	.tool-page { padding-block: var(--sp-5) var(--sp-8); }
</style>
