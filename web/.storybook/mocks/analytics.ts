/** Component previews never emit analytics or call the production API. */
export function track(_event: string, _properties: Record<string, unknown> = {}) {}

export function trackOutboundClick(_url: string, _label?: string) {}

export function recordBrowserVisit(_route: string | null) {}
