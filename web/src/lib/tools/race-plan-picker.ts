export function filterPlanRaces<T extends {title:string; region:string; date:string; courses:string[]}>(races: T[], filters: {query:string; region:string; course:string; month:string}): T[] {
  const normalize = (value: string) => value.toLowerCase().replace(/\s+/g, '');
  const query = normalize(filters.query);
  return races.filter(race => (!query || normalize(race.title).includes(query) || normalize(race.region).includes(query))
    && (!filters.region || race.region === filters.region)
    && (!filters.course || race.courses.includes(filters.course))
    && (!filters.month || race.date.slice(5, 7) === filters.month));
}
export function planPage<T>(races: T[], requested: number, size: number) {
  const pages = Math.max(1, Math.ceil(races.length / size));
  const page = Math.min(pages, Math.max(1, requested));
  return {items:races.slice((page - 1) * size, page * size), page, pages};
}
