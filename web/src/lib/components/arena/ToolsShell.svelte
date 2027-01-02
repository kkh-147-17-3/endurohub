<script lang="ts">
	import ShareMeta from '$lib/components/ShareMeta.svelte';
	import type { Snippet } from 'svelte';
	import '$lib/styles/tools.css';
	import Button from '$lib/components/eh/Button.svelte';
	import Tabs from '$lib/components/eh/Tabs.svelte';
	import ToolGuide from '$lib/components/Tools/ToolGuide.svelte';
	import { getToolPage } from '$lib/seo/tool-pages';

	interface Props {
		children: Snippet;
		currentPath: string;
		showPlanLink?: boolean;
	}

	let {
		children,
		currentPath,
		showPlanLink = true,
	}: Props = $props();

	const tool = $derived(getToolPage(currentPath));
	const isRacePlan = $derived(currentPath === '/tools/race-plan');
	const isGlossary = $derived(currentPath === '/running-terms');
	const tabs = [
		{ id: 'pace', label: '페이스 계산', href: '/tools/pace-calculator' },
		{ id: 'vo2', label: 'VDOT 계산기', href: '/tools/vo2max' },
		{ id: 'predict', label: '기록 예측', href: '/tools/race-predictor' },
		{ id: 'plan', label: '훈련 플랜', href: '/tools/training-plan' },
		{ id: 'race-plan', label: '구간표 만들기', href: '/tools/race-plan' },
		{ id: 'glossary', label: '용어 사전', href: '/running-terms' },
	];
</script>

<svelte:head>
	{#if tool}
		<title>{tool.title}</title>
		<meta name="description" content={tool.description} />
	{/if}
</svelte:head>

{#if tool}
	<ShareMeta title={tool.h1} description={tool.description} image="/images/og-{tool.slug}.png" />
{/if}

<div class="tools-shell">
	<div class="v-container tool-head" class:with-tabs={tool || isGlossary || isRacePlan}>
		<div class="eh-page-head">
			{#if tool || isGlossary || isRacePlan}<a href="/tools" class="back-link">‹ 러닝 도구</a>{/if}
			<div class="title-row">
				<h1 class="eh-h1">{tool?.h1 ?? (isGlossary ? '러닝 용어 사전' : isRacePlan ? '구간표 만들기' : '러닝 도구')}</h1>
				{#if showPlanLink && !isRacePlan}
					<Button href="/tools/race-plan" size="sm" variant="signal">구간표 만들기</Button>
				{/if}
			</div>
			{#if tool}<p class="intro">{tool.intro}</p>{:else if isGlossary}<p class="intro">마라톤과 러닝에서 자주 쓰이는 용어를 찾아보세요.</p>{/if}
		</div>
		{#if tool || isGlossary || isRacePlan}
			<Tabs mode="navigation" label="러닝 도구" items={tabs} activeId={tabs.find((tab) => tab.href === currentPath)?.id ?? ''} />
		{/if}
	</div>
	{@render children()}
	{#if tool}<ToolGuide {tool} />{/if}
</div>

<style>
	.tool-head { padding-top: var(--sp-8); }
	.title-row { display: flex; align-items: center; justify-content: space-between; flex-wrap: wrap; gap: var(--sp-3); }
	.title-row :global(.eh-btn) { min-height: 44px; }
	.with-tabs .eh-page-head { margin-block-end: var(--tab-section-gap); }
	.with-tabs + :global(.tool-page) { padding-block-start: var(--tab-section-gap); }
	.back-link { width: fit-content; color: var(--text-accent); font-size: 13px; font-weight: 700; }
	.back-link:hover { text-decoration: underline; }
	.intro { max-width: 68ch; }
	@media (max-width: 520px) {
		.tool-head :global(.eh-tabs) { --tab-inline-padding: var(--sp-2); }
		.tool-head :global(.eh-tab) { font-size: var(--text-caption); }
	}
	@media (max-width: 368px) {
		.tool-head :global(.eh-tabs) { --tab-inline-padding: var(--sp-1); gap: 0; }
	}
	@media (max-width: 340px) {
		.tool-head :global(.eh-tabs) { margin-inline: calc(-1 * var(--sp-2)); max-width: calc(100% + var(--sp-4)); }
	}
	@media (max-width: 768px) { .tool-head { padding-top: var(--sp-5); } }
</style>
