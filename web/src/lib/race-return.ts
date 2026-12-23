const sportLists = new Map([
	['/running', '마라톤'],
	['/swimming', '수영'],
	['/cycling', '자전거'],
	['/triathlon', '철인3종'],
	['/trail-running', '트레일러닝']
]);

/** Only same-tab list navigations get a return link. Keep canonical race URLs clean. */
export function raceListReturn(value: string | null | undefined): string | null {
	if (!value || /[#\\\x00-\x1f\x7f]/.test(value)) return null;
	const path = value.split('?', 1)[0];
	return sportLists.has(path) || path === '/races' || path === '/mypage/favorites' || /^\/races\/year\/\d{4}$/.test(path) ? value : null;
}

export function raceListLabel(source: string): string {
	const sport = sportLists.get(source.split('?', 1)[0]);
	if (sport) return sport + ' 대회로';
	if (source.startsWith('/mypage/favorites')) return '관심 대회로';
	const year = /^\/races\/year\/(\d{4})/.exec(source)?.[1];
	return year ? year + '년 일정으로' : '검색 결과로';
}
