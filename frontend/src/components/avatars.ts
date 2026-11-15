// Avatar colours for the family circle and the family phones (initials on a soft gradient; no photos, no real people).
const PAIRS: [string, string][] = [
  ['#7c6cff', '#4b3fd6'],
  ['#14b8a6', '#0f766e'],
  ['#f472b6', '#be185d'],
  ['#f59e0b', '#b45309'],
  ['#38bdf8', '#1d4ed8'],
]

export function avatarGradient(index: number): string {
  const [a, b] = PAIRS[index % PAIRS.length]
  return `linear-gradient(145deg, ${a}, ${b})`
}

export function initialOf(name: string): string {
  return name.trim().charAt(0).toUpperCase() || '?'
}
