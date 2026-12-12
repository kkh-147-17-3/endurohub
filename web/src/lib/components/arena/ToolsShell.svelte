<script lang="ts">
	import type { Snippet } from 'svelte';
	import { page } from '$app/state';
	import '$lib/styles/tools.css';
	import Tabs from '$lib/components/eh/Tabs.svelte';
	import ToolGuide from '$lib/components/Tools/ToolGuide.svelte';
	import { getToolPage } from '$lib/seo/tool-pages';

	let {
		children,
		currentPath,
	}: {
		children: Snippet;
		currentPath: string;
	} = $props();

	const tool = $derived(getToolPage(currentPath));
	const isGlossary = $derived(currentPath === '/running-terms');
	const appUrl = $derived((page.data.appUrl || 'https://www.endurohub.kr').replace(/\/$/, ''));
	const ogImage = $derived(`${appUrl}/images/og-image.png`);
	const tabs = [
		{ id: 'pace', label: '페이스 계산', href: '/tools/pace-calculator' },
		{ id: 'vo2', label: 'VDOT', href: '/tools/vo2max' },
		{ id: 'predict', label: '기록 예측', href: '/tools/race-predictor' },
		{ id: 'plan', label: '훈련 플랜', href: '/tools/training-plan' },
		{ id: 'glossary', label: '용어 사전', href: '/running-terms' },
	];
</script>

<svelte:head>
	{#if tool}
		<title>{tool.title}</title>
		<meta name="description" content={tool.description} />
		<meta property="og:type" content="website" />
		<meta property="og:title" content={tool.title} />
		<meta property="og:description" content={tool.description} />
		<meta property="og:image" content={ogImage} />
		<meta property="og:image:width" content="1200" />
		<meta property="og:image:height" content="630" />
		<meta name="twitter:image" content={ogImage} />
	{/if}
</svelte:head>

<div class="tools-shell">
	<div class="v-container tool-head" class:with-tabs={tool || isGlossary}>
		<div class="eh-page-head">
			{#if tool || isGlossary}<a href="/tools" class="back-link">‹ 러닝 도구</a>{/if}
			<h1 class="eh-h1">{tool?.h1 ?? (isGlossary ? '러닝 용어 사전' : '러닝 도구')}</h1>
			{#if tool}<p class="intro">{tool.intro}</p>{:else if isGlossary}<p class="intro">마라톤과 러닝에서 자주 쓰이는 용어를 찾아보세요.</p>{/if}
		</div>
		{#if tool || isGlossary}
			<Tabs mode="navigation" label="러닝 도구" items={tabs} activeId={tabs.find((tab) => tab.href === currentPath)?.id ?? ''} />
		{/if}
	</div>
	{@render children()}
	{#if tool}<ToolGuide {tool} />{/if}
</div>

<style>
	.tool-head { padding-top: var(--sp-8); }
	.with-tabs .eh-page-head { margin-block-end: var(--tab-section-gap); }
	.with-tabs + :global(.tool-page) { padding-block-start: var(--tab-section-gap); }
	.back-link { width: fit-content; color: var(--text-accent); font-size: 13px; font-weight: 700; }
	.back-link:hover { text-decoration: underline; }
	.intro { max-width: 68ch; }
	@media (max-width: 800px) { .tool-head { padding-top: var(--sp-5); } }
</style>
