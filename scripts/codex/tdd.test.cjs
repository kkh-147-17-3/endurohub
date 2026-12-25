const { test } = require('node:test');
const assert = require('node:assert/strict');
const { execFileSync } = require('node:child_process');
const { mkdtempSync, mkdirSync, writeFileSync, rmSync, unlinkSync } = require('node:fs');
const { tmpdir } = require('node:os');
const { join } = require('node:path');
const { handle, runTests } = require('./tdd.cjs');

function project(t) {
    const root = mkdtempSync(join(tmpdir(), 'endurohub tdd-'));
    t.after(() => rmSync(root, { recursive: true, force: true }));
    execFileSync('git', ['init', '-q'], { cwd: root });
    for (const dir of ['api', 'web/src', 'web/tests']) mkdirSync(join(root, dir), { recursive: true });
    const write = (file, text) => writeFileSync(join(root, file), text);
    const calls = [];
    const run = area => { calls.push(area); return true; };
    const event = (hook_event_name, extra, runner = run) =>
        handle({ session_id: 's', turn_id: '1', hook_event_name, ...extra }, root, runner);
    return { root, write, calls, start: extra => event('UserPromptSubmit', extra),
        stop: (extra, runner) => event('Stop', extra, runner) };
}

test('prompt asks for concrete examples and an unchanged dirty tree does not trigger tests', t => {
    const p = project(t);
    p.write('api/models.py', 'existing work');
    const context = p.start().hookSpecificOutput.additionalContext;
    assert.match(context, /성공/);
    assert.match(context, /실패/);
    p.write('web/src/README.md', 'docs');
    assert.deepEqual(p.stop(), {});
    assert.deepEqual(p.calls, []);
});

test('detect edits to dirty files, staged additions and deletions in their own turn', t => {
    const p = project(t);
    p.write('api/models.py', 'one');
    p.write('web/src/item.ts', 'initial');
    p.start();
    p.write('api/models.py', 'two');
    p.start({ session_id: 'other' });
    unlinkSync(join(p.root, 'web/src/item.ts'));
    p.write('web/tests/new.test.mjs', 'export {}');
    execFileSync('git', ['add', 'web/tests'], { cwd: p.root });
    assert.deepEqual(p.stop({ session_id: 'other' }), {});
    assert.deepEqual(p.calls, ['web']);
    p.calls.length = 0;
    assert.deepEqual(p.stop(), {});
    assert.deepEqual(p.calls.sort(), ['api', 'web']);
});

test('real failing web test requests one continuation and a passing test allows completion', t => {
    const p = project(t);
    p.start();
    p.write('web/tests/example.test.mjs', 'throw Error("fixture failure")');
    const result = p.stop({}, runTests);
    assert.equal(result.decision, 'block');
    assert.match(result.reason, /web/);
    p.write('web/tests/example.test.mjs', 'import { test } from "node:test"; test("works", () => {});');
    assert.deepEqual(p.stop({ stop_hook_active: true }, runTests), {});
});

test('a pending policy question or a second failure must not cause another continuation', t => {
    for (const extra of [{ last_assistant_message: '비즈니스 규칙 확인\n마감 시각과 같으면 허용할까요?' },
        { stop_hook_active: true }]) {
        const p = project(t);
        p.start();
        p.write('api/models.py', 'changed');
        const result = p.stop(extra, () => false);
        assert.equal(result.decision, undefined);
        assert.match(result.systemMessage, /api/);
    }
});

test('an unrelated turn cannot consume a previous snapshot', t => {
    const p = project(t);
    p.start();
    p.write('api/models.py', 'changed');
    assert.equal(p.stop({ turn_id: '2' }).decision, undefined);
    assert.deepEqual(p.calls, []);
});
