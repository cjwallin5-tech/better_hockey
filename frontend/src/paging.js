import { useMemo, useState } from 'react'
import { useUrlSync } from './urlState.js'

export const PAGE_SIZE = 50

/** Where a page sits in a list: the page is clamped into range, `offset` is the index of its first row. */
export function pageWindow(total, page, size = PAGE_SIZE) {
  const lastPage = Math.max(0, Math.ceil(total / size) - 1)
  const shown = Math.min(Math.max(0, page), lastPage)
  return { page: shown, lastPage, offset: shown * size }
}

/**
 * Client-side paging for a list that is already sorted and filtered. `resetKey` is anything that should send the
 * list back to page 1 when it changes (a filter, a sort, a tab). `param` is the URL key that keeps the page in the
 * link (a page with two lists gives each its own); null keeps it out of the URL.
 */
export function usePaging(items, { resetKey = '', param = 'page', size = PAGE_SIZE } = {}) {
  const [page, setPage] = useState(() => {
    const n = param ? Number(new URLSearchParams(window.location.search).get(param)) : 0
    return Number.isFinite(n) && n > 1 ? n - 1 : 0
  })
  // A change to the list's own filters returns to page 1 (a page in the link survives the first load).
  const key = JSON.stringify(resetKey)
  const [seenKey, setSeenKey] = useState(key)
  if (seenKey !== key) { setSeenKey(key); setPage(0) }
  const w = pageWindow(items.length, page, size)
  // While the list is still empty (loading) keep the requested page in the link rather than clamping it away.
  useUrlSync(param ? [[param, (items.length ? w.page : page) + 1, 1]] : [])
  const rows = useMemo(() => items.slice(w.offset, w.offset + size), [items, w.offset, size])
  return { rows, offset: w.offset, page: w.page, lastPage: w.lastPage, setPage, total: items.length }
}
