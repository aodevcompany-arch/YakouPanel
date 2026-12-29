export type CPUSample = { time: number; usage: number };
/** Approximate average core use: 100% = one core. No sample, invalid interval,
 * counter reset or non-finite data means unavailable, not zero. */
export function estimateCPU(previous: CPUSample | undefined, current: CPUSample): number | undefined {
  if (!previous || ![previous.time, previous.usage, current.time, current.usage].every(Number.isFinite) || current.time <= previous.time || previous.usage < 0 || current.usage < previous.usage) return undefined;
  const result = (current.usage - previous.usage) / ((current.time - previous.time) * 1e6) * 100;
  return Number.isFinite(result) ? result : undefined;
}
