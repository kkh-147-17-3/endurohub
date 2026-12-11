<script lang="ts">
	import type { Snippet } from 'svelte';
	import { page } from '$app/state';
	import '$lib/styles/tools.css';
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
	<div class="v-container tool-head">
		<div class="eh-page-head">
			{#if tool || isGlossary}<a href="/tools" class="back-link">‹ 러닝 도구</a>{/if}
			<h1 class="eh-h1">{tool?.h1 ?? (isGlossary ? '러닝 용어 사전' : '러닝 도구')}</h1>
			{#if tool}<p class="intro">{tool.intro}</p>{:else if isGlossary}<p class="intro">마라톤과 러닝에서 자주 쓰이는 용어를 찾아보세요.</p>{/if}
		</div>
		{#if tool || isGlossary}
			<nav class="eh-tabs tool-tabs" aria-label="러닝 도구">
				{#each tabs as tab (tab.id)}
					<a class="eh-tab" class:eh-tab--on={tab.href === currentPath}
						aria-current={tab.href === currentPath ? 'page' : undefined} href={tab.href}>{tab.label}</a>
				{/each}
			</nav>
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
	.tool-tabs { gap: var(--sp-2); overflow-x: visible; flex-wrap: wrap; }
	.tool-tabs > a { min-height: 40px; padding: 9px var(--sp-2); }
	@media (max-width: 800px) { .tool-head { padding-top: var(--sp-5); } }
	@media (max-width: 540px) {
		.tool-tabs { display: grid; grid-template-columns: repeat(5, minmax(0, 1fr)); gap: var(--sp-1); }
		.tool-tabs > a {
			display: grid; place-items: center; min-height: 44px; padding: 6px 2px;
			font-size: var(--text-caption); text-align: center; white-space: normal; word-break: keep-all;
		}
	}
</style>
