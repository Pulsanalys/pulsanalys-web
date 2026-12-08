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
