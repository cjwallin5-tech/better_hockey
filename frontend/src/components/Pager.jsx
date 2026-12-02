/** First / Prev / Next / Last buttons for a list paged by usePaging; renders nothing when everything fits on one page. */
export default function Pager({ page, lastPage, setPage, busy = false }) {
  if (lastPage <= 0) return null
  return (
    <div className="pager">
      <button disabled={page === 0 || busy} onClick={() => setPage(0)}>« First</button>
      <button disabled={page === 0 || busy} onClick={() => setPage(page - 1)}>‹ Prev</button>
      <span>Page {(page + 1).toLocaleString()} of {(lastPage + 1).toLocaleString()}</span>
      <button disabled={page >= lastPage || busy} onClick={() => setPage(page + 1)}>Next ›</button>
      <button disabled={page >= lastPage || busy} onClick={() => setPage(lastPage)}>Last »</button>
    </div>
  )
}
