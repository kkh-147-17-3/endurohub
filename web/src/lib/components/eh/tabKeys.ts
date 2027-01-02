export function nextEnabledTab(items: readonly { disabled?: boolean }[], index: number, key: string): number | null {
  if (!items.length || !['ArrowRight', 'ArrowLeft', 'Home', 'End'].includes(key)) return null;
  const direction = key === 'ArrowLeft' || key === 'End' ? -1 : 1;
  let next = key === 'Home' ? 0 : key === 'End' ? items.length - 1 : (index + direction + items.length) % items.length;
  for (let checked = 0; checked < items.length; checked++) {
    if (!items[next].disabled) return next;
    next = (next + direction + items.length) % items.length;
  }
  return null;
}
