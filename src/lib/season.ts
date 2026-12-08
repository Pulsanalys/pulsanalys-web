/**
 * The winter season: Christmas and New Year decorations.
 * Dates are Stockholm days, both inclusive. Change them here for next year.
 * The markup is only built while the season has not ended, and a small script
 * switches it on in the browser only between the start and end dates, so it
 * disappears on its own the day after `end` even without a new build.
 */
export const SEASON = {
  start: "2026-12-08",
  newYear: "2026-12-27", // greeting switches from Christmas to New Year
  end: "2027-01-10", // last day of the first week of January
};

const stockholm = (day: string, endOfDay = false) => Date.parse(`${day}T${endOfDay ? "23:59:59" : "00:00:00"}+01:00`);

export const seasonWindow = {
  start: stockholm(SEASON.start),
  newYear: stockholm(SEASON.newYear),
  end: stockholm(SEASON.end, true),
};

/** True while the build happens before the season is over. */
export const seasonBuild = Date.now() <= seasonWindow.end;

/** The year the New Year greeting wishes for. */
export const newYear = new Date(seasonWindow.end).getUTCFullYear();

/** Small deterministic random numbers, so every build draws the same picture. */
export function seeded(seed: number) {
  let s = seed >>> 0;
  return () => {
    s = (s + 0x6d2b79f5) >>> 0;
    let t = s;
    t = Math.imul(t ^ (t >>> 15), t | 1);
    t ^= t + Math.imul(t ^ (t >>> 7), t | 61);
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}

/** First to fourth Sunday of Advent for the Christmas in `year` (Stockholm dates as YYYY-MM-DD). */
export function adventSundays(year: number): string[] {
  const christmas = new Date(Date.UTC(year, 11, 25));
  const fourth = new Date(christmas);
  fourth.setUTCDate(25 - (christmas.getUTCDay() || 7)); // the Sunday before Christmas Day
  return [3, 2, 1, 0].map((w) => {
    const d = new Date(fourth);
    d.setUTCDate(fourth.getUTCDate() - 7 * w);
    return d.toISOString().slice(0, 10);
  });
}

/** A hand-drawn outline: each straight edge of a polygon becomes a slightly bent curve. */
export function sketch(points: [number, number][], rnd: () => number, amp = 1.4, closed = true): string {
  const f = (n: number) => n.toFixed(1);
  let d = `M${f(points[0][0])} ${f(points[0][1])}`;
  const n = closed ? points.length : points.length - 1;
  for (let i = 0; i < n; i++) {
    const [x1, y1] = points[i];
    const [x2, y2] = points[(i + 1) % points.length];
    const mx = (x1 + x2) / 2 + (rnd() - 0.5) * amp * 2;
    const my = (y1 + y2) / 2 + (rnd() - 0.5) * amp * 2;
    d += ` Q${f(mx)} ${f(my)} ${f(x2)} ${f(y2)}`;
  }
  return closed ? d + " Z" : d;
}

/** A filled pine: stacked, slightly drooping tiers. */
export function pine(x: number, base: number, h: number, rnd: () => number, tiers = 4): string {
  const f = (n: number) => n.toFixed(1);
  const top = base - h;
  let d = "";
  for (let k = 0; k < tiers; k++) {
    const t0 = top + (k * h) / (tiers + 0.6);
    const t1 = top + ((k + 1.6) * h) / (tiers + 0.6);
    const w = (h * 0.2 + (k + 1) * h * 0.075) * (0.92 + rnd() * 0.16);
    const sag = 2 + rnd() * 3;
    d += `M${f(x)} ${f(t0)} Q${f(x - w * 0.4)} ${f(t1 - (t1 - t0) * 0.45)} ${f(x - w)} ${f(t1)} Q${f(x)} ${f(t1 - sag)} ${f(x + w)} ${f(t1 + (rnd() - 0.5) * 2)} Q${f(x + w * 0.4)} ${f(t1 - (t1 - t0) * 0.45)} ${f(x)} ${f(t0)} Z `;
  }
  return d;
}
