<script lang="ts">
    import { applyAction, enhance } from '$app/forms';
    import type { SubmitFunction } from '@sveltejs/kit';
    import { onDestroy, tick, untrack } from 'svelte';
    import { Button, Field, FilterChip, Select } from '$lib/components/eh';
    import { loginHref } from '$lib/auth-return';
    import { fmtTime, parseTime } from '$lib/tools';
    import type { AuthUser } from '$lib/types';

    let { data, form } = $props();
    const steps = ['이메일', '닉네임', '종목', '지역', '기록'];
    const sportsOptions = [
        { value: 'running', label: '러닝' },
        { value: 'trail_running', label: '트레일러닝' },
        { value: 'cycling', label: '자전거' },
        { value: 'swimming', label: '수영' },
        { value: 'triathlon', label: '철인3종' }
    ];
    const distances: Record<string, string[]> = {
        running: ['5K', '10K', '하프', '풀코스', '울트라'],
        trail_running: ['10K↓', '10–30K', '30–50K', '50–100K', '100K↑'],
        cycling: ['그란폰도', '100K', '200K', 'MTB XC', 'MTB DH'],
        swimming: ['오픈워터 1.5K', '오픈워터 3K', '오픈워터 5K', '수영장 단축', '수영장 장축'],
        triathlon: ['스프린트', '올림픽', '하프(70.3)', '풀(140.6)']
    };
    const regionOptions = ['서울', '경기', '인천', '부산', '대구', '광주', '대전', '울산', '세종', '강원', '충북', '충남', '전북', '전남', '경북', '경남', '제주'];

    let step = $state<number>(untrack(() => data.startStep));
    let heading = $state<HTMLHeadingElement>();
    let otp = $state<HTMLInputElement>();
    let email = $state(untrack(() => data.user?.email || data.pendingEmail || ''));
    let nickname = $state(untrack(() => data.user?.nickname ?? ''));
    let sports = $state<string[]>(untrack(() => data.user?.preferredSports ?? []));
    let regions = $state<string[]>(untrack(() => data.user?.preferredRegions ?? []));
    let terms = $state(false);
    let privacy = $state(false);
    let updates = $state(untrack(() => !!data.user?.emailUpdatesOptIn));
    let showCode = $state(false);
    let sentTo = $state('');
    let code = $state('');
    let resendUntil = $state(0);
    let now = $state(0);
    let timer: ReturnType<typeof setInterval> | undefined;
    let pending = $state<'send' | 'verify' | 'nickname' | 'complete' | null>(null);
    let requestError = $state('');
    const secondsRemaining = $derived(Math.max(0, Math.ceil((resendUntil - now) / 1000)));
    const canSend = $derived(/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(email.trim()) && terms && privacy);
    const retry = $derived(loginHref(data.returnTo));

    function firstError(errors: unknown): string {
        if (!errors || typeof errors !== 'object') return '';
        for (const messages of Object.values(errors)) {
            if (typeof messages === 'string') return messages;
            if (Array.isArray(messages) && typeof messages[0] === 'string') return messages[0];
        }
        return '';
    }

    const serverError = $derived(
        step === 0 && form?.action === 'sendEmail' ? firstError(form.sendErrors)
            : step === 0 && form?.action === 'verifyEmail' ? firstError(form.verifyErrors)
            : step === 1 && form?.action === 'setNickname' ? firstError(form.nicknameErrors)
            : step === 4 && form?.action === 'complete' ? firstError(form.errors) : ''
    );

    async function move(next: number) {
        step = next;
        requestError = '';
        await tick();
        heading?.focus();
    }

    function startCooldown() {
        clearInterval(timer);
        now = Date.now();
        resendUntil = now + 120000;
        timer = setInterval(() => {
            now = Date.now();
            if (now >= resendUntil) clearInterval(timer);
        }, 1000);
    }
    onDestroy(() => clearInterval(timer));

    async function openCode(address: string) {
        sentTo = address;
        showCode = true;
        code = '';
        await tick();
        otp?.focus();
    }

    function submitAction(kind: NonNullable<typeof pending>, onSuccess: (data: Record<string, unknown>) => void | Promise<void>): SubmitFunction {
        return ({ formData, cancel }) => {
            if (pending) {
                cancel();
                return;
            }
            const submittedEmail = String(formData.get('email') ?? '').trim();
            pending = kind;
            requestError = '';
            return async ({ result }) => {
                try {
                    if (result.type === 'error') {
                        requestError = '요청을 처리하지 못했습니다. 잠시 후 다시 시도해 주세요.';
                        return;
                    }
                    await applyAction(result);
                    if (result.type === 'success' && result.data) {
                        await onSuccess({ ...result.data, submittedEmail });
                    }
                } finally {
                    pending = null;
                }
            };
        };
    }

    const send = submitAction('send', async (result) => {
        startCooldown();
        await openCode(String(result.submittedEmail));
    });
    const verify = submitAction('verify', async (result) => {
        const member = result.user as AuthUser;
        if (!member) return;
        nickname = member.nickname ?? '';
        sports = member.preferredSports ?? [];
        regions = member.preferredRegions ?? [];
        await move(!nickname ? 1 : member.onboardingCompleted ? 5 : 2);
    });
    const saveNickname = submitAction('nickname', async (result) => {
        const member = result.user as AuthUser;
        if (member) await move(member.onboardingCompleted ? 5 : 2);
    });
    let savedCount = $state(0);
    let requestedCount = $state(0);
    const complete = submitAction('complete', async (result) => {
        if (result.done) {
            savedCount = Number(result.recordsSaved ?? 0);
            requestedCount = records.length;
            await move(5);
        }
    });

    function toggle(values: string[], value: string) {
        return values.includes(value) ? values.filter((item) => item !== value) : [...values, value];
    }

    function normalizeCode(raw: string) {
        return raw.replace(/[０-９]/g, (character) => String.fromCharCode(character.charCodeAt(0) - 0xfee0))
            .replace(/[^0-9]/g, '').slice(0, 6);
    }

    let showRecordForm = $state(false);
    let records = $state<Array<{ id: number; sport: string; distance: string; name: string; record_date: string; seconds: number }>>([]);
    let recordId = 0;
    let recordSport = $state('running');
    let recordDistance = $state('');
    let customDistance = $state('');
    let recordTime = $state('');
    let recordName = $state('');
    let recordDate = $state('');
    let recordError = $state('');
    const recordsPayload = $derived(JSON.stringify(records.map(({ id, seconds, ...record }) => ({
        ...record,
        hours: Math.floor(seconds / 3600),
        minutes: Math.floor(seconds % 3600 / 60),
        seconds: seconds % 60
    }))));

    function addRecord() {
        const distance = (recordDistance === 'custom' ? customDistance : recordDistance).trim();
        const seconds = parseTime(recordTime);
        if (!distance || !Number.isFinite(seconds) || seconds >= 360000) {
            recordError = '거리와 100시간 미만의 완주 시간을 입력해 주세요.';
            return;
        }
        records = [...records, { id: ++recordId, sport: recordSport, distance, name: recordName.trim(), record_date: recordDate, seconds }];
        recordDistance = '';
        customDistance = '';
        recordName = '';
        recordTime = '';
        recordDate = '';
        recordError = '';
        showRecordForm = false;
    }
</script>

<svelte:head>
    <title>회원가입 — 엔듀로허브</title>
    <meta name="robots" content="noindex" />
</svelte:head>

<section class="eh-panel onboarding" aria-labelledby="onboarding-title" aria-busy={!!pending}>
    {#if step < 5}
        <ol class="steps" aria-label="가입 진행 단계">
            {#each steps as label, index (label)}
                <li aria-current={index === step ? 'step' : undefined} class:finished={index < step}>{label}</li>
            {/each}
        </ol>
    {/if}

    <header class="head">
        <h1 class="eh-h1" id="onboarding-title" tabindex="-1" bind:this={heading}>
            {step === 0 ? (showCode ? '인증 코드 입력' : '이메일 인증')
                : step === 1 ? '닉네임 설정'
                : step === 2 ? '관심 종목'
                : step === 3 ? '관심 지역'
                : step === 4 ? '완주 기록'
                : '가입이 완료되었습니다'}
        </h1>
        {#if step === 0}
            {#if showCode}<p><strong>{sentTo}</strong>로 보낸 6자리 인증 코드를 입력하세요.</p>
            {:else}<p>인증 코드를 받을 이메일을 입력하고 필수 항목을 확인해 주세요.</p>{/if}
        {:else if step === 1}<p>커뮤니티에서 사용할 이름입니다. 마이페이지에서 바꿀 수 있습니다.</p>
        {:else if step === 2}<p>추천받고 싶은 종목을 선택하세요. 여러 종목을 고를 수 있습니다.</p>
        {:else if step === 3}<p>주로 참가하는 지역을 선택하세요. 여러 지역을 고를 수 있습니다.</p>
        {:else if step === 4}<p>최근 완주 기록을 추가하면 러닝 도구에서 바로 사용할 수 있습니다.</p>
        {/if}
    </header>

    {#if requestError || serverError}<p class="form-error" role="alert">{requestError || serverError}</p>{/if}

    {#if step === 0 && !showCode}
        <form class="auth-fields" method="POST" action="?/sendEmail" use:enhance={send}>
            <Field type="email" name="email" label="이메일" autocomplete="email" placeholder="you@example.com" bind:value={email} required />
            <fieldset class="consents">
                <legend class="eh-field__label">가입 동의</legend>
                <label><input type="checkbox" bind:checked={terms} required /><span><a href="/terms" target="_blank" rel="noopener">서비스 이용약관</a>에 동의합니다 <small>필수</small></span></label>
                <label><input type="checkbox" bind:checked={privacy} required /><span><a href="/privacy" target="_blank" rel="noopener">개인정보 수집·이용 및 처리방침</a>을 확인했습니다 <small>필수</small></span></label>
                <label><input type="checkbox" bind:checked={updates} /><span>대회 일정과 이벤트 소식 이메일을 받습니다 <small>선택</small></span></label>
            </fieldset>
            <Button type="submit" variant="signal" fullWidth disabled={!canSend || !!pending || (email.trim() === sentTo && secondsRemaining > 0)}>
                {pending === 'send' ? '발송 중…' : '인증 코드 보내기'}
            </Button>
            <Button variant="ghost" fullWidth disabled={!canSend || !!pending} onclick={() => openCode(email.trim())}>이미 받은 코드 입력</Button>
        </form>
        <a class="text-link" href={retry}>소셜 계정 다시 선택</a>
    {:else if step === 0}
        <form class="auth-fields" method="POST" action="?/verifyEmail" use:enhance={verify}>
            <input type="hidden" name="email_updates_opt_in" value={String(updates)} />
            <div class="eh-field">
                <label for="verification-code" class="eh-field__label">인증 코드</label>
                <input class="eh-input code-input" id="verification-code" name="code"
                    bind:this={otp} value={code} type="text" inputmode="numeric" autocomplete="one-time-code"
                    pattern={'[0-9]{6}'} required aria-invalid={form?.action === 'verifyEmail' && !!serverError}
                    oninput={(event) => { code = normalizeCode(event.currentTarget.value); event.currentTarget.value = code; }} />
            </div>
            <Button type="submit" variant="signal" fullWidth disabled={code.length !== 6 || !!pending}>
                {pending === 'verify' ? '확인 중…' : '인증 확인'}
            </Button>
        </form>
        <div class="actions">
            <Button variant="secondary" disabled={!!pending} onclick={() => { showCode = false; requestError = ''; }}>이메일 변경</Button>
            <form method="POST" action="?/sendEmail" use:enhance={send}>
                <input type="hidden" name="email" value={sentTo} />
                <Button type="submit" variant="secondary" disabled={secondsRemaining > 0 || !!pending}>코드 다시 보내기</Button>
            </form>
        </div>
        {#if secondsRemaining > 0}<p class="hint">{secondsRemaining}초 후 코드를 다시 보낼 수 있습니다.</p>{/if}
    {:else if step === 1}
        <form class="auth-fields" method="POST" action="?/setNickname" use:enhance={saveNickname}>
            <Field label="닉네임" name="nickname" autocomplete="nickname" bind:value={nickname} minlength="2" maxlength="50" required
                placeholder="2–50자" aria-describedby="nickname-hint" aria-invalid={!!serverError} error={!!serverError} />
            <p class="hint" id="nickname-hint">한글, 영문, 숫자, 밑줄과 하이픈을 사용할 수 있습니다.</p>
            <Button type="submit" variant="signal" fullWidth disabled={nickname.trim().length < 2 || !!pending}>
                {pending === 'nickname' ? '저장 중…' : '닉네임 저장'}
            </Button>
        </form>
    {:else if step === 2 || step === 3}
        <div class="chips" role="group" aria-label={step === 2 ? '종목 선택' : '지역 선택'}>
            {#if step === 2}
                {#each sportsOptions as item (item.value)}
                    <FilterChip selected={sports.includes(item.value)} onclick={() => (sports = toggle(sports, item.value))}>{item.label}</FilterChip>
                {/each}
            {:else}
                {#each regionOptions as region (region)}
                    <FilterChip selected={regions.includes(region)} onclick={() => (regions = toggle(regions, region))}>{region}</FilterChip>
                {/each}
            {/if}
        </div>
        <div class="actions actions-end">
            {#if step === 3}<Button variant="secondary" onclick={() => move(2)}>이전</Button>{/if}
            <Button variant="signal" onclick={() => move(step + 1)}>
                {(step === 2 ? sports.length : regions.length) ? '다음' : '건너뛰기'}
            </Button>
        </div>
    {:else if step === 4}
        {#if records.length}
            <ul class="record-list">
                {#each records as record (record.id)}
                    <li>
                        <div><strong>{record.name || record.distance}</strong><span class="hint">{fmtTime(record.seconds)}</span></div>
                        <Button variant="ghost" size="sm" onclick={() => (records = records.filter((item) => item.id !== record.id))}
                            aria-label={(record.name || record.distance) + ' 기록 삭제'}>삭제</Button>
                    </li>
                {/each}
            </ul>
        {/if}
        {#if showRecordForm}
            <form class="record-form auth-fields" onsubmit={(event) => { event.preventDefault(); addRecord(); }}>
                <Select label="종목" options={sportsOptions} value={recordSport} onchange={(event) => { recordSport = (event.target as HTMLSelectElement).value; recordDistance = ''; }} />
                <Select label="거리 또는 종목 구분" options={[{ value: '', label: '선택' }, ...(distances[recordSport] ?? []), { value: 'custom', label: '직접 입력' }]} bind:value={recordDistance} />
                {#if recordDistance === 'custom'}<Field label="거리 직접 입력" bind:value={customDistance} maxlength="50" />{/if}
                <Field label="완주 시간" placeholder="예: 1:42:15" bind:value={recordTime} required />
                <div class="record-fields">
                    <Field label="대회명 (선택)" bind:value={recordName} maxlength="100" />
                    <Field label="대회 날짜 (선택)" type="date" bind:value={recordDate} />
                </div>
                {#if recordError}<p class="form-error" role="alert">{recordError}</p>{/if}
                <div class="actions actions-end">
                    <Button variant="secondary" onclick={() => (showRecordForm = false)}>닫기</Button>
                    <Button type="submit" variant="signal">기록 저장</Button>
                </div>
            </form>
        {:else}
            <div class="actions"><Button variant="secondary" onclick={() => (showRecordForm = true)}>기록 추가</Button></div>
        {/if}

        <form method="POST" action="?/complete" use:enhance={complete}>
            <input type="hidden" name="preferred_sports" value={sports.join(',')} />
            <input type="hidden" name="preferred_regions" value={regions.join(',')} />
            <input type="hidden" name="records" value={recordsPayload} />
            <div class="actions actions-end">
                <Button variant="secondary" disabled={!!pending} onclick={() => move(3)}>이전</Button>
                <Button type="submit" variant="signal" disabled={!!pending || showRecordForm}>
                    {pending === 'complete' ? '저장 중…' : records.length ? '저장하고 완료' : '기록 건너뛰고 완료'}
                </Button>
            </div>
        </form>
    {:else}
        {#if requestedCount > savedCount}
            <p class="form-error" role="status">{requestedCount}개 중 {savedCount}개 기록을 저장했습니다. 남은 기록은 마이페이지에서 추가할 수 있습니다.</p>
        {:else if savedCount > 0}
            <p class="hint">{savedCount}개 완주 기록을 저장했습니다.</p>
        {/if}
        <div class="actions">
            <Button variant="signal" href={data.returnTo}>{data.returnTo === '/' ? '대회 일정 보기' : '이전 화면으로 돌아가기'}</Button>
            <Button variant="secondary" href="/mypage">마이페이지</Button>
        </div>
    {/if}
</section>

<style>
    .onboarding { display: grid; gap: var(--sp-5); width: min(100%, 560px); margin-inline: auto; padding: var(--sp-6); }
    .steps { display: grid; grid-template-columns: repeat(5, minmax(0, 1fr)); gap: 4px; color: var(--text-muted); font-size: var(--text-caption); text-align: center; }
    .steps li { padding: 5px 0; border-radius: var(--r-1); }
    .steps .finished { color: var(--text-accent); }
    .steps li[aria-current] { background: var(--accent-tint); color: var(--text-accent); font-weight: var(--w-heading); }
    .head { display: grid; gap: var(--heading-gap); }
    .head h1:focus { outline: none; }
    .head p, .hint { color: var(--text-muted); overflow-wrap: anywhere; font-size: var(--text-body-sm); }
    .hint { font-size: var(--text-caption); }
    .auth-fields { display: grid; gap: var(--sp-4); }
    .consents, .record-form { display: grid; gap: var(--sp-3); background: var(--bg-section); padding: var(--sp-3); border-radius: var(--r-2); }
    .consents legend { padding-block: var(--value-gap); }
    .consents label { display: flex; align-items: flex-start; gap: var(--sp-2); font-size: var(--text-body-sm); }
    .consents input { flex: 0 0 16px; width: 16px; height: 16px; margin-top: 3px; accent-color: var(--accent); }
    .consents small { margin-left: 4px; color: var(--text-muted); font-size: var(--text-caption); }
    .consents a, .text-link { color: var(--text-accent); text-decoration: underline; text-underline-offset: 3px; }
    .text-link { width: fit-content; font-size: var(--text-body-sm); }
    .code-input { font-variant-numeric: tabular-nums; letter-spacing: 0.15em; }
    .form-error { padding: var(--sp-3); background: var(--danger-bg); color: var(--danger); border-radius: var(--r-2); font-size: var(--text-body-sm); overflow-wrap: anywhere; }
    .chips, .actions { display: flex; flex-wrap: wrap; align-items: center; gap: var(--sp-2); }
    .actions-end { justify-content: flex-end; }
    .record-fields { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: var(--sp-2); }
    .record-fields :global(input) { min-width: 0; width: 100%; }
    .record-list li, .record-list li > div { display: flex; align-items: baseline; flex-wrap: wrap; gap: var(--sp-2); }
    .record-list li { justify-content: space-between; padding-block: var(--sp-2); border-bottom: var(--border-hair); }
    @media (max-width: 800px) { .onboarding { padding: var(--sp-4); } }
    @media (max-width: 400px) { .record-fields { grid-template-columns: minmax(0, 1fr); } }
</style>
