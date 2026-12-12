import test from 'node:test';
import assert from 'node:assert/strict';
import { clientApiFetch } from '../src/lib/api.client.ts';

test('a failed comment or upload cannot be interpreted as success', async (t) => {
    const respond = (value, status) => t.mock.method(globalThis, 'fetch', async () => Response.json(value, { status }));
    respond({ detail: 'Not found.' }, 404);
    await assert.rejects(clientApiFetch('/posts/1/comments/'), /찾을 수 없습니다/);
    respond({ error: '이미지 크기는 최대 5MB까지 가능합니다.' }, 400);
    await assert.rejects(clientApiFetch('/posts/upload-image/'), /5MB/);
    const validation = { errors: { content: ['댓글 내용을 입력해 주세요.'] } };
    respond(validation, 422);
    assert.deepEqual(await clientApiFetch('/posts/1/comments/'), validation);
});
