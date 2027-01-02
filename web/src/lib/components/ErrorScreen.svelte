<script lang="ts">
	import type { errorScreen } from '$lib/error-screen';

	interface Props {
		status: number;
		screen: ReturnType<typeof errorScreen>;
		onRetry?: () => void;
	}

	let { status, screen, onRetry }: Props = $props();

	const illustrations: Partial<Record<number, string>> = {
		401: 'login',
		403: 'access',
		404: 'trail',
		429: 'rate',
		503: 'unavailable'
	};
	const illustration = $derived(illustrations[status] ?? (status >= 500 ? 'server' : 'request'));

	function retry(event: MouseEvent) {
		if (!onRetry || event.defaultPrevented || event.button || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
		event.preventDefault();
		onRetry();
	}
</script>

<section class="error-page" aria-labelledby="error-title">
	<div class="error-panel">
		<div class="error-copy">
			<p class="error-status">오류 {status}</p>
			<h1 id="error-title">{screen.title}</h1>
			<p class="error-description">{screen.description}</p>
			<div class="error-actions">
				<a class="eh-btn eh-btn--md eh-btn--signal" href={screen.primary.href}
					data-sveltekit-reload={screen.primary.href === '' ? true : undefined}
					onclick={screen.primary.href === '' ? retry : undefined}>{screen.primary.label}</a>
				<a class="eh-btn eh-btn--md eh-btn--secondary" href={screen.secondary.href}>{screen.secondary.label}</a>
			</div>
		</div>
		<img class="error-illustration" src="/images/error-{illustration}.webp" alt="" width="640" height="327" />
	</div>
	{#if status === 404}
		<nav class="error-links" aria-label="주요 메뉴 바로가기">
			<a href="/races"><strong>대회 검색</strong><span>종목·지역·기간으로 찾기</span></a>
			<a href="/calendar"><strong>월간 일정</strong><span>달력으로 이번 달 대회 보기</span></a>
			<a href="/community"><strong>커뮤니티</strong><span>후기와 훈련 정보 나누기</span></a>
			<a href="/tools"><strong>러닝 도구</strong><span>페이스·구간표·훈련 플랜</span></a>
		</nav>
	{/if}
</section>

<style>
	.error-page {
		display: grid;
		align-content: center;
		min-height: min(65svh, 608px);
		padding: var(--sp-16) var(--container-pad);
		background: var(--bg-section);
	}
	.error-panel {
		display: grid;
		width: min(100%, 1200px);
		grid-template-columns: minmax(0, 3fr) minmax(0, 2fr);
		margin-inline: auto;
		overflow: hidden;
		border: var(--border-hair);
		border-radius: var(--r-panel);
		background: var(--surface-card);
	}
	.error-copy {
		align-self: center;
		min-width: 0;
		padding: var(--sp-12);
		word-break: keep-all;
		overflow-wrap: anywhere;
	}
	.error-status {
		color: var(--text-accent);
		font-size: var(--text-caption);
		font-weight: var(--w-heading);
		font-variant-numeric: tabular-nums;
	}
	h1 {
		margin: var(--sp-3) 0 0;
		color: var(--text-strong);
		font-size: var(--text-h1);
		font-weight: var(--w-heading);
		line-height: var(--leading-heading);
		letter-spacing: var(--track-display);
	}
	.error-description {
		max-width: 40ch;
		margin: var(--sp-4) 0 0;
		color: var(--text-muted);
		font-size: var(--font-size-body);
		line-height: var(--leading-body);
	}
	.error-actions { display: flex; flex-wrap: wrap; gap: var(--sp-2); margin-top: var(--sp-8); }
	.error-links { width: min(100%, 1200px); margin: var(--sp-4) auto 0; display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); gap: var(--sp-3); }
	.error-links a {
		display: grid; gap: var(--sp-1); padding: var(--sp-4);
		background: var(--surface-card); border: var(--border-hair); border-radius: var(--r-panel);
		text-decoration: none;
		transition: border-color var(--dur-fast) var(--ease-out), background-color var(--dur-fast) var(--ease-out);
	}
	.error-links a:hover { border-color: var(--accent-border); background: var(--paper-100); text-decoration: none; }
	.error-links strong { color: var(--text-strong); font-size: var(--text-body-sm); font-weight: var(--w-heading); }
	.error-links a:hover strong { color: var(--text-accent); }
	.error-links span { color: var(--text-muted); font-size: var(--text-caption); line-height: 1.45; }
	.error-illustration {
		align-self: center;
		justify-self: start;
		width: min(90%, 280px);
		height: auto;
		aspect-ratio: 640 / 327;
		object-fit: contain;
	}
	@media (max-width: 768px) {
		.error-links { grid-template-columns: repeat(2, minmax(0, 1fr)); }
		.error-page { padding: var(--sp-8) var(--container-pad-mobile) var(--sp-12); min-height: min(52svh, 430px); }
		h1 { font-size: 26px; }
		.error-description { font-size: 15px; }
		.error-actions { margin-top: var(--sp-6); }
		.error-panel {
			width: min(100%, 640px);
			grid-template-columns: 1fr auto;
			padding: var(--sp-5) var(--sp-5) var(--sp-8);
			word-break: keep-all;
		}
		.error-copy { display: contents; }
		.error-status { grid-area: 1 / 1; align-self: center; }
		h1, .error-description, .error-actions { grid-column: 1 / -1; }
		.error-illustration { grid-area: 1 / 2; width: 112px; }
	}
</style>
