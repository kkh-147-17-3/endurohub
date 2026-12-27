<script lang="ts">
	import BrandLogo from '$lib/components/BrandLogo.svelte';
	let { children } = $props();
</script>

<div class="auth-flow">
	<header class="auth-header">
		<div class="v-container auth-header__inner">
			<a class="eh-nav__wordmark" href="/" aria-label="엔듀로허브 홈"><BrandLogo /></a>
			<a class="auth-home" href="/">대회 일정</a>
		</div>
	</header>
	<div class="auth-content">
		{@render children()}
	</div>
</div>

<style>
	.auth-flow {
		min-height: 100dvh;
		background: var(--bg-section);
	}
	.auth-header { border-bottom: var(--border-hair); background: var(--surface-card); }
	.auth-header__inner { min-height: var(--header-height); display: flex; justify-content: space-between; align-items: center; gap: var(--sp-3); }
	.auth-home { color: var(--text-muted); font-size: var(--text-body-sm); font-weight: var(--w-strong); }
	.auth-home:hover { color: var(--text-accent); }
	.auth-content { padding: var(--sp-10) var(--container-pad-mobile) var(--sp-12); }
	:global(body:has(.auth-flow)) { padding-bottom: 0; }
	@media (max-width: 800px) { .auth-content { padding-block: var(--sp-5) var(--sp-8); } }
</style>
