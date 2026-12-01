/** How far a row moved in the ranking since the last game day: a green arrow up, a red one down, nothing if it held its place. */
export default function RankMove({ change }) {
  if (!change) return <span className="rank-move" aria-hidden="true" />
  const up = change > 0
  const n = Math.abs(change)
  return (
    <span className={`rank-move ${up ? 'up' : 'down'}`} title={`${up ? 'Up' : 'Down'} ${n} ${n === 1 ? 'place' : 'places'} since the last game day`}>
      <i aria-hidden="true">{up ? '▲' : '▼'}</i>{n}
    </span>
  )
}
