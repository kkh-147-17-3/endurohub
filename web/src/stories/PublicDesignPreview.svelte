<script lang="ts">
	import YearSchedule from '$lib/components/races/YearSchedule.svelte';
	import PaceCalculator from '$lib/components/Tools/PaceCalculator.svelte';
	import ToolsHub from '../routes/tools/+page.svelte';
	import PaceCalculatorPage from '../routes/tools/pace-calculator/+page.svelte';
	import VdotCalculator from '../routes/tools/vo2max/+page.svelte';
	import RacePredictor from '../routes/tools/race-predictor/+page.svelte';
	import TrainingPlan from '../routes/tools/training-plan/+page.svelte';
	import RunningGlossary from '../routes/running-terms/+page.svelte';
	import currentComponents from '$lib/styles/eh-components.css?raw';
	import { createPublicTrainingExample } from '$lib/tools/public-training-example';
	import { calendarProps } from './fixtures';

	let { view }: { view: 'year' | 'tools' | 'pace' | 'pace-page' | 'vdot' | 'predictor' | 'plan' | 'glossary' } = $props();

	const layoutData = {
		appName: '엔듀로허브',
		appUrl: 'https://www.endurohub.kr',
		currentYear: 2026,
		currentMonth: 11,
		kakaoJsKey: '',
		naverMapClientId: '',
		googleAnalyticsId: '',
		feedbackFormUrl: '',
		isAdmin: false,
		user: null,
		popup: null
	};
	const calculatorData = { ...layoutData, prefill: null };
	const planData = {
		...calculatorData,
		goalRaces: [],
		signedIn: false,
		publicExample: createPublicTrainingExample('2026-11-07')
	};
</script>

{@html `<style data-public-preview>${currentComponents}</style>`}

<div class="eh-public">
	{#if view === 'year'}
		<YearSchedule year={2026} referenceDate="2026-11-07" racesByMonth={{ '11': Object.values(calendarProps.racesGrouped).flat() }} />
	{:else if view === 'tools'}
		<ToolsHub />
	{:else if view === 'pace'}
		<div class="v-container eh-page"><PaceCalculator compact /></div>
	{:else if view === 'pace-page'}
		<PaceCalculatorPage data={calculatorData} />
	{:else if view === 'vdot'}
		<VdotCalculator data={calculatorData} />
	{:else if view === 'predictor'}
		<RacePredictor data={calculatorData} />
	{:else if view === 'plan'}
		<TrainingPlan data={planData} />
	{:else}
		<RunningGlossary data={layoutData} />
	{/if}
</div>
