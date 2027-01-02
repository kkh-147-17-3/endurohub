<script lang="ts">
	import type { LayoutData } from '../routes/$types';
	import { createPublicTrainingExample } from '$lib/tools/public-training-example';
	import ToolsHub from '../routes/tools/+page.svelte';
	import PaceCalculator from '../routes/tools/pace-calculator/+page.svelte';
	import VdotCalculator from '../routes/tools/vo2max/+page.svelte';
	import RacePredictor from '../routes/tools/race-predictor/+page.svelte';
	import TrainingPlan from '../routes/tools/training-plan/+page.svelte';
	import RunningGlossary from '../routes/running-terms/+page.svelte';

	interface Props {
		path: string;
		layout: LayoutData;
		referenceDate: string;
	}

	let { path, layout, referenceDate }: Props = $props();
	const calculator = $derived({ ...layout, prefill: null });
	const training = $derived({
		...calculator, signedIn: !!layout.user, underReview: false, unavailable: false,
		goalRaces: layout.user ? [{ id: 'spring-goal-marathon', name: '봄빛 풀코스 마라톤', date: '2027-04-03', distKm: 42.195 }] : [],
		publicExample: createPublicTrainingExample(referenceDate)
	});
</script>

{#if path === '/tools/pace-calculator'}
	<PaceCalculator data={calculator} />
{:else if path === '/tools/vo2max'}
	<VdotCalculator data={calculator} />
{:else if path === '/tools/race-predictor'}
	<RacePredictor data={calculator} />
{:else if path === '/tools/training-plan'}
	<TrainingPlan data={training} />
{:else if path === '/running-terms'}
	<RunningGlossary data={layout} />
{:else}
	<ToolsHub />
{/if}
