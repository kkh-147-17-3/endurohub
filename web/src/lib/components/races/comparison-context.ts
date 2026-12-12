import { createContext } from 'svelte';
import type { ComparisonItem } from '$lib/race-compare';

// Owned by the layout, so selection survives SPA navigation without sharing data between SSR requests.
export const [getComparison, setComparison] = createContext<{ items: ComparisonItem[] }>();
