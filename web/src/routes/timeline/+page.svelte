<script lang="ts">
    import ShareMeta from '$lib/components/ShareMeta.svelte';
    import CalendarRaceList from '$lib/components/calendar/CalendarRaceList.svelte';
    import { raceCanonicalPath } from '$lib/seo/race-url';
    import { daysUntil, seasonRows, type SeasonRace } from '$lib/season';
    import { sportLabels } from '$lib/race';
    import SignInForm from '$lib/components/SignInForm.svelte';
    import { notify } from '$lib/notify';
    import { formatDate, formatDateDay, formatDateShort } from '$lib/date';
    import { StatBlock, Badge, Button, Modal, IconButton, Tabs } from '$lib/components/eh';
    import ConfirmDialog from '$lib/components/eh/ConfirmDialog.svelte';
    import RaceRecordFields, { finishTimeError } from '$lib/components/RaceRecordFields.svelte';
    import { clientApiFetch, isApiError } from '$lib/api.client';
    import { invalidateAll } from '$app/navigation';
    import { tick, untrack } from 'svelte';
    import type { Snapshot } from '@sveltejs/kit';

    let { data } = $props();

    const seasonToday = $derived(data.seasonToday);
    const year = $derived(data.seasonYear);
    const currentYear = $derived(data.currentYear);
    const isCurrentSeason = $derived(year === currentYear);
    const searchUrl = $derived(`/races?month_from=${year}-01&month_to=${year}-12`);
    const races = $derived(seasonRows(data.races, year, seasonToday));
    const scheduled = $derived(races.filter(r => !r.scheduleIssue));
    const nextRace = $derived(scheduled.find(r => r.date >= seasonToday));
    const goal = $derived(scheduled.find(r => r.mainGoal && r.date >= seasonToday));
    const logged = $derived(races.filter(r => r.userStatus === 'logged').length);
    const statusTabs = [
        { id: 'all', label: '전체' },
        { id: 'maybe', label: '관심' },
        { id: 'confirmed_going', label: '참가 예정' },
        { id: 'logged', label: '완주 기록' }
    ] as const;
    type Status = (typeof statusTabs)[number]['id'];
    let status = $state<Status>('all');
    let month = $state<number | null>(null);
    const months = $derived.by(() => {
        const counts = Array<number>(12).fill(0);
        for (const race of scheduled) counts[race.month - 1]++;
        return counts;
    });

    // Unverified dates never enter a month's results, but saved finishes remain accessible.
    function matches(r: SeasonRace) {
        if (status === 'all') return true;
        if (status === 'logged') return r.userStatus === 'logged';
        return !r.past && !r.scheduleIssue && r.userStatus === status;
    }
    const visible = $derived(scheduled.filter(r => (!month || r.month === month) && matches(r)));
    const upcoming = $derived(visible.filter(r => !r.past));
    const past = $derived(visible.filter(r => r.past).reverse());
    const issues = $derived(month ? [] : races.filter(r => r.scheduleIssue && matches(r)));
    const firstGroup = $derived(upcoming.length ? upcoming : past.length ? past : issues);
    const recent = $derived(isCurrentSeason && past.find(r => r.userStatus !== 'logged' && r.canLog
        && daysUntil(r.lastDay, seasonToday) >= -14));

    function clearFilters() {
        month = null;
        status = 'all';
    }

    function countdown(race?: SeasonRace) {
        return race ? `D-${daysUntil(race.date, seasonToday)}` : '—';
    }

    function seasonPath(target: number) {
        return target === currentYear ? '/timeline' : `/timeline?year=${target}`;
    }

    /** Human label for the logged course, derived from its code. */
    function loggedCourseLabel(r: SeasonRace): string {
        if (!r.loggedCode) return r.loggedLabel ?? '';
        const c = r.courses.find((c) => c.code === r.loggedCode);
        return c?.label ?? r.loggedLabel ?? r.loggedCode;
    }

    // ── Participation toggle (관심 ↔ 참가 예정) ──────────────────────────────
    let partBusy = $state<string | null>(null);

    async function setParticipation(r: SeasonRace, status: 'maybe' | 'confirmed_going') {
        if (partBusy || r.scheduleIssue) return;
        partBusy = r.slug;
        try {
            const res = await clientApiFetch<{ success?: boolean }>(
                `/me/races/${encodeURIComponent(r.slug)}/participation/`,
                { method: 'PUT', body: { status } },
            );
            if (res?.success) await invalidateAll();
            else notify(firstError(res) ?? '참가 상태를 저장하지 못했습니다. 다시 시도해 주세요.', 'error');
        } catch {
            notify('참가 상태를 저장하지 못했습니다. 다시 시도해 주세요.', 'error');
        } finally {
            partBusy = null;
        }
    }

    // ── Record logging (완주 기록 입력 / 수정 / 삭제) ────────────────────────
    let logOpen = $state(false);
    let logRace = $state<SeasonRace | null>(null);
    let logCode = $state('');
    const logFormId = $props.id();
    let logH = $state<number | undefined>(0);
    let logM = $state<number | undefined>(0);
    let logS = $state<number | undefined>(0);
    let logPb = $state(false);
    let logPublic = $state(false);
    let logBusy = $state(false);
    let logError = $state('');
    let confirmDelete = $state(false);
    let deleteError = $state('');
    const canSave = $derived(logRace?.canLog
        ? !!logCode && !finishTimeError(logH, logM, logS)
        : !!logRace?.result?.public && !logPublic);
    const isEditing = $derived(logRace?.userStatus === 'logged');

    // Year links reuse this page. Only history navigation should restore a selection.
    let filterYear = untrack(() => year);
    $effect(() => {
        if (filterYear === year) return;
        filterYear = year;
        clearFilters();
        closeLog();
    });

    export const snapshot: Snapshot<{ year: number; month: number | null; status: Status }> = {
        capture: () => ({ year, month, status }),
        restore: saved => {
            if (saved.year !== year) return;
            filterYear = year;
            month = saved.month && months[saved.month - 1] ? saved.month : null;
            status = scheduled.length ? saved.status : 'all';
        }
    };

    function openLog(r: SeasonRace) {
        if (!r.canLog && r.userStatus !== 'logged') return;
        logRace = r;
        logError = '';
        if (r.userStatus === 'logged') {
            const savedCode = r.loggedCode ?? '';
            logCode = !r.courseConfirmationRequired && r.courses.some((course) => course.code === savedCode)
                ? savedCode
                : '';
            const parts = (r.result?.time ?? '').split(':').map((n) => Number(n) || 0);
            if (parts.length === 3) {
                [logH, logM, logS] = parts;
            } else if (parts.length === 2) {
                logH = 0;
                [logM, logS] = parts;
            } else {
                logH = logM = logS = 0;
            }
            logPb = r.result?.pb ?? false;
            logPublic = r.result?.public ?? false;
        } else {
            const planned = r.courses.filter(course => r.plannedCodes?.includes(course.code));
            logCode = planned.length === 1 ? planned[0].code : r.courses.length === 1 ? r.courses[0].code : '';
            logH = logM = logS = 0;
            logPb = false;
            logPublic = false;
        }
        logOpen = true;
    }

    function closeLog() {
        confirmDelete = false;
        deleteError = '';
        logOpen = false;
        logRace = null;
        logError = '';
    }

    async function finishLog() {
        if (!logRace) return;
        const actionId = `${logFormId}-action-${logRace.slug}`;
        // Close stacked dialogs from the top so the editor can restore focus.
        if (confirmDelete) {
            confirmDelete = false;
            await tick();
        }
        closeLog();
        await invalidateAll();
        await tick();
        // A refresh can replace the edit button with a create button or vice versa.
        if (document.activeElement === document.body) {
            document.getElementById(actionId)?.focus({ preventScroll: true });
        }
    }

    function firstError(res: unknown): string | null {
        if (!isApiError(res)) return null;
        const errors = res.errors as Record<string, unknown>;
        for (const v of Object.values(errors)) {
            if (Array.isArray(v) && v.length) return String(v[0]);
            if (typeof v === 'string') return v;
        }
        return null;
    }

    function focusLogError(node: HTMLElement) {
        node.scrollIntoView({ block: 'nearest' });
        node.focus({ preventScroll: true });
    }

    async function submitLog(event: SubmitEvent) {
        event.preventDefault();
        if (!logRace || logBusy || confirmDelete || !canSave) return;
        logBusy = true;
        logError = '';
        try {
            const res = await clientApiFetch<{ success?: boolean }>(
                `/me/races/${encodeURIComponent(logRace.slug)}/result/`,
                {
                    method: logRace.canLog ? 'POST' : 'PATCH',
                    body: !logRace.canLog ? { is_public: false } : {
                        course_code: logCode,
                        hours: logH,
                        minutes: logM,
                        seconds: logS,
                        is_personal_best: logPb,
                        is_public: logPublic,
                    },
                },
            );
            if (res?.success) {
                await finishLog();
            } else {
                logError = firstError(res) ?? '기록 저장에 실패했습니다.';
            }
        } catch {
            logError = '기록 저장에 실패했습니다.';
        } finally {
            logBusy = false;
        }
    }

    async function deleteLog() {
        if (!logRace || !isEditing || !confirmDelete || logBusy) return;
        logBusy = true;
        deleteError = '';
        try {
            const res = await clientApiFetch<{ success?: boolean }>(
                `/me/races/${encodeURIComponent(logRace.slug)}/result/`,
                { method: 'DELETE' },
            );
            if (res?.success) {
                await finishLog();
            } else {
                deleteError = firstError(res) ?? '기록 삭제에 실패했습니다.';
            }
        } catch {
            deleteError = '기록 삭제에 실패했습니다.';
        } finally {
            logBusy = false;
        }
    }

</script>

<svelte:head>
    <title>시즌 타임라인 - 엔듀로허브</title>
    <meta name="description" content="관심 대회를 한눈에 보는 연간 타임라인" />
    <meta name="robots" content="noindex" />
</svelte:head>

<ShareMeta
    title="시즌 타임라인"
    description="관심 대회를 저장하고 접수 일정, 참가 계획과 완주 기록을 한 해 단위로 살펴보세요."
    image="/images/og-timeline.png"
/>

<div class="v-container eh-page timeline-page">
    <header class="eh-page-head">
        <h1 class="eh-h1">시즌 타임라인</h1>
        {#if data.isAuthed || data.explicitYear}
        <nav class="year" aria-label="시즌 선택">
            {#each [-1, 1] as step}
                {@const target = year + step}
                {@const enabled = target >= 2000 && target <= Math.min(data.latestYear, 9999)}
                {#if step === 1}<strong class="eh-data">{year}년</strong>{/if}
                <IconButton label={`${target}년 시즌 보기`} href={enabled ? seasonPath(target) : undefined} disabled={!enabled}>
                    <svg width="18" height="18" aria-hidden="true" viewBox="0 0 24 24" fill="none"
                        stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
                        <path d={step < 0 ? 'm15 6-6 6 6 6' : 'm9 6 6 6-6 6'} />
                    </svg>
                </IconButton>
            {/each}
            {#if !isCurrentSeason}<Button variant="secondary" size="sm" href="/timeline">올해</Button>{/if}
        </nav>
        {:else}
            <div class="guest-head-actions">
                <span class="season-label">{year} 시즌</span>
                <Button variant="secondary" size="sm" href={`/races/year/${year}`}>{year} 연간 일정</Button>
            </div>
        {/if}
        {#if !data.isAuthed}
            <p>관심 대회를 저장하고 한 해의 참가 일정과 완주 기록을 시간순으로 모아 봅니다.</p>
        {/if}
    </header>

    {#if !data.isAuthed}
        <div class="guest">
            <section aria-labelledby="suggestions">
                <div class="section-head">
                    <h2 id="suggestions" class="eh-h2">{isCurrentSeason ? '지금 접수 중인 대회' : `${year}년 대회`}</h2>
                    <span class="section-note">{isCurrentSeason ? '오늘 기준 마감 임박순' : `${year}년 주요 일정`}</span>
                </div>
                {#if data.seasonUnavailable}
                    {@render unavailable()}
                {:else if data.publicRaces.length}
                    <CalendarRaceList tabular narrowFallback rows={data.publicRaces} groupByDate={false} showYear showSport={false} hideSingleCount />
                    <div class="guest-foot">
                        <span>관심 대회를 저장하면 접수 마감일과 기록이 타임라인에 자동 정리됩니다.</span>
                        <a href={isCurrentSeason ? '/races?status=registration_open' : searchUrl}>
                            {isCurrentSeason ? '접수 중인 대회 더 보기' : `${year}년 대회 더 보기`}
                        </a>
                    </div>
                {:else}
                    <div class="eh-panel empty">
                        <p>{isCurrentSeason ? '지금 접수 중인 대회가 없습니다.' : `${year}년에 등록된 대회가 없습니다.`}</p>
                        <Button variant="secondary" href="/races">대회 찾기</Button>
                    </div>
                {/if}
            </section>
            <section aria-labelledby="start">
                <div class="section-head">
                    <h2 id="start" class="eh-h2">내 시즌 구성 예시</h2>
                    <span class="section-note">로그인 후 연도별 전환</span>
                </div>
                <div class="eh-panel guide">
                    <p class="guide-lede">관심 표시, 참가 예정, 완주 기록이 한 흐름으로 쌓입니다.</p>
                    <ul class="sample-timeline" aria-label="시즌 타임라인 예시">
                        <li>
                            <span class="sample-date eh-data">01.23</span>
                            <span class="sample-body"><strong>북극곰 마라톤</strong><small>목표 · 예시</small></span>
                            <Badge status="open">참가 예정</Badge>
                        </li>
                        <li>
                            <span class="sample-date eh-data">03.27</span>
                            <span class="sample-body"><strong>양천마라톤대회</strong><small>10km · 예시</small></span>
                            <Badge status="upcoming">관심 · 알림</Badge>
                        </li>
                        <li>
                            <span class="sample-date eh-data">10.18</span>
                            <span class="sample-body"><strong>전년 완주 기록</strong><small>하프 · 예시</small></span>
                            <span class="sample-record eh-data">1:48:24</span>
                        </li>
                    </ul>
                    <div class="guide-cta">
                        <SignInForm returnTo={seasonPath(year)}>
                            <Button variant="signal" fullWidth type="submit">로그인하고 시작하기</Button>
                        </SignInForm>
                        <span class="guide-hint">무료 · 10초 시작</span>
                    </div>
                </div>
            </section>
        </div>
    {:else if data.seasonUnavailable}
        {@render unavailable()}
    {:else if !races.length}
        <div class="eh-panel empty">
            <h2 class="eh-h2">{year}년에 저장한 대회가 없습니다</h2>
            <p>대회에서 관심을 표시하면 이곳에 일정이 추가됩니다.</p>
            <Button variant="signal" href={searchUrl}>대회 찾기</Button>
        </div>
    {:else}
        <section class="eh-panel summary" aria-label={`${year}년 시즌 요약`}>
            <div class="stats">
                <StatBlock size="sm" label="저장한 대회" value={races.length} unit="개" />
                <StatBlock size="sm" label="다음 대회" value={countdown(nextRace)} accent={!!nextRace} />
                <StatBlock size="sm" label="메인 목표" value={countdown(goal)} />
                <StatBlock size="sm" label="완주 기록" value={logged} unit="개" />
            </div>
            {#if scheduled.length}
                <div class="months" role="group" aria-label="개최 월로 대회 필터링">
                    {#each months as count, index}
                        {@const m = index + 1}
                        <button type="button" aria-pressed={month === m} disabled={!count}
                            aria-label={`${m}월 대회 ${count}개`}
                            onclick={() => month = month === m ? null : m}>
                            {m}월
                            <strong class="eh-data">{count || '–'}</strong>
                        </button>
                    {/each}
                </div>
            {/if}
        </section>

        {#if recent}
            {@const race = recent}
            <div class="reminder">
                <p><strong>{race.title}</strong> 완주하셨나요?</p>
                <Button variant="secondary" size="sm" onclick={() => openLog(race)}>기록 남기기</Button>
            </div>
        {/if}

        {#if scheduled.length}
            <div class="toolbar">
                <Tabs mode="group" items={statusTabs} activeId={status} label="참가 상태" onchange={id => status = id} />
                <div class="wide">{@render browse()}</div>
            </div>
        {/if}

        <div class="groups" aria-live="polite">
            {#if !visible.length && !issues.length}
                <div class="eh-panel empty">
                    <p>{month ? `${month}월에 ` : ''}선택한 조건에 맞는 대회가 없습니다.</p>
                    <Button variant="secondary" onclick={clearFilters}>전체 대회 보기</Button>
                </div>
            {/if}
            {@render group('다가오는 대회', upcoming)}
            {@render group('지난 대회', past)}
            {@render group('취소되거나 일정 확인이 필요한 대회', issues)}
        </div>
    {/if}
</div>

{#snippet browse()}
    {#if month}
        <Button variant="secondary" size="sm" onclick={() => month = null}>전체 월 보기</Button>
    {:else}
        <Button variant="secondary" size="sm" href={searchUrl}>대회 찾기</Button>
    {/if}
{/snippet}

{#snippet unavailable()}
    <div class="eh-panel empty">
        <h2 class="eh-h2">{year}년 시즌 일정을 불러오지 못했습니다</h2>
        <Button variant="secondary" href={seasonPath(year)} data-sveltekit-reload>다시 불러오기</Button>
    </div>
{/snippet}

{#snippet group(title: string, rows: SeasonRace[])}
    {#if rows.length}
        <section>
            <div class="section-head">
                <h2 class="eh-h2">{month ? `${month}월 ` : ''}{title} <span class="eh-data">{rows.length}개</span></h2>
                {#if rows === firstGroup && scheduled.length}<div class="compact">{@render browse()}</div>{/if}
            </div>
            <ul class="eh-panel list">
                {#each rows as r (r.slug)}
                    <li class:issue={!!r.scheduleIssue} id={`season-${r.slug}`}>
                        {#if !r.scheduleIssue}
                            <time datetime={r.date} class="eh-data">
                                <strong>{formatDateShort(r.date)}</strong>
                                <span>{formatDateDay(r.date)}</span>
                            </time>
                        {/if}
                        <div class="details">
                            <div class="title">
                                <a id={`${logFormId}-name-${r.slug}`} href={raceCanonicalPath(r.slug)}>{r.title}</a>
                                {#if r.mainGoal && !r.scheduleIssue}<span class="accent">메인 목표</span>{/if}
                            </div>
                            {#if !r.scheduleIssue}
                                <div class="meta">
                                    <span>{[r.region || r.location, sportLabels[r.sport] || r.sportLabel].filter(Boolean).join(' · ')}</span>
                                    {#if r.lastDay !== r.date}
                                        <span>{formatDateShort(r.date)} ~ {formatDateShort(r.lastDay)}</span>
                                    {/if}
                                    {#if !r.result && r.distances?.length}
                                        <span>
                                            {#each r.courses as course, i}
                                                {#if i}{' · '}{/if}<span class:accent={r.plannedCodes?.includes(course.code)}>{course.label}</span>
                                            {/each}
                                        </span>
                                    {/if}
                                </div>
                                {#if !r.past && !r.ongoing && r.userStatus !== 'logged' && r.registrationEnd}
                                    {@const left = daysUntil(r.registrationEnd, seasonToday)}
                                    <p class:urgent={left >= 0 && left <= 7}>
                                        {left < 0 ? '접수 마감됨' : '접수 마감'} {r.registrationEnd.startsWith(`${year}-`) ? formatDateShort(r.registrationEnd) : formatDate(r.registrationEnd)}
                                        {#if left >= 0}<strong class="eh-data">D-{left}</strong>{/if}
                                    </p>
                                {/if}
                            {/if}
                            {#if r.result}
                                <div class="result eh-data">
                                    {#if loggedCourseLabel(r)}<span>{loggedCourseLabel(r)}</span>{/if}
                                    <strong>{r.result.time}</strong>
                                    {#if r.result.pace}<span>{r.result.pace}</span>{/if}
                                    {#if r.result.pb}<span class="accent">개인 최고</span>{/if}
                                </div>
                            {/if}
                            {#if r.note}<p class="note">{r.note}</p>{/if}
                            {#if r.courseConfirmationRequired && r.canLog}
                                <p class="urgent">기록 수정에서 완주한 코스를 확인해 주세요.</p>
                            {/if}
                        </div>
                        <div class="actions" role="group" aria-labelledby={`${logFormId}-name-${r.slug}`}>
                            {#if r.scheduleIssue}
                                {#if r.scheduleIssue === 'cancelled'}<Badge status="cancelled" />
                                {:else}<Badge status="closing">일정 확인 필요</Badge>{/if}
                            {:else if r.userStatus === 'logged'}
                                <Badge status="open">완주</Badge>
                            {:else if r.ongoing}
                                <Badge status="live">진행 중</Badge>
                            {:else if r.past}
                                <Badge status="closed">기록 없음</Badge>
                            {:else if r.userStatus === 'confirmed_going'}
                                <Badge status="open">참가 예정</Badge>
                            {:else if !r.unsavedInterest}
                                <Badge status="upcoming">관심</Badge>
                            {/if}
                            {@render actions(r)}
                        </div>
                    </li>
                {/each}
            </ul>
        </section>
    {/if}
{/snippet}

{#snippet actions(r: SeasonRace)}
    {#if !r.scheduleIssue && !r.past && !r.ongoing && r.userStatus !== 'logged'}
        {#if partBusy === r.slug}
            <Button variant="ghost" size="sm" disabled>저장 중…</Button>
        {:else if r.userStatus === 'confirmed_going'}
            <Button variant="ghost" size="sm" disabled={!!partBusy} onclick={() => setParticipation(r, 'maybe')}>관심으로</Button>
        {:else}
            {#if r.unsavedInterest}
                <Button variant="ghost" size="sm" disabled={!!partBusy} onclick={() => setParticipation(r, 'maybe')}>관심 대회로 저장</Button>
            {/if}
            <Button variant="secondary" size="sm" disabled={!!partBusy} onclick={() => setParticipation(r, 'confirmed_going')}>참가 예정으로</Button>
        {/if}
    {/if}
    {#if r.userStatus === 'logged'}
        <Button id="{logFormId}-action-{r.slug}" variant="ghost" size="sm" onclick={() => openLog(r)}>기록 수정</Button>
    {:else if r.canLog}
        <Button id="{logFormId}-action-{r.slug}" variant="secondary" size="sm" onclick={() => openLog(r)}>기록 입력</Button>
    {/if}
{/snippet}

<Modal
    bind:open={logOpen}
    maxWidth="460px"
    title={logRace?.title ?? '완주 기록'}
    eyebrow={isEditing ? '기록 수정' : '기록 등록'}
    description={logRace?.scheduleIssue === 'cancelled' ? '대회 취소'
        : logRace?.scheduleIssue === 'under_review' ? '일정 확인 필요'
        : logRace ? [logRace.date.replaceAll('-', '.'), logRace.region].filter(Boolean).join('  ') : ''}
    busy={logBusy}
    onclose={closeLog}
>
    {#if logRace}
        <form id={logFormId} onsubmit={submitLog} oninput={() => (logError = '')}>
            <fieldset class="log-fields" disabled={logBusy}>
                {#if !logRace.canLog}
                    <p>현재 이 대회에는 기록을 새로 남기거나 수정할 수 없습니다. 공개한 기록은 숨기거나 삭제할 수 있습니다.</p>
                    {#if logRace.result?.public}
                        <label><input type="checkbox" bind:checked={logPublic} /> 닉네임과 완주 기록 공개</label>
                    {/if}
                {:else}
                {#if logRace.courseConfirmationRequired}
                    <p>이전 기록의 코스를 정확히 구분할 수 없습니다. 완주한 코스를 다시 선택해 주세요.</p>
                {/if}
                <RaceRecordFields
                    courses={logRace.courses}
                    bind:course={logCode}
                    bind:hours={logH}
                    bind:minutes={logM}
                    bind:seconds={logS}
                    bind:personalBest={logPb}
                    bind:publish={logPublic}
                />
                {/if}
            </fieldset>
            {#if logError}<p class="log-error" role="alert" tabindex="-1" use:focusLogError>{logError}</p>{/if}
        </form>
    {/if}
    {#snippet footer()}
        {#if isEditing}
            <button type="button" class="eh-btn eh-btn--ghost eh-btn--md log-delete" aria-haspopup="dialog"
                disabled={logBusy} onclick={() => (confirmDelete = true)}>삭제</button>
        {/if}
        <Button variant="secondary" disabled={logBusy} onclick={closeLog}>취소</Button>
        <Button variant="signal" type="submit" form={logFormId} disabled={!canSave || logBusy}>
            {logBusy && !confirmDelete ? '저장 중…' : isEditing ? '수정' : '저장'}
        </Button>
    {/snippet}
</Modal>

<ConfirmDialog
    bind:open={confirmDelete}
    title="완주 기록을 삭제할까요?"
    description={logRace ? `${[logRace.title, loggedCourseLabel(logRace), logRace.result?.time].filter(Boolean).join(' ')} 기록을 삭제하면 복구할 수 없습니다. 작성한 리뷰와 닉네임은 남고 완주 시간은 사라집니다.` : ''}
    confirmLabel="기록 삭제"
    busy={logBusy}
    error={deleteError}
    onclose={() => (deleteError = '')}
    onconfirm={deleteLog}
/>

<style>
    .timeline-page { max-width: 1200px; }
    .season-label {
        padding: 6px 12px; border: var(--border-hair); border-radius: var(--r-2);
        background: var(--surface-card); color: var(--text-strong); font-size: var(--text-body-sm); font-weight: 700;
    }
    .eh-page-head { grid-template-columns: minmax(0, 1fr) auto; align-items: center; }
    .eh-page-head p { grid-column: 1 / -1; }
    .year, .section-head, h2, .reminder, .toolbar, .title, .meta, .actions, .result {
        display: flex; align-items: center; flex-wrap: wrap; gap: var(--caption-gap);
    }
    .year { gap: var(--sp-1); color: var(--text-strong); }
    .year strong { font-size: var(--text-h3); }
    .section-head, .reminder, .toolbar { justify-content: space-between; }
    .section-head { margin-bottom: var(--sp-3); }
    .guest .section-head { min-height: 34px; align-items: baseline; }
    .guest { padding-top: var(--sp-4); }
    .guest-head-actions { display: flex; align-items: center; gap: var(--sp-2); }
    .section-note { font-size: var(--text-xs); color: var(--text-muted); }
    .guest-foot {
        display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between; gap: var(--sp-2);
        margin-top: var(--sp-3); font-size: var(--text-xs); color: var(--text-muted);
    }
    .guest-foot a { color: var(--text-accent); font-weight: 700; text-decoration: none; }
    .guest-foot a:hover { text-decoration: underline; }
    .guide-lede { color: var(--text-muted); font-size: var(--text-xs); margin-bottom: var(--sp-3); }
    .sample-timeline { list-style: none; margin: 0 0 var(--sp-4); padding: 0; border-top: var(--border-hair); }
    .sample-timeline li {
        display: grid; grid-template-columns: 44px minmax(0, 1fr) auto; align-items: center;
        gap: var(--sp-2); padding-block: 11px; border-bottom: var(--border-hair);
    }
    .sample-date { font-family: var(--font-figures); font-size: 16px; font-weight: 700; color: var(--text-strong); }
    .sample-body { display: flex; align-items: baseline; gap: 6px; min-width: 0; flex-wrap: wrap; }
    .sample-body strong { font-size: 13.5px; font-weight: 700; color: var(--text-strong); }
    .sample-body small { font-size: var(--text-xs); color: var(--text-muted); }
    .sample-record { font-family: var(--font-figures); font-size: 15px; font-weight: 700; color: var(--text-strong); }
    .guide-cta { display: grid; grid-template-columns: minmax(0, 1fr) auto; align-items: center; gap: var(--sp-3); }
    .guide-hint { font-size: var(--text-xs); color: var(--text-muted); white-space: nowrap; }
    h2 span, time span {
        font-size: var(--text-caption); font-weight: var(--w-body); color: var(--text-muted); letter-spacing: var(--track-body);
    }
    .guest, .groups {
        display: grid; grid-template-columns: minmax(0, 1fr); gap: var(--sp-6); align-items: start;
    }
    .guest { grid-template-columns: minmax(0, 1fr) minmax(320px, 38%); }
    .guide, .empty, .reminder { font-size: var(--text-body-sm); overflow-wrap: anywhere; }
    .guide { padding: var(--sp-4) var(--sp-5); }
    .empty { color: var(--text-muted); }
    .empty {
        display: grid; justify-items: center; text-align: center; gap: var(--sp-4);
        padding: var(--sp-10) var(--sp-4);
    }

    .summary, .stats, .months { display: grid; }
    .summary {
        grid-template-columns: minmax(0, 1fr); align-items: center; gap: var(--sp-5);
        padding: var(--sp-5); margin-bottom: var(--sp-6);
    }
    .stats { grid-template-columns: repeat(4, minmax(0, 1fr)); text-align: center; }
    .months { grid-template-columns: repeat(12, minmax(0, 1fr)); gap: var(--sp-1); }
    .months button {
        display: grid; place-content: center; gap: var(--value-gap); min-height: 60px;
        background: var(--accent-tint); color: var(--text-accent); border: 0; border-radius: var(--r-2);
        font: inherit; font-size: var(--text-caption); line-height: var(--leading-tight);
        cursor: pointer; padding: var(--sp-1) 0;
    }
    .months button:disabled { color: var(--text-muted); background: var(--bg-section); cursor: default; }
    .months button[aria-pressed="true"] { background: var(--accent); color: white; }
    .months strong { font-size: var(--text-body-sm); }
    .months button:disabled strong { font-weight: var(--w-body); }
    .reminder {
        margin: calc(-1 * var(--sp-3)) 0 var(--sp-6); padding: var(--sp-3) var(--sp-4);
        border-radius: var(--r-panel); background: var(--accent-tint);
    }
    .reminder p { flex: 1 1 130px; }
    .reminder strong { color: var(--text-strong); }
    .toolbar { margin-bottom: var(--tab-section-gap); }
    .compact { display: none; }
    .groups { gap: var(--sp-8); }

    .list { padding: 0 var(--sp-5); list-style: none; margin: 0; }
    li {
        display: grid; grid-template-columns: 52px minmax(0, 1fr) auto;
        align-items: start; gap: var(--sp-3); padding-block: var(--sp-4);
        scroll-margin-block-start: calc(var(--header-height) + var(--sp-4));
    }
    li + li { border-top: var(--border-hair); }
    li:target .title a { color: var(--text-accent); }
    li.issue { grid-template-columns: minmax(0, 1fr) auto; }
    time, .details {
        display: grid; gap: var(--value-gap); color: var(--text-muted); font-size: var(--text-caption);
        overflow-wrap: anywhere; grid-template-columns: minmax(0, 1fr);
    }
    time strong, .title a {
        color: var(--text-strong); font-size: var(--font-size-body); font-weight: var(--w-heading); line-height: 1.5;
    }
    .title a { text-decoration: none; min-width: 0; }
    .accent, .result strong { color: var(--text-accent); font-weight: var(--w-heading); }
    .meta, .result { gap: var(--sp-1) var(--sp-3); }
    .result { color: var(--text-body); font-size: var(--text-body-sm); }
    .result strong { font-size: var(--font-size-body); }
    .note { color: var(--text-body); }
    .urgent { color: var(--caution); }
    .details p strong { margin-left: var(--sp-1); }
    .actions { align-self: center; justify-content: flex-end; max-width: 300px; }
    .log-fields > label { display: flex; align-items: center; gap: var(--sp-2); min-height: 44px; }

    @media (hover: hover) and (pointer: fine) {
        .title a:hover { color: var(--text-accent); text-decoration: underline; text-underline-offset: 3px; }
        .months button:enabled[aria-pressed="false"]:hover { box-shadow: inset 0 0 0 1px var(--accent-indicator); }
    }
    @media (min-width: 1060px) {
        .summary:has(.months) { grid-template-columns: 2fr 3fr; }
    }
    @media (min-width: 769px) {
        .actions :global(.eh-btn) { min-width: 98px; }
    }
    @media (max-width: 768px) {
        .guest { grid-template-columns: minmax(0, 1fr); }
        .summary, .guide { padding: var(--sp-4); }
        .list { padding-inline: var(--sp-4); }
        li { grid-template-columns: 48px minmax(0, 1fr); }
        li.issue { grid-template-columns: minmax(0, 1fr); }
        .actions { grid-column: -2 / -1; justify-content: start; max-width: none; }
    }
    @media (max-width: 620px) {
        .eh-page-head:has(.year :global(.eh-btn)) { grid-template-columns: minmax(0, 1fr); }
        .months { grid-template-columns: repeat(6, minmax(0, 1fr)); }
        .months button { min-height: 52px; gap: var(--sp-1); }
        .summary { padding: var(--sp-4) var(--sp-3); gap: var(--sp-4); margin-bottom: var(--sp-5); }
        .reminder { padding: var(--sp-3); margin-bottom: var(--sp-5); }
        .toolbar { --tab-inline-padding: 12px; }
        .groups { gap: var(--sp-6); }
    }
    @media (max-width: 500px) {
        .compact { display: block; }
        .wide { display: none; }
        .toolbar { --tab-inline-padding: 10px; margin-bottom: var(--sp-4); }
        .toolbar :global(.eh-tabs) { width: 100%; }
        .toolbar :global(.eh-tab) { flex-grow: 1; }
        .list { padding-inline: var(--sp-3); }
        .section-head { gap: var(--sp-1); }
        .compact :global(.eh-btn) { padding-inline: var(--sp-2); }
    }
    @media (max-width: 380px) {
        .eh-page-head { grid-template-columns: minmax(0, 1fr); }
        .toolbar { --tab-inline-padding: 7px; }
        .stats :global(.eh-stat__value) { font-size: var(--text-h3); }
        h2 { font-size: var(--text-h3); }
    }
    .log-fields { min-width: 0; margin: 0; padding: 0; border: 0; }
    .log-error { color: var(--danger); font-size: var(--text-caption); margin: var(--sp-2) 0 0; }
    .log-delete { color: var(--danger); padding-inline: var(--sp-3); margin-right: auto; }
    @media (hover: hover) and (pointer: fine) {
        .log-delete:hover:not(:disabled) { color: var(--danger); background: var(--danger-bg); }
    }
</style>
