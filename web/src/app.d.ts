/// <reference types="@sveltejs/kit" />

declare module '*.otf' {
	const url: string;
	export default url;
}

declare module '*.ttf' {
	const url: string;
	export default url;
}

declare global {
	function gtag(...args: unknown[]): void;
	interface Window {
		dataLayer: unknown[];
		gtag: (...args: unknown[]) => void;
	}

	namespace App {
		interface Error {
			message: string;
			code?: string;
			/** Client only. Keeps a successfully rendered schedule if hydration fails. */
			yearSchedule?: HTMLElement;
			homeSchedule?: HTMLElement;
			/** Only public race details may survive a failed first client render. */
			raceDetail?: [hero: HTMLElement, overview: HTMLElement];
		}
		interface Locals {
			clientIp: string;
			/** Written by our own proxies only, so it is safe for limits. Empty without a proxy. */
			proxyIp: string;
			authToken: string;
			sessionId: string;
			userAgent: string;
			/** Set in hooks from admin_token cookie vs ADMIN_SECRET (fresh every request; do not rely on cached parent() data for guards). */
			isAdmin: boolean;
		}
		interface PageData {
			appName: string;
			appUrl: string;
			currentYear: number;
			kakaoJsKey: string;
			naverMapClientId: string;
			googleAnalyticsId: string;
			feedbackFormUrl: string;
			isAdmin: boolean;
			user: import('$lib/types').AuthUser | null;
		}
		interface PageState {
			calendarReturn?: string;
			fromMonthList?: boolean;
			fromRecommendations?: boolean;
			recommendationsExpanded?: boolean;
			allRaceRegions?: boolean;
			raceRecommendationOrder?: string;
			raceListReturn?: string;
			raceTitle?: string;
			paceTarget?: import('$lib/tools').PaceTarget;
			planGoal?: import('$lib/tools/race-pace').PlanGoal;
		}
		// interface Platform {}
	}
}

export {};
