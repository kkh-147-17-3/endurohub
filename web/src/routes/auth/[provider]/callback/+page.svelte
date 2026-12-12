<script lang="ts">
    import { Button } from '$lib/components/eh';
    let { data } = $props();
</script>

<svelte:head>
    <title>로그인 안내 — 엔듀로허브</title>
    <meta name="robots" content="noindex" />
</svelte:head>

<section class="eh-panel callback-card" aria-labelledby="callback-title">
    <h1 class="eh-h1" id="callback-title">로그인 안내</h1>
    <p class="callback-error" role="alert">{data.error}</p>
    <div class="actions">
        <Button variant="signal" href={data.retryHref}>다시 로그인하기</Button>
        <Button variant="secondary" href="/">대회 일정 보기</Button>
    </div>
</section>

<style>
    .callback-card { display: grid; gap: var(--sp-4); width: min(100%, 440px); margin-inline: auto; padding: var(--sp-6); }
    .callback-error { padding: var(--sp-3); background: var(--danger-bg); color: var(--danger); border-radius: var(--r-2); font-size: var(--text-body-sm); overflow-wrap: anywhere; }
    .actions { display: flex; flex-wrap: wrap; gap: var(--sp-2); }
    @media (max-width: 800px) { .callback-card { padding: var(--sp-4); } }
</style>
