// === Pagination (Django/DRF style) ===

/** DRF PageNumberPagination 봉투: count/next/previous/results. */
export interface PaginatedResponse<T> {
	count: number;
	next: string | null;
	previous: string | null;
	results: T[];
}

// === Race ===

export type Sport = 'running' | 'swimming' | 'cycling' | 'triathlon' | 'trail_running';
export type RaceStatus = 'upcoming' | 'registration_open' | 'registration_closed' | 'finished' | 'cancelled';

export interface EntryFee {
	distance: string;
	fee: string;
}

export interface Distance {
	selectableDays?: string[];
	repeatEntryAllowed?: boolean;
	waves?: { name: string; time: string }[];
	feeOptions?: { name: string; price: number; general: boolean; giveaways?: string[] }[];
	name: string;
	// The API renders the `distances` JSON via CamelCaseJSONRenderer, so these
	// arrive camelCased (like every other field) — match that here.
	distanceMeter?: number | null;
	fee?: number | null;
	cutoff?: string | null;
	startTime?: string | null;
}

export interface RegistrationPhase {
	type: string;
	label: string;
	start: string | null;
	end: string | null;
}

export interface RaceGuide {
	checked: string;
	heading: string;
	summary: string;
	startTime?: string;
	cutoff?: string;
	untimed?: boolean;
	operator?: string;
	entries: { name: string; meters?: number; price: number; note?: string }[];
	notes: string[];
	sources: { label: string; url: string }[];
}

export interface PeriodRace {
	startDate: string;
	endDate: string;
	teamSize: number;
	finale: { day: string; time: string };
	rosterDeadline: string;
	verification: string;
	phases: { name: string; start: string; end: string; perPerson: number }[];
}

export interface Race {
	periodRace?: PeriodRace;
	organizerNotices?: string[] | null;
	gatheringTime?: string | null;
	registrationEndTime?: string | null;
	registrationReview?: boolean;
	startTimeReview?: boolean;
	gatheringTimeReview?: boolean;
	id: number;
	titleFromSlug?: boolean;
	scheduleUnderReview?: boolean;
	officialConfirmation?: {
		date: boolean;
		location: boolean;
		courses?: Distance[];
		corroboratingUrl?: string;
		registrationEnd?: string;
		registrationEndTime?: string;
		url: string;
	};
	slug: string;
	title: string;
	edition: string | null;
	sport: Sport;
	sportLabel: string;

	raceDate: string | null;
	raceEndDate: string | null;
	startTime: string | null;

	location: string | null;
	address: string | null;
	latitude: number | null;
	longitude: number | null;
	region: string | null;

	distances: Distance[] | null;
	/** Official public timetable when the stored record choices differ. */
	publishedCourses?: Distance[];
	distanceCategoryValues?: string[];

	registrationStart: string | null;
	registrationEnd: string | null;
	registrationPhases: RegistrationPhase[] | null;
	entryFee: EntryFee[] | null;
	entryGuide?: RaceGuide;
	minimumCondition?: string;

	officialUrl: string | null;
	source: string | null;
	sourceUrl: string | null;

	status: RaceStatus;
	statusLabel: string;

	description: string | null;
	organizer: string | null;
	organizerContact: string | null;
	organizerEmail: string | null;

	imageSrc: string | null;
	imageSrcThumb: string | null;
	giveaways: string[] | null;
	courseImageSrcs: string[];
	giveawayImageSrcs: string[];

	viewCount: number;
	daysUntilRace: number;
	daysUntilRegistrationEnd: number | null;
	isRegistrationOpen: boolean;

	recapUrl: string | null;
	aiSummary: string | null;
	url: string;

	isFavorited: boolean;

	weatherForecast: WeatherForecast | null;

	courseSurface: string | null;
	courseDifficulty: string | null;
	aidStations: string | null;
	timingMethod: string | null;
	parking: string | null;

	createdAt: string;
	updatedAt: string;
}

// All nested JSONField keys are recursively converted to camelCase by
// djangorestframework_camel_case on the server, so these interfaces use
// camelCase even though the Python source stores snake_case.
export interface WeatherHourSample {
	time: string | null;
	temperature: number | null;
	apparentTemperature: number | null;
	rainProb: number | null;
	wind: string | null;
	condition: string | null;
	conditionIcon: string | null;
	weatherCode: number | null;
}

export interface WeatherWindow {
	startTime: string | null;
	endTime: string | null;
	condition: string | null;
	conditionIcon: string | null;
	weatherCode: number | null;
	tempMin: number | null;
	tempMax: number | null;
	apparentTempMin: number | null;
	apparentTempMax: number | null;
	rainProbMax: number | null;
	wind: string | null;
}

export interface WeatherForecast {
	tempHigh: number | null;
	tempLow: number | null;
	rainProb: number | null;
	wind: string | null;
	condition: string | null;
	conditionIcon: string | null;
	weatherCode: number | null;
	raceWindow?: WeatherWindow | null;
	raceHours?: WeatherHourSample[] | null;
	fetchedAt: string;
}

export interface FavoriteToggleResponse {
	success: boolean;
	favorited: boolean;
}

// === Auth ===

export interface AuthUser {
	id: number;
	email: string;
	nickname: string;
	profileImage: string;
	emailVerified: boolean;
	emailUpdatesOptIn: boolean;
	emailRegistrationOpen: boolean;
	emailRegistrationClosing: boolean;
	emailRaceChanges: boolean;
	emailRaceEve: boolean;
	emailRecordReminder: boolean;
	emailSeasonRecap: boolean;
	preferredSports: string[] | null;
	preferredRegions: string[] | null;
	onboardingCompleted: boolean;
	needsNickname: boolean;
	needsEmailVerification: boolean;
	needsOnboarding: boolean;
}

export interface OAuthLoginResponse {
	authorizeUrl: string;
	state?: string;
}

export interface OAuthCallbackResponse {
	token: string;
	user: AuthUser;
}

export interface OAuthPendingResponse {
	pendingToken: string;
	/** Address the provider reported, offered as a prefill. Still needs verification. */
	email?: string;
}

export interface NicknameSetupResponse {
	success: boolean;
	user: AuthUser;
}

export interface EmailSendResponse {
	success: boolean;
	message: string;
}

export interface EmailVerifyResponse {
	success: boolean;
	message: string;
	user: AuthUser;
}

export interface PendingEmailVerifyResponse {
	token: string;
	user: AuthUser;
}

export interface MeResponse {
	user: AuthUser | null;
}

export interface ProfileUpdateResponse {
	success: boolean;
	message: string;
	user: AuthUser;
}

export interface OnboardingResponse {
	success: boolean;
	message: string;
	user: AuthUser;
}

export interface RaceRecord {
	id: number;
	isMergeHistory?: boolean;
	isLinked?: boolean;
	sport: string;
	sportLabel: string;
	distance: string;
	distanceMeter?: number | null;
	courseCode: string;
	name: string;
	recordDate: string;
	durationSeconds: number;
	time: string;
	isPersonalBest: boolean;
	isPublic: boolean;
	createdAt: string;
}

export interface RaceRecordListResponse {
	records: RaceRecord[];
}

// === Post ===

export interface TaggedRace {
	id: number;
	slug: string;
	title: string;
	sport: Sport;
	sportLabel: string;
}

export interface Post {
	id: number;
	nickname: string;
	title: string;
	content: string;
	contentText: string;
	category?: string | null;
	images: string[] | null;
	imageSrcs: string[];
	viewCount: number;
	commentCount: number;
	likeCount: number;
	createdAt: string;
	createdAtFormatted: string;
	updatedAt: string;
	taggedRaces?: TaggedRace[];
	comments?: PostComment[];
	isOwner?: boolean;
}

// === Comments ===

export interface CommentBase {
	id: number;
	parentId: number | null;
	nickname: string;
	content: string;
	isReply: boolean;
	createdAt: string;
	createdAtFormatted: string;
	replies?: CommentBase[];
	isOwner?: boolean;
}

export interface PostComment extends CommentBase {
	postId: number;
}

export interface NoticeComment extends CommentBase {
	noticeId: number;
}

// === Review ===

export interface Review {
	id: number;
	nickname: string;
	rating: number;
	comment: string;
	completionTime?: string | null;
	courseDifficulty?: string | null;
	operationSatisfaction?: number | null;
	recommendationTags?: string[] | null;
	createdAt: string;
	createdAtFormatted: string;
	likeCount: number;
	hasLiked: boolean;
}

export interface ReviewStats {
	count: number;
	average: number;
	averageOperationSatisfaction?: number;
	difficultyDistribution?: Record<string, number>;
}

export interface HomeActivityRace {
	id: number;
	slug: string;
	title: string;
	sport: Sport;
	sportLabel: string;
	raceDate: string | null;
}

export interface HomeReview extends Review {
	race: HomeActivityRace;
}

export interface HomeRaceRecord {
	id: number;
	nickname: string;
	sport: Sport;
	sportLabel: string;
	courseCode: string;
	courseLabel: string;
	time: string;
	metricLabel: string;
	metricValue: string;
	date: string | null;
	durationSeconds: number;
	me: boolean;
	createdAt: string;
	race: HomeActivityRace;
}

export interface HomeCommunityResponse {
	recentReviews: HomeReview[];
	recentRecords: HomeRaceRecord[];
}

/** Wire payload used when a review also creates the required linked race record. */
export interface ReviewRaceRecordPayload {
	course_code: string;
	hours: number;
	minutes: number;
	seconds: number;
	is_public: boolean;
}

// === API Response Types ===

export interface HomeResponse {
	closingSoon: Race[];
	upcomingRaces: Race[];
	recentlyAdded: Race[];
	recentPosts: Post[];
	sportCounts: Record<string, number>;
	totalUpcoming: number;
	recommendations?: RecommendationsResponse;
}

export interface RecommendationsResponse {
	type: 'personalized' | 'popular';
	races: Race[];
	reason: { topSports: string[]; topRegions: string[] } | null;
}

export interface RaceListResponse extends PaginatedResponse<Race> {
	filters: {
		regions: string[];
		sports: SportOption[];
		distanceCategories: Record<string, DistanceCategory[]>;
	};
	applied: {
		sport: string[];
		region: string[];
		status: string[];
		name: string | null;
		distanceCategory: string[];
		monthFrom: string | null;
		monthTo: string | null;
	};
}

/** 시즌 기록 — 대회에 연결된 공개 완주 기록 한 건. */
export interface SeasonRecord {
	id?: number;
	isMergeHistory?: boolean;
	nickname: string;
	courseCode: string;
	courseLabel: string;
	/** "1:24:37" 또는 "41:56" */
	time: string;
	/** "4'01\"" — 코스 거리를 알 수 없으면 빈 문자열 */
	pace: string;
    /** 기록 등록일의 ISO 날짜 문자열 */
    date: string | null;
	durationSeconds: number;
	/** 현재 로그인 사용자의 기록 여부 */
	me: boolean;
}

export interface TimelineEvent {
	kind: string;
	label: string;
	day: string;
	at: string | null;
	detail: string;
	source: string;
	general: boolean;
}

export interface RaceDetailResponse {
	timelineEvents?: TimelineEvent[];
	race: Race;
	canonicalSlug?: string;
	googleNoindex?: true;
	intro?: { text: string; sources: string[] };
	nextEdition?: Race | null;
	editionAlertSubscribed?: boolean;
	editionAlertAvailable?: boolean;
	nearbyRaces?: Race[];
	pastRaces?: { id: number; slug: string; title: string; raceDate: string }[];
	relatedRaces: { label: string; races: Race[] }[];
	relatedPosts: Post[];
	reviews: Review[];
	reviewStats: ReviewStats;
	hasReviewed: boolean;
	seasonRecords: SeasonRecord[];
}

export interface RaceYearlyResponse {
	publicMonths?: string[];
	races: Record<string, Race[]>;
	year: number;
	totalCount: number;
}

export interface CalendarResponse {
	filters?: RaceListResponse['filters'];
	publicMonths?: string[];
	year: number;
	month: number;
	startOfMonth: string;
	racesGrouped: Record<string, Race[]>;
	previousMonth: { year: number; month: number } | null;
	nextMonth: { year: number; month: number } | null;
	sport: string[];
	region: string[];
	sports: SportOption[];
	regions: string[];
}

export interface PostDetailResponse {
	post: Post;
	hasLiked: boolean;
	prevPost: { id: number; title: string } | null;
	nextPost: { id: number; title: string } | null;
	sidebar: {
		popularPosts: Post[];
		recentPosts: Post[];
		upcomingRaces: Array<{
			id: number;
			slug: string;
			title: string;
			sport: Sport;
			sportLabel: string;
			raceDate: string;
		}>;
		sameRacePosts: Post[];
	};
}

export interface PostListResponse extends PaginatedResponse<Post> {
	search: string | null;
	category: string | null;
	sort: string;
	sidebar: {
		popularPosts: Post[];
		upcomingRaces: Array<{
			id: number;
			slug: string;
			title: string;
			sport: Sport;
			sportLabel: string;
			raceDate: string;
		}>;
	};
}

export interface PostRacesResponse {
	races: Array<{
		id: number;
		title: string;
		sport: Sport;
		sportLabel: string;
		raceDate: string;
	}>;
}

export interface SitemapResponse {
	races: Array<{ slug: string; updatedAt: string; lastmod?: string }>;
	calendarLastmod?: Record<string, string>;
	posts: Array<{ id: number; updatedAt: string }>;
	notices: Array<{ id: number; slug: string | null; updatedAt: string }>;
	calendarMonths: Array<{ year: number; month: number }>;
}

// === Filter Types ===

export interface SportOption {
	value: Sport;
	label: string;
}

export interface DistanceCategory {
	value: string;
	label: string;
	type: 'range' | 'range_m' | 'keyword' | 'non_numeric';
	min?: number;
	max?: number;
	keyword?: string;
}

// === Action Response Types ===

export interface ApiErrors {
	errors: Record<string, string[]>;
}

export interface ReviewCreateResponse {
	success: boolean;
	message: string;
	review: Review;
	raceRecord?: RaceRecord;
}

export interface PostCreateResponse {
	success: boolean;
	message: string;
	post: Post;
	redirect: string;
}

export interface PostUpdateResponse {
	success: boolean;
	message: string;
	post: Post;
	redirect: string;
}

export interface PostDeleteResponse {
	success: boolean;
	message: string;
	redirect: string;
}

export interface VerifyPasswordResponse {
	success: boolean;
	post: Post;
	races: Array<{
		id: number;
		title: string;
		sport: Sport;
		sportLabel: string;
		raceDate: string;
	}>;
	editToken: string;
}

export interface CommentCreateResponse<TComment extends CommentBase = CommentBase> {
	success: boolean;
	message: string;
	comment: TComment;
}

export interface CommentUpdateResponse<TComment extends CommentBase = CommentBase> {
	success: boolean;
	message: string;
	comment: TComment;
}

export interface CommentDeleteResponse {
	success: boolean;
	message: string;
}

export interface LikeToggleResponse {
	success: boolean;
	liked: boolean;
	likeCount: number;
}
