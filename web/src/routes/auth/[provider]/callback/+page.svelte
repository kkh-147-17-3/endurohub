<script lang="ts">
    import { Button } from '$lib/components/eh';
    let { data } = $props();
</script>

<svelte:head>
    <title>로그인 안내 - 엔듀로허브</title>
    <meta name="robots" content="noindex" />
</svelte:head>

<section class="eh-panel callback-card" aria-labelledby="callback-title">
    <h1 class="eh-h1" id="callback-title">{data.providerName} 로그인이 중단되었습니다</h1>
    <p class="callback-error" role="alert">{data.error}</p>
    <div class="actions">
        <Button variant="signal" fullWidth href={data.retryHref}>다른 계정으로 로그인하기</Button>
        <Button variant="secondary" fullWidth href={data.returnTo}>{data.returnTo === '/' ? '대회 일정 보기' : '이전 화면으로 돌아가기'}</Button>
    </div>
    <p class="support"><span>문제가 계속되면</span><a href="mailto:contact@endurohub.kr">contact@endurohub.kr</a></p>
</section>

<style>
    .callback-card { display: grid; gap: var(--sp-5); width: min(100%, var(--container-auth)); margin-inline: auto; padding: var(--sp-6); }
    .callback-error { padding: var(--sp-4); background: var(--danger-bg); border: 1px solid var(--danger); color: var(--danger); border-radius: var(--r-2); font-size: var(--text-body-sm); line-height: 1.55; overflow-wrap: anywhere; }
    .actions { display: grid; gap: var(--sp-2); }
    .support {
        display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between; gap: var(--sp-2);
        padding-top: var(--sp-4); border-top: var(--border-hair);
        color: var(--text-muted); font-size: var(--text-caption);
    }
    .support a { color: var(--text-accent); font-weight: 600; text-decoration: underline; text-underline-offset: 3px; }
    @media (max-width: 768px) { .callback-card { padding: var(--sp-5); } }
</style>
