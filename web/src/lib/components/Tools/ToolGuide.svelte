<script lang="ts">
	import type { ToolPage } from '$lib/seo/tool-pages';

	interface Props {
		tool: ToolPage;
	}

	let { tool }: Props = $props();
</script>

<div class="guide v-container">
	<section class="eh-panel tool-panel" aria-labelledby={`${tool.slug}-guide`}>
		<h2 class="eh-h2" id={`${tool.slug}-guide`}>사용 방법과 계산 기준</h2>
		<div class="guide-grid">
			<div class="tool-stack">
				<div>
					<h3 class="eh-h3">이럴 때 활용하세요</h3>
					<ul>{#each tool.useCases as item}<li>{item}</li>{/each}</ul>
				</div>
				<div>
					<h3 class="eh-h3">사용 순서</h3>
					<ol>{#each tool.steps as item}<li>{item}</li>{/each}</ol>
				</div>
			</div>
			<div class="tool-stack">
				<div>
					<h3 class="eh-h3">계산 방식</h3>
					<p>{tool.method.explanation}</p>
					<div class="formulas">{#each tool.method.formulas as formula}<code>{formula}</code>{/each}</div>
				</div>
				<div>
					<h3 class="eh-h3">결과를 읽을 때</h3>
					<ul>{#each tool.assumptions as item}<li>{item}</li>{/each}</ul>
				</div>
			</div>
		</div>
	</section>
	<section class="eh-panel tool-panel">
		<h2 class="eh-h2">자주 묻는 질문</h2>
		<div class="faq">
			{#each tool.faqs as faq}
				<details><summary class="eh-row eh-row--wide">{faq.question}</summary><p>{faq.answer}</p></details>
			{/each}
		</div>
	</section>
	<nav class="eh-panel tool-panel" aria-label="함께 사용할 도구와 대회 정보">
		<h2 class="eh-h2">함께 보면 좋은 정보</h2>
		<div class="related-grid">
			{#each tool.related as link}
				<a class="eh-row" href={link.href}><strong>{link.label}</strong><span>{link.description}</span></a>
			{/each}
		</div>
	</nav>
</div>

<style>
	.guide { display: grid; gap: var(--sp-3); padding-bottom: var(--sp-12); }
	p, li { font-size: var(--text-body-sm); line-height: var(--leading-body); color: var(--text-muted); }
	h3 { margin-bottom: var(--caption-gap); }
	ul { list-style: none; padding: 0; }
	ol { list-style: decimal; padding-left: 1.25rem; }
	li + li { margin-top: var(--value-gap); }
	.guide-grid { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: var(--sp-6); }
	.formulas { display: grid; gap: var(--value-gap); padding: var(--sp-3); margin-top: var(--sp-3); background: var(--bg-section); border-radius: var(--r-2); }
	code { font-size: var(--text-caption); color: var(--text-body); white-space: normal; overflow-wrap: anywhere; }
	details + details { border-top: var(--border-hair); }
	summary { padding-block: var(--sp-2); min-height: 40px; font-size: var(--text-body-sm); font-weight: var(--w-strong); cursor: pointer; }
	details p { padding-bottom: var(--sp-3); }
	.related-grid { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: var(--sp-3); }
	.related-grid a { display: grid; gap: var(--value-gap); align-content: start; border-radius: var(--r-2); background: var(--bg-section); padding: var(--sp-3); color: var(--text-strong); text-decoration: none; }
	@media (hover: hover) and (pointer: fine) {
		.related-grid a:hover strong { color: var(--text-accent); text-decoration: underline; text-underline-offset: 3px; }
	}
	.related-grid strong { font-size: var(--text-body-sm); }
	.related-grid span { color: var(--text-muted); font-size: var(--text-caption); line-height: var(--leading-body); }
	@media (max-width: 768px) { .guide-grid, .related-grid { grid-template-columns: minmax(0, 1fr); gap: var(--sp-3); } }
</style>
