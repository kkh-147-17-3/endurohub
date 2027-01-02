<script lang="ts">
	import ShareMeta from '$lib/components/ShareMeta.svelte';
	import ToolsShell from '$lib/components/arena/ToolsShell.svelte';
	import PaceCalculator from '$lib/components/Tools/PaceCalculator.svelte';

	const tools = [
		{ href: '/tools/race-plan', title: '구간표 만들기', description: '대회를 선택해 목표 기록에 맞는 구간별 통과 시각을 확인합니다.' },
		{ href: '/races?compare=1', title: '대회 비교', description: '종목에 관계없이 대회 2~3개의 일정, 참가비, 코스와 접수 마감을 비교합니다.' },
		{ href: '/tools/race-predictor', title: '대회 기록 예측', description: '최근 기록으로 다른 거리의 예상 완주 시간과 평균 페이스를 비교합니다.' },
		{ href: '/tools/vo2max', title: 'VDOT 계산기', description: '러닝 거리와 기록으로 VDOT 근사값과 거리별 동등 기록을 확인합니다.' },
		{ href: '/tools/training-plan', title: '훈련 플랜', description: '16주 예시로 준비기부터 테이퍼링까지 훈련 구성을 살펴봅니다.' },
		{ href: '/running-terms', title: '러닝 용어 사전', description: '페이스와 훈련 용어를 찾아보세요.' }
	];
</script>

<svelte:head>
	<title>러닝 도구 - 엔듀로허브</title>
	<meta name="description" content="대회 비교, 페이스 계산기, 훈련 플랜 공개 예시, VDOT와 동등 기록, 대회 기록 예측 — 러너를 위한 도구" />
</svelte:head>

<ShareMeta
	title="러닝 도구"
	description="목표 페이스와 예상 완주 시간을 계산하고 16주 마라톤 훈련 플랜을 살펴보세요."
	image="/images/og-tools.png"
/>

<ToolsShell currentPath="/tools">
	<div class="v-container hub">
		<PaceCalculator compact />
		<section aria-labelledby="training-tools">
			<h2 class="eh-h2" id="training-tools">대회와 훈련</h2>
			<div class="tool-list">
				{#each tools as tool (tool.href)}
					<a class="eh-panel eh-row" href={tool.href}>
						<div>
							<h3>{tool.title}</h3>
							<p>{tool.description}</p>
						</div>
						<svg width="16" height="16" aria-hidden="true" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="m9 6 6 6-6 6" /></svg>
					</a>
				{/each}
			</div>
		</section>
	</div>
</ToolsShell>

<style>
	.hub { display: grid; gap: var(--sp-6); padding-bottom: var(--sp-12); }
	.tool-list { margin-top: var(--sp-3); display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: var(--sp-3); }
	.tool-list a { display: flex; justify-content: space-between; align-items: center; gap: var(--sp-3); padding: var(--sp-4); color: var(--text-strong); text-decoration: none; }

	@media (hover: hover) and (pointer: fine) {
		.tool-list a:hover :is(h3, svg) { color: var(--text-accent); }
	}
	.tool-list h3 { font-size: 16px; font-weight: 700; }
	.tool-list p { margin-top: var(--value-gap); color: var(--text-muted); font-size: 14px; }
	.tool-list svg { flex: none; color: var(--text-muted); }
	@media (max-width: 768px) { .tool-list { grid-template-columns: 1fr; } }
</style>
