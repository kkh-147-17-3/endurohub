import { calendarStatuses, distanceOptions, isRegion, REGISTRATION_STATUSES, type CalendarFilters } from './calendar-filters';
import { sportLabels } from './race';
import type { RaceListResponse } from './types';

export type FilterOptions = RaceListResponse['filters'];
export type Selection = Pick<RaceListResponse['applied'], 'region' | 'sport' | 'distanceCategory' | 'status'>;
type Option = { value: string; label: string };

export function calendarSelection(filters: CalendarFilters): Selection {
	return {
		region: filters.regions, sport: filters.sports,
		distanceCategory: filters.distances ?? [], status: calendarStatuses(filters)
	};
}

export function calendarChanges(changes: Partial<Selection>): Partial<CalendarFilters> {
	return {
		...(changes.region && { regions: changes.region }),
		...(changes.sport && { sports: changes.sport, distances: [] }),
		...(changes.distanceCategory && { distances: changes.distanceCategory }),
		...(changes.status && { statuses: changes.status, openOnly: false })
	};
}

export function filterFields(options: FilterOptions, selected: Selection) {
	const regions = new Set([...options.regions, ...selected.region].filter(isRegion));
	const distances = distanceOptions(selected.sport, options.distanceCategories);
	return [
		{ key: 'region', label: '지역', empty: '전국', options: [...regions].map(value => ({ value, label: value })) },
		{ key: 'sport', label: '종목', empty: '전체 종목', options: options.sports.map(({ value, label }) => ({ value, label: sportLabels[value] ?? label })) },
		{ key: 'distanceCategory', label: '거리', empty: '전체 거리', options: distances },
		{ key: 'status', label: '접수 상태', empty: '전체', options: REGISTRATION_STATUSES }
	] as const;
}

export function optionLabel(options: Option[], value: string) {
	return options.find(option => option.value === value)?.label ?? value;
}
