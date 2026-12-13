import type { Race } from '../types';

type RaceEventInput = Pick<
    Race,
    | 'title' | 'description' | 'raceDate' | 'raceEndDate' | 'sportLabel'
    | 'location' | 'address' | 'region' | 'latitude' | 'longitude'
    | 'imageSrc' | 'sport' | 'status' | 'registrationStart' | 'registrationEnd' | 'organizer'
>;

interface RaceEventOptions {
    appUrl: string;
    pageUrl: string;
    officialUrl: string | null;
    minFee: number | null;
}

/** Describe known facts only; a closed registration does not imply sold-out tickets. */
export function buildRaceEventSchema(race: RaceEventInput, options: RaceEventOptions) {
    const { appUrl, pageUrl, officialUrl, minFee } = options;
    const organizer = race.organizer?.trim();
    const hasCoordinates = race.latitude != null && race.longitude != null;
    const finish = race.raceEndDate || race.raceDate;
    const { registrationStart: start, registrationEnd: end } = race;
    const invalidWindow = (start && end && start > end)
        || (finish && ((start && start > finish) || (end && end > finish)));
    const venue = (value: string | null) => {
        const text = value?.trim();
        return !text || /^(?:장소\s*)?(?:미정|추후\s*공지|확인\s*중|TBD)$/i.test(text) ? undefined : text;
    };
    const location = venue(race.location);
    const address = venue(race.address);

    return {
        '@context': 'https://schema.org',
        '@type': 'SportsEvent',
        name: race.title,
        description: Array.from(race.description?.replace(/\s+/g, ' ').trim() || '').slice(0, 200).join('')
            || [race.title, location, race.sportLabel, '대회'].filter(Boolean).join(' · '),
        startDate: race.raceDate || undefined,
        endDate: race.raceEndDate || race.raceDate || undefined,
        // A past event remains scheduled; only an explicit cancellation changes this status.
        eventStatus: race.status === 'cancelled'
            ? 'https://schema.org/EventCancelled'
            : 'https://schema.org/EventScheduled',
        eventAttendanceMode: 'https://schema.org/OfflineEventAttendanceMode',
        url: pageUrl,
        sport: race.sportLabel,
        location: location || address ? {
            '@type': 'Place',
            name: location,
            address: {
                '@type': 'PostalAddress',
                streetAddress: address,
                addressRegion: race.region || undefined,
                addressCountry: 'KR',
            },
            geo: hasCoordinates ? {
                '@type': 'GeoCoordinates',
                latitude: race.latitude,
                longitude: race.longitude,
            } : undefined,
        } : undefined,
        image: new URL(
            race.imageSrc || `/images/og-${race.sport.replace('_', '-')}.png`, appUrl,
        ).href,
        sameAs: officialUrl || undefined,
        offers: !invalidWindow && race.status !== 'cancelled' && minFee != null && Number.isFinite(minFee) && minFee >= 0 ? {
            '@type': 'Offer',
            url: officialUrl || pageUrl,
            // Upcoming, closed and finished states do not tell us whether capacity sold out.
            availability: race.status === 'registration_open' ? 'https://schema.org/InStock' : undefined,
            price: String(minFee),
            priceCurrency: 'KRW',
            validFrom: race.registrationStart || undefined,
            validThrough: race.registrationEnd || undefined,
        } : undefined,
        organizer: organizer ? {
            '@type': 'Organization',
            name: organizer,
            url: officialUrl || undefined,
        } : undefined,
    };
}

/** Keep user/source text from terminating the surrounding JSON-LD script element. */
export function serializeJsonLd(value: unknown): string {
    return JSON.stringify(value).replace(/</g, '\\u003c');
}
