import { authReturnPath, loginHref } from './auth-return';
import { readCalendarReturn } from './calendar-filters';

type Action = { label: string; href: string };
type ErrorScreen = {
	title: string;
	description: string;
	primary: Action;
	secondary: Action;
};

const home = { label: '홈으로 가기', href: '/' };
const search = { label: '대회 검색', href: '/races' };
const notices = { label: '공지사항 보기', href: '/notice' };
// An empty link requests the current document again as a GET, including its query.
const retry = { label: '다시 시도', href: '' };

export function errorScreen(status: number, url: URL, routeId: string | null, signedIn: boolean): ErrorScreen {
	if (status === 404) {
		if (routeId === '/races/[slug]') {
			const calendar = readCalendarReturn(url.searchParams.get('calendar'));
			return {
				title: '대회를 찾을 수 없습니다',
				description: '대회 검색에서 이름이나 지역으로 다른 대회를 찾아보세요.',
				primary: search,
				secondary: calendar ? { label: '보던 일정으로', href: calendar } : home
			};
		}
		if (routeId === '/races/year/[year]') {
			return {
				title: '연간 일정을 찾을 수 없습니다',
				description: '월간 캘린더에서 날짜별 대회를 확인해 보세요.',
				primary: { label: '월간 캘린더 보기', href: '/calendar' }, secondary: search
			};
		}
		if (routeId === '/posts/[id]' || routeId === '/posts/[id]/edit') {
			return {
				title: '게시글을 찾을 수 없습니다',
				description: '커뮤니티에서 다른 참가자의 글을 확인해 보세요.',
				primary: { label: '커뮤니티로 가기', href: '/community' }, secondary: home
			};
		}
		if (routeId === '/notice/[id]') {
			return {
				title: '공지사항을 찾을 수 없습니다',
				description: '공지사항 목록에서 최신 안내를 확인해 보세요.',
				primary: notices, secondary: home
			};
		}
		return {
			title: '페이지를 찾을 수 없습니다',
			description: '주소를 다시 확인하거나 대회 검색에서 원하는 일정을 찾아보세요.',
			primary: search, secondary: home
		};
	}

	const login = { label: '로그인하기', href: loginHref(authReturnPath(url.pathname + url.search + url.hash)) };
	if (status === 401) {
		return {
			title: '로그인이 필요합니다',
			description: '로그인한 뒤 보던 페이지로 돌아갈 수 있습니다.',
			primary: login, secondary: home
		};
	}
	if (status === 403) {
		return {
			title: '접근 권한이 필요합니다',
			description: signedIn ? '현재 계정에는 이 페이지를 볼 권한이 없습니다.' : '이 페이지는 권한이 있는 계정으로만 볼 수 있습니다.',
			primary: signedIn ? home : login, secondary: signedIn ? search : home
		};
	}
	if (status === 429) {
		return {
			title: '요청이 너무 많습니다',
			description: '짧은 시간에 여러 요청이 들어왔습니다. 잠시 기다린 뒤 다시 시도해 주세요.',
			primary: retry, secondary: home
		};
	}
	const elsewhere = url.pathname.replace(/\/$/, '') === '/notice' ? home : notices;
	if (status === 503) {
		return {
			title: '지금은 서비스를 이용할 수 없습니다',
			description: '잠시 후 다시 시도해 주세요. 서비스 안내는 공지사항에서 확인할 수 있습니다.',
			primary: retry, secondary: elsewhere
		};
	}
	if (status >= 500) {
		return {
			title: '페이지를 불러오지 못했습니다',
			description: '일시적인 오류가 발생했습니다. 잠시 후 이 페이지를 다시 열어 주세요.',
			primary: retry, secondary: elsewhere
		};
	}
	return {
		title: '요청을 처리할 수 없습니다',
		description: '입력한 주소를 확인하거나 홈에서 다시 시작해 주세요.',
		primary: home, secondary: search
	};
}
