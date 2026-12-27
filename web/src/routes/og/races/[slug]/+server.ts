import { error } from '@sveltejs/kit';
import { read } from '$app/server';
import type { RequestHandler } from './$types';
import { apiFetch } from '$lib/api';
import type { RaceDetailResponse } from '$lib/types';
import { racePreview } from '$lib/og/race-card';
import { createRenderer } from '$lib/og/render';
import tokens from '$lib/styles/eh-tokens.css?raw';
import logo from '../../../../../static/brand/endurohub-logo-color.svg?raw';
import calendar from '$lib/og/art/calendar.svg?raw';
import trail_running from '$lib/og/art/trail.svg?raw';
import triathlon from '$lib/og/art/triathlon.svg?raw';
import running from '$lib/og/art/runner.svg?raw';
import cycling from '$lib/og/art/cycling.svg?raw';
import swimming from '$lib/og/art/swimming.svg?raw';
import regular from '$lib/og/fonts/Pretendard-Regular.otf';
import bold from '$lib/og/fonts/Pretendard-Bold.otf';

async function loadRenderer() {
	const fonts = await Promise.all([read(regular).arrayBuffer(), read(bold).arrayBuffer()]);
	return createRenderer(tokens, { logo, calendar, running, cycling, swimming, trail_running, triathlon }, ...fonts);
}

let renderer: ReturnType<typeof loadRenderer> | undefined;

export const GET: RequestHandler = async ({ params, locals }) => {
	const { race } = await apiFetch<RaceDetailResponse>(`/races/${encodeURIComponent(params.slug)}/`, {
		userAgent: locals.userAgent,
		clientIp: locals.clientIp
	});
	if (!race) error(404, '대회를 찾을 수 없습니다.');

	renderer ??= loadRenderer().catch((err) => {
		renderer = undefined;
		throw err;
	});
	const render = await renderer;
	const png = await render({ scene: race.sport, race: racePreview(race) });
	return new Response(new Uint8Array(png), {
		headers: {
			'Content-Type': 'image/png',
			'Cache-Control': 'public, max-age=300, s-maxage=300, must-revalidate'
		}
	});
};
