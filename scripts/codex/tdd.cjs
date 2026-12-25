const { execFileSync, spawnSync } = require('node:child_process');
const { createHash } = require('node:crypto');
const fs = require('node:fs');
const { join, resolve } = require('node:path');

const reminder = '기능 추가·동작 변경·버그 수정에는 .agents/skills/tdd/SKILL.md를 적용하세요. ' +
    '비즈니스 규칙이 모호하면 테스트 작성 전에 구체적인 성공·실패 사례와 경계값을 제시해 사용자에게 질문하고, ' +
    '답변 전에는 해당 규칙에 의존하는 테스트와 구현을 보류하세요. 명확한 요구사항은 다시 묻지 마세요.';

// Hash working files, including staged and untracked work. A dirty path can change again.
function snapshot(root) {
    const files = execFileSync('git', ['ls-files', '-co', '--exclude-standard', '-z', '--',
        'api', 'web/src', 'web/tests', 'web/package.json', 'web/package-lock.json'],
        { cwd: root, encoding: 'utf8', windowsHide: true }).split('\0').sort();
    const hashes = { api: createHash('sha256'), web: createHash('sha256') };
    for (const file of files) {
        if (!/\.(py|html|svelte|[cm]?[jt]sx?|json)$|^api\/(pytest\.ini|requirements(-dev)?\.txt)$/.test(file)) continue;
        const path = join(root, file);
        if (!fs.lstatSync(path, { throwIfNoEntry: false })?.isFile()) continue;
        const hash = hashes[file.split('/')[0]];
        hash.update(file).update('\0').update(createHash('sha256').update(fs.readFileSync(path)).digest());
    }
    return { api: hashes.api.digest('hex'), web: hashes.web.digest('hex') };
}

function runTests(area, root) {
    const cwd = join(root, area);
    const windows = process.platform === 'win32';
    const venv = join(cwd, 'venv', windows ? 'Scripts/python.exe' : 'bin/python');
    const python = fs.existsSync(venv) ? venv : (windows ? 'python' : 'python3');
    const api = area === 'api';
    const env = { ...process.env };
    // Don't let Node treat the web suite as a recursive test-runner invocation.
    delete env.NODE_TEST_CONTEXT;
    if (api) Object.assign(env, { DJANGO_SETTINGS_MODULE: 'config.settings_test', PYTHONUTF8: '1' });
    const result = spawnSync(api ? python : process.execPath,
        api ? ['-m', 'pytest', '-q'] : ['--experimental-strip-types', '--test', 'tests/*.test.mjs'],
        {
            cwd, windowsHide: true, stdio: 'ignore', timeout: api ? 180000 : 45000,
            env,
        });
    return result.status === 0;
}

function handle(input, root, run = runTests) {
    const start = input.hook_event_name === 'UserPromptSubmit';
    const output = start ? { hookSpecificOutput: {
        hookEventName: 'UserPromptSubmit', additionalContext: reminder,
    } } : {};
    if (!start && input.hook_event_name !== 'Stop') return {};
    if (!input.session_id || !input.turn_id) return { ...output, systemMessage: 'TDD 훅에 세션 또는 턴 ID가 없습니다.' };

    // Store only digests. One file per session also bounds leftovers after interruptions.
    const dir = join(root, '.cache', 'codex-tdd');
    const id = createHash('sha256').update(input.session_id).digest('hex');
    const state = join(dir, id + '.json');
    if (start) {
        fs.mkdirSync(dir, { recursive: true });
        fs.writeFileSync(state, JSON.stringify({ turn: input.turn_id, before: snapshot(root) }));
        return output;
    }
    if (!fs.existsSync(state)) return { systemMessage: 'TDD 시작 기록이 없어 자동 검증을 건너뛰었습니다.' };
    const { turn, before } = JSON.parse(fs.readFileSync(state, 'utf8'));
    if (turn !== input.turn_id) return { systemMessage: '다른 턴의 TDD 기록으로는 자동 검증할 수 없습니다.' };
    const after = snapshot(root);
    const failed = Object.keys(after).filter(area => before[area] !== after[area] && !run(area, root));
    const waiting = input.last_assistant_message?.trimStart().startsWith('비즈니스 규칙 확인');
    const message = 'TDD 자동 검증 실패 또는 실행 불가: ' + failed.join(', ');
    if (failed.length && !input.stop_hook_active && !waiting) {
        return { decision: 'block', reason: message +
            '. 해당 테스트를 직접 실행해 원인을 확인하세요. 이번 변경의 문제만 수정하고, 기존 실패나 환경 문제는 보고하세요. 미확정 정책은 사용자에게 질문하세요.' };
    }
    fs.unlinkSync(state);
    return failed.length ? { systemMessage: message } : {};
}

function main() {
    try {
        const input = JSON.parse(fs.readFileSync(0, 'utf8').replace(/^\uFEFF/, ''));
        console.log(JSON.stringify(handle(input, resolve(__dirname, '../..'))));
    } catch (error) {
        console.log(JSON.stringify({ systemMessage: 'TDD 자동 검증을 실행하지 못했습니다. ' + error.message }));
    }
}

module.exports = { main, handle, runTests };
if (require.main === module) main();
