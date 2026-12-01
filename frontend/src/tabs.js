/**
 * The tab to show for a requested id: the tab itself, or the one an old id has been folded into (`aliases` maps old id -> current id, so a
 * link to a tab that was merged still lands where its content now lives), or the first tab.
 */
export function resolveTab(tabs, requested, aliases = {}) {
  const id = aliases[requested] ?? requested
  return tabs.find((t) => t.id === id) ?? tabs[0]
}
