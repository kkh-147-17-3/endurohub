import assert from 'node:assert/strict';
import test from 'node:test';
import * as utils from '../src/lib/utils.ts';
test('community excerpts remove list markers and identify title-only bodies', () => {
    assert.equal(typeof utils.postExcerpt, 'function');
    assert.equal(utils.postExcerpt('ㅈㄱㄴ'), '본문 없음 (제목 질문)');
    assert.equal(utils.postExcerpt('- 첫 줄\n- 둘째 줄'), '첫 줄 둘째 줄');
});

test('plain-text list items render as a semantic list and are escaped', () => {
    assert.equal(utils.formatPostContent('- 첫 줄\n- <script>'), '<ul><li>첫 줄</li><li>&lt;script&gt;</li></ul>');
});
