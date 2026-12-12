<script lang="ts">
	import { page } from '$app/state';
	import ToolsShell from '$lib/components/arena/ToolsShell.svelte';
	import PaceCalculator from '$lib/components/Tools/PaceCalculator.svelte';

	let { data } = $props();
</script>

<ToolsShell currentPath={page.url.pathname}>
	<div class="v-container tool-page">
		<PaceCalculator prefill={data.prefill} />
	</div>
</ToolsShell>

<style>
	.tool-page { padding-block: var(--sp-5) var(--sp-8); }
</style>
