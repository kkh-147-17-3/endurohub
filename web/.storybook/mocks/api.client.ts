import type { ReviewRaceRecordPayload } from '$lib/types';
import { reviews } from '../../src/stories/fixtures';

export class ClientApiError extends Error {}

type SeasonWrite = {
    method?: string;
    body?: Partial<ReviewRaceRecordPayload> & {
        status?: 'maybe' | 'confirmed_going';
        is_personal_best?: boolean;
    };
};
type SeasonHandler = (slug: string, request: SeasonWrite) => void;
let seasonHandler: SeasonHandler | undefined;

export function onSeasonWrite(handler: SeasonHandler) {
    seasonHandler = handler;
    return () => {
        if (seasonHandler === handler) seasonHandler = undefined;
    };
}

const likedPaths = new Map<string, boolean>();

/** Local deterministic responses for reversible preview interactions. */
export async function clientApiFetch<T>(path: string, options?: unknown): Promise<T> {
    const season = path.match(/^\/me\/races\/([^/]+)\/(?:participation|result)\/$/);
    if (season && seasonHandler) {
        seasonHandler(decodeURIComponent(season[1]), (options ?? {}) as SeasonWrite);
        return { success: true } as T;
    }
    const reviewId = Number(path.match(/reviews\/(\d+)/)?.[1]);
    const initialCount = reviews.find((review) => review.id === reviewId)?.likeCount ?? 0;
    const liked = !likedPaths.get(path);
    likedPaths.set(path, liked);
    return { success: true, liked, likeCount: initialCount + (liked ? 1 : 0) } as T;
}

export function isApiError(response: unknown): response is { errors: Record<string, string[]> } {
    return !!response && typeof response === 'object' && 'errors' in response;
}
