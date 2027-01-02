import assert from 'node:assert/strict';
import { after, before, test } from 'node:test';
import { startToolsServer } from './support/tools-server.mjs';

const sample = {
	id: 1, slug: '태백-트레일', title: '태백 트레일', sport: 'trail_running', region: '강원',
	raceDate: '2027-01-24', raceEndDate: '2027-01-25', status: 'registration_open',
	daysUntilRegistrationEnd: 18, minimumCondition: '사전 접수 기준', distances: [{ name: '17km', fee: 30000 }]
};
const preview = [
	{ ...sample, id: 2, slug: '검토중', title: '미확정 대회', scheduleUnderReview: true,
		raceDate: '2026-12-12', raceEndDate: null, distances: [{ name: '숨긴 코스', fee: 12345 }] },
	{ ...sample, distances: [...sample.distances, { name: '30km' }] },
	{ ...sample, id: 3, slug: '취소', title: '취소된 대회', status: 'cancelled', raceEndDate: null }
];
let server;
before(async () => {
	server = await startToolsServer({ respond(req, res, { path }) {
		if (path !== '/api/v1/races/') return false;
		const query = new URL(req.url, 'http://fixture.local').searchParams;
		const sport = query.get('sport');
		const open = query.get('status') === 'registration_open';
		if (sport === 'running' && !open) {
			// As in the API, apply the date range and ordering before cutting 20-row pages.
			const upcoming = Array.from({ length: 25 }, (_, i) => ({
				...sample, sport, id: i + 1, slug: 'run-' + i, title: '마라톤 ' + i,
				raceDate: '2027-01-' + String(i + 1).padStart(2, '0'), raceEndDate: null, status: i === 24 ? 'registration_open' : 'registration_closed'
			}));
			const rows = query.get('period') === 'all'
				? [{ ...upcoming[0], slug: 'past', id: 26, raceDate: '2026-01-01', status: 'finished' }, ...upcoming]
				: upcoming;
			if (query.get('ordering') === '-race_date') rows.reverse();
			const offset = query.get('page') === '2' ? 20 : 0;
			res.end(JSON.stringify({
				count: rows.length, results: rows.slice(offset, offset + 20), next: offset ? null : '?page=2',
				previous: offset ? '?page=1' : null, filters: { sports: [], regions: [], distanceCategories: {} },
				applied: { sport: [sport], status: [], region: [], distanceCategory: [] },
			}));
		} else if (sport === 'running' && open) res.end(JSON.stringify({ count: 1, results: [{ ...sample, sport, id: 25, slug: 'run-24', title: '마라톤 24', raceDate: '2027-01-25', raceEndDate: null, daysUntilRegistrationEnd: 1 }] }));
		else if (sport === 'cycling' && open) res.writeHead(503).end('{}');
		else if (sport === 'swimming') res.end(JSON.stringify({ count: 0, results: [] }));
		else if (sport === 'trail_running') res.end(JSON.stringify(open
			? { count: 7, results: [sample] } : { count: 23, results: preview }));
		else res.end(JSON.stringify({ count: 1, results: [{ ...sample, sport }] }));
		return true;
	} });
});
after(async () => { await server?.close(); });

async function landing(path) {
	const response = await fetch(server.baseUrl + path);
	assert.equal(response.status, 200);
	const html = await response.text();
	const main = html.match(/<main\b[^>]*>[\s\S]*?<\/main>/)?.[0];
	assert.ok(main);
	assert.equal(html.match(/<main\b/g)?.length, 1);
	const tabs = main.match(/<nav\b[^>]*aria-label="종목별 대회"[^>]*>[\s\S]*?<\/nav>/)?.[0];
	assert.ok(tabs);
	assert.equal(tabs.match(/aria-current="page"/g)?.length, 1);
	for (const url of ['/running', '/swimming', '/cycling', '/triathlon', '/trail-running']) {
		const link = tabs.match(/<a\b[^>]*>/g).find(tag => tag.includes('href="' + url + '"'));
		assert.ok(link, url);
		assert.equal(link.includes('aria-current="page"'), url === path);
	}
	return { html, main };
}

test('sport landing shows one chronological list and uses API totals for filtered search', async () => {
	const { html, main } = await landing('/trail-running');
	assert.equal(main.match(/datetime="2027-01-24"/g)?.length, 2);
	assert.ok(main.includes('datetime="2027-01-25"'));
	assert.ok(main.includes('대회 취소'));
	assert.ok(main.includes('사전 접수 기준'));
	assert.match(html, /<title>[^<]*트레일러닝 대회 일정 2027/);
	assert.ok(main.includes('일정 확인 필요'));
	assert.ok(!main.includes('2026-12-12') && !main.includes('숨긴 코스'));
	assert.ok(main.indexOf('태백 트레일') < main.indexOf('미확정 대회'));
	assert.ok(main.includes('href="/races/' + encodeURIComponent(sample.slug) + '"'));
	assert.ok(main.includes('전체 23개 대회 보기'));
	assert.ok(main.includes('접수 중 7개 보기'));
	assert.match(main, /href="\/races\?sport=trail_running&(?:amp;)?status=registration_open"/);
	const collection = [...html.matchAll(/<script type="application\/ld\+json">(.+?)<\/script>/g)]
		.map(match => JSON.parse(match[1])).find(data => data['@type'] === 'CollectionPage');
	assert.equal(collection.mainEntity.numberOfItems, preview.length);
	assert.deepEqual(collection.mainEntity.itemListElement.map(item => item.name),
		['태백 트레일', '취소된 대회', '미확정 대회']);
});

test('sport landing brings open races beyond the first chronological page to the front', async () => {
    const { main } = await landing('/running');
    const slugs = [...main.matchAll(/href="\/races\/([^"/?]+)"/g)].map(match => match[1]);
    assert.equal(slugs[0], 'run-24');
    assert.equal(new Set(slugs).size, slugs.length);
	const row = main.split('href="/races/run-24"')[1].split('</a>')[0];
	assert.match(row, /마감 임박/);
	assert.match(row, /마감 D-1/);
	assert.doesNotMatch(row, /접수 중/, 'the same race is closing soon in search');
});

test('desktop sport results align date, title, region, fee and status in five columns', {
	skip: !process.env.PLAYWRIGHT_MODULE,
}, async t => {
	const { chromium } = await import(process.env.PLAYWRIGHT_MODULE);
	const browser = await chromium.launch({ executablePath: process.env.CHROMIUM_EXECUTABLE_PATH });
	t.after(() => browser.close());
	const page = await browser.newPage({ viewport: { width: 1440, height: 900 } });
	await page.route('**/*', route => new URL(route.request().url()).origin === server.baseUrl ? route.continue() : route.abort());
	await page.goto(server.baseUrl + '/running', { waitUntil: 'networkidle' });
	assert.ok(await page.getByText('5,000m', { exact: true }).count());
	assert.ok(await page.getByText('10,000m', { exact: true }).count());
	const row = page.locator('.table-mode .race-row').first();
	for (const width of [1440, 1100, 1000, 901]) {
		await page.setViewportSize({ width, height: 900 });
		const boxes = await row.locator(':scope > .date-column, :scope > .row-copy, :scope > .table-meta, :scope > .table-fee, :scope > .row-status').evaluateAll(nodes => nodes.map(node => ({ x: node.getBoundingClientRect().x, width: node.getBoundingClientRect().width })));
		assert.equal(boxes.length, 5);
		if (width >= 1200) assert.ok(boxes.every((box, i) => i === 0 || box.x > boxes[i - 1].x), JSON.stringify(boxes));
		assert.ok(boxes[1].width >= 80, `${width}px: title column ${boxes[1].width}px`);
	}
});

test('sport results read out the full race date at every width', {
	skip: !process.env.PLAYWRIGHT_MODULE,
}, async t => {
	const { chromium } = await import(process.env.PLAYWRIGHT_MODULE);
	const browser = await chromium.launch({ executablePath: process.env.CHROMIUM_EXECUTABLE_PATH });
	t.after(() => browser.close());
	const page = await browser.newPage();
	await page.route('**/*', route => new URL(route.request().url()).origin === server.baseUrl ? route.continue() : route.abort());
	await page.goto(server.baseUrl + '/running', { waitUntil: 'networkidle' });
	const race = page.getByRole('main').getByRole('link').filter({ hasText: '마라톤 24' });
	for (const [width, date] of [[390, '2027.01.25 (월)'], [1000, '2027년 1월 25 월요일'], [1440, '2027.01.25 (월)']]) {
		await page.setViewportSize({ width, height: 900 });
		const name = (await race.ariaSnapshot()).match(/link "([^"]*)"/)?.[1];
		assert.ok(name?.startsWith(date + ' 마라톤 24 '), `${width}px: ${name}`);
	}
});

test('multi-course trail rows keep the last day and direct the reader to course dates on the race itself', async () => {
	const { main } = await landing('/trail-running');
	const row = main.split('href="/races/' + encodeURIComponent(sample.slug) + '"')[1].split('</a>')[0];
	assert.ok(row.includes('datetime="2027-01-25"') && row.includes('코스별 출발일 확인'));
	assert.equal(main.match(/코스별 출발일 확인/g)?.length, 1);
	assert.ok(!(await landing('/running')).main.includes('코스별 출발일 확인'));
});

test('an empty schedule keeps the sport in the archive link and retains course information', async () => {
	const { main } = await landing('/swimming');
	assert.match(main, /href="\/races\?sport=swimming&(?:amp;)?period=all"/);
	assert.ok(main.includes('오픈워터') && main.includes('<summary'));
	assert.ok(!main.includes('접수 중 0개'));
});

test('the counted sport link carries the upcoming schedule through search, comparison and page two', async () => {
	const { main } = await landing('/running');
	const href = main.replace(/<!--[\s\S]*?-->/g, '').match(/<a\b[^>]*href="([^"]+)"[^>]*>\s*전체 25개 대회 보기/)?.[1];
	assert.ok(href, 'counted schedule link');
	const url = new URL(href.replaceAll('&amp;', '&'), server.baseUrl);
	assert.equal(url.pathname, '/races');
	assert.equal(url.searchParams.get('sport'), 'running');
	const read = async target => {
		const response = await fetch(target);
		assert.equal(response.status, 200, server.getLogs());
		return (await response.text()).split('<main')[1].split('</main>')[0]
			.replace(/<!--[\s\S]*?-->/g, '').replaceAll('&amp;', '&');
	};
	const slugs = html => [...html.matchAll(/href="\/races\/([^"/?]+)"/g)].map(match => match[1]);
	const list = await read(url);
	assert.equal(list.match(/<span[^>]*role="status"[^>]*>\s*(\d+개 대회)/)?.[1], '25개 대회');
	assert.ok(list.includes('다가오는 대회'));
	assert.equal(slugs(main)[0], 'run-24');
	assert.equal(slugs(list)[0], 'run-0');
	assert.equal(list.match(/<ul\b[^>]*class="rows\b/g)?.length, 1);
	const pageTwo = list.match(/<a\b[^>]*href="([^"]+)"[^>]*rel="next"[^>]*>다음<\/a>/)?.[1];
	assert.ok(pageTwo);
	assert.deepEqual(slugs(await read(new URL(pageTwo, url))), ['run-20', 'run-21', 'run-22', 'run-23', 'run-24']);
	url.searchParams.set('compare', '1');
	assert.deepEqual(slugs(await read(url)), slugs(list));
});

test('the schedule and search remain available when the optional open total fails', async () => {
	const { main } = await landing('/cycling');
	assert.ok(main.includes('href="/races?sport=cycling"'));
	assert.ok(main.includes('태백 트레일') && !main.includes('status=registration_open'));
});
