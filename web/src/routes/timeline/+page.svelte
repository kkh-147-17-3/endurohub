<script lang="ts">
    import ShareMeta from '$lib/components/ShareMeta.svelte';
    import CalendarRaceList from '$lib/components/calendar/CalendarRaceList.svelte';
    import type { Race } from '$lib/types';
    import { raceCanonicalPath } from '$lib/seo/race-url';
    import { finishAllowed, raceCourseOptions } from '$lib/race-result';
    import { kstTodayStr } from '$lib/date';
    import { StatBlock, Badge, Button, Modal } from '$lib/components/eh';
    import ConfirmDialog from '$lib/components/eh/ConfirmDialog.svelte';
    import RaceRecordFields, { finishTimeError } from '$lib/components/RaceRecordFields.svelte';
    import { clientApiFetch, isApiError } from '$lib/api.client';
    import { notify } from '$lib/notify';
    import { invalidateAll } from '$app/navigation';
    import { tick } from 'svelte';

    let { data } = $props();

    // ── Types ──────────────────────────────────────────────────────────────
    type SeasonStatus = 'confirmed_going' | 'maybe' | 'unknown' | 'logged';

    interface SeasonCourse {
        code: string;
        label: string;
        distKm: number;
    }

    interface SeasonResult {
        time: string;
        pace: string;
        pb?: boolean;
        public?: boolean;
    }

    interface SeasonRace {
        id: string;
        slug: string;
        name: string;
        url: string;
        region: string;
        date: string;
        lastDay: string;
        canLog: boolean;
        month: number;
        day: number;
        sport: string;
        courses: SeasonCourse[];
        deadline: { m: number; day: number; year: number } | null;
        scheduleIssue: 'cancelled' | 'under_review' | null;
        userStatus: SeasonStatus;
        unsavedInterest: boolean;
        courseConfirmationRequired?: boolean;
        plannedCodes?: string[];
        loggedCode?: string;
        loggedLabel?: string;
        result?: SeasonResult;
        recentlyPassed?: boolean;
        mainGoal?: boolean;
        note?: string;
    }

    /**
     * Optional participation fields the backend does not return yet.
     * When the "my season" API (see notes at bottom of file) ships, the load
     * function can attach this and the strip/rows light up the richer states
     * (참가 예정 / 완주 기록 / 메인 목표 / 선택 종목). Until then we derive what
     * we honestly can from the race date + registration deadline.
     */
    type RaceWithParticipation = Race & {
        userStatus?: SeasonStatus;
        courseConfirmationRequired?: boolean;
        plannedCodes?: string[];
        loggedCode?: string;
        loggedLabel?: string;
        result?: SeasonResult;
        mainGoal?: boolean;
        note?: string;
    };

    // ── Date helpers ───────────────────────────────────────────────────────
    const seasonToday = $derived(String(data.seasonToday || kstTodayStr()));
    const todayParts = $derived(seasonToday.split('-').map(Number));
    const currentYear = $derived(Number(data.currentYear) || todayParts[0]);
    const today = $derived(new Date(`${seasonToday}T00:00:00+09:00`));
    const year = $derived(Number(data.seasonYear) || currentYear);
    const isCurrentSeason = $derived(year === currentYear);
    const todayIso = $derived(seasonToday);
    const todayMonth = $derived(todayParts[1]);
    const todayDay = $derived(todayParts[2]);

    const months = [
        { m: 1, label: 'JAN', kr: '1월' },
        { m: 2, label: 'FEB', kr: '2월' },
        { m: 3, label: 'MAR', kr: '3월' },
        { m: 4, label: 'APR', kr: '4월' },
        { m: 5, label: 'MAY', kr: '5월' },
        { m: 6, label: 'JUN', kr: '6월' },
        { m: 7, label: 'JUL', kr: '7월' },
        { m: 8, label: 'AUG', kr: '8월' },
        { m: 9, label: 'SEP', kr: '9월' },
        { m: 10, label: 'OCT', kr: '10월' },
        { m: 11, label: 'NOV', kr: '11월' },
        { m: 12, label: 'DEC', kr: '12월' }
    ];

    const isLeap = $derived(year % 4 === 0 && (year % 100 !== 0 || year % 400 === 0));
    const monthDays = $derived([31, isLeap ? 29 : 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31]);
    const totalDays = $derived(monthDays.reduce((a, b) => a + b, 0));
    const cumDays = $derived.by(() => {
        const out = [0];
        for (const d of monthDays) out.push(out[out.length - 1] + d);
        return out;
    });

    function dayOfYear(m: number, d: number): number {
        return cumDays[Math.max(0, m - 1)] + d;
    }
    /** horizontal position as a 0–100 percentage of the year */
    function pct(m: number, d: number): number {
        return Math.max(0, Math.min(100, (dayOfYear(m, d) / totalDays) * 100));
    }
    /** left edge / width of a month as a % of the year — proportional to its
     *  real length so the header axis matches where pins (by day-of-year) land. */
    function monthLeft(m: number): number {
        return (cumDays[m - 1] / totalDays) * 100;
    }
    function monthWidth(m: number): number {
        return (monthDays[m - 1] / totalDays) * 100;
    }

    const todayDoy = $derived(dayOfYear(todayMonth, todayDay));
    const todayPct = $derived((todayDoy / totalDays) * 100);

    // ── Race data mapping ──────────────────────────────────────────────────
    function parseDate(d: string | null): { m: number; day: number; year: number } | null {
        if (!d) return null;
        const parts = d.split('-');
        if (parts.length < 3) return null;
        return { year: Number(parts[0]), m: Number(parts[1]), day: Number(parts[2]) };
    }

    /** Derive an honest user status from the race date when the API gives none. */
    function deriveStatus(rd: { m: number; day: number; year: number }): {
        status: SeasonStatus;
        recentlyPassed: boolean;
    } {
        const diff = daysFromToday(rd);
        if (diff < -14) return { status: 'unknown', recentlyPassed: false };
        if (diff < 0) return { status: 'unknown', recentlyPassed: true };
        // Favourited but no participation declared yet → 관심.
        return { status: 'maybe', recentlyPassed: false };
    }

    const seasonRaces: SeasonRace[] = $derived(
        (data.races as RaceWithParticipation[])
            .map((race): SeasonRace | null => {
                const rd = parseDate(race.raceDate);
                if (!rd || rd.year !== year) return null;
                const scheduleIssue = race.status === 'cancelled' ? 'cancelled'
                    : race.scheduleUnderReview ? 'under_review' : null;
                const reg = scheduleIssue ? null : parseDate(race.registrationEnd);
                const courses: SeasonCourse[] = raceCourseOptions(
                    race.distances,
                    race.sport,
                    race.sportLabel,
                ).map((course) => ({
                    code: course.code,
                    label: course.label,
                    distKm: course.distanceKm,
                }));

                // A later schedule correction must not change the saved course when editing a time.
                if (scheduleIssue && race.loggedCode && !courses.some((course) => course.code === race.loggedCode)) {
                    courses.unshift({ code: race.loggedCode, label: race.loggedCode, distKm: 0 });
                }

                const lastDay = race.raceEndDate || race.raceDate || '';
                const derived = deriveStatus(parseDate(lastDay) ?? rd);
                const userStatus = race.userStatus ?? derived.status;

                return {
                    id: race.slug,
                    slug: race.slug,
                    name: race.title,
                    url: race.url,
                    region: race.region ?? race.location ?? '',
                    date: race.raceDate ?? '',
                    lastDay,
                    canLog: finishAllowed(race, todayIso),
                    month: rd.m,
                    day: rd.day,
                    sport: race.sport,
                    courses,
                    deadline: reg,
                    scheduleIssue,
                    userStatus,
                    unsavedInterest: userStatus === 'maybe' && race.isFavorited === false,
                    courseConfirmationRequired: race.courseConfirmationRequired,
                    plannedCodes: race.plannedCodes,
                    loggedCode: race.loggedCode,
                    loggedLabel: race.loggedLabel,
                    result: race.result,
                    recentlyPassed: isCurrentSeason && userStatus === 'unknown' ? derived.recentlyPassed : false,
                    mainGoal: !scheduleIssue && !!race.mainGoal,
                    note: race.note
                };
            })
            .filter((r): r is SeasonRace => r !== null)
            .sort((a, b) => a.date.localeCompare(b.date))
    );

    // ── Derived collections ────────────────────────────────────────────────
    // Keep saved notes and results, but only plot verified dates or use them for reminders.
    const scheduled = $derived(seasonRaces.filter((r) => !r.scheduleIssue));
    const scheduleIssues = $derived(seasonRaces.filter((r) => r.scheduleIssue));
    const upcoming = $derived(scheduled.filter((r) => !isPast(r)));
    const past = $derived(scheduled.filter(isPast));
    const pending = $derived(past.filter((r) => r.recentlyPassed && r.userStatus === 'unknown'));

    // Leave room for each 86px label and an 8px gap before reusing a lane.
    let stripWidth = $state(0);
    const stripLayout = $derived.by(() => {
        const ends: number[] = [];
        const pins = scheduled.map((race) => {
            const left = pct(race.month, race.day);
            const x = left * (stripWidth || 640) / 100;
            let lane = ends.findIndex((end) => end <= x);
            if (lane < 0) lane = ends.length;
            ends[lane] = x + 94;
            return { race, left, lane };
        });
        return { pins, height: Math.max(3, ends.length) * 38 + 18 };
    });

    // ── Mobile vertical timeline rail ───────────────────────────────────────
    // Chronological sequence interleaving month dividers + a single TODAY marker
    // (inserted before the first race on/after today) with the race nodes.
    type RailItem =
        | { kind: 'today' }
        | { kind: 'month'; label: string }
        | { kind: 'node'; race: SeasonRace };

    const railItems: RailItem[] = $derived.by(() => {
        const items: RailItem[] = [];
        let lastMonth = 0;
        let todayPlaced = false;
        for (const r of scheduled) {
            const doy = dayOfYear(r.month, r.day);
            if (isCurrentSeason && !todayPlaced && doy >= todayDoy) {
                items.push({ kind: 'today' });
                todayPlaced = true;
            }
            if (r.month !== lastMonth) {
                items.push({ kind: 'month', label: months[r.month - 1].label });
                lastMonth = r.month;
            }
            items.push({ kind: 'node', race: r });
        }
        if (isCurrentSeason && !todayPlaced) items.push({ kind: 'today' });
        return items;
    });

    const stats = $derived(
        (() => {
            const nowMs = today.getTime();
            const next = upcoming[0];
            const dday = (d: string) => Math.max(
                0,
                Math.round((new Date(`${d}T00:00:00+09:00`).getTime() - nowMs) / 86400000),
            );
            const goal = year >= currentYear
                ? upcoming.find((r) => r.mainGoal) ?? upcoming[upcoming.length - 1]
                : undefined;
            return {
                totalRaces: scheduled.length,
                logged: seasonRaces.filter((r) => r.userStatus === 'logged').length,
                nextRaceDays: next ? dday(next.date) : null,
                mainGoalDays: goal ? dday(goal.date) : null,
                mainGoalName: goal?.name ?? '—'
            };
        })()
    );

    // ── UI state ───────────────────────────────────────────────────────────
    let sel = $state<string | null>(null);
    function toggle(id: string) {
        sel = sel === id ? null : id;
    }

    function daysFromToday(day: { year: number; m: number; day: number }) {
        return (Date.UTC(day.year, day.m - 1, day.day) - Date.UTC(currentYear, todayMonth - 1, todayDay)) / 86_400_000;
    }

    function isPast(r: SeasonRace): boolean {
        return r.lastDay < todayIso;
    }

    /** Human label for the logged course, derived from its code. */
    function loggedCourseLabel(r: SeasonRace): string {
        if (!r.loggedCode) return '';
        const c = r.courses.find((c) => c.code === r.loggedCode);
        return c?.label ?? r.loggedLabel ?? r.loggedCode;
    }

    // ── Participation toggle (관심 ↔ 참가 예정) ──────────────────────────────
    let partBusy = $state<string | null>(null);

    async function setParticipation(r: SeasonRace, status: 'maybe' | 'confirmed_going') {
        if (partBusy || r.scheduleIssue) return;
        partBusy = r.slug;
        const fallback = '참가 상태를 저장하지 못했습니다. 다시 시도해 주세요.';
        try {
            const res = await clientApiFetch<{ success?: boolean }>(
                `/me/races/${r.slug}/participation/`,
                { method: 'PUT', body: { status } },
            );
            if (res?.success) await invalidateAll();
            else notify(firstError(res) ?? fallback, 'error');
        } catch {
            notify(fallback, 'error');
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

    // Query-only year navigation reuses this component. Never leave an old
    // season's expanded row or result dialog open over the newly loaded year.
    $effect(() => {
        year;
        sel = null;
        closeLog();
    });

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
            logCode = r.courses[0]?.code ?? '';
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
        const actionId = logFormId + '-action-' + logRace.id;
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
                `/me/races/${logRace.slug}/result/`,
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
                `/me/races/${logRace.slug}/result/`,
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

    // ── Helpers ────────────────────────────────────────────────────────────
    const ST: Record<SeasonStatus, string> = {
        confirmed_going: 'going',
        maybe: 'maybe',
        unknown: 'unknown',
        logged: 'logged'
    };
    const STATUS_LABELS: Record<SeasonStatus, string> = {
        confirmed_going: '참가 예정',
        maybe: '관심',
        unknown: '미확인',
        logged: '완주 기록'
    };

    function deadlineInfo(r: SeasonRace): { text: string; countdown?: string; warn: boolean } | null {
        if (isPast(r) || r.scheduleIssue || !r.deadline) return null;
        if (r.userStatus === 'logged' || r.userStatus === 'unknown') return null;
        const left = daysFromToday(r.deadline);
        if (left < 0) return { text: `접수 마감됨 ${r.deadline.m}.${r.deadline.day}`, warn: false };
        return { text: `접수 마감 ${r.deadline.m}.${r.deadline.day}`, countdown: `D-${left}`, warn: left <= 14 };
    }

    function isPlanned(r: SeasonRace, code: string): boolean {
        return (r.plannedCodes ?? []).includes(code) || r.loggedCode === code;
    }

    const userName = $derived(data.isAuthed ? (data.user?.nickname?.trim() ?? '') : '');
    const timelinePath = $derived(year === currentYear ? '/timeline' : `/timeline?year=${year}`);
    const loginHref = $derived(`/auth/login?next=${encodeURIComponent(timelinePath)}`);
</script>

<svelte:head>
    <title>시즌 타임라인 — 엔듀로허브</title>
    <meta name="description" content="관심 대회를 한눈에 보는 연간 타임라인" />
    <meta name="robots" content="noindex" />
</svelte:head>

<ShareMeta
    title="시즌 타임라인"
    description="관심 대회를 저장하고 접수 일정, 참가 계획과 완주 기록을 한 해 단위로 살펴보세요."
    image="/images/og-timeline.png"
/>

<div class="v-container eh-page tl">
    {#if !data.isAuthed}
        <header class="eh-page-head">
            <h1 class="eh-h1">시즌 타임라인</h1>
            <p>관심 대회부터 참가와 완주까지, 한 시즌의 계획을 확인하세요.</p>
        </header>
        <div class="guest-layout">
            <section class="eh-panel guest-races">
                <div class="guest-head">
                    <h2 class="eh-h2">{year === currentYear ? '지금 접수 가능한 대회' : year + '년 대회'}</h2>
                    <a href={'/races/year/' + year}>연간 일정</a>
                </div>
                {#if data.publicRaces.length}
                    <CalendarRaceList rows={data.publicRaces} groupByDate={false} panel={false} />
                {:else}
                    <p>연간 일정에서 종목별 대회를 찾아보세요.</p>
                {/if}
            </section>
            <section class="eh-panel guest-start">
                <h2 class="eh-h2">내 시즌 만들기</h2>
                <p>로그인하면 관심 대회와 참가 예정 대회를 저장하고, 완주 기록까지 한곳에서 볼 수 있습니다.</p>
                <div class="guest-actions">
                    {#if year === currentYear && data.publicRaces.length}
                        <Button variant="signal" href="/races?status=registration_open">접수 가능한 대회 더 보기</Button>
                    {:else}
                        <Button variant="signal" href="/races">대회 둘러보기</Button>
                    {/if}
                    <Button variant="secondary" href={loginHref}>로그인하기</Button>
                </div>
            </section>
        </div>
    {:else}
    <!-- ── Header ─────────────────────────────────────────────────────────── -->
    <div class="hd">
        <div>
            {#if userName}<div class="eh-micro season-owner">{userName}</div>{/if}
            <h1>시즌 타임라인</h1>
            <nav class="year-nav" aria-label="시즌 연도 선택">
                {#if year > 2000}
                    <a href={`/timeline?year=${year - 1}`} title={`${year - 1}년 시즌 보기`}>
                        <span aria-hidden="true">←&nbsp;</span>
                        {year - 1}<span class="sr-only">년 시즌 보기</span>
                    </a>
                {/if}
                <strong>{year}</strong>
                {#if year < data.latestYear}
                    <a href={year + 1 === currentYear ? '/timeline' : `/timeline?year=${year + 1}`} title={`${year + 1}년 시즌 보기`}>
                        {year + 1}<span class="sr-only">년 시즌 보기</span>
                        <span aria-hidden="true">&nbsp;→</span>
                    </a>
                {/if}
            </nav>
        </div>
        {#if seasonRaces.length > 0}
            <div class="hd-stats">
                <StatBlock label={`${year} 대회`} value={stats.totalRaces} size="md" />
                <StatBlock label="다음 대회" value={stats.nextRaceDays != null ? `D-${stats.nextRaceDays}` : '—'} size="md" accent />
                <StatBlock label="메인 목표" value={stats.mainGoalDays != null ? `D-${stats.mainGoalDays}` : '—'} size="md" />
                <StatBlock label="완주 기록" value={stats.logged} size="md" />
            </div>
        {/if}
    </div>

    {#if data.seasonUnavailable}
        <div class="empty-state" role="alert">
            <h2>{year}년 시즌 일정을 불러오지 못했습니다</h2>
            <div class="empty-actions">
                <Button variant="secondary" href={timelinePath} data-sveltekit-reload>다시 불러오기</Button>
            </div>
        </div>
    {:else if seasonRaces.length === 0}
        <div class="empty-state">
                <h2>{year}년에 저장한 대회가 없습니다</h2>
                <p>
                    관심 있는 대회에 ♥ 를 누르거나 참가 예정을 표시하면 이곳 타임라인에
                    한눈에 모입니다. 완주 후엔 기록도 남길 수 있어요.
                </p>
                <div class="empty-actions">
                    <Button variant="primary" size="md" href="/races?reset=1">대회 둘러보기 →</Button>
                </div>
        </div>
    {:else}

    <!-- ── Pending-log banner ─────────────────────────────────────────────── -->
    {#if pending.length > 0}
        {@const p = pending[0]}
        <div class="pending">
            <Badge status="closing">기록 대기</Badge>
            <span style="font-size: 14px;">
                <b>{p.name}</b>이(가) 끝난 지 {-daysFromToday(parseDate(p.lastDay)!)}일 — 완주 기록을 남겨두면
                도구·예측에 반영됩니다.
            </span>
            <span style="margin-left: auto;">
                <Button variant="primary" size="sm" onclick={() => openLog(p)}>기록 남기기</Button>
            </span>
        </div>
    {/if}

    <!-- ── Year strip (gantt) ─────────────────────────────────────────────── -->
    {#if scheduled.length}
    <div class="strip-wrap">
        <div class="strip">
            <div class="strip-months">
                {#each months as m (m.m)}
                    <span style="left: {monthLeft(m.m)}%; width: {monthWidth(m.m)}%">{m.label}</span>
                {/each}
            </div>
            <div class="strip-body" bind:clientWidth={stripWidth} style:height={stripLayout.height + 'px'}>
                {#each months.slice(1) as m (m.m)}
                    <div class="strip-gridline" style="left: {monthLeft(m.m)}%"></div>
                {/each}
                {#if isCurrentSeason}
                    <div class="strip-today" class:near-end={todayPct > 94} style="left: {todayPct}%">
                        <span class="lbl">TODAY</span>
                    </div>
                {/if}
                {#each stripLayout.pins as { race: r, left, lane } (r.id)}
                    <button
                        class="race-pin {ST[r.userStatus]}"
                        class:goal={r.mainGoal}
                        class:sel={sel === r.id}
                        aria-pressed={sel === r.id}
                        style="left: {left}%; top: {14 + lane * 38}px"
                        onclick={() => toggle(r.id)}
                        title={`${r.name} · ${STATUS_LABELS[r.userStatus]}${r.mainGoal ? ' · 메인 목표' : ''}`}
                        aria-label={`${r.month}월 ${r.day}일 ${r.name} · ${STATUS_LABELS[r.userStatus]}${r.mainGoal ? ' · 메인 목표' : ''}`}
                    >
                        <span class="mk"></span>
                        <span class="nm">{r.name}</span>
                    </button>
                {/each}
            </div>
        </div>

        <!-- Mobile vertical rail (replaces the gantt below 768px) -->
        <div class="mstrip">
            {#each railItems as item, i (i)}
                {#if item.kind === 'today'}
                    <div class="mtoday">
                        <span class="tdate eh-data">{todayMonth}.{todayDay}</span>
                        <span class="mrail" aria-hidden="true"></span>
                        <span class="tpill">TODAY</span>
                    </div>
                {:else if item.kind === 'month'}
                    <div class="mmonth">
                        <span></span>
                        <span class="mrail"><span class="mtick"></span></span>
                        <span class="mlbl eh-micro">{item.label}</span>
                    </div>
                {:else}
                    {@render mnode(item.race)}
                {/if}
            {/each}
        </div>

        <div class="legend">
            <span><span class="mk going"></span>참가 예정</span>
            <span><span class="mk maybe"></span>관심</span>
            <span><span class="mk logged"></span>완주 기록</span>
            <span><span class="mk unknown"></span>미확인</span>
            <span style="margin-left: auto; color: var(--text-faint);">◆ 더블 사이즈 = 시즌 메인 목표</span>
        </div>
    </div>

    {/if}

    <!-- ── Upcoming ───────────────────────────────────────────────────────── -->
    <section class="sec">
        <div class="sechead">
            <div class="sechead-l">
                <h2>다가오는 대회</h2>
            </div>
            <span class="eh-micro" style="color: var(--text-faint);">{upcoming.length}개 대회</span>
        </div>
        <div class="rows">
            {#each upcoming as r (r.id)}
                {@render row(r)}
            {:else}
                <p class="empty">다가오는 관심 대회가 없습니다. <a href="/races?reset=1">대회 둘러보기 →</a></p>
            {/each}
        </div>
    </section>

    {#if scheduleIssues.length}
        <section class="sec">
            <div class="sechead">
                <h2>취소되거나 일정 확인이 필요한 대회</h2>
            </div>
            <div class="rows">
                {#each scheduleIssues as r (r.id)}
                    {@render row(r)}
                {/each}
            </div>
        </section>
    {/if}

    <!-- ── Past ───────────────────────────────────────────────────────────── -->
    {#if past.length > 0}
        <section class="sec">
            <div class="sechead">
                <div class="sechead-l">
                    <h2>지난 대회</h2>
                </div>
                <span class="eh-micro" style="color: var(--text-faint);">{past.length}개 대회</span>
            </div>
            <div class="rows">
                {#each past as r (r.id)}
                    {@render row(r)}
                {/each}
            </div>
        </section>
        {/if}
    {/if}
    {/if}
</div>

<!-- ── Race row snippet ───────────────────────────────────────────────────── -->
{#snippet row(r: SeasonRace)}
    {@const ddl = deadlineInfo(r)}
    <div
        class="rrow"
        class:issue={!!r.scheduleIssue}
        class:goal={r.mainGoal}
        class:sel={sel === r.id}
    >
        {#if !r.scheduleIssue}
            <div class="dt">
                <span class="eh-data">{months[r.month - 1].label}</span>
                <b class="eh-data">{r.month}.{String(r.day).padStart(2, '0')}</b>
            </div>
        {/if}
        <div style="min-width: 0;">
            {#if r.scheduleIssue}
                <a class="nm" href={raceCanonicalPath(r.slug)}>{r.name}</a>
            {:else}
                <button class="nm" type="button" aria-pressed={sel === r.id} onclick={() => toggle(r.id)}>
                    {r.name}
                </button>
                <p class="race-region">
                    {#if r.region}<span>{r.region}</span>{/if}
                    <a href={raceCanonicalPath(r.slug)} aria-label={r.name + ' 상세 보기'}>상세 보기</a>
                </p>
            {/if}
            <div class="sub">
                <span class="codes">
                    {#if r.result && loggedCourseLabel(r)}
                        <span class="code eh-data planned">{loggedCourseLabel(r)}</span>
                    {:else if !r.scheduleIssue}
                        {#each r.courses.slice(0, 4) as c (c.code)}
                            <span class="code eh-data" class:planned={isPlanned(r, c.code)}>{c.label}</span>
                        {/each}
                    {/if}
                </span>
            </div>
            {#if r.result}
                <div class="result-line eh-data">
                    <b>{r.result.time}</b>
                    {#if r.result.pace}<span>{r.result.pace}</span>{/if}
                    {#if r.result.pb}<span>PB</span>{/if}
                </div>
            {/if}
            {#if r.note}<p class="race-note">{r.note}</p>{/if}
            {#if r.courseConfirmationRequired && r.canLog}
                <p class="race-note">기록 수정에서 완주한 코스를 확인해 주세요.</p>
            {:else if r.unsavedInterest && !r.scheduleIssue && !isPast(r)}
                <p class="race-note">관심 대회로 저장하면 설정한 알림을 받을 수 있어요.</p>
            {/if}
        </div>
        <div class="right">
            {#if r.scheduleIssue === 'cancelled'}
                <Badge status="cancelled" />
            {:else if r.scheduleIssue === 'under_review'}
                <Badge status="closing">일정 확인 필요</Badge>
            {:else if r.userStatus === 'logged'}
                <span class="logged-chip">완주 기록</span>
            {:else if r.userStatus === 'confirmed_going'}
                <Badge status="open">참가 예정</Badge>
            {:else if r.userStatus === 'maybe'}
                <Badge status="upcoming">관심</Badge>
            {:else}
                <Badge status="closed">미확인</Badge>
            {/if}

            {#if ddl}
                <span class="ddl eh-data" class:warn={ddl.warn}>{ddl.text}</span>
                {#if ddl.countdown}<span class="ddl-countdown eh-data" class:warn={ddl.warn}>{ddl.countdown}</span>{/if}
            {/if}
            {#if !r.scheduleIssue && !isPast(r) && r.userStatus !== 'logged'}
                {#if r.userStatus === 'confirmed_going'}
                    <Button variant="ghost" size="sm" disabled={!!partBusy} onclick={() => setParticipation(r, 'maybe')}>
                        {partBusy === r.slug ? '저장 중…' : '관심으로'}
                    </Button>
                {:else}
                    {#if r.unsavedInterest}
                        <Button variant="ghost" size="sm" disabled={!!partBusy} onclick={() => setParticipation(r, 'maybe')}>관심 대회로 저장</Button>
                    {/if}
                    <Button variant="secondary" size="sm" disabled={!!partBusy} onclick={() => setParticipation(r, 'confirmed_going')}>
                        {partBusy === r.slug ? '저장 중…' : '참가 예정으로'}
                    </Button>
                {/if}
            {/if}
            {#if r.userStatus === 'logged'}
                <Button id="{logFormId}-action-{r.id}" variant="ghost" size="sm" onclick={() => openLog(r)}>기록 수정</Button>
            {:else if r.canLog}
                <Button id="{logFormId}-action-{r.id}" variant="secondary" size="sm" onclick={() => openLog(r)}>기록 입력</Button>
            {/if}
        </div>
    </div>
{/snippet}

<!-- ── Mobile rail node snippet ────────────────────────────────────────────── -->
{#snippet mnode(r: SeasonRace)}
    {@const ddl = deadlineInfo(r)}
    <button
        class="mnode {ST[r.userStatus]}"
        class:goal={r.mainGoal}
        class:sel={sel === r.id}
        aria-pressed={sel === r.id}
        onclick={() => toggle(r.id)}
        title={`${r.name} · ${STATUS_LABELS[r.userStatus]}${r.mainGoal ? ' · 메인 목표' : ''}`}
    >
        <span class="mdate eh-data">{r.month}.{String(r.day).padStart(2, '0')}</span>
        <span class="mrail"><span class="mk"></span></span>
        <span class="mbody">
            <span class="mname">{r.name}</span>
            <span class="mmeta">
                {#if r.region}<span>{r.region}</span>{/if}
                {#if r.mainGoal}<span class="goaltag">메인 목표</span>{/if}
            </span>
            {#if ddl}
                <span class="mdeadline">
                    <span class="ddl eh-data" class:warn={ddl.warn}>{ddl.text}</span>
                    {#if ddl.countdown}<span class="ddl-countdown eh-data" class:warn={ddl.warn}>{ddl.countdown}</span>{/if}
                </span>
            {/if}
            {#if r.result}<span class="mresult eh-data">{r.result.time}</span>{/if}
            <span class="sr-only">{STATUS_LABELS[r.userStatus]}</span>
        </span>
    </button>
{/snippet}

<!-- ── 완주 기록 입력 / 수정 모달 ──────────────────────────────────────────── -->
<Modal
    bind:open={logOpen}
    maxWidth="460px"
    title={logRace?.name ?? '완주 기록'}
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
    description={logRace ? [logRace.name, loggedCourseLabel(logRace), logRace.result?.time].filter(Boolean).join(' ') + ' 기록을 삭제하면 복구할 수 없습니다. 작성한 리뷰와 닉네임은 남고 완주 시간은 사라집니다.' : ''}
    confirmLabel="기록 삭제"
    busy={logBusy}
    error={deleteError}
    onclose={() => (deleteError = '')}
    onconfirm={deleteLog}
/>

<style>
    /* ════════════════════════════════════════════════════════════════════
       Season Timeline — recreated from the v2 "Season Timeline" prototype.
       All colours come from eh-tokens.css. No hardcoded hex.
       ════════════════════════════════════════════════════════════════════ */

    .tl {
        padding-bottom: var(--sp-16);
    }

    /* ── Empty state (로그인 유도 / 빈 시즌) ──────────────────────────────── */
    .empty-state {
        margin-top: 28px;
        border: 1px solid var(--ink-900);
        background: var(--paper-0);
        padding: 56px 40px;
        text-align: center;
    }
    .empty-state h2 {
        margin-top: 0;
        font-size: clamp(22px, 3vw, 30px);
        font-weight: var(--w-display);
        letter-spacing: var(--track-display);
        line-height: var(--leading-heading);
        color: var(--text-strong);
    }
    .empty-state p {
        max-width: 46ch;
        margin: 12px auto 0;
        font-size: var(--text-caption);
        line-height: 1.7;
        color: var(--text-muted);
    }
    .empty-actions {
        margin-top: 26px;
        display: flex;
        align-items: center;
        justify-content: center;
        gap: 18px;
        flex-wrap: wrap;
    }
    .guest-layout { display: grid; grid-template-columns: minmax(0, 1.7fr) minmax(0, 1fr); align-items: start; gap: var(--sp-6); }
    .guest-races, .guest-start { min-width: 0; padding: var(--sp-5); }
    .guest-head { display: flex; flex-wrap: wrap; align-items: baseline; justify-content: space-between; gap: var(--caption-gap); margin-bottom: var(--sp-3); }
    .guest-head a { color: var(--text-accent); font-size: 13px; font-weight: 700; }
    .guest-head a:hover { text-decoration: underline; }
    .guest-races p, .guest-start p { margin-top: var(--heading-gap); font-size: 15px; color: var(--text-muted); }
    .guest-actions { display: flex; flex-wrap: wrap; gap: var(--sp-2); margin-top: var(--sp-5); }
    @media (max-width: 800px) {
        .guest-layout { grid-template-columns: minmax(0, 1fr); gap: var(--sp-3); }
        .guest-races, .guest-start { padding: var(--sp-4); }
        .guest-actions { margin-top: var(--sp-4); }
    }
    /* ── Header ──────────────────────────────────────────────────────────── */
    .hd {
        padding: 40px 0 0;
        display: flex;
        align-items: flex-end;
        justify-content: space-between;
        gap: 20px;
        flex-wrap: wrap;
    }
    .hd h1 {
        font-size: clamp(34px, 4.5vw, 52px);
        font-weight: var(--w-display);
        letter-spacing: var(--track-display);
        line-height: var(--leading-display);
        margin-top: 0;
        color: var(--text-strong);
    }
    .season-owner {
        margin-bottom: 8px;
    }
    .year-nav {
        display: flex;
        min-height: 36px;
        align-items: center;
        gap: 14px;
        margin-top: 16px;
        font-size: 12px;
        font-variant-numeric: tabular-nums;
    }
    .year-nav a {
        display: inline-flex;
        min-height: 36px;
        align-items: center;
        padding: 0 2px;
        color: var(--text-muted);
        font-weight: 650;
        text-decoration: none;
    }
    .year-nav a:hover {
        color: var(--text-strong);
        text-decoration: underline;
        text-underline-offset: 4px;
    }
    .year-nav strong {
        color: var(--text-strong);
        font-size: 13px;
    }
    .hd-stats {
        display: flex;
        gap: 36px;
        flex-wrap: wrap;
    }

    /* ── Pending banner ──────────────────────────────────────────────────── */
    .pending {
        display: flex;
        align-items: center;
        gap: 14px;
        flex-wrap: wrap;
        border: 1px solid var(--ink-900);
        background: var(--accent-tint);
        padding: 14px 18px;
        margin-top: 26px;
    }
    .pending b {
        font-weight: 700;
    }

    /* ── Year strip (gantt) ──────────────────────────────────────────────── */
    .strip-wrap {
        margin-top: 32px;
        border-top: var(--border-rule);
        padding-top: 14px;
    }
    .strip {
        /* Keep the first and last pin labels inside the chart. */
        padding-inline: 43px;
        position: relative;
        border: 1px solid var(--line);
        background: var(--paper-0);
        margin-top: 12px;
    }
    .strip-months {
        position: relative;
        height: 33px;
        border-bottom: var(--border-hair);
    }
    .strip-months span {
        position: absolute;
        top: 0;
        height: 100%;
        box-sizing: border-box;
        padding: 8px 0 0 8px;
        font-size: var(--text-micro);
        font-weight: var(--w-strong);
        letter-spacing: var(--track-micro);
        color: var(--text-muted);
        border-left: 1px solid var(--line);
        overflow: hidden;
        white-space: nowrap;
    }
    .strip-months span:first-child {
        border-left: 0;
    }
    .strip-body {
        position: relative;
    }
    .strip-gridline {
        position: absolute;
        top: 0;
        bottom: 0;
        width: 1px;
        background: var(--line);
    }
    .strip-today {
        position: absolute;
        top: -33px;
        bottom: 0;
        width: 2px;
        background: var(--accent);
        z-index: 3;
        pointer-events: none;
    }
    .strip-today .lbl {
        position: absolute;
        top: 0;
        left: 6px;
        font-size: 9px;
        font-weight: 800;
        letter-spacing: 0.08em;
        color: #fff;
        background: var(--accent);
        padding: 2px 6px;
        white-space: nowrap;
    }
    .strip-today.near-end .lbl { left: auto; right: 6px; }
    .race-pin {
        position: absolute;
        transform: translateX(-50%);
        display: flex;
        flex-direction: column;
        align-items: center;
        gap: 4px;
        background: none;
        border: 0;
        padding: 0;
        cursor: pointer;
        z-index: 2;
    }
    .race-pin .mk {
        width: 12px;
        height: 12px;
        border: 1.5px solid var(--ink-900);
        background: var(--paper-0);
        transform: rotate(45deg);
        transition: transform var(--dur-fast) var(--ease-out);
    }
    .race-pin.going .mk {
        background: var(--accent);
        border-color: var(--accent-strong);
    }
    .race-pin.logged .mk {
        background: var(--ink-900);
    }
    .race-pin.maybe .mk {
        border-style: dashed;
        border-color: var(--ink-400);
    }
    .race-pin.unknown .mk {
        border-color: var(--ink-300);
        background: var(--paper-100);
    }
    .race-pin.goal .mk {
        width: 15px;
        height: 15px;
        box-shadow: 0 0 0 3px var(--accent-tint);
    }
    .race-pin:hover .mk,
    .race-pin.sel .mk {
        transform: rotate(45deg) scale(1.25);
    }
    .race-pin .nm {
        font-size: 10px;
        font-weight: 600;
        color: var(--text-muted);
        white-space: nowrap;
        max-width: 86px;
        overflow: hidden;
        text-overflow: ellipsis;
    }
    .race-pin.sel .nm,
    .race-pin:hover .nm {
        color: var(--text-strong);
        font-weight: 700;
    }

    .legend {
        display: flex;
        gap: 18px;
        margin-top: 10px;
        flex-wrap: wrap;
    }
    .legend span {
        display: inline-flex;
        align-items: center;
        gap: 7px;
        font-size: 12px;
        color: var(--text-muted);
    }
    .legend .mk {
        width: 9px;
        height: 9px;
        border: 1.5px solid var(--ink-900);
        background: var(--paper-0);
        transform: rotate(45deg);
        flex: none;
    }
    .legend .mk.going {
        background: var(--accent);
        border-color: var(--accent-strong);
    }
    .legend .mk.logged {
        background: var(--ink-900);
    }
    .legend .mk.maybe {
        border-style: dashed;
        border-color: var(--ink-400);
    }
    .legend .mk.unknown {
        border-color: var(--ink-300);
        background: var(--paper-100);
    }

    /* ── Sections ────────────────────────────────────────────────────────── */
    .sec {
        margin-top: 40px;
    }
    .sechead {
        border-top: var(--border-rule);
        padding-top: var(--sp-3);
        display: flex;
        align-items: baseline;
        justify-content: space-between;
        gap: var(--sp-4);
        flex-wrap: wrap;
    }
    .sechead-l {
        display: flex;
        align-items: baseline;
        gap: 12px;
    }
    .sechead h2 {
        font-size: var(--text-h3);
        font-weight: var(--w-strong);
        letter-spacing: var(--track-heading);
        color: var(--text-strong);
    }
    .rows {
        margin-top: 4px;
    }
    .empty {
        padding: 28px 4px;
        color: var(--text-muted);
        font-size: var(--text-caption);
    }
    .empty a {
        color: var(--accent-strong);
        text-decoration: none;
        font-weight: 600;
    }

    /* ── Race rows ───────────────────────────────────────────────────────── */
    .rrow {
        position: relative;
        isolation: isolate;
        display: grid;
        grid-template-columns: 86px minmax(0, 1fr) auto;
        gap: 18px;
        align-items: center;
        padding: 16px 4px;
        border-bottom: var(--border-hair);
        cursor: pointer;
        transition: background var(--dur-fast) var(--ease-out);
    }
    .rrow.issue { grid-template-columns: minmax(0, 1fr) auto; }
    .rrow.sel {
        background: var(--accent-tint);
    }
    .rrow.goal {
        border-left: 3px solid var(--accent);
        padding-left: 12px;
    }
    .rrow .dt b {
        display: block;
        font-size: 20px;
        font-weight: 800;
        letter-spacing: -0.02em;
        line-height: 1.05;
        color: var(--text-strong);
    }
    .rrow .dt span {
        font-size: 11px;
        color: var(--text-faint);
        font-weight: 600;
        letter-spacing: 0.05em;
    }
    /* Let the title toggle the whole row without nesting the action buttons inside it. */
    .rrow .nm::after { content: ''; position: absolute; inset: 0; }
    .rrow .right :global(button) { position: relative; z-index: 1; }
    .rrow .nm {
        display: block;
        text-align: left;
        cursor: pointer;
        font-size: 16px;
        font-weight: 700;
        letter-spacing: var(--track-heading);
        color: var(--text-strong);
    }
    .race-region, .race-note { margin-top: 5px; font-size: 12.5px; color: var(--text-muted); }
    .race-region { display: flex; flex-wrap: wrap; align-items: center; column-gap: var(--sp-2); }
    .race-region a {
        position: relative;
        z-index: 1;
        display: inline-flex;
        align-items: center;
        min-height: 32px;
        font-weight: var(--w-strong);
        color: var(--text-accent);
        text-decoration: underline;
        text-underline-offset: 3px;
    }
    .rrow .sub {
        display: flex;
        gap: 10px;
        margin-top: 5px;
        font-size: 12.5px;
        color: var(--text-muted);
        flex-wrap: wrap;
        align-items: center;
    }
    .rrow .sub .codes {
        display: inline-flex;
        flex-wrap: wrap;
        gap: 4px;
    }
    .rrow .sub .code {
        font-size: 10.5px;
        font-weight: 700;
        padding: 1px 6px;
        border: 1px solid var(--line);
        color: var(--text-muted);
        border-radius: var(--r-2);
    }
    .rrow .sub .code.planned {
        border-color: var(--ink-900);
        color: var(--text-strong);
    }
    .rrow .right {
        display: flex;
        flex-direction: column;
        align-items: flex-end;
        gap: 6px;
    }
    .rrow .ddl {
        font-size: 11.5px;
        color: var(--text-faint);
    }
    .rrow .ddl.warn {
        color: var(--caution);
        font-weight: 700;
    }
    .ddl-countdown { font-size: 12px; font-weight: 700; color: var(--text-muted); }
    .ddl-countdown.warn { color: var(--caution); }
    .logged-chip {
        display: inline-flex;
        align-items: center;
        height: 24px;
        padding: 0 9px;
        gap: 6px;
        background: var(--ink-900);
        color: var(--paper-0);
        font-size: 12px;
        font-weight: 600;
        border-radius: var(--r-2);
    }
    .result-line {
        display: flex;
        flex-wrap: wrap;
        align-items: baseline;
        gap: 8px 14px;
        margin-top: 8px;
        font-size: 12.5px;
        color: var(--text-accent);
        font-weight: 700;
    }
    .result-line b { font-size: 18px; }

    /* ── Mobile vertical timeline rail ───────────────────────────────────────
       Hidden on desktop; the @media block below swaps the gantt strip for this
       continuous vertical rail with month dividers and a TODAY marker. */
    .mstrip {
        display: none;
    }
    .mnode,
    .mmonth,
    .mtoday {
        display: grid;
        grid-template-columns: 44px 22px minmax(0, 1fr);
        gap: 12px;
        width: 100%;
        text-align: left;
        background: none;
        border: 0;
        padding: 0;
        font-family: inherit;
    }
    .mnode {
        cursor: pointer;
        align-items: stretch;
        transition: background var(--dur-fast) var(--ease-out);
    }
    @media (hover: hover) and (pointer: fine) {
        .rrow:not(.sel):hover, .mnode:not(.sel):hover { background: var(--paper-100); }
    }
    .mnode.sel {
        background: var(--accent-tint);
    }
    .mrail {
        position: relative;
        display: flex;
        align-items: center;
        justify-content: center;
    }
    .mrail::before {
        content: '';
        position: absolute;
        top: 0;
        bottom: 0;
        left: 50%;
        transform: translateX(-50%);
        width: 2px;
        background: var(--line);
    }
    .mnode .mdate {
        align-self: center;
        text-align: right;
        font-size: 14px;
        font-weight: 800;
        letter-spacing: -0.02em;
        color: var(--text-strong);
        padding: 14px 0;
    }
    .mnode .mk {
        position: relative;
        z-index: 1;
        width: 12px;
        height: 12px;
        border: 1.5px solid var(--ink-900);
        background: var(--paper-0);
        transform: rotate(45deg);
        transition: transform var(--dur-fast) var(--ease-out);
    }
    .mnode.sel .mk,
    .mnode:active .mk {
        transform: rotate(45deg) scale(1.2);
    }
    .mnode.going .mk {
        background: var(--accent);
        border-color: var(--accent-strong);
    }
    .mnode.logged .mk {
        background: var(--ink-900);
    }
    .mnode.maybe .mk {
        border-style: dashed;
        border-color: var(--ink-400);
    }
    .mnode.unknown .mk {
        border-color: var(--ink-300);
        background: var(--paper-100);
    }
    .mnode.goal .mk {
        width: 16px;
        height: 16px;
        box-shadow: 0 0 0 3px var(--accent-tint);
    }
    .mnode .mbody {
        align-self: center;
        min-width: 0;
        padding: 11px 10px 11px 0;
        display: flex;
        flex-direction: column;
        gap: 3px;
    }
    .mnode .mname {
        font-size: 15px;
        font-weight: 700;
        letter-spacing: var(--track-heading);
        line-height: 1.2;
        overflow: hidden;
        text-overflow: ellipsis;
        white-space: nowrap;
        color: var(--text-strong);
    }
    .mnode .mmeta {
        display: flex;
        align-items: center;
        flex-wrap: wrap;
        gap: 8px;
        font-size: 11.5px;
        color: var(--text-faint);
        font-weight: 600;
    }
    .mnode .mmeta .goaltag {
        color: var(--text-accent);
        font-weight: 700;
    }
    .mnode .mdeadline { display: flex; flex-wrap: wrap; gap: 8px; margin-top: 4px; font-size: 11.5px; color: var(--text-muted); }
    .mnode .mdeadline .ddl.warn {
        color: var(--caution);
        font-weight: 700;
    }
    .mnode .mresult {
        display: block;
        margin-top: 6px;
        color: var(--text-accent);
        font-weight: 700;
    }
    /* month divider */
    .mmonth {
        align-items: center;
    }
    .mmonth .mtick {
        position: relative;
        z-index: 1;
        width: 12px;
        height: 2px;
        background: var(--ink-300);
    }
    .mmonth .mlbl {
        padding: 9px 0;
        color: var(--text-faint);
    }
    /* today divider */
    .mtoday {
        align-items: center;
    }
    .mtoday .tdate {
        text-align: right;
        font-size: 12px;
        font-weight: 800;
        letter-spacing: -0.01em;
        color: var(--accent);
        align-self: center;
    }
    .mtoday .mrail::before {
        background: var(--accent);
    }
    .mtoday .tpill {
        align-self: center;
        justify-self: start;
        font-size: 10px;
        font-weight: 800;
        letter-spacing: 0.08em;
        color: #fff;
        background: var(--accent);
        padding: 3px 8px;
    }

    /* ── 기록 입력 모달 ──────────────────────────────────────────────────── */
    .log-fields { min-width: 0; margin: 0; padding: 0; border: 0; }
    .log-error { color: var(--danger); font-size: var(--text-caption); margin: var(--sp-2) 0 0; }
    .log-delete { color: var(--danger); padding-inline: var(--sp-3); margin-right: auto; }
    @media (hover: hover) and (pointer: fine) {
        .log-delete:hover:not(:disabled) { color: var(--danger); background: var(--danger-bg); }
    }

    @media (max-width: 768px) {
        .hd {
            padding-top: 22px;
        }
        /* Swap the horizontal gantt for the vertical rail — far more legible
           on a narrow viewport than a squeezed 12-month strip. */
        .strip {
            display: none;
        }
        .mstrip {
            display: block;
            margin-top: 14px;
        }
        .rrow {
            grid-template-columns: 64px minmax(0, 1fr);
        }
        .rrow.issue { grid-template-columns: minmax(0, 1fr); }
        .rrow.issue .right { grid-column: 1; }
        .rrow .right {
            grid-column: 2;
            flex-direction: row;
            align-items: center;
            justify-content: flex-start;
            flex-wrap: wrap;
        }
        .rrow .dt b {
            font-size: 17px;
        }
    }
</style>
