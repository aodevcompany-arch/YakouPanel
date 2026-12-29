import { describe, it, expect } from "vitest";
import { estimateCPU } from "./yakouCPU";
describe("yakouCPU samples", () => {
  it("estimates one core and allows multicore use", () => {
    expect(estimateCPU({time: 0, usage: 0}, {time: 65000, usage: 65e9})).toBe(100);
    expect(estimateCPU({time: 0, usage: 0}, {time: 65000, usage: 130e9})).toBe(200);
  });
  it("does not invent data for first sample, reset, invalid time or nonfinite values", () => {
    expect(estimateCPU(undefined, {time: 0, usage: 0})).toBeUndefined();
    expect(estimateCPU({time: 0, usage: 1}, {time: 1000, usage: 0})).toBeUndefined();
    expect(estimateCPU({time: 1, usage: 0}, {time: 1, usage: 5})).toBeUndefined();
    expect(estimateCPU({time: 0, usage: 0}, {time: 1, usage: Infinity})).toBeUndefined();
    expect(estimateCPU({time: 0, usage: 0}, {time: 1000, usage: 0})).toBe(0);
  });
});
