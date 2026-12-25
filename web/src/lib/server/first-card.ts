import { createHash } from 'node:crypto';

export function firstCardVariant(sessionId: string, mode: string | undefined): 'A' | 'B' | null {
	if (mode !== undefined && mode !== 'ab') return null;
	const bucket = createHash('sha256').update('detail_first_v1:' + sessionId).digest()[0];
	return bucket < 128 ? 'A' : 'B';
}
