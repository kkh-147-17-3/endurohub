import type { Distance } from '$lib/types';

export type CourseRow = Omit<Distance, 'distanceMeter' | 'startTime'> & {
    distance_meter?: number | null;
    start_time?: string | null;
};

export type CourseInput = (Distance & CourseRow) | string;

// Normalize once. Do not send both spellings of a field in the same PATCH.
export function courseRows(value: CourseInput[] | null): CourseRow[] {
    return (value ?? []).map((course) => {
        if (typeof course === 'string') return { name: course };
        const { distanceMeter, startTime, ...row } = course;
        return {
            ...row,
            distance_meter: distanceMeter ?? row.distance_meter ?? null,
            start_time: startTime ?? row.start_time ?? null,
        };
    });
}

export function numericField(field: string, raw: string): number | null {
    if (!raw.trim()) return null;
    const value = Number(raw);
    if (!Number.isFinite(value)) throw new Error('유효한 숫자를 입력해 주세요.');
    if (field === 'latitude' && Math.abs(value) > 90) {
        throw new Error('위도는 -90에서 90 사이로 입력해 주세요.');
    }
    if (field === 'longitude' && Math.abs(value) > 180) {
        throw new Error('경도는 -180에서 180 사이로 입력해 주세요.');
    }
    return value;
}
