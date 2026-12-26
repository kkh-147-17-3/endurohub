import type { Race, Sport } from '$lib/types';

export const arenaSportCode: Record<Sport, string> = {
    running: 'RUN',
    swimming: 'SWIM',
    cycling: 'CYC',
    triathlon: 'TRI',
    trail_running: 'TRL',
};

export const arenaSportShort: Record<Sport, string> = {
    running: '러닝',
    swimming: '수영',
    cycling: '사이클',
    triathlon: '철인3종',
    trail_running: '트레일러닝',
};

const M = (n: number) => Math.round(n * 10) / 10;

export function arenaDistLabel(race: Race): string {
    const ds = race.distances ?? [];
    if (ds.length === 0) return '—';
    const meters = ds
        .map((d) => d.distanceMeter)
        .filter((m): m is number => typeof m === 'number' && m > 0);
    if (meters.length > 0) {
        const max = Math.max(...meters);
        const km = max / 1000;
        if (km >= 100) return `${Math.round(km)}K`;
        return `${M(km).toFixed(1)}K`;
    }
    return ds[0].name;
}

function parseFee(raw: string | null | undefined): number | null {
    if (!raw) return null;
    const digits = String(raw).replace(/[^0-9]/g, '');
    if (!digits) return null;
    const v = Number(digits);
    return Number.isFinite(v) ? v : null;
}

export function arenaMinFee(race: Race): number | null {
    const fees: number[] = [];
    const withOptions = new Set<string>();
    for (const d of race.distances ?? []) {
        if (d.feeOptions?.length) {
            withOptions.add(d.name);
            for (const option of d.feeOptions) {
                if (option.general && option.price > 0) fees.push(option.price);
            }
            continue;
        }
        if (typeof d.fee === 'number' && d.fee >= 0) fees.push(d.fee);
    }
    for (const ef of race.entryFee ?? []) {
        if (withOptions.has(ef.distance)) continue;
        const v = parseFee(ef.fee);
        if (v && v > 0) fees.push(v);
    }
    if (fees.length === 0) return null;
    return Math.min(...fees);
}

export function arenaFeeRange(race: Race): { min: number | null; max: number | null } {
    const fees: number[] = [];
    const withOptions = new Set<string>();
    for (const d of race.distances ?? []) {
        if (d.feeOptions?.length) {
            withOptions.add(d.name);
            for (const option of d.feeOptions) {
                if (option.general && option.price > 0) fees.push(option.price);
            }
            continue;
        }
        if (typeof d.fee === 'number' && d.fee >= 0) fees.push(d.fee);
    }
    for (const ef of race.entryFee ?? []) {
        if (withOptions.has(ef.distance)) continue;
        const v = parseFee(ef.fee);
        if (v && v > 0) fees.push(v);
    }
    if (fees.length === 0) return { min: null, max: null };
    return { min: Math.min(...fees), max: Math.max(...fees) };
}

export function arenaFeeShort(fee: number | null): string {
    if (fee == null) return '—';
    if (fee === 0) return '무료';
    if (fee >= 10000) return `₩${M(fee / 10000)}만`;
    if (fee >= 1000) return `₩${M(fee / 1000)}천`;
    return `₩${fee}`;
}

/** Price shown on race lists. A missing fee and a free course are distinct. */
export function raceListFee(race: Race, style: 'short' | 'full' = 'short'): string {
    if (race.scheduleUnderReview || race.status === 'cancelled') return '';
    const { min, max } = arenaFeeRange(race);
    if (min == null) return '';
    const format = style === 'full' ? (v: number) => v.toLocaleString('ko-KR') + '원' : arenaFeeShort;
    if (min === 0) return max ? '무료~' + format(max) : '무료';
    return format(min) + (max != null && max > min ? (style === 'full' ? '부터' : '~') : '');
}

export function arenaFeeFull(fee: number | null): string {
    if (fee == null) return '—';
    return `₩${fee.toLocaleString('ko-KR')}`;
}

export function arenaShortDate(date: string | null): string {
    if (!date) return '';
    const parts = date.split('-');
    if (parts.length < 3) return date;
    return `${parts[1]}.${parts[2]}`;
}

/** Open registrations only count down to a known deadline. */
export function arenaDday(race: Race): { value: number | null; urgent: boolean } {
    if (race.status === 'cancelled' || race.scheduleUnderReview || race.registrationReview) return { value: null, urgent: false };
    const v = race.daysUntilRegistrationEnd ?? (race.status === 'registration_open' ? null : race.daysUntilRace);
    if (v == null) return { value: null, urgent: false };
    return { value: v, urgent: v >= 0 && v <= 7 };
}

export function arenaDdayLabel(race: Race): string {
    if (race.status === 'cancelled') return '대회 취소';
    const { value } = arenaDday(race);
    if (value == null) return 'D-—';
    if (value < 0) return '마감';
    if (value === 0) return '오늘';
    return `D-${String(value).padStart(2, '0')}`;
}
