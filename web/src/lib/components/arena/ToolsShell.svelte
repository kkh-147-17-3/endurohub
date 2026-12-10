<script lang="ts">
	import type { Snippet } from 'svelte';
	import { page } from '$app/stores';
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
	const appUrl = $derived(($page.data.appUrl || 'https://www.endurohub.kr').replace(/\/$/, ''));
	const ogImage = $derived(`${appUrl}/images/og-image.png`);
	const tabs = [
		{ id: 'pace', label: '페이스 계산', href: '/tools/pace-calculator' },
		{ id: 'vo2', label: 'VDOT', href: '/tools/vo2max' },
		{ id: 'predict', label: '기록 예측', href: '/tools/race-predictor' },
		{ id: 'plan', label: '트레이닝 플랜', href: '/tools/training-plan' },
	];
	const activeId = $derived(tabs.find((t) => t.href === currentPath)?.id ?? '');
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
	<div class="v-container tool-head">
		<div class="eh-page-head">
			{#if tool}<a href="/tools" class="back-link">‹ 러닝 도구</a>{/if}
			<h1 class="eh-h1">{tool?.h1 ?? '러닝 도구'}</h1>
			{#if tool}<p class="intro">{tool.intro}</p>{/if}
		</div>
		{#if tool}
			<div class="tabs-wrap"><Tabs items={tabs} {activeId} /></div>
		{/if}
	</div>
	{@render children()}
	{#if tool}<ToolGuide {tool} />{/if}
</div>

<style>
	.tool-head { padding-top: var(--sp-8); }
	.back-link { width: fit-content; color: var(--text-accent); font-size: 13px; font-weight: 700; }
	.back-link:hover { text-decoration: underline; }
	.intro { max-width: 68ch; }
	.tabs-wrap :global(.eh-tabs) { overflow-x: visible; flex-wrap: wrap; }
	.tabs-wrap :global(.eh-tab) { padding: 9px 12px; }
	@media (max-width: 800px) { .tool-head { padding-top: var(--sp-5); } }
</style>
