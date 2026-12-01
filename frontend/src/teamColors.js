// Each team's main color, lightened where the real one is too dark to read on the dark theme. Used for card accents only.
const COLORS = {
  ANA: '#F47A38', BOS: '#FFB81C', BUF: '#3A6FD8', CGY: '#D2001C', CAR: '#CC0000', CHI: '#CF0A2C',
  COL: '#A5314F', CBJ: '#2A6BC4', DAL: '#00A870', DET: '#CE1126', EDM: '#FF6A13', FLA: '#C8102E',
  LAK: '#A2AAAD', MIN: '#2E7D5B', MTL: '#AF1E2D', NSH: '#FFB81C', NJD: '#CE1126', NYI: '#3E7BD6',
  NYR: '#2D6FD6', OTT: '#D2232A', PHI: '#F74902', PIT: '#FFB81C', SJS: '#2B8FA0', SEA: '#68A2B9',
  STL: '#3A6FD8', TBL: '#3A6FD8', TOR: '#3A6FD8', UTA: '#6CACE4', VAN: '#3E8FD0', VGK: '#B4975A',
  WSH: '#D8212F', WPG: '#4A78C2',
}

export const teamColor = (abbrev) => COLORS[abbrev] ?? '#8a93a0'

// When two teams in a game have colors too close to tell apart (two reds, two blues, two golds: about one pairing in six), the home side
// switches to a neutral, so the split bars and the win-chance bar still show which side is which.
// Mid-tones, so they show on the dark theme and on the light one (a near-white would vanish on a white card).
const NEUTRALS = ['#8A93A0', '#5A6472']
export const CLASH_DISTANCE = 50

const rgb = (hex) => [1, 3, 5].map((i) => parseInt(hex.slice(i, i + 2), 16))
/** How far apart two #rrggbb colors are, as straight-line distance in RGB (0 to about 441). */
export const colorDistance = (a, b) => Math.hypot(...rgb(a).map((v, i) => v - rgb(b)[i]))

/** [away color, home color] for a game. The away color is always the team's own; the home color is too unless they clash. */
export function matchupColors(away, home) {
  const a = teamColor(away)
  const h = teamColor(home)
  if (colorDistance(a, h) >= CLASH_DISTANCE) return [a, h]
  return [a, NEUTRALS.reduce((best, n) => (colorDistance(a, n) > colorDistance(a, best) ? n : best))]
}

/** The --away and --home style variables the game cards and banners read. */
export function matchupVars(away, home) {
  const [a, h] = matchupColors(away, home)
  return { '--away': a, '--home': h }
}

/** Every team abbreviation that has a color. */
export const TEAMS = Object.keys(COLORS)

const luminance = (hex) => {
  const [r, g, b] = [1, 3, 5].map((i) => parseInt(hex.slice(i, i + 2), 16) / 255).map((c) => (c <= 0.03928 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4))
  return 0.2126 * r + 0.7152 * g + 0.0722 * b
}
const contrast = (a, b) => (Math.max(luminance(a), luminance(b)) + 0.05) / (Math.min(luminance(a), luminance(b)) + 0.05)
const INK = '#10141a'

/** White or near-black, whichever reads better on a background of this #rrggbb color (a number on a gold badge needs dark text). */
export const readableOn = (hex) => (contrast('#ffffff', hex) >= contrast(INK, hex) ? '#ffffff' : INK)
