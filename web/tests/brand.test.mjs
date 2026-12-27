import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { Resvg } from '@resvg/resvg-js';

const read = path => readFileSync(new URL(path, import.meta.url));
const symbol = read('../../brand/SVG/endurohub-symbol-color.svg');

test('이벤트 페이지는 구형 내장 아이콘 없이 공식 심벌 하나만 선언한다', () => {
    for (const file of ['../../coffee-coupon-event.html', '../static/coffee-coupon-event.html']) {
        const html = read(file).toString();
        assert.equal(html.match(/rel="icon"/g)?.length, 1, file);
        assert.match(html, /rel="icon"[^>]+href="[^"]+\.svg/);
    }
});

test('파비콘은 리본 SVG와 같은 그림을 사용하고 예전 아이콘 경로도 유지한다', () => {
    const head = read('../src/app.html').toString();
    assert.ok(head.includes('href="/favicon.svg?v='));
    assert.deepEqual(read('../static/favicon.svg'), symbol);
    for (const size of [16, 32, 48, 96, 180, 192, 512]) {
        const png = read(`../static/favicon-${size}.png`);
        assert.deepEqual(png, new Resvg(symbol, { font: { loadSystemFonts: false }, fitTo: { mode: 'width', value: size } }).render().asPng());
    }
    assert.deepEqual(read('../static/favicon-16x16.png'), read('../static/favicon-16.png'));
    assert.deepEqual(read('../static/favicon.png'), read('../static/favicon-32.png'));
    const ico = read('../static/favicon.ico');
    assert.equal(ico.readUInt16LE(4), 3);
    for (const [index, size] of [16, 32, 48].entries()) {
        const offset = 6 + 16 * index;
        const start = ico.readUInt32LE(offset + 12);
        assert.equal(ico[offset], size);
        assert.deepEqual(ico.subarray(start, start + ico.readUInt32LE(offset + 8)), read(`../static/favicon-${size}.png`));
    }
});
