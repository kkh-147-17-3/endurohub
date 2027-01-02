<script lang="ts">
	import BrandLogo from '$lib/components/BrandLogo.svelte';
	let { children } = $props();
</script>

<div class="auth-flow">
	<header class="auth-header">
		<div class="v-container auth-header__inner">
			<a class="eh-nav__wordmark" href="/" aria-label="엔듀로허브 홈"><BrandLogo /></a>
			<a class="auth-home" href="/">대회 일정으로</a>
		</div>
	</header>
	<div class="auth-content">
		{@render children()}
	</div>
	<footer class="auth-footer">
		<div class="v-container auth-footer__inner">
			<span>© 엔듀로허브</span>
			<nav class="auth-footer__links" aria-label="서비스 안내">
				<a href="/about">서비스 소개</a>
				<a href="/terms">서비스 이용약관</a>
				<a href="/privacy">개인정보처리방침</a>
				<a href="mailto:contact@endurohub.kr">문의하기</a>
			</nav>
		</div>
	</footer>
</div>

<style>
	.auth-flow {
		display: flex;
		flex-direction: column;
		min-height: 100dvh;
		background: var(--bg-section);
	}
	.auth-header { border-bottom: var(--border-hair); background: var(--surface-card); }
	.auth-header__inner { min-height: var(--header-height); display: flex; justify-content: space-between; align-items: center; gap: var(--sp-3); }
	.auth-home { color: var(--text-muted); font-size: var(--text-body-sm); font-weight: var(--w-strong); text-decoration: none; }
	.auth-home:hover { color: var(--text-accent); }
	.auth-content { flex: 1; display: grid; align-content: center; padding: var(--sp-10) var(--container-pad-mobile) var(--sp-12); }
	.auth-footer { border-top: var(--border-hair); background: var(--paper-0); padding-block: var(--sp-3); color: var(--text-muted); font-size: var(--text-caption); }
	.auth-footer__inner { display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between; gap: var(--sp-2) var(--sp-4); }
	.auth-footer__links { display: flex; flex-wrap: wrap; align-items: center; gap: var(--sp-2) var(--sp-4); }
	.auth-footer__links a { color: var(--text-muted); text-decoration: none; }
	.auth-footer__links a:hover { color: var(--text-accent); text-decoration: underline; text-underline-offset: 3px; }
	:global(body:has(.auth-flow)) { padding-bottom: 0; }
	@media (max-width: 768px) {
		.auth-content { padding-block: var(--sp-5) var(--sp-8); }
		.auth-footer__inner { justify-content: center; text-align: center; }
		.auth-footer__links { justify-content: center; }
	}
</style>
