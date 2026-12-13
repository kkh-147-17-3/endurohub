import { arenaSportCode } from '$lib/arena';
import type { Distance, Sport, Race } from '$lib/types';

export function finishAllowed(race: Pick<Race, 'raceDate' | 'raceEndDate' | 'status' | 'scheduleUnderReview'>, today: string) {
    return !!race.raceDate && race.raceDate <= today && (!race.raceEndDate || race.raceEndDate <= today)
        && !race.scheduleUnderReview && race.status !== 'cancelled';
}

export interface RaceCourseOption {
    code: string;
    label: string;
    distanceKm: number;
}

/** Keep identifiers in sync with accounts/courses.py. */
export function courseCodeForDistance(distance: Distance): string {
    const meters = distance.distanceMeter;
    if (meters && Number.isFinite(meters) && meters > 0) {
        return meters < 1000 || meters % 100 ? `${meters}M` : `${meters / 1000}K`;
    }
    return Array.from((distance.name || '').trim()).slice(0, 4).join('').toUpperCase();
}

function divisionId(name: string, start: string, occurrence: number): string {
    let value = 2166136261;
    for (const byte of new TextEncoder().encode([name, start, occurrence].join('\n'))) {
        value = Math.imul(value ^ byte, 16777619);
    }
    return (value >>> 0).toString(16).padStart(8, '0');
}

export function distanceKm(distance: Distance): number {
    if (distance.distanceMeter && distance.distanceMeter > 0) {
        return distance.distanceMeter / 1000;
    }
    const matched = (distance.name || '').replaceAll(',', '').match(/(\d+(?:\.\d+)?)\s*(km|m)?/i);
    return matched ? Number(matched[1]) / (matched[2]?.toLowerCase() === 'm' ? 1000 : 1) : 0;
}

export function raceCourseOptions(
    distances: (Distance | string)[] | null | undefined,
    sport: Sport,
    sportLabel: string,
): RaceCourseOption[] {
    // Cached older race payloads can still contain plain labels or mixed rows.
    const rows: Distance[] = [];
    for (const item of distances ?? []) {
        if (item && typeof item === 'object') {
            rows.push(item);
        } else if (typeof item === 'string' && item.trim()) {
            const name = item.trim();
            const row: Distance = { name };
            const match = name.match(/^([0-9]+(?:,[0-9]{3})*(?:\.[0-9]+)?)\s*(km|k|m)$/i);
            if (match) {
                const meters = Number(match[1].replaceAll(',', '')) * (match[2].toLowerCase() === 'm' ? 1 : 1000);
                if (meters > 0 && meters <= 1_000_000_000) row.distanceMeter = Number(meters.toFixed(6));
            }
            rows.push(row);
        }
    }
    const counts = new Map<string, number>();
    const occurrences = new Map<string, number>();
    for (const distance of rows) {
        const code = courseCodeForDistance(distance);
        counts.set(code, (counts.get(code) ?? 0) + 1);
    }

    const courses: RaceCourseOption[] = [];
    for (const distance of rows) {
        let code = courseCodeForDistance(distance);
        if (!code) continue;
        const name = distance.name?.trim() || code;
        let label = name;
        if ((counts.get(code) ?? 0) > 1 || code.length > 20) {
            const start = (distance.startTime || '').trim();
            const key = JSON.stringify([code, name, start]);
            const occurrence = (occurrences.get(key) ?? 0) + 1;
            occurrences.set(key, occurrence);
            code = code.slice(0, 11) + '@' + divisionId(name, start, occurrence);
            if (start) label += ` (${start} 출발)`;
            if (occurrence > 1) label += ` (${occurrence})`;
        }
        courses.push({ code, label, distanceKm: distanceKm(distance) });
    }
    return courses.length ? courses : [{ code: arenaSportCode[sport], label: sportLabel, distanceKm: 0 }];
}
