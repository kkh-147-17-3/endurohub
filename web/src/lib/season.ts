import type { Race } from './types';
import { finishAllowed, raceCourseOptions } from './race-result';

export interface SeasonEntry extends Race {
    userStatus?: 'confirmed_going' | 'maybe' | 'unknown' | 'logged';
    courseConfirmationRequired?: boolean;
    plannedCodes?: string[];
    loggedCode?: string;
    loggedLabel?: string;
    result?: { time: string; pace: string; pb?: boolean; public?: boolean };
    mainGoal?: boolean;
    note?: string;
}

/** Race dates and the server's KST reference are calendar dates, independent of browser time zone. */
export function daysUntil(date: string, today: string) {
    return (Date.parse(date) - Date.parse(today)) / 86_400_000;
}

export function seasonRows(races: SeasonEntry[], year: number, today: string) {
    return races.flatMap(race => {
        const date = race.raceDate;
        if (!date?.startsWith(year + '-')) return [];
        const lastDay = race.raceEndDate || date;
        const scheduleIssue = race.status === 'cancelled' ? 'cancelled' as const
            : race.scheduleUnderReview ? 'under_review' as const : null;
        const userStatus = race.userStatus ?? (lastDay < today ? 'unknown' : 'maybe');
        const courses = raceCourseOptions(race.distances, race.sport, race.sportLabel);

        // A corrected schedule may no longer list the course attached to an existing result.
        if (scheduleIssue && race.loggedCode && !courses.some(c => c.code === race.loggedCode)) {
            courses.unshift({ code: race.loggedCode, label: race.loggedLabel || race.loggedCode, distanceKm: 0 });
        }

        return [{
            ...race, date, lastDay, month: Number(date.slice(5, 7)), courses, userStatus, scheduleIssue,
            canLog: finishAllowed(race, today),
            unsavedInterest: userStatus === 'maybe' && race.isFavorited === false,
            ongoing: date < today && lastDay >= today,
            past: lastDay < today
        }];
    }).sort((a, b) => a.date.localeCompare(b.date));
}

export type SeasonRace = ReturnType<typeof seasonRows>[number];
