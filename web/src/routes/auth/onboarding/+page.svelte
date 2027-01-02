<script lang="ts">
    import { applyAction, enhance } from '$app/forms';
    import { invalidate } from '$app/navigation';
    import type { SubmitFunction } from '@sveltejs/kit';
    import { onDestroy, tick, untrack } from 'svelte';
    import { Button, Field, FilterChip } from '$lib/components/eh';
    import { loginHref, normalizeVerificationCode, raceContext } from '$lib/auth-return';
    import { durationLabel } from '$lib/tools';
    import FreeRecordForm, { sportsOptions, type FreeRecordInput } from '$lib/components/FreeRecordForm.svelte';
    import type { AuthUser } from '$lib/types';

    let { data, form } = $props();
    const steps = ['이메일', '닉네임', '관심 설정', '완주 기록'];
    const regionOptions = ['서울', '경기', '인천', '부산', '대구', '광주', '대전', '울산', '세종', '강원', '충북', '충남', '전북', '전남', '경북', '경남', '제주'];
    const interestSports = sportsOptions.map((item) => item.value === 'running' ? { ...item, label: '마라톤' } : item);
    const returnRace = $derived(raceContext(data.returnTo));

    let step = $state<number>(untrack(() => data.startStep));
    let heading = $state<HTMLHeadingElement>();
    let otp = $state<HTMLInputElement>();
    let email = $state(untrack(() => data.user?.email || data.pendingEmail || ''));
    let nickname = $state(untrack(() => data.user?.nickname ?? ''));
    let sports = $state<string[]>(untrack(() => data.user?.preferredSports ?? []));
    let regions = $state<string[]>(untrack(() => data.user?.preferredRegions ?? []));
    let nationwide = $state(false);
    let terms = $state(false);
    let privacy = $state(false);
    let updates = $state(untrack(() => !!data.user?.emailUpdatesOptIn));
    let showCode = $state(false);
    let sentTo = $state('');
    let code = $state('');
    let otpFocused = $state(false);
    let resendUntil = $state(0);
    let expiresUntil = $state(0);
    let now = $state(0);
    let timer: ReturnType<typeof setInterval> | undefined;
    let pending = $state<'send' | 'verify' | 'nickname' | 'complete' | null>(null);
    let requestError = $state('');
    const secondsRemaining = $derived(Math.max(0, Math.ceil((resendUntil - now) / 1000)));
    const expiresRemaining = $derived(Math.max(0, Math.ceil((expiresUntil - now) / 1000)));
    const expiryLabel = $derived(
        expiresRemaining > 0
            ? `${String(Math.floor(expiresRemaining / 60)).padStart(2, '0')}:${String(expiresRemaining % 60).padStart(2, '0')} 남음`
            : ''
    );
    const validEmail = $derived(/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(email.trim()));
    const canSend = $derived(validEmail && terms && privacy);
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
            : step === 3 && form?.action === 'complete' ? firstError(form.errors) : ''
    );

    async function move(next: number) {
        if (next === 4) await invalidate('app:auth');
        step = next;
        requestError = '';
        await tick();
        heading?.focus();
    }

    function startCooldown() {
        clearInterval(timer);
        now = Date.now();
        resendUntil = now + 60000;
        expiresUntil = now + 600000;
        timer = setInterval(() => {
            now = Date.now();
            if (now >= Math.max(resendUntil, expiresUntil)) clearInterval(timer);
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
        await move(!nickname ? 1 : member.onboardingCompleted ? 4 : 2);
    });
    const saveNickname = submitAction('nickname', async (result) => {
        const member = result.user as AuthUser;
        if (member) await move(member.onboardingCompleted ? 4 : 2);
    });
    let savedCount = $state(0);
    let requestedCount = $state(0);
    let savedMember = $state<AuthUser | null>(null);
    const complete = submitAction('complete', async (result) => {
        if (result.done) {
            savedCount = Number(result.recordsSaved ?? 0);
            requestedCount = records.length;
            savedMember = (result.user as AuthUser) ?? null;
            await move(4);
        }
    });

    function toggle(values: string[], value: string) {
        return values.includes(value) ? values.filter((item) => item !== value) : [...values, value];
    }

    let showRecordForm = $state(false);
    let records = $state<Array<FreeRecordInput & { id: number }>>([]);
    let recordId = 0;
    const recordsPayload = $derived(JSON.stringify(records.map(({ id, ...record }) => record)));

    function addRecord(record: FreeRecordInput) {
        records = [...records, { ...record, id: ++recordId }];
        showRecordForm = false;
    }
</script>

<svelte:head>
    <title>회원가입 - 엔듀로허브</title>
    <meta name="robots" content="noindex" />
</svelte:head>

<section class="eh-panel onboarding" aria-labelledby="onboarding-title" aria-busy={!!pending}>
    {#if step < 4}
        <ol class="steps" aria-label="가입 진행 단계">
            {#each steps as label, index (label)}
                <li aria-current={index === step ? 'step' : undefined} class:finished={index < step}>
                    {#if index < step}<span aria-hidden="true">✓ </span>{label}{:else}<span aria-hidden="true">{index + 1}. </span>{label}{/if}
                </li>
            {/each}
        </ol>
    {/if}

    <header class="head">
        {#if step === 4}<span class="done-badge">가입 완료</span>{/if}
        <h1 class="eh-h1" id="onboarding-title" tabindex="-1" bind:this={heading}>
            {step === 0 ? (showCode ? '인증 코드 입력' : '이메일 인증')
                : step === 1 ? '닉네임 설정'
                : step === 2 ? '관심 설정'
                : step === 3 ? '완주 기록'
                : '가입이 완료되었습니다'}
        </h1>
        {#if step === 0}
            {#if showCode}<p><strong>{sentTo}</strong>로 보낸 6자리 인증 코드를 입력하세요.</p>
            {:else}<p>기존 계정을 보호하고 대회 접수 알림을 정확히 보내기 위해 이메일 소유 여부를 한 번 확인합니다.</p>{/if}
        {:else if step === 1}<p>리뷰와 커뮤니티 글에 표시할 이름입니다. 가입 후 마이페이지에서 언제든 바꿀 수 있습니다.</p>
        {:else if step === 2}<p>관심 종목과 지역을 선택하세요. 고른 조건에 맞는 대회 일정과 마감 소식을 우선 추천해 드립니다.</p>
        {:else if step === 3}<p>예전 완주 기록이 있다면 한 건만 넣어두세요. 러닝 도구에서 매번 다시 입력하지 않아도 됩니다.</p>
        {:else}<p>설정한 관심 조건으로 대회 일정과 알림을 바로 받아볼 수 있습니다.</p>
        {/if}
    </header>

    {#if requestError || serverError}<p class="form-error" role="alert">{requestError || serverError}</p>{/if}

    {#if step === 0 && !showCode}
        <form class="auth-fields" method="POST" action="?/sendEmail" use:enhance={send}>
            <Field type="email" name="email" label="이메일" autocomplete="email" placeholder="you@example.com" bind:value={email} required />
            <fieldset class="consents">
                <legend class="sr-only">가입 동의</legend>
                <div class="consents-head">
                    <span class="consents-title">가입 동의</span>
                    <label class="consent-all"><input type="checkbox" data-consent-all checked={terms && privacy && updates} onchange={(event) => { terms = privacy = updates = event.currentTarget.checked; }} /><strong>전체 동의</strong></label>
                </div>
                <label>
                    <input type="checkbox" bind:checked={terms} required />
                    <small>필수</small>
                    <span><a href="/terms" target="_blank" rel="noopener">서비스 이용약관</a>에 동의합니다</span>
                </label>
                <label>
                    <input type="checkbox" bind:checked={privacy} required />
                    <small>필수</small>
                    <span><a href="/privacy" target="_blank" rel="noopener">개인정보 수집·이용 및 처리방침</a>을 확인했습니다</span>
                </label>
                <label>
                    <input type="checkbox" bind:checked={updates} />
                    <small>선택</small>
                    <span>대회 일정과 이벤트 소식 이메일을 받습니다</span>
                </label>
            </fieldset>
            <Button type="submit" variant="signal" fullWidth disabled={!canSend || !!pending || (email.trim() === sentTo && secondsRemaining > 0)}>
                {pending === 'send' ? '발송 중…' : '인증 코드 보내기'}
            </Button>
            {#if !terms || !privacy}<p class="hint">계속하려면 필수 항목을 확인해 주세요.</p>{/if}
            <div class="foot-links">
                <a class="text-link" href={retry}>소셜 계정 다시 선택</a>
                <button type="button" class="text-btn" disabled={!canSend || !!pending} onclick={() => openCode(email.trim())}>이미 받은 코드 입력</button>
            </div>
        </form>
    {:else if step === 0}
        <form class="auth-fields" method="POST" action="?/verifyEmail" use:enhance={verify}>
            <input type="hidden" name="email_updates_opt_in" value={String(updates)} />
            <input type="hidden" name="terms_agreed" value={String(terms)} />
            <input type="hidden" name="privacy_agreed" value={String(privacy)} />
            <div class="eh-field">
                <div class="code-label-row">
                    <label for="verification-code" class="eh-field__label">인증 코드</label>
                    {#if expiryLabel}<span class="code-expiry eh-data">유효시간 {expiryLabel}</span>{/if}
                </div>
                <div class="code-control">
                <div class="code-slots" aria-hidden="true">{#each Array(6) as _, index}<span class:filled={!!code[index]} class:active={otpFocused && index === Math.min(code.length, 5)}>{code[index] || ''}</span>{/each}</div>
                <input class="code-input" id="verification-code" name="code"
                    bind:this={otp} value={code} type="text" inputmode="numeric" autocomplete="one-time-code"
                    pattern={'[0-9]{6}'} required aria-invalid={form?.action === 'verifyEmail' && !!serverError}
                    onfocus={() => (otpFocused = true)}
                    onblur={() => (otpFocused = false)}
                    oninput={(event) => { code = normalizeVerificationCode(event.currentTarget.value); event.currentTarget.value = code; }} />
                </div>
            </div>
            <Button type="submit" variant="signal" fullWidth disabled={code.length !== 6 || !!pending}>
                {pending === 'verify' ? '확인 중…' : '인증 확인'}
            </Button>
        </form>
        <div class="actions actions-between">
            <Button variant="secondary" disabled={!!pending} onclick={() => { showCode = false; requestError = ''; }}>이메일 변경</Button>
            <form method="POST" action="?/sendEmail" use:enhance={send}>
                <input type="hidden" name="email" value={sentTo} />
                <Button type="submit" variant="secondary" disabled={secondsRemaining > 0 || !!pending}>{secondsRemaining > 0 ? `${secondsRemaining}초 후 다시 보내기` : '코드 다시 보내기'}</Button>
            </form>
        </div>
        <p class="help-box">인증 코드는 발송 후 10분 동안 유효합니다. 메일이 보이지 않으면 스팸함을 확인해 주세요. 다른 기기에서 메일을 열었다면 이 화면으로 돌아와 코드를 입력해 주세요.</p>
    {:else if step === 1}
        <form class="auth-fields" method="POST" action="?/setNickname" use:enhance={saveNickname}>
            <div class="nick-field">
                <div class="nick-head">
                    <label for="onboarding-nickname" class="eh-field__label">닉네임</label>
                    <span class="nick-count eh-data">{nickname.length} / 50자</span>
                </div>
                <input id="onboarding-nickname" class="eh-input" class:eh-input--error={!!serverError}
                    name="nickname" autocomplete="nickname" bind:value={nickname} minlength="2" maxlength="50" required
                    placeholder="2–50자" aria-describedby="nickname-hint" aria-invalid={!!serverError} />
            </div>
            <p class="hint" id="nickname-hint">2~50자. 한글, 영문, 숫자, 공백, 밑줄과 하이픈을 사용할 수 있습니다.</p>
            <div class="preview-row" aria-hidden="true">
                <span class="preview-av">{nickname.trim().charAt(0) || '엔'}</span>
                <div class="preview-meta">
                    <span class="preview-label">리뷰·게시글 표시 예시</span>
                    <strong>{nickname.trim() || '닉네임'}</strong>
                </div>
            </div>
            <Button type="submit" variant="signal" fullWidth disabled={nickname.trim().length < 2 || !!pending}>
                {pending === 'nickname' ? '저장 중…' : '닉네임 저장'}
            </Button>
        </form>
    {:else if step === 2}
        <div class="interest-group">
            <div class="interest-heading">
                <h2>관심 종목</h2>
                <div class="interest-meta">
                    <span class="interest-count">{sports.length}개 선택됨</span>
                    <button class="skip" type="button" onclick={() => sports = []}>종목 건너뛰기</button>
                </div>
            </div>
            <div class="chips" role="group" aria-label="종목 선택">
                {#each interestSports as item (item.value)}
                    <FilterChip selected={sports.includes(item.value)} onclick={() => (sports = toggle(sports, item.value))}>{item.label}</FilterChip>
                {/each}
            </div>
        </div>
        <div class="interest-group">
            <div class="interest-heading">
                <h2>관심 지역</h2>
                <div class="interest-meta">
                    <span class="interest-count">{nationwide ? '전국' : `${regions.length}개 선택됨`}</span>
                    <button class="skip" type="button" onclick={() => { regions = []; nationwide = false; }}>지역 건너뛰기</button>
                </div>
            </div>
            <div class="chips" role="group" aria-label="지역 선택">
                <FilterChip selected={nationwide} onclick={() => { nationwide = !nationwide; regions = []; }}>전국</FilterChip>
                {#each regionOptions as region (region)}
                    <FilterChip selected={regions.includes(region)} onclick={() => { nationwide = false; regions = toggle(regions, region); }}>{region}</FilterChip>
                {/each}
            </div>
        </div>
        <div class="actions actions-between interest-actions">
            <Button variant="secondary" onclick={() => move(1)}>이전</Button>
            <div class="interest-actions__right">
                <button class="skip" type="button" onclick={() => { sports = []; regions = []; nationwide = false; move(3); }}>모두 건너뛰기</button>
                <Button variant="signal" onclick={() => move(3)}>다음 단계로</Button>
            </div>
        </div>
    {:else if step === 3}
        {#if records.length}
            <ul class="record-list">
                {#each records as record (record.id)}
                    <li>
                        <div><strong>{record.name || record.distance}</strong><span class="hint">{durationLabel(record.hours * 3600 + record.minutes * 60 + record.seconds)}</span></div>
                        <Button variant="ghost" size="sm" disabled={!!pending} onclick={() => (records = records.filter((item) => item.id !== record.id))}
                            aria-label={`${record.name || record.distance} 기록 삭제`}>삭제</Button>
                    </li>
                {/each}
            </ul>
        {/if}
        {#if showRecordForm}
            <FreeRecordForm onsave={addRecord} oncancel={() => showRecordForm = false} />
        {:else if !records.length}
            <div class="record-empty">
                <strong>아직 추가한 기록이 없습니다</strong>
                <p>예: 10K 52분을 입력하면 페이스 계산기와 훈련 플랜의 기준 기록으로 바로 연결됩니다.</p>
                <Button variant="secondary" disabled={!!pending} onclick={() => (showRecordForm = true)}>기록 추가</Button>
            </div>
        {:else}
            <div class="actions"><Button variant="secondary" disabled={!!pending} onclick={() => (showRecordForm = true)}>기록 추가</Button></div>
        {/if}

        <form method="POST" action="?/complete" use:enhance={complete}>
            <input type="hidden" name="preferred_sports" value={sports.join(',')} />
            <input type="hidden" name="preferred_regions" value={regions.join(',')} />
            <input type="hidden" name="nationwide" value={String(nationwide)} />
            <input type="hidden" name="records" value={recordsPayload} />
            <div class="actions actions-between">
                <Button variant="secondary" disabled={!!pending} onclick={() => move(2)}>이전</Button>
                <Button type="submit" variant="signal" disabled={!!pending || showRecordForm}>
                    {pending === 'complete' ? '저장 중…' : records.length ? '저장하고 완료' : '나중에 입력하고 가입 완료'}
                </Button>
            </div>
            {#if showRecordForm}<p class="hint">기록을 저장하거나 닫은 뒤 완료할 수 있습니다.</p>{/if}
        </form>
    {:else}
        <p class="welcome">{nickname}님, 환영합니다.</p>
        {#if savedMember}
            <div class="summary-box">
                <div class="summary-row"><span>저장된 관심 종목:</span><strong>{savedMember.preferredSports?.length ? savedMember.preferredSports.map((value) => interestSports.find((item) => item.value === value)?.label || value).join(', ') : '없음'}</strong></div>
                <div class="summary-row"><span>저장된 관심 지역:</span><strong>{savedMember.preferredRegions?.length ? savedMember.preferredRegions.join(', ') : '지역 제한 없음'}</strong></div>
                <div class="summary-row"><span>완주 기록:</span><strong>{savedCount > 0 ? `${savedCount}개 저장됨` : '나중에 추가'}</strong></div>
            </div>
        {/if}
        {#if requestedCount > savedCount}
            <p class="form-error" role="status">{requestedCount}개 중 {savedCount}개 기록을 저장했습니다. 남은 기록은 마이페이지에서 추가할 수 있습니다.</p>
        {/if}
        <div class="done-actions">
            <Button variant="signal" fullWidth href={data.returnTo}>{data.returnTo === '/' ? '대회 일정 보기' : returnRace ? `${returnRace.title}로 이동` : '이전 화면으로 돌아가기'}</Button>
            <Button variant="secondary" fullWidth href="/mypage">마이페이지</Button>
        </div>
    {/if}
</section>

<style>
    .onboarding { display: grid; gap: var(--sp-5); width: min(100%, var(--container-interest)); margin-inline: auto; padding: var(--sp-6); }
    .steps { display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); gap: 6px; color: var(--text-muted); font-size: var(--text-caption); text-align: center; }
    .steps li { padding: 6px 4px; border-radius: var(--r-1); background: var(--bg-section); border: 1px solid transparent; }
    .steps .finished { background: var(--positive-bg); color: var(--positive); font-weight: 600; }
    .steps li[aria-current] { background: var(--accent-tint); border-color: var(--accent-border); color: var(--text-accent); font-weight: var(--w-heading); }
    .head { display: grid; gap: var(--heading-gap); }
    .head h1:focus { outline: none; }
    .head p, .hint { color: var(--text-muted); overflow-wrap: anywhere; font-size: var(--text-body-sm); }
    .hint { font-size: var(--text-caption); }
    .auth-fields { display: grid; gap: var(--sp-4); }
    .consents { display: grid; gap: var(--sp-3); background: var(--bg-section); padding: var(--sp-4); border: var(--border-hair); border-radius: var(--r-2); }
    .consents-head { display: flex; align-items: center; justify-content: space-between; gap: var(--sp-2); padding-bottom: var(--sp-2); border-bottom: var(--border-hair); }
    .consents-title { font-size: var(--text-caption); font-weight: var(--w-heading); color: var(--text-strong); }
    .consent-all { align-items: center !important; cursor: pointer; }
    .consent-all input { margin-top: 0 !important; }
    .consents label { display: flex; align-items: flex-start; gap: var(--sp-2); font-size: var(--text-body-sm); }
    .consents input { flex: 0 0 16px; width: 16px; height: 16px; margin-top: 3px; accent-color: var(--accent); }
    .consents small { flex: none; font-weight: 600; line-height: 22px; color: var(--text-muted); font-size: var(--text-caption); }
    .consents input:required + small { color: var(--text-strong); }
    .consents span { word-break: keep-all; overflow-wrap: anywhere; }
    .consents a, .text-link { color: var(--text-accent); text-decoration: underline; text-underline-offset: 3px; }
    .foot-links { display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between; gap: var(--sp-2); padding-top: var(--sp-2); border-top: var(--border-hair); }
    .text-btn { font-size: var(--text-body-sm); font-weight: 600; color: var(--text-body); text-decoration: underline; text-underline-offset: 3px; }
    .text-btn:hover:not(:disabled) { color: var(--text-accent); }
    .text-btn:disabled { opacity: 0.45; cursor: not-allowed; text-decoration: none; }
    .text-link { width: fit-content; font-size: var(--text-body-sm); }
    .code-label-row { display: flex; align-items: baseline; justify-content: space-between; gap: var(--sp-2); }
    .code-expiry { font-size: var(--text-caption); font-weight: 600; color: var(--text-accent); }
    .code-control { position: relative; }
    .code-slots { display: grid; grid-template-columns: repeat(6, minmax(0, 1fr)); gap: 8px; }
    .code-slots span {
        display: grid; place-items: center; min-height: 60px;
        border: var(--border-hair); border-radius: var(--r-2); background: var(--bg-section);
        font-family: var(--font-figures); font-size: 32px; font-weight: 700; color: var(--text-strong);
        font-variant-numeric: tabular-nums;
        transition: border-color var(--dur-fast) var(--ease-out), background-color var(--dur-fast) var(--ease-out);
    }
    .code-slots span.filled { border-color: var(--line-control); background: var(--paper-0); }
    .code-slots span.active { border-color: var(--accent-border); background: var(--accent-tint); }
    .code-input { position: absolute; inset: 0; width: 100%; height: 100%; opacity: 0; cursor: text; }
    .code-control:focus-within { outline: 2px solid var(--text-accent); outline-offset: 3px; border-radius: var(--r-2); }
    .help-box {
        padding: var(--sp-3); background: var(--bg-section); border: var(--border-hair); border-radius: var(--r-2);
        color: var(--text-muted); font-size: var(--text-caption); line-height: 1.55;
    }
    .done-badge {
        width: fit-content; padding: 4px 10px; border-radius: var(--r-1);
        background: var(--positive-bg); color: var(--positive);
        font-size: var(--text-xs); font-weight: var(--w-heading);
    }
    .nick-field { display: grid; gap: var(--field-gap); }
    .nick-head { display: flex; align-items: baseline; justify-content: space-between; gap: var(--sp-2); }
    .nick-count { font-size: var(--text-caption); color: var(--text-muted); }
    .preview-row {
        display: flex; align-items: center; gap: var(--sp-3);
        padding: var(--sp-3) var(--sp-4);
        background: var(--bg-section); border: var(--border-hair); border-radius: var(--r-2);
    }
    .preview-av {
        width: 34px; height: 34px; flex: none;
        display: grid; place-items: center;
        border-radius: var(--r-1); border: 1px solid var(--accent-border);
        background: var(--accent-tint); color: var(--text-accent);
        font-size: var(--text-body-sm); font-weight: 700;
    }
    .preview-meta { display: grid; gap: 2px; min-width: 0; }
    .preview-label { font-size: var(--text-caption); color: var(--text-muted); }
    .preview-meta strong { font-size: var(--text-body-sm); color: var(--text-strong); overflow-wrap: anywhere; }
    .welcome { font-size: var(--text-body); font-weight: var(--w-heading); color: var(--text-strong); }
    .summary-box {
        display: grid; gap: var(--sp-2); padding: var(--sp-4);
        background: var(--bg-section); border: var(--border-hair); border-radius: var(--r-2);
        font-size: var(--text-body-sm);
    }
    .summary-row { display: flex; align-items: baseline; justify-content: space-between; gap: var(--sp-3); }
    .summary-row span { color: var(--text-muted); }
    .summary-row strong { color: var(--text-strong); text-align: right; }
    .done-actions { display: grid; gap: var(--sp-2); }
    .form-error { padding: var(--sp-3); background: var(--danger-bg); color: var(--danger); border-radius: var(--r-2); font-size: var(--text-body-sm); overflow-wrap: anywhere; }
    .chips, .actions { display: flex; flex-wrap: wrap; align-items: center; gap: var(--sp-2); }
    .actions-between { justify-content: space-between; }
    .interest-actions__right { display: flex; flex-wrap: wrap; align-items: center; gap: var(--sp-3); }
    .interest-group {
        display: grid; gap: var(--sp-3); padding: var(--sp-4);
        background: var(--bg-section); border: var(--border-hair); border-radius: var(--r-2);
    }
    .interest-heading { display: flex; justify-content: space-between; align-items: baseline; gap: var(--sp-2); flex-wrap: wrap; }
    .interest-heading h2 { font-size: var(--text-body-sm); font-weight: var(--w-heading); color: var(--text-strong); }
    .interest-meta { display: flex; align-items: baseline; gap: var(--sp-3); }
    .interest-count { color: var(--text-accent); font-size: var(--text-caption); font-weight: 600; }
    .skip { color: var(--text-muted); font-size: var(--text-caption); width: fit-content; text-decoration: underline; text-underline-offset: 3px; }
    .skip:hover { color: var(--text-strong); }
    .chips :global(button) { min-height: 40px; }
    .record-empty {
        display: grid; justify-items: center; gap: var(--sp-3); text-align: center;
        border: 1px dashed var(--line-control); border-radius: var(--r-2);
        padding: var(--sp-6) var(--sp-4); background: var(--bg-section);
    }
    .record-empty strong { color: var(--text-strong); font-size: var(--text-body-sm); }
    .record-empty p { margin: 0; max-width: 38ch; color: var(--text-muted); font-size: var(--text-caption); line-height: 1.55; }
    .record-list li, .record-list li > div { display: flex; align-items: baseline; flex-wrap: wrap; gap: var(--sp-2); }
    .record-list li { justify-content: space-between; padding-block: var(--sp-2); border-bottom: var(--border-hair); }
    @media (max-width: 768px) {
        .onboarding { padding: var(--sp-4); }
        .interest-group { padding: var(--sp-3); }
        .interest-actions {
            position: sticky; bottom: 0; z-index: 1;
            display: grid; grid-template-columns: auto 1fr; align-items: center; gap: var(--sp-2);
            padding: var(--sp-3) var(--sp-4); margin: 0 calc(-1 * var(--sp-4)) calc(-1 * var(--sp-4));
            background: var(--surface-card); border-top: var(--border-hair);
        }
        .interest-actions__right { display: contents; }
        .interest-actions__right .skip { grid-column: 1 / -1; justify-self: center; order: 3; padding-top: 2px; }
        .interest-actions :global(.eh-btn--signal) { width: 100%; }
    }
</style>
