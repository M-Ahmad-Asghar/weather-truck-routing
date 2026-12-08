export function formatMiles(mi: number): string {
  if (mi >= 100) return `${Math.round(mi).toLocaleString('en-US')} mi`
  if (mi >= 10) return `${Math.round(mi)} mi`
  return `${mi.toFixed(1).replace(/\.0$/, '')} mi`
}

export function formatLoad(lb: number): string {
  return `${Math.round(lb).toLocaleString('en-US')} lb`
}
