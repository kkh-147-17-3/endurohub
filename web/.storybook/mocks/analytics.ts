/** Component previews never emit analytics or call the production API. */
export function track(_event: string, _properties: Record<string, unknown> = {}) {}

export function trackOutboundClick(_url: string, _label?: string) {}

export function trackRecommendation(_kind: string, _id: number, _position: number, _strategy: string) {}
export function recordBrowserVisit(_route: string | null) {}
/** Previews do not send race analytics. */
export function trackRaceAction(_action: string) {}
