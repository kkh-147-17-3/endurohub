<script lang="ts">
    import { enhance } from '$app/forms';
    import type { PageProps } from './$types';
    import { invalidate } from '$app/navigation';
    import { clientApiFetch, isApiError } from '$lib/api.client';
    import { Button, Field } from '$lib/components/eh';
    import type { ApiErrors, NicknameSetupResponse } from '$lib/types';
    import PersonalRecords from './PersonalRecords.svelte';
    import { emailOptions } from './email-settings';

    let { data, form }: PageProps = $props();

    let user = $derived(form?.user || data.user);
    let emailUpdatesOptIn = $derived(form?.preferences?.email_updates_opt_in ?? user.emailUpdatesOptIn ?? false);
    let isSubmitting = $state(false);
    let edited = $state(false);
    let errorMessage = $derived(Object.values(form?.errors ?? {}).flat()[0]);

    let savedNickname = $state('');
    let nextNickname = $state('');
    let editingNickname = $state(false);
    let nicknameBusy = $state(false);
    let nicknameError = $state('');
    const nickname = $derived(savedNickname || user.nickname || '');

    async function saveNickname(event: SubmitEvent) {
        event.preventDefault();
        if (nicknameBusy) return;
        nicknameBusy = true;
        nicknameError = '';
        try {
            const result = await clientApiFetch<NicknameSetupResponse | ApiErrors>('/auth/nickname/', {
                method: 'POST', body: { nickname: nextNickname.trim() }
            });
            if (isApiError(result)) {
                nicknameError = result.errors.nickname?.[0] || '닉네임을 확인해 주세요.';
                return;
            }
            if (!result.user?.nickname) throw new Error();
            savedNickname = result.user.nickname;
            editingNickname = false;
            await invalidate('app:auth');
        } catch {
            nicknameError = '닉네임을 저장하지 못했습니다. 잠시 후 다시 시도해 주세요.';
        } finally {
            nicknameBusy = false;
        }
    }

    let initials = $derived(
        (nickname || user.email || '?').slice(0, 1).toUpperCase()
    );
</script>

<svelte:head>
    <title>마이페이지 - 엔듀로허브</title>
    <meta name="robots" content="noindex" />
</svelte:head>

<div class="mp-wrap v-container">
    <div class="mp-page">

        <!-- Page header -->
        <header class="mp-hd">
            <h1 class="eh-h1">마이페이지</h1>
            <p class="eh-body mp-lead">계정 정보와 알림 설정을 한곳에서 관리합니다.</p>
        </header>

        <!-- ── 01 · Identity strip ── -->
        <div class="identity">
            <!-- Avatar + name -->
            <div class="id-main">
                <div class="id-row">
                    {#if user.profileImage}
                        <img src={user.profileImage} alt={nickname || '프로필'} class="id-avatar id-avatar--img" />
                    {:else}
                        <span class="id-avatar">{initials}</span>
                    {/if}
                    <span>
                        <span class="id-name">{nickname || '닉네임 미설정'}</span>
                        <span class="id-email">{user.email || '이메일 미등록'}</span>
                    </span>
                </div>
            </div>
        </div>

        <!-- ── 이메일 미인증 안내 ── -->
        {#if !user.emailVerified}
            <div class="alert-bar">
                <div class="alert-body">
                    <span class="eh-micro" style="color: var(--danger)">필수 안내</span>
                    <div class="alert-title">이메일 인증이 필요합니다</div>
                    <p class="alert-desc">인증을 완료하면 계정 관련 안내와 알림을 받을 수 있습니다.</p>
                </div>
                <a href="/auth/onboarding" class="alert-cta">인증하기 →</a>
            </div>
        {/if}

        <!-- ── 01 · 계정 정보 ── -->
        <section class="mp-section">
            <div class="v-sechead">
                <h2 class="eh-h3">계정 정보</h2>
            </div>

            <div class="v-table" style="margin-top: var(--sp-4)">
                <div class="info-row">
                    <span class="eh-micro info-key">EMAIL</span>
                    <span class="info-val">
                        {user.email || '미등록'}
                        {#if user.emailVerified}
                            <span class="badge ok" style="margin-left: var(--sp-2)">인증됨</span>
                        {/if}
                    </span>
                    <span></span>
                </div>
                <div class="info-row">
                    <span class="eh-micro info-key">NICKNAME</span>
                    <span class="info-val">
                        {nickname || '미설정'}
                        <span class="info-note">커뮤니티 표시 이름</span>
                    </span>
                    <Button variant="secondary" size="sm" disabled={editingNickname}
                        onclick={() => { nextNickname = nickname; nicknameError = ''; editingNickname = true; }}>닉네임 변경</Button>
                </div>
                {#if editingNickname}
                    <form class="nickname-edit" onsubmit={saveNickname}>
                        <Field label="새 닉네임" bind:value={nextNickname} autocomplete="nickname" required
                            minlength="2" maxlength="50" disabled={nicknameBusy} hint="한글, 영문, 숫자, 밑줄과 하이픈을 사용할 수 있습니다." />
                        {#if nicknameError}<p class="status-bar err" role="alert">{nicknameError}</p>{/if}
                        <div>
                            <Button variant="ghost" disabled={nicknameBusy} onclick={() => editingNickname = false}>취소</Button>
                            <Button type="submit" variant="signal" disabled={nicknameBusy || nextNickname.trim().length < 2}>
                                {nicknameBusy ? '저장 중…' : '변경 저장'}
                            </Button>
                        </div>
                    </form>
                {:else if savedNickname}
                    <p class="status-bar ok" role="status">닉네임을 변경했습니다.</p>
                {/if}
                <div class="info-row info-row--last">
                    <span class="eh-micro info-key">PASSWORD</span>
                    <span class="info-val">
                        <span class="info-note">소셜 로그인 계정 — 비밀번호 없음</span>
                    </span>
                    <span></span>
                </div>
            </div>
        </section>

        <section class="mp-section" id="personal-records">
            {#key data.user.id}
                <PersonalRecords initial={data.records} />
            {/key}
        </section>

        <!-- ── 02 · 바로가기 ── -->
        <section class="mp-section">
            <div class="v-sechead">
                <h2 class="eh-h3">바로가기</h2>
            </div>

            <div class="shortcuts">
                <a href="/mypage/favorites" class="v-card shortcut">
                    <span class="sh-num eh-data" aria-hidden="true">01</span>
                    <span class="sh-arrow" aria-hidden="true">↗</span>
                    <span class="sh-label">관심 대회</span>
                    <span class="sh-meta">저장한 대회 보기</span>
                </a>
                <a href="/" class="v-card shortcut">
                    <span class="sh-num eh-data" aria-hidden="true">02</span>
                    <span class="sh-arrow" aria-hidden="true">↗</span>
                    <span class="sh-label">캘린더</span>
                    <span class="sh-meta">내 종목 일정 보기</span>
                </a>
                <a href="/tools/pace-calculator" class="v-card shortcut">
                    <span class="sh-num eh-data" aria-hidden="true">03</span>
                    <span class="sh-arrow" aria-hidden="true">↗</span>
                    <span class="sh-label">페이스 도구</span>
                    <span class="sh-meta">목표 페이스 계산</span>
                </a>
                <a href="/posts" class="v-card shortcut">
                    <span class="sh-num eh-data" aria-hidden="true">04</span>
                    <span class="sh-arrow" aria-hidden="true">↗</span>
                    <span class="sh-label">커뮤니티</span>
                    <span class="sh-meta">훈련 일지 · 자유 게시판</span>
                </a>
            </div>
        </section>

        <!-- ── 03 · 알림 설정 ── -->
        <section class="mp-section" id="email-settings">
            <div class="v-sechead">
                <h2 class="eh-h3">알림 설정</h2>
            </div>

            <form
                method="POST"
                class="notif-form"
                style="margin-top: var(--sp-4)"
                onchange={() => edited = true}
                use:enhance={() => {
                    isSubmitting = true;
                    return async ({ update }) => {
                        try {
                            await update({ reset: false });
                            edited = false;
                        } finally {
                            isSubmitting = false;
                        }
                    };
                }}
            >
                <div class="v-table" inert={isSubmitting}>
                    <label class="v-trow notif-row notif-master">
                        <span>
                            <span class="notif-name">이메일 알림 수신</span>
                            <span class="notif-desc">주간 대회 소식과 신규 대회, 이벤트 안내를 받습니다.</span>
                        </span>
                        <span class="notif-toggle-wrap">
                            <input
                                type="checkbox"
                                name="email_updates_opt_in"
                                bind:checked={emailUpdatesOptIn}
                                class="sw-hidden"
                            />
                            <span class="v-sw"><span class="knob"></span></span>
                        </span>
                    </label>
                    <p class="notif-note">
                        {#if emailUpdatesOptIn}
                            추가로 받을 알림을 선택하세요. 발송 시간은 한국 시간 기준입니다.
                        {:else}
                            이메일 수신을 켜면 아래 알림을 선택할 수 있습니다. 수신을 꺼도 선택한 항목은 유지됩니다.
                        {/if}
                    </p>
                    <!-- Inert keeps checked options in FormData while delivery is paused. -->
                    <div class="notif-options" inert={!emailUpdatesOptIn}>
                        {#each emailOptions as option (option.name)}
                            <label class="v-trow notif-row">
                                <span>
                                    <span class="notif-name">{option.title}</span>
                                    <span class="notif-desc">{option.description}</span>
                                </span>
                                <span class="notif-toggle-wrap">
                                    <input
                                        type="checkbox"
                                        name={option.name}
                                        checked={form?.preferences?.[option.name] ?? user[option.field] ?? false}
                                        class="sw-hidden"
                                    />
                                    <span class="v-sw"><span class="knob"></span></span>
                                </span>
                            </label>
                        {/each}
                    </div>
                </div>

                <p class="notif-fine">
                    계정 보안 및 인증 등 필수 안내는 수신 설정과 관계없이 발송됩니다.
                </p>

                {#if !edited && form?.successMessage}
                    <div class="status-bar ok" role="status">{form.successMessage}</div>
                {:else if !edited && errorMessage}
                    <div class="status-bar err" role="alert">{errorMessage}</div>
                {/if}

                <div style="margin-top: var(--sp-4); display: flex; justify-content: flex-end">
                    <button type="submit" class="save-btn" disabled={isSubmitting}>
                        {isSubmitting ? '저장 중…' : '저장'}
                    </button>
                </div>
            </form>
        </section>

        <!-- ── 04 · 계정 관리 ── -->
        <section class="mp-section">
            <div class="v-sechead">
                <h2 class="eh-h3">계정 관리</h2>
            </div>

            <div class="danger-box" style="margin-top: var(--sp-4)">
                <!-- Logout -->
                <div class="danger-row danger-row--last">
                    <div>
                        <div class="danger-name">로그아웃</div>
                        <p class="danger-desc">이 기기에서 로그아웃합니다. 저장한 대회와 설정은 유지됩니다.</p>
                    </div>
                    <form method="POST" action="/auth/logout">
                        <button type="submit" class="ghost-btn">로그아웃</button>
                    </form>
                </div>
            </div>
        </section>

    </div>
</div>

<style>
    .nickname-edit { display: grid; gap: var(--sp-3); max-width: 480px; padding-block: var(--sp-3); }
    .nickname-edit > div { display: flex; gap: var(--sp-2); }
    .mp-wrap {
        padding-top: var(--sp-10);
        padding-bottom: var(--sp-20);
    }
    .mp-page {
        max-width: 980px;
        margin: 0 auto;
        display: flex;
        flex-direction: column;
        gap: var(--sp-12);
    }

    /* ── Header ── */
    .mp-hd {
        display: flex;
        flex-direction: column;
        gap: var(--sp-3);
        padding-bottom: var(--sp-6);
        border-bottom: var(--border-rule);
    }
    .mp-lead {
        color: var(--text-muted);
        max-width: 540px;
        margin: 0;
    }

    /* ── Identity strip ── */
    .identity {
        border: 1px solid var(--ink-900);
        background: var(--paper-0);
    }
    .identity > div {
        padding: 22px 24px;
        min-height: 116px;
        display: flex;
        flex-direction: column;
        justify-content: space-between;
        gap: var(--sp-2);
    }

    .id-row {
        overflow-wrap: anywhere;
        display: flex;
        align-items: center;
        gap: 14px;
    }
    .id-avatar {
        width: 52px;
        height: 52px;
        flex: none;
        border: 1.5px solid var(--ink-900);
        border-radius: var(--r-1);
        display: grid;
        place-items: center;
        font-size: 22px;
        font-weight: 800;
        background: var(--paper-50);
        color: var(--text-strong);
    }
    .id-avatar--img {
        object-fit: cover;
        font-size: 0;
    }
    .id-name {
        display: block;
        font-size: 20px;
        font-weight: 700;
        letter-spacing: var(--track-heading);
        line-height: 1.1;
        color: var(--text-strong);
    }
    .id-email {
        display: block;
        font-size: 12px;
        color: var(--text-muted);
        margin-top: 4px;
    }
    /* Badges */
    .badge {
        display: inline-flex;
        align-items: center;
        height: 22px;
        padding: 0 8px;
        font-size: 11px;
        font-weight: 700;
        letter-spacing: 0.08em;
        text-transform: uppercase;
        border-radius: var(--r-2);
    }
    .badge.ok { color: var(--positive); background: var(--positive-bg); }

    /* ── Alert bar ── */
    .alert-bar {
        display: flex;
        align-items: center;
        gap: var(--sp-5);
        padding: 18px 22px;
        border: 1px solid var(--danger);
        border-left-width: 3px;
        background: var(--danger-bg);
        flex-wrap: wrap;
    }
    .alert-body { flex: 1; display: flex; flex-direction: column; gap: var(--sp-1); min-width: 0; }
    .alert-title {
        font-size: 15px;
        font-weight: 700;
        color: var(--text-strong);
    }
    .alert-desc {
        font-size: 13px;
        color: var(--text-muted);
        line-height: 1.5;
        margin: 0;
        word-break: keep-all;
    }
    .alert-cta {
        display: inline-flex;
        align-items: center;
        gap: var(--sp-2);
        padding: 10px 16px;
        background: var(--danger);
        color: #fff;
        font-size: 13px;
        font-weight: 700;
        text-decoration: none;
        flex-shrink: 0;
        border-radius: var(--r-1);
    }
    .alert-cta:hover { background: color-mix(in oklch, var(--danger) 85%, black); }

    /* ── Section wrapper ── */
    .mp-section { display: flex; flex-direction: column; }

    /* ── Account info table ── */
    .info-row {
        display: grid;
        grid-template-columns: 110px minmax(0, 1fr) auto;
        align-items: center;
        gap: var(--sp-5);
        padding: 16px 22px;
        border-bottom: var(--border-hair);
    }
    .info-row--last { border-bottom: 0; }
    .info-key { color: var(--text-faint); }
    .info-val {
        overflow-wrap: anywhere;
        font-size: var(--text-body-sm);
        font-weight: 500;
        display: flex;
        align-items: center;
        gap: var(--sp-2);
        flex-wrap: wrap;
        min-width: 0;
        color: var(--text-strong);
    }
    .info-note {
        font-size: 12px;
        color: var(--text-faint);
    }

    /* ── Shortcuts grid ── */
    .shortcuts {
        display: grid;
        grid-template-columns: repeat(4, 1fr);
        gap: var(--sp-3);
        margin-top: var(--sp-4);
    }
    .shortcut {
        padding: 18px 20px;
        min-height: 120px;
        display: flex;
        flex-direction: column;
        position: relative;
        text-decoration: none;
        color: var(--text-strong);
    }
    .shortcut:hover { border-color: var(--ink-900); transform: translateY(-2px); box-shadow: var(--shadow-card-hover); }
    .sh-num {
        font-size: var(--text-micro);
        font-weight: var(--w-strong);
        letter-spacing: var(--track-micro);
        color: var(--text-faint);
    }
    .sh-arrow {
        position: absolute;
        top: 14px;
        right: 18px;
        color: var(--text-faint);
        font-size: 15px;
    }
    .shortcut:hover .sh-arrow { color: var(--text-strong); }
    .sh-label {
        font-size: 16px;
        font-weight: 700;
        letter-spacing: var(--track-heading);
        margin-top: auto;
        color: var(--text-strong);
    }
    .sh-meta {
        font-size: 12px;
        color: var(--text-muted);
        margin-top: var(--sp-1);
        line-height: 1.45;
    }

    /* ── Notifications ── */
    #email-settings { scroll-margin-top: calc(var(--header-height) + var(--sp-3)); }
    .notif-row {
        grid-template-columns: minmax(0, 1fr) auto;
        gap: var(--sp-4);
        cursor: pointer;
        word-break: keep-all;
    }
    .notif-master { border-bottom: var(--border-rule); }
    @media (hover: hover) and (pointer: fine) {
        .notif-row:hover { background: var(--paper-100); }
    }
    .notif-note {
        padding: var(--sp-3) 18px;
        margin: 0;
        color: var(--text-muted);
        background: var(--paper-50);
        font-size: var(--text-caption);
        border-bottom: var(--border-hair);
        word-break: keep-all;
    }
    .notif-options[inert] { background: var(--paper-50); }
    .notif-options[inert] .notif-name { color: var(--text-muted); }
    .notif-options[inert] .v-sw { filter: grayscale(1); opacity: .55; }
    .notif-name {
        font-size: var(--text-body-sm);
        font-weight: var(--w-strong);
        color: var(--text-strong);
    }
    .notif-desc {
        display: block;
        margin-top: var(--sp-1);
        font-size: 12px;
        color: var(--text-muted);
        line-height: 1.5;
    }
    .notif-toggle-wrap {
        display: flex;
        justify-content: center;
        align-items: center;
        position: relative;
    }
    /* DS switch */
    .v-sw {
        width: 38px;
        height: 22px;
        border: 1px solid var(--line);
        background: var(--paper-50);
        position: relative;
        border-radius: var(--r-1);
        transition: background var(--dur-fast) var(--ease-out), border-color var(--dur-fast) var(--ease-out);
        flex-shrink: 0;
    }
    .v-sw .knob {
        position: absolute;
        top: 2px;
        left: 2px;
        width: 16px;
        height: 16px;
        background: var(--ink-300);
        border-radius: var(--r-1);
        transition: left var(--dur-fast) var(--ease-out), background var(--dur-fast) var(--ease-out);
    }
    .sw-hidden:checked + .v-sw { background: var(--accent); border-color: var(--accent-strong); }
    .sw-hidden:checked + .v-sw .knob { left: 18px; background: #fff; }
    .sw-hidden:focus-visible + .v-sw { outline: 2px solid var(--ink-900); outline-offset: 3px; }
    .sw-hidden {
        position: absolute;
        inset: 0;
        opacity: 0;
        cursor: pointer;
        width: 100%;
        height: 100%;
        margin: 0;
    }

    .notif-fine {
        margin: var(--sp-3) 0 0;
        font-size: 12px;
        color: var(--text-faint);
        line-height: 1.6;
        word-break: keep-all;
    }
    .status-bar {
        margin-top: var(--sp-3);
        padding: 10px 14px;
        font-size: 13px;
        border: 1px solid;
        line-height: 1.5;
        word-break: keep-all;
        border-radius: var(--r-1);
    }
    .status-bar.ok {
        color: var(--positive);
        border-color: var(--positive);
        background: var(--positive-bg);
    }
    .status-bar.err {
        color: var(--danger);
        border-color: var(--danger);
        background: var(--danger-bg);
    }
    .save-btn {
        height: 34px;
        padding: 0 16px;
        background: var(--ink-900);
        color: var(--paper-0);
        border: 1px solid var(--ink-900);
        font-size: 13px;
        font-weight: var(--w-strong);
        cursor: pointer;
        font-family: var(--font-sans);
        border-radius: var(--r-1);
    }
    .save-btn:hover:not(:disabled) { background: var(--ink-700); border-color: var(--ink-700); }
    .save-btn:disabled { cursor: not-allowed; opacity: 0.5; }

    /* ── Danger zone ── */
    .danger-box {
        border: var(--border-hair);
        background: var(--paper-50);
    }
    .danger-row {
        display: flex;
        align-items: center;
        justify-content: space-between;
        gap: var(--sp-5);
        padding: 16px 22px;
        border-bottom: var(--border-hair);
        flex-wrap: wrap;
    }
    .danger-row--last { border-bottom: 0; }
    .danger-name {
        font-size: var(--text-body-sm);
        font-weight: var(--w-strong);
        color: var(--text-strong);
    }
    .danger-desc {
        font-size: 12px;
        color: var(--text-muted);
        margin: var(--sp-1) 0 0;
        line-height: 1.5;
        max-width: 520px;
        word-break: keep-all;
    }
    .ghost-btn {
        height: 34px;
        padding: 0 14px;
        font-size: 13px;
        font-weight: var(--w-strong);
        background: transparent;
        border: 1px solid var(--line);
        color: var(--text-muted);
        cursor: pointer;
        font-family: var(--font-sans);
        border-radius: var(--r-1);
        transition: border-color var(--dur-fast) var(--ease-out), color var(--dur-fast) var(--ease-out);
    }
    .ghost-btn:hover { border-color: var(--ink-900); color: var(--text-strong); }

    /* ── Responsive ── */
    @media (max-width: 900px) {
        .shortcuts { grid-template-columns: 1fr 1fr; }
    }
    @media (max-width: 768px) {
        .mp-wrap { padding-top: var(--sp-6); }
        .info-row { grid-template-columns: minmax(0, 1fr) auto; gap: var(--sp-2); padding-inline: var(--sp-2); }
        .info-val, .id-name, .id-email { overflow-wrap: anywhere; }
        .id-row > span { min-width: 0; }
        .info-key { display: none; }
    }
    @media (max-width: 540px) {
        .shortcuts { grid-template-columns: 1fr 1fr; }
    }
</style>
