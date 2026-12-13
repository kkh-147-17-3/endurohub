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
	sample,
	{ ...sample, id: 3, slug: '취소', title: '취소된 대회', status: 'cancelled', raceEndDate: null }
];
let server;
before(async () => {
	server = await startToolsServer({ respond(req, res, { path }) {
		if (path !== '/api/v1/races/') return false;
		const query = new URL(req.url, 'http://fixture.local').searchParams;
		const sport = query.get('sport');
		const open = query.get('status') === 'registration_open';
		if (sport === 'cycling' && open) res.writeHead(503).end('{}');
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
	assert.equal(main.match(/datetime="2027-01-24"/g)?.length, 1);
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

test('an empty schedule keeps the sport in the archive link and retains course information', async () => {
	const { main } = await landing('/swimming');
	assert.match(main, /href="\/races\?sport=swimming&(?:amp;)?period=all"/);
	assert.ok(main.includes('오픈워터') && main.includes('<summary'));
	assert.ok(!main.includes('접수 중 0개'));
});

test('the schedule and search remain available when the optional open total fails', async () => {
	const { main } = await landing('/cycling');
	assert.ok(main.includes('href="/races?sport=cycling"'));
	assert.ok(main.includes('태백 트레일') && !main.includes('status=registration_open'));
});
