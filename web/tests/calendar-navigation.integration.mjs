import assert from 'node:assert/strict';
import { after, before, test } from 'node:test';
import { kstTodayStr } from '../src/lib/date.ts';
import { startToolsServer } from './support/tools-server.mjs';

const [year, month] = kstTodayStr().split('-').map(Number);
const previous = month === 1 ? { year: year - 1, month: 12 } : { year, month: month - 1 };
const archive = '/calendar?month=' + previous.month + '&year=' + previous.year;
const slug = '서울-테스트달리기';
const canonicalRace = '/races/' + encodeURIComponent(slug);

let server;
before(async () => {
    server = await startToolsServer({ respond(req, res, { path }) {
        if (path === '/api/v1/home/community/') {
            res.end(JSON.stringify({ recentReviews: [], recentRecords: [] }));
            return true;
        }
        if (path !== '/api/v1/races/calendar/') return false;
        const params = new URL(req.url, 'http://fixture.local').searchParams;
        const y = Number(params.get('year')), m = Number(params.get('month'));
        const date = y + '-' + String(m).padStart(2, '0') + '-04';
        const current = y === year && m === month;
        res.end(JSON.stringify({
            year: y, month: m, previousMonth: current ? previous : null,
            nextMonth: current ? null : { year, month },
            racesGrouped: { [date]: [{
                id: 1, title: '서울 테스트달리기', slug, raceDate: date, region: '서울',
                sport: 'running', sportLabel: '마라톤', status: 'upcoming', distances: [],
            }] },
            sports: [{ value: 'running', label: '마라톤' }], regions: ['서울']
        }));
        return true;
    } });
});
after(async () => { await server?.close(); });

async function calendarLinks(path) {
    const response = await fetch(server.baseUrl + path);
    assert.equal(response.status, 200);
    const html = await response.text();
    return [...html.matchAll(/<a\b[^>]*\bhref="([^"]+)"/g)].map((match) => match[1].replaceAll('&amp;', '&'));
}

test('day, expanded month, and list links always expose the same clean race path', async () => {
    for (const path of ['/', '/?day=4', archive, archive + '&day=4&view=list&sport=running']) {
        const hrefs = await calendarLinks(path);
        const races = hrefs.filter((href) => href.startsWith(canonicalRace));
        assert.deepEqual(races, path.includes('view=list') ? [canonicalRace] : [canonicalRace, canonicalRace]);
        assert.ok(!hrefs.some((href) => href.includes('calendar=')));
    }
});

test('month arrows use canonical month paths and carry filters across the home boundary', async () => {
    assert.ok((await calendarLinks('/')).includes(archive));
    const home = await calendarLinks('/?day=4&sport=running&view=list');
    assert.ok(home.includes(archive + '&sport=running&view=list'));
    const previousMonth = await calendarLinks(archive + '&day=4&sport=running&view=list');
    assert.ok(previousMonth.includes('/?sport=running&view=list'));
});
