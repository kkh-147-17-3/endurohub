<script lang="ts">
    import { applyAction, enhance } from '$app/forms';
    import { page } from '$app/state';
    import type { SubmitFunction } from '@sveltejs/kit';

    let { data, form } = $props();
    const forFavorites = $derived(data.returnTo.split('?')[0] === '/mypage/favorites');
    let connecting = $state('');

    const SOCIALS = [
        {
            id: 'kakao',
            label: '카카오 로그인',
            svg: '<svg viewBox="0 0 18 18" width="18" height="18" aria-hidden="true"><path fill="#000000" d="M9 1.2C4.58 1.2 1 3.98 1 7.41c0 2.2 1.47 4.12 3.68 5.2-.16.57-.59 2.13-.67 2.46-.1.41.15.4.32.29.13-.09 2.07-1.4 2.91-1.97.57.08 1.16.13 1.76.13 4.42 0 8-2.78 8-6.21C17 3.98 13.42 1.2 9 1.2z"/></svg>'
        },
        {
            id: 'naver',
            label: '네이버 로그인',
            svg: '<svg viewBox="0 0 24 24" width="17" height="17" aria-hidden="true"><path fill="#102718" d="M16.273 12.845 7.376 0H0v24h7.726V11.156L16.624 24H24V0h-7.727z"/></svg>'
        },
        {
            id: 'google',
            label: 'Google 계정으로 로그인',
            svg: '<svg viewBox="0 0 18 18" width="18" height="18" aria-hidden="true"><path fill="#4285F4" d="M17.64 9.2c0-.637-.057-1.251-.164-1.84H9v3.481h4.844a4.14 4.14 0 0 1-1.796 2.716v2.259h2.908c1.702-1.567 2.684-3.875 2.684-6.615z"/><path fill="#34A853" d="M9 18c2.43 0 4.467-.806 5.956-2.18l-2.908-2.259c-.806.54-1.837.86-3.048.86-2.344 0-4.328-1.584-5.036-3.711H.957v2.332A8.997 8.997 0 0 0 9 18z"/><path fill="#FBBC05" d="M3.964 10.71A5.41 5.41 0 0 1 3.682 9c0-.593.102-1.17.282-1.71V4.958H.957A8.996 8.996 0 0 0 0 9c0 1.452.348 2.827.957 4.042l3.007-2.332z"/><path fill="#EA4335" d="M9 3.58c1.321 0 2.508.454 3.44 1.345l2.582-2.58C13.463.891 11.426 0 9 0A8.997 8.997 0 0 0 .957 4.958L3.964 7.29C4.672 5.163 6.656 3.58 9 3.58z"/></svg>'
        }
    ];

    const start: SubmitFunction = ({ submitter, cancel, formData }) => {
        // Older emails used only a fragment, which the server cannot read.
        if (data.returnTo === '/mypage' && location.hash === '#email-settings') formData.set('section', 'email-settings');
        if (connecting) {
            cancel();
            return;
        }
        connecting = submitter instanceof HTMLButtonElement ? submitter.value : '';
        return async ({ result }) => {
            if (result.type === 'redirect') {
                window.location.assign(result.location);
                return;
            }
            connecting = '';
            await applyAction(result);
        };
    };
</script>

<svelte:head>
    <title>로그인·회원가입 - 엔듀로허브</title>
    <meta name="description" content="소셜 계정으로 엔듀로허브에 로그인하거나 가입하세요." />
    <meta name="robots" content="noindex" />
</svelte:head>

<div class="auth-wrap">
<section class="eh-panel auth-card" aria-labelledby="login-title">
    <header>
        <h1 class="eh-h1" id="login-title">로그인·회원가입</h1>
        {#if data.race}
            <div class="ctx-box">
                <div class="ctx-copy">
                    <span class="ctx-eyebrow">로그인 후 돌아갈 대회</span>
                    <strong class="ctx-title">{page.state.raceTitle || data.race.title}</strong>
                    {#if data.race.action}<p>로그인 후 {data.race.action}을 계속할 수 있습니다.</p>{/if}
                </div>
                <a class="ctx-back" href={data.returnTo}>대회로 돌아가기</a>
            </div>
        {:else if forFavorites}
            <div class="ctx-box">
                <div class="ctx-copy">
                    <span class="ctx-eyebrow">관심 대회 동기화</span>
                    <strong class="ctx-title">관심 대회를 다른 기기에서도 보려면</strong>
                    <p>로그인 후 이 브라우저에 저장한 대회를 계정으로 옮겨 주세요.</p>
                </div>
                <a class="ctx-back" href={data.returnTo}>관심 대회로 돌아가기</a>
            </div>
        {/if}
        <p class="lead">소셜 계정으로 계속하세요. 처음 이용하시면 이메일 인증과 가입 안내가 이어집니다.</p>
    </header>

    <form class="socials" method="POST" use:enhance={start} aria-busy={!!connecting}>
        {#each SOCIALS as social (social.id)}
            <button class="social-btn {social.id}" type="submit" name="provider" value={social.id} disabled={!!connecting}>
                <span class="logo" aria-hidden="true">{@html social.svg}</span>
                <span>{connecting === social.id ? '계정 연결 중…' : social.label}</span>
            </button>
        {/each}
    </form>

    {#if form?.error}<p class="auth-error" role="alert">{form.error}</p>{/if}

    <p class="auth-links">가입 시 다음 단계에서 <a href="/terms">서비스 이용약관</a>과 <a href="/privacy">개인정보처리방침</a> 동의를 직접 확인합니다.</p>
</section>
<p class="sub-note">별도 비밀번호 없이 소셜 계정으로 로그인합니다.</p>
</div>

<style>
    .auth-wrap { display: grid; gap: var(--sp-3); width: min(100%, var(--container-auth)); margin-inline: auto; }
    .auth-card { display: grid; gap: var(--sp-5); padding: var(--sp-8); }
    header { display: grid; gap: var(--sp-3); }
    .lead { color: var(--text-muted); font-size: var(--text-body-sm); line-height: 1.55; }
    .ctx-box {
        display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between; gap: var(--sp-2) var(--sp-3);
        padding: var(--sp-3) var(--sp-4);
        background: var(--accent-tint); border: 1px solid var(--accent-border); border-radius: var(--r-2);
    }
    .ctx-copy { display: grid; gap: 2px; min-width: 0; flex: 1 1 180px; overflow-wrap: anywhere; }
    .ctx-eyebrow { font-size: var(--text-xs); font-weight: 600; color: var(--text-accent); }
    .ctx-title { color: var(--text-strong); font-size: var(--text-body-sm); font-weight: var(--w-heading); }
    .ctx-copy p { color: var(--text-muted); font-size: var(--text-caption); line-height: 1.45; margin-top: 2px; }
    .ctx-back {
        font-size: var(--text-caption); font-weight: 600; color: var(--text-accent);
        white-space: nowrap; text-decoration: underline; text-underline-offset: 3px;
    }
    .socials { display: grid; gap: var(--sp-2); }
    .social-btn {
        display: grid; grid-template-columns: 40px minmax(0, 1fr) 40px; align-items: center;
        min-height: 48px; border: 1px solid transparent; border-radius: var(--r-2);
        font-size: var(--text-body-sm); font-weight: var(--w-strong);
    }
    .social-btn span:nth-child(2) { grid-column: 2; }
    .logo { display: grid; place-items: center; }
    .social-btn:disabled { cursor: wait; opacity: 0.65; }
    .social-btn:hover:not(:disabled) { filter: brightness(0.95); }
    .kakao { color: #1c1c1c; background: #fee500; }
    .naver { color: #102718; background: #03c75a; }
    .google { color: #1f1f1f; background: #fff; border-color: #747775; }
    .auth-error { padding: var(--sp-3); color: var(--danger); background: var(--danger-bg); border-radius: var(--r-2); font-size: var(--text-body-sm); }
    .auth-links {
        padding-top: var(--sp-4); border-top: var(--border-hair);
        color: var(--text-muted); text-align: center; line-height: 1.6; font-size: var(--text-caption);
    }
    .auth-links a { color: var(--text-strong); text-decoration: underline; text-underline-offset: 3px; }
    .auth-links a:hover { color: var(--text-accent); }
    .sub-note { color: var(--text-muted); text-align: center; font-size: var(--text-caption); }
    @media (max-width: 768px) { .auth-card { padding: var(--sp-5); } }
</style>
