import { Resvg } from '@resvg/resvg-js';
import satori, { type Font } from 'satori';
import type { Sport } from '../types';
import type { racePreview } from './race-card';

type Art = Record<Sport | 'calendar', string>;
type PageCard = { headline: [string, string]; subtitle: string } & (
	| { scene: 'menu'; illustration: string }
	| { scene: Sport | 'home' }
);
type Card = PageCard | { scene: Sport; race: ReturnType<typeof racePreview> };

// Use the light-theme tokens from the app, independent of the crawler's color scheme.
function palette(css: string) {
	function token(name: string) {
		const value = css.match(new RegExp(`--${name}:\\s*(#[0-9a-f]{6})`, 'i'))?.[1];
		if (!value) throw new Error('Missing social card color: ' + name);
		return value;
	}
	return {
		ink: token('ink-900'), muted: token('ink-500'), paper: token('paper-0'), neutral: token('paper-100'),
		green: token('signal-600'), dark: token('signal-700'), slash: token('accent-indicator'),
		mint: token('signal-100'), hill: token('signal-200'),
		danger: token('danger'),
		caution: token('caution'),
		running: token('sport-run'), cycling: token('sport-ride'), swimming: token('sport-swim'),
		triathlon: token('sport-tri'), trail_running: token('sport-trail')
	};
}

type Palette = ReturnType<typeof palette>;

// Only packaged SVGs go through this path. Race data is always a Satori text node.
function figure(source: string, color: string, transform?: string) {
	const drawing = source.replace(/<svg[^>]*>|<\/svg>/g, '').replaceAll('currentColor', color);
	return transform ? `<g transform="${transform}">${drawing}</g>` : drawing;
}

function landscape(card: Card, c: Palette, art: Art) {
	const paper = `<rect width="1200" height="630" fill="${c.paper}"/>`;
	if (card.scene === 'menu') {
		return paper + figure(card.illustration, c.green, 'translate(644 56) scale(1.06)');
	}
	if ('race' in card && card.race.notice) {
		const { cancelled } = card.race;
		const calendar = art.calendar.replace('#dates', cancelled ? '#cancelled' : '#review');
		return paper + figure(calendar, cancelled ? c.danger : c.caution, 'translate(752 132) scale(.78)');
	}

	const hills = `
		<clipPath id="horizon"><circle cx="1000" cy="324" r="284"/></clipPath>
		<g clip-path="url(#horizon)">
		<circle cx="1000" cy="324" r="284" fill="${c.mint}"/>
		<path fill="${c.paper}" d="M740 181h168q-8-14-34-14c-15-40-69-36-80-4q-33-7-54 18M1064 118h159q-25-19-39-17c-13-22-50-33-75 2q-27-3-45 15"/>
		<path fill="${c.hill}" d="M646 431Q719 397 802 313L838 330 949 252 1006 294 1161 160 1210 207V562H646Z"/>
		<path fill="#91d7bb" d="M670 475L844 351 886 366 982 312 1023 327 1200 210V586H670Z"/>
		<path fill="#5ebc98" d="M698 490Q851 385 970 379C1073 375 1140 272 1200 272V570H698Z"/>
		</g>`;
	const water = `
		<path fill="#72cdd3" d="M592 524Q702 338 825 393T1013 386Q1098 336 1200 350V650H582Z"/>
		<path fill="${c.swimming}" d="M566 569Q732 385 872 426T1071 418Q1143 384 1200 399V650H560Z"/>
		<path fill="#0d718c" d="M582 585Q701 440 896 497T1200 477V650H582Z"/>
		<path fill="white" d="M545 581Q751 434 929 556 691 505 626 650H502ZM779 426Q879 476 1040 455 913 512 779 426M1027 536Q1136 494 1200 514Q1098 518 1027 536"/>`;
	const track = `
		<path fill="${c.green}" d="M494 636C715 330 1034 481 1200 306V642Z"/>
		<path fill="${c.dark}" d="M650 637C822 401 1095 512 1200 390V638Z"/>
		<g fill="none" stroke="#ffffff" stroke-width="5">
			<path d="M540 643C721 359 1049 481 1211 329"/>
			<path d="M642 646C822 390 1050 516 1211 373"/>
			<path d="M754 653C895 447 1089 534 1211 425"/>
			<path d="M888 646C998 526 1107 574 1211 492"/>
			<path d="M1070 651Q1100 619 1211 578"/>
		</g>`;

	// Both 88px wheels have a 15px stroke. Rotate the road and bike around
	// their common tangent instead of positioning the tires independently.
	const road = `
		<path fill="${c.green}" d="M-240 840Q-80 345 168 366L640 329V922H-240Z"/>
		<path fill="#304942" d="M-245 815Q-154 406 51 406H660V920H-245Z"/>
		<path fill="none" stroke="#fff" stroke-width="6" d="M-223 808Q-135 418 51 418H660"/>
		<path fill="none" stroke="#fff" stroke-width="12" stroke-dasharray="154 72" d="M-65 505H660"/>`;
	// The trail's upper edge runs through the front shoe and both pole tips.
	const mountain = `
		<path fill="${c.dark}" d="M560 606L732 427 797 452 904 358 1016 422 1200 254V635H544Z"/>
		<path fill="${c.green}" d="M506 635L632 504 704 528 913 418 954 433 1200 306V644Z"/>
		<path fill="#efcc8e" d="M468 638L660 542 1200 347.6V630Z"/>
		<path fill="#ce9b5d" d="M540 634L716 549 813 527 1028 436 1136 410 1200 374V636Z"/>
		<path fill="${c.dark}" d="M640 632L765 566 882 530 962 541 978 502 1200 416V635Z"/>
		<path fill="${c.green}" d="M852 638L1062 545 1102 546 1200 474V642Z"/>`;
	const transition = `
		<path fill="${c.green}" d="M490 636Q633 448 826 448H1200V642Z"/>
		<path fill="${c.dark}" d="M601 636Q698 542 813 528H1200V642Z"/>
		<path fill="none" stroke="#fff" stroke-width="6" d="M550 658Q666 497 839 497H1200M714 648Q791 568 904 568H1200"/>
		<path fill="white" d="M1057 464H1076L1010 630H983Z"/>`;

	if (card.scene === 'home') {
		// Three disciplines, read from the water down to the finish straight.
		return paper + hills
			+ figure(art.swimming, c.swimming, 'translate(762 -4) scale(.68)')
			+ `<g transform="translate(548 214) scale(.56) rotate(-8 250 438.5)">${road}${figure(art.cycling, c.cycling)}</g>
				<g transform="translate(0 96) scale(1 .90)">${track}</g>`
			+ figure(art.running, c.green, 'translate(794 232) scale(.77)');
	}
	let scene: string;
	switch (card.scene) {
		case 'swimming':
			scene = water + figure(art.swimming, c.swimming, 'translate(660 72)');
			break;
		case 'cycling':
			scene = `<g transform="translate(650 84) rotate(-12 250 438.5)">${road}${figure(art.cycling, c.cycling)}</g>`;
			break;
		case 'trail_running':
			scene = mountain + figure(art.trail_running, c.trail_running, 'translate(660 54)');
			break;
		case 'triathlon':
			scene = transition + figure(art.triathlon, c.triathlon, 'translate(662 72)');
			break;
		default:
			scene = track + figure(art.running, c.running, 'translate(659 54) scale(1.05)');
	}
	// Give long titles and venues extra space without scaling any typography.
	const transform = 'race' in card ? 'translate(192 101) scale(.84)' : 'translate(0 0)';
	return `${paper}<g transform="${transform}">${hills}${scene}</g>`;
}
// Plain element objects avoid interpreting titles containing angle brackets or ampersands.
type Style = Record<string, number | string>;
function box(style: Style, children: unknown) {
	return { type: 'div', props: { style: { display: 'flex', ...style }, children } };
}

function wordmark(c: Palette) {
	return box({ position: 'absolute', left: 72, top: 48, fontSize: 44, fontWeight: 700, letterSpacing: -2 }, [
		box({}, 'ENDURO'), box({ color: c.slash, marginLeft: 2, marginRight: 2 }, '/'), box({}, 'HUB')
	]);
}

function pageDetails(card: PageCard, c: Palette) {
	return box({ position: 'absolute', left: 68, top: 184, flexDirection: 'column' }, [
		...card.headline.map(text => box({
			fontSize: 92, lineHeight: 1.16, fontWeight: 700, letterSpacing: -1.6
		}, text)),
		box({ marginTop: 32, marginLeft: 4, fontSize: 42, color: c.muted }, card.subtitle)
	]);
}

// Satori's multi-line clamp can insert "undefined" after a wrapped Latin
// word. Compose bounded rows first and keep the full title in the meta tags.
function lengthEm(text: string) {
	// Approximate Pretendard Bold advances with a small safety margin.
	return Array.from(text).reduce((sum, ch) => sum + (
		ch === ' ' ? 0.24 : /[ilI.,]/.test(ch) ? 0.3 : /[MWmw]/.test(ch) ? 1 :
		/[a-z0-9]/.test(ch) ? 0.64 : /[A-Z]/.test(ch) ? 0.75 : 0.86
	), 0);
}

function wrap(words: string[], limit: number) {
	const lines: string[] = [];
	let line = '';
	for (const word of words) {
		const next = line ? line + ' ' + word : word;
		if (lengthEm(next) <= limit) {
			line = next;
			continue;
		}
		if (line) lines.push(line);
		line = '';
		// A name with no spaces may itself be wider than a whole row.
		for (const char of word) {
			if (lengthEm(line + char) > limit) {
				lines.push(line);
				line = '';
			}
			line += char;
		}
	}
	if (line) lines.push(line);
	return lines;
}

const titleWidth = 660;
const minTitleSize = 60;
export function titleLayout(title: string) {
	const words = (title.trim() || '대회').split(/\s+/);
	const longest = words.reduce((max, word) => Math.max(max, lengthEm(word)), 0);
	for (const size of [80, 72, 64, minTitleSize]) {
		const limit = titleWidth / size;
		if (size > minTitleSize && longest > limit) continue;
		const lines = wrap(words, limit);
		if (lines.length > (size > minTitleSize ? 2 : 3)) continue;
		// Shorten the longest row only if the line count stays the same.
		const balanced = wrap(words, Math.min(limit, Math.max(longest, lengthEm(title) / lines.length + 1)));
		return { size, lines: balanced.length === lines.length ? balanced : lines };
	}

	const lines = wrap(words, titleWidth / minTitleSize).slice(0, 3);
	const last = Array.from(lines[2]);
	if (lengthEm(lines[2] + '…') > titleWidth / minTitleSize && lines[2].includes(' ')) {
		last.splice(last.lastIndexOf(' '));
	}
	while (lengthEm(last.join('') + '…') > titleWidth / minTitleSize) last.pop();
	lines[2] = last.join('').replace(/\s+[&+|,/-]$/, '').trimEnd() + '…';
	return { size: minTitleSize, lines };
}

// Don't spend the only venue line on a province and district. Keep the
// untouched location in the metadata and retain an address if no venue follows.
export function venueLabel(place: string) {
	const limit = 556 / 44;
	const value = place.replace(/\s+/g, ' ').trim();
	if (lengthEm(value) <= limit) return value;
	const venue = value
		.replace(/^(?:[가-힣]+(?:특별자치도|특별시|광역시|특별자치시)|경기도|강원도|충청[남북]도|전라[남북]도|경상[남북]도|제주도)\s+/, '')
		.replace(/^(?:[가-힣]{2,}시\s+)?(?:[가-힣]+[구군]\s+)?/, '');
	if (!venue || /^[^ ]+(?:로|길)\s*\d/.test(venue)) return value;
	if (lengthEm(venue) <= limit) return venue;
	return venue.replace(/\s+(?:출발선|집결지|집합 장소)$/, '');
}

function dateRows(date: string) {
	if (!date) return [];
	const [start, end] = date.split('~');
	// Keep a weekend together. If the month or year changes, retain both
	// endpoints instead of cutting off the end date at the edge of the card.
	return end?.includes('월') ? [start + ' ~', end] : [date];
}

function eventDetails(race: ReturnType<typeof racePreview>, c: Palette) {
	const { title, sport, status, notice, date, place, cancelled, open } = race;
	const { size, lines } = titleLayout(title);
	const dates = dateRows(date);
	const detail = {
		whiteSpace: 'nowrap', textOverflow: 'ellipsis', overflow: 'hidden', lineHeight: 1.2,
		fontSize: 44, color: c.muted
	};
	const state = notice
		? box({ fontSize: 72, lineHeight: 1.15, fontWeight: 700, color: cancelled ? c.danger : c.caution }, status)
		: box({ alignItems: 'center', fontWeight: 700, height: 64 }, [
			...(status ? [box({
				color: open ? c.green : c.ink, background: open ? c.mint : c.neutral,
				borderRadius: 32, padding: '4px 20px', fontSize: 48, lineHeight: 1.15, marginRight: 20
			}, status)] : []),
			box({ fontSize: 42, color: c.muted }, sport)
		]);

	return box({
		position: 'absolute', left: 72, top: 108, width: titleWidth, height: 480,
		flexDirection: 'column', justifyContent: 'center'
	}, [
		state,
		...lines.map((line, index) => box({
			marginTop: index ? 0 : 16, fontSize: size, fontWeight: 700, lineHeight: 1.14,
			letterSpacing: -size * 0.016, whiteSpace: 'nowrap', width: '100%', overflow: 'hidden'
		}, line)),
		...(notice ? [box({ ...detail, width: titleWidth, marginTop: 28 }, notice)] : []),
		...dates.map((row, index) => box({
			...detail, width: titleWidth, marginTop: index ? 0 : 24, fontSize: row.includes('~') && dates.length === 1 ? 46 : 48,
			fontWeight: 700, color: c.green
		}, row)),
		...(place ? [box({ ...detail, marginTop: date ? 4 : 24, width: 556 }, venueLabel(place))] : [])
	]);
}

export function createRenderer(css: string, art: Art, regular: ArrayBuffer, bold: ArrayBuffer) {
	const c = palette(css);
	const fonts: Font[] = [
		{ name: 'Pretendard', data: regular, weight: 400, style: 'normal' },
		{ name: 'Pretendard', data: bold, weight: 700, style: 'normal' }
	];
	return async function render(card: Card) {
		const content = box({ width: 1200, height: 630, fontFamily: 'Pretendard', color: c.ink }, [
			wordmark(c), 'race' in card ? eventDetails(card.race, c) : pageDetails(card, c)
		]);
		const text = await satori(content as Parameters<typeof satori>[0], { width: 1200, height: 630, fonts });
		const svg = text.replace(/<svg[^>]*>/, root => root + landscape(card, c, art));
		return new Resvg(svg, { font: { loadSystemFonts: false } }).render().asPng();
	};
}
