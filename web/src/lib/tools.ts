// Running formulas + helpers used by /tools (Pace, Training Plan, VO2max, Race Predictor)

import type { Race } from '$lib/types';

export interface DistancePreset {
    code: string;
    km: number;
    label: string;
}

export const STD_DISTANCES: DistancePreset[] = [
    { code: '5K', km: 5, label: '5K' },
    { code: '10K', km: 10, label: '10K' },
    { code: 'HM', km: 21.0975, label: '하프' },
    { code: 'FM', km: 42.195, label: '풀코스' },
];

// Map a stored race-record distance label to kilometres for the running tools.
// Ambiguous labels and ranges are deliberately excluded from automatic prefill.
const RECORD_DIST_KM: Record<string, number> = {
    '5K': 5,
    '10K': 10,
    '하프': 21.0975,
    '하프코스': 21.0975,
    'HM': 21.0975,
    'FM': 42.195,
    '풀코스': 42.195,
};

export function recordDistanceToKm(distance: string): number {
    if (!distance) return 0;
    const d = distance.trim();
    if (Object.hasOwn(RECORD_DIST_KM, d)) return RECORD_DIST_KM[d];
    const match = d.match(/^(\d+(?:\.\d+)?)\s*(km|k|킬로미터|킬로|m|미터|mi|마일)?$/i);
    if (!match) return 0;
    let n = parseFloat(match[0]);
    if (!Number.isFinite(n) || n <= 0) return 0;
    const unit = match[2]?.toLowerCase();
    if (unit === '마일' || unit === 'mi') n *= 1.609344;
    if (unit === 'm' || unit === '미터') n /= 1000;
    return Number.isFinite(n) && n > 0 ? n : 0;
}

export interface RecordPrefill {
    distKm: number;
    timeSec: number;
    timeStr: string;
    label: string;
}

interface PrefillRecord {
    sport: string;
    distance: string;
    distanceMeter?: number | null;
    courseCode?: string;
    durationSeconds: number;
    time: string;
}

// Older course codes used one decimal place (21.1K, 42.2K), while new
// ones use metres for precision and an optional @suffix for duplicate courses.
function prefillDistance(record: PrefillRecord): number {
    const meters = record.distanceMeter;
    const code = record.courseCode?.split('@')[0] ?? '';
    const km = meters && Number.isFinite(meters) && meters > 0
        ? meters / 1000
        : recordDistanceToKm(code) || recordDistanceToKm(record.distance);
    if (km === 21.1 || Math.abs(km - 21.0975) <= 0.00051) return 21.0975;
    if (km === 42.2) return 42.195;
    return km;
}

// Pick the most recent running/trail record that maps to a usable distance + time.
// `records` is expected newest-first (the API orders by -created_at).
export function pickRunningRecordPrefill(records: PrefillRecord[] | null | undefined): RecordPrefill | null {
    if (!records) return null;
    for (const r of records) {
        if (r.sport !== 'running' && r.sport !== 'trail_running') continue;
        const km = prefillDistance(r);
        if (km > 0 && Number.isFinite(r.durationSeconds) && r.durationSeconds > 0) {
            const timeStr = fmtTime(r.durationSeconds);
            // Division names such as 일반부 do not tell runners which distance was applied.
            const name = r.distance || `${km}km`;
            const distance = r.distanceMeter && recordDistanceToKm(name) !== km ? `${name} (${km}km)` : name;
            return { distKm: km, timeSec: r.durationSeconds, timeStr, label: `${r.sport === 'trail_running' ? '트레일 · ' : ''}${distance} · ${timeStr}` };
        }
    }
    return null;
}

export const ZONE_INK = {
    E: 'var(--arena-zone-e)',
    M: 'var(--arena-zone-m)',
    T: 'var(--arena-zone-t)',
    I: 'var(--arena-zone-i)',
    R: 'var(--arena-zone-r)',
} as const;

export type ZoneKey = keyof typeof ZONE_INK;

// ── Formulas ─────────────────────────────────
// Riegel: T2 = T1 * (D2/D1)^k  (default k = 1.06)
export function riegel(t1Sec: number, d1Km: number, d2Km: number, k = 1.06): number {
    if (![t1Sec, d1Km, d2Km, k].every((n) => Number.isFinite(n) && n > 0)) return NaN;
    const result = t1Sec * Math.pow(d2Km / d1Km, k);
    return Number.isFinite(result) ? result : NaN;
}

export interface PaceTarget {
    km: number;
    seconds: number;
    sourceKm: number;
    sourceSeconds: number;
}

// Use the same whole seconds for the displayed prediction, the pace and the finish split.
export function paceTarget(sourceKm: number, sourceSeconds: number, km: number): PaceTarget {
    return { km, seconds: Math.round(riegel(sourceSeconds, sourceKm, km)), sourceKm, sourceSeconds };
}

// The short-time prompt disambiguates manually entered mm:ss, never a
// calculation. Only trust an exact target reproducible from a valid source.
export function readPaceTime(value: string, km: number, target?: PaceTarget): RunningTime {
    if (target && target.km === km && target.seconds === parseTime(value)
        && Number.isSafeInteger(target.seconds) && target.seconds > 0
        && readRunningTime(fmtTime(target.sourceSeconds), target.sourceKm).seconds === target.sourceSeconds
        && paceTarget(target.sourceKm, target.sourceSeconds, km).seconds === target.seconds) {
        return { seconds: target.seconds };
    }
    return readRunningTime(value, km);
}

// VDOT (Daniels) — approximation
//   VO2 (ml/kg/min) = -4.6 + 0.182258*v + 0.000104*v^2     (v = m/min)
//   %VO2max = 0.8 + 0.1894393*exp(-0.012778*t) + 0.2989558*exp(-0.1932605*t)  (t = min)
//   VDOT = VO2 / %VO2max
export function vdot(distKm: number, timeSec: number): number {
    if (![distKm, timeSec].every((n) => Number.isFinite(n) && n > 0)) return NaN;
    const distMeters = distKm * 1000;
    const tMin = timeSec / 60;
    const v = distMeters / tMin; // m/min
    const vo2 = -4.6 + 0.182258 * v + 0.000104 * v * v;
    const pct =
        0.8 +
        0.1894393 * Math.exp(-0.012778 * tMin) +
        0.2989558 * Math.exp(-0.1932605 * tMin);
    const result = vo2 / pct;
    return Number.isFinite(result) && result > 0 ? result : NaN;
}

// VDOT inverse — given a VDOT value, predict time for a distance via binary search
export function timeFromVdot(targetVdot: number, distKm: number): number {
    if (![targetVdot, distKm].every((n) => Number.isFinite(n) && n > 0)) return NaN;
    let lo = 1;
    let hi = 60 * 60 * 8;
    if (!Number.isFinite(vdot(distKm, lo)) || vdot(distKm, lo) < targetVdot) return NaN;
    // Expand the bracket instead of silently clamping slower equivalents to eight hours.
    for (let i = 0; i < 32 && vdot(distKm, hi) > targetVdot; i++) hi *= 2;
    if (vdot(distKm, hi) > targetVdot) return NaN;
    for (let i = 0; i < 64; i++) {
        const mid = (lo + hi) / 2;
        const v = vdot(distKm, mid);
        if (v > targetVdot) lo = mid;
        else hi = mid;
    }
    return (lo + hi) / 2;
}

export interface TrainingPace {
    label: string;
    sec: number;
    hr: string;
}

// Daniels training paces — approximate linear regression on VDOT
export function trainingPaces(v: number): Record<ZoneKey, TrainingPace> {
    const easyMin = 12.55 - 0.11 * v;
    const marathonMin = 11.42 - 0.105 * v;
    const thresholdMin = 10.85 - 0.103 * v;
    const intervalMin = 10.11 - 0.099 * v;
    const repMin = 9.49 - 0.097 * v;
    const sec = (m: number) => Math.max(120, Math.round(m * 60));
    return {
        E: { label: 'Easy', sec: sec(easyMin), hr: '65–79%' },
        M: { label: 'Marathon', sec: sec(marathonMin), hr: '80–85%' },
        T: { label: 'Threshold', sec: sec(thresholdMin), hr: '86–90%' },
        I: { label: 'Interval', sec: sec(intervalMin), hr: '95–100%' },
        R: { label: 'Repetition', sec: sec(repMin), hr: '— max' },
    };
}

// ── Format helpers ─────────────────────────────────
export function fmtTime(sec: number): string {
    if (!Number.isFinite(sec) || sec < 0) return '—';
    const t = Math.round(sec);
    const h = Math.floor(t / 3600);
    const m = Math.floor((t % 3600) / 60);
    const s = t % 60;
    if (h > 0) return `${h}:${String(m).padStart(2, '0')}:${String(s).padStart(2, '0')}`;
    return `${m}:${String(s).padStart(2, '0')}`;
}

export function fmtPace(secPerKm: number): string {
    if (!Number.isFinite(secPerKm) || secPerKm < 0) return '—';
    const total = Math.round(secPerKm);
    const m = Math.floor(total / 60);
    const s = total % 60;
    return `${m}'${String(s).padStart(2, '0')}"`;
}

// Parse "1:42:15" / "42:15" / "42" (minutes)
export function parseTime(str: string): number {
    const value = str.trim();
    if (!/^\d+(?::\d{1,2}){0,2}$/.test(value)) return NaN;
    const parts = value.split(':').map(Number);
    if (parts.slice(1).some((p) => p >= 60)) return NaN;
    const total = parts.length === 3 ? parts[0] * 3600 + parts[1] * 60 + parts[2]
        : parts.length === 2 ? parts[0] * 60 + parts[1] : parts[0] * 60;
    return Number.isFinite(total) && total > 0 ? total : NaN;
}

// Keep out-of-range minutes/seconds visible for correction instead of carrying them.
export function runningTimeParts(value: string): string[] {
    const text = value.trim();
    if (/^\d+:\d{1,2}:\d{1,2}$/.test(text)) return text.split(':');
    const clock = /^(\d+):([6-9]\d)$/.exec(text);
    if (clock && Number.isSafeInteger(Number(clock[1]))) {
        const minutes = Number(clock[1]);
        return [String(Math.floor(minutes / 60)), String(minutes % 60).padStart(2, '0'), clock[2]];
    }
    const seconds = parseTime(text);
    if (!Number.isSafeInteger(seconds)) return ['', '', ''];
    return [String(Math.floor(seconds / 3600)), String(Math.floor(seconds / 60) % 60).padStart(2, '0'),
        String(seconds % 60).padStart(2, '0')];
}

export interface RunningTime {
    seconds: number;
    error?: string;
    suggestion?: { value: string; label: string };
    invalidUnit?: '분' | '초';
}

export function durationLabel(seconds: number): string {
    const h = Math.floor(seconds / 3600);
    const m = Math.floor(seconds / 60) % 60;
    const s = seconds % 60;
    return [h && h + '시간', m && m + '분', s && s + '초'].filter(Boolean).join(' ');
}

// A deliberately generous typo check, not a performance threshold. Keep parseTime
// distance-independent for non-tool callers and never silently reinterpret m:ss.
export function readRunningTime(value: string, km: number): RunningTime {
    const seconds = parseTime(value);
    if (!Number.isSafeInteger(seconds) || !Number.isFinite(km) || km <= 0) {
        // In m:ss the first number can exceed 59. Only h:mm:ss limits minutes.
        const clock = /^\d+:(?:(\d{1,2}):)?(\d{1,2})$/.exec(value.trim());
        if (clock && Number(clock[1]) >= 60) {
            return { seconds: NaN, error: '분은 00~59로 입력해 주세요.', invalidUnit: '분' };
        }
        if (clock && Number(clock[2]) >= 60) {
            return { seconds: NaN, error: '초는 00~59로 입력해 주세요.', invalidUnit: '초' };
        }
        return { seconds: NaN, error: '0보다 큰 시간을 입력해 주세요. 예를 들어 50분은 50:00으로 입력합니다.' };
    }
    if (seconds / km >= 60) return { seconds };

    const result: RunningTime = {
        seconds: NaN,
        error: `입력한 시간은 ${durationLabel(seconds)}입니다. 선택한 거리에 비해 너무 짧습니다.`,
    };
    if (/^\d+:\d{2}$/.test(value.trim()) && seconds * 60 / km >= 60) {
        const corrected = seconds * 60;
        result.suggestion = { value: fmtTime(corrected), label: durationLabel(corrected) };
    }
    return result;
}

// Parse pace "4:51" or "4'51\"" → seconds per km
export function parsePace(str: string): number {
    if (!str) return 0;
    const cleaned = str.replace("'", ':').replace('"', '');
    const [m, s] = cleaned.split(':').map((x) => parseInt(x, 10) || 0);
    return (m || 0) * 60 + (s || 0);
}

// ── Training plan periodization ─────────────────────────────────
// Daniels-style 4-phase periodization. Ported 1:1 from the Claude Design
// handoff (v2/Tools.html · PlanTool): phase weeks distributed by %, weekly
// volume ramps within each phase, every 4th non-taper week is a -18% cutback.
export type PhaseName = 'BASE' | 'BUILD' | 'PEAK' | 'TAPER';

export interface PhaseDef {
    name: PhaseName;
    pct: number;
    color: string;
    ink: string;
    focus: ZoneKey;
    desc: string;
}

export const PHASE_DEFS: PhaseDef[] = [
    { name: 'BASE', pct: 0.34, color: 'var(--signal-100)', ink: 'var(--signal-700)', focus: 'E', desc: '유산소 베이스 · 주간 볼륨 점증' },
    { name: 'BUILD', pct: 0.3, color: 'var(--info-bg)', ink: 'var(--info)', focus: 'T', desc: '역치 템포 + LSD 거리 연장' },
    { name: 'PEAK', pct: 0.23, color: 'var(--caution-bg)', ink: 'var(--caution)', focus: 'I', desc: 'VO₂max 인터벌 + 레이스 페이스' },
    { name: 'TAPER', pct: 0.13, color: 'var(--danger-bg)', ink: 'var(--danger)', focus: 'M', desc: '볼륨 감축 · 강도 유지 · 회복' },
];

export type PlanZone = 'E' | 'LONG' | 'T' | 'I' | 'M' | 'REST' | 'RACE';
export type RunDays = 5 | 6;

// phase → 7-day pattern (MON…SUN), 5- and 6-day-per-week variants
const DAY_PATTERNS: Record<RunDays, Record<PhaseName, PlanZone[]>> = {
    5: {
        BASE: ['E', 'REST', 'E', 'REST', 'E', 'LONG', 'REST'],
        BUILD: ['E', 'T', 'REST', 'E', 'REST', 'LONG', 'REST'],
        PEAK: ['E', 'I', 'REST', 'T', 'REST', 'LONG', 'REST'],
        TAPER: ['E', 'M', 'REST', 'E', 'REST', 'RACE', 'REST'],
    },
    6: {
        BASE: ['E', 'E', 'REST', 'E', 'E', 'LONG', 'REST'],
        BUILD: ['E', 'T', 'E', 'REST', 'E', 'LONG', 'REST'],
        PEAK: ['E', 'I', 'E', 'T', 'REST', 'LONG', 'REST'],
        TAPER: ['E', 'M', 'E', 'REST', 'E', 'RACE', 'REST'],
    },
};

export const DOW = ['MON', 'TUE', 'WED', 'THU', 'FRI', 'SAT', 'SUN'] as const;

// Spread `weeks` total across the four phases by their pct, never below 1 each.
export function distributeWeeks(weeks: number): number[] {
    const alloc = PHASE_DEFS.map((p) => Math.max(1, Math.round(weeks * p.pct)));
    let sum = alloc.reduce((a, b) => a + b, 0);
    while (sum > weeks) {
        const i = alloc.indexOf(Math.max(...alloc));
        alloc[i]--;
        sum--;
    }
    while (sum < weeks) {
        alloc[0]++;
        sum++;
    }
    return alloc;
}

export interface PlanDay {
    dow: string;
    zone: PlanZone;
}

export interface PlanWeek {
    wk: number;
    phase: PhaseName;
    color: string;
    ink: string;
    weekKm: number;
    days: PlanDay[];
    cutback: boolean;
    monday: Date;
}

export interface BuiltPlan {
    plan: PlanWeek[];
    alloc: number[];
    peak: PlanWeek;
    totalKm: number;
    longMax: number;
    peakKm: number;
    raceName: string;
}

export function buildPlan(
    weeks: number,
    v: number,
    daysPerWeek: RunDays,
    raceDate: string,
    raceName: string
): BuiltPlan {
    const alloc = distributeWeeks(weeks);
    const peakKm = Math.round(48 + Math.max(0, v - 38) * 2.3); // weekly peak volume
    const plan: PlanWeek[] = [];
    let wk = 0;
    PHASE_DEFS.forEach((ph, pi) => {
        const n = alloc[pi];
        for (let i = 0; i < n; i++) {
            wk++;
            const prog = n > 1 ? i / (n - 1) : 1;
            let mult =
                ph.name === 'BASE'
                    ? 0.6 + prog * 0.28
                    : ph.name === 'BUILD'
                        ? 0.88 + prog * 0.12
                        : ph.name === 'PEAK'
                            ? 1.0 + prog * 0.15
                            : 0.85 - prog * 0.42; // TAPER descends
            const cutback = ph.name !== 'TAPER' && wk % 4 === 0;
            if (cutback) mult *= 0.82;
            const weekKm = Math.round(peakKm * mult);
            const pattern = DAY_PATTERNS[daysPerWeek][ph.name];
            const days: PlanDay[] = pattern.map((z, di) => ({ dow: DOW[di], zone: z }));
            const monday = new Date(`${raceDate}T00:00:00`);
            monday.setDate(monday.getDate() - (weeks - wk + 1) * 7);
            plan.push({ wk, phase: ph.name, color: ph.color, ink: ph.ink, weekKm, days, cutback, monday });
        }
    });
    const peak = plan.reduce((m, w) => (w.weekKm > m.weekKm ? w : m), plan[0]);
    const totalKm = plan.reduce((a, w) => a + w.weekKm, 0);
    const longMax = Math.max(...plan.map((w) => Math.round(w.weekKm * 0.36)));
    return { plan, alloc, peak, totalKm, longMax, peakKm, raceName };
}

// Per-day workout detail for the focused-week grid.
interface ZoneSpec {
    label: string;
    sub: string;
    zone: ZoneKey;
    frac?: number;
    km?: number;
}

const ZSPEC: Record<'E' | 'LONG' | 'T' | 'I' | 'M', ZoneSpec> = {
    E: { label: 'Easy', sub: '회복 · 베이스', zone: 'E', frac: 0.16 },
    LONG: { label: 'LSD', sub: 'Easy 페이스 장거리', zone: 'E', frac: 0.36 },
    T: { label: 'Threshold', sub: '템포 지속주', zone: 'T', km: 8 },
    I: { label: 'Interval', sub: '5×1K · R 90s', zone: 'I', km: 5 },
    M: { label: 'Marathon', sub: '레이스 페이스', zone: 'M', km: 6 },
};

export interface DayDetail {
    label: string;
    sub: string;
    rest?: boolean;
    race?: boolean;
    km?: number;
    pace?: number;
    zoneInk?: string;
}

export function dayDetail(
    zone: PlanZone,
    weekKm: number,
    paces: Record<ZoneKey, TrainingPace>,
    raceName: string
): DayDetail {
    if (zone === 'REST') return { label: '휴식', sub: '완전 휴식 · 크로스', rest: true };
    if (zone === 'RACE') return { label: 'RACE', sub: raceName, race: true };
    const s = ZSPEC[zone];
    const km = s.km != null ? s.km : Math.round(weekKm * (s.frac ?? 0));
    return { label: s.label, sub: s.sub, km, pace: paces[s.zone].sec, zoneInk: ZONE_INK[s.zone] };
}

// A target-race option for the Training Plan, derived from the signed-in user's
// 관심대회 (favorite races) for the season.
export interface GoalRaceOption {
    id: string; // race slug — stable + unique
    name: string;
    date: string; // ISO yyyy-mm-dd
    distKm: number | null; // longest distance on offer, for the RACE-day label
}

// Longest distance (km) offered by a race, from its distances JSON.
function longestDistanceKm(race: Race): number | null {
    const meters = (race.distances ?? [])
        .map((d) => d.distanceMeter ?? 0)
        .filter((m) => m > 0);
    return meters.length ? Math.max(...meters) / 1000 : null;
}

// Minimum lead time for a race to be a viable training goal: at least a month
// out (한 달 이상 남은 대회만). Anything closer can't be meaningfully periodized.
export const MIN_GOAL_LEAD_DAYS = 30;

// Turn the user's favorite races into target-race options, keeping only races
// that are far enough ahead to plan for (마감되지 않은 + 한 달 이상 남음) and
// ordering them by race date so the nearest goal comes first.
export function favoriteRacesToGoals(races: Race[]): GoalRaceOption[] {
    return races
        .filter(
            (r) => !!r.raceDate && (r.sport === 'running' || r.sport === 'trail_running')
                && !r.scheduleUnderReview && r.status !== 'finished' && String(r.status) !== 'cancelled'
                && r.daysUntilRace >= MIN_GOAL_LEAD_DAYS
        )
        .map((r) => ({
            id: r.slug,
            name: r.title,
            date: r.raceDate as string,
            distKm: longestDistanceKm(r)
        }))
        .sort((a, b) => a.date.localeCompare(b.date));
}

// Whole days from today (local) until an ISO date, floored at 0.
export function daysUntil(isoDate: string): number {
    const target = new Date(`${isoDate}T00:00:00`);
    const now = new Date();
    const today = new Date(now.getFullYear(), now.getMonth(), now.getDate());
    return Math.max(0, Math.round((target.getTime() - today.getTime()) / 86400000));
}
