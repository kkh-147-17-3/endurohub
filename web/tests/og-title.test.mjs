import assert from 'node:assert/strict';
import { test } from 'node:test';
import { titleLayout, venueLabel } from '../src/lib/og/render.ts';

test('share titles keep Korean words together and preserve the entire name when it fits', () => {
    for (const title of ['서울마라톤', '2027 서울 한강 봄 마라톤', '2027 연합뉴스 하남 국제 트레일런 페스티벌']) {
        const { size, lines } = titleLayout(title);
        assert.ok(size >= 60);
        assert.ok(lines.length <= 3);
        assert.equal(lines.join(' '), title);
    }
});

test('overlong names have at most three rows and a single ellipsis', () => {
    for (const title of ['2027 KOREA INTERNATIONAL MARATHON & TRIATHLON SUMMER IRON CHALLENGE SERIES 10K',
            '걷기달리기'.repeat(22), '전국 동호인과 가족이 함께 달리는 가을 시민 건강 달리기 대회 '.repeat(4)]) {
        const { size, lines } = titleLayout(title);
        assert.ok(size >= 60);
        assert.equal(lines.length, 3);
        assert.match(lines[2], /…$/);
        assert.doesNotMatch(lines.join(''), /undefined|……/);
    }
});

test('short venue labels preserve islands and street addresses', () => {
    assert.equal(venueLabel('서울특별시 영등포구 여의도 한강공원 이벤트광장 출발선'), '여의도 한강공원 이벤트광장');
    assert.equal(venueLabel('경기도 성남시 분당구 탄천종합운동장 옆 잔디광장 집결지'), '탄천종합운동장 옆 잔디광장');
    assert.equal(venueLabel('제주 서귀포시'), '제주 서귀포시');
    assert.equal(venueLabel('서울특별시 송파구 올림픽로 424'), '서울특별시 송파구 올림픽로 424');
});
