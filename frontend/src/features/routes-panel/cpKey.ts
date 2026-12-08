/** Identifies one checkpoint across routes: "<route id>:<checkpoint index>". */
export type CpKey = `${string}:${number}`
export const cpKey = (routeId: string, index: number): CpKey => `${routeId}:${index}`
