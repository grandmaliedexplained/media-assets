const FULL = { maxWidth: "infinity", maxHeight: "infinity" }, LEFT = { maxWidth: "infinity", frameAlign: "leading" };
const DAY = 86400000, START = "2026-06-16";
const settingsOf = ctx => ctx.settings ?? Object.fromEntries(Object.entries(widget.settings).map(([key, s]) => [key, s.default]));

// Dates, from parts.js
const dayAt = (year, month, day) => Date.UTC(year, month - 1, day) / DAY;
const FORMATS = new Map(), formatOf = (locale, options) => { const key = locale + JSON.stringify(options); if (!FORMATS.has(key)) FORMATS.set(key, new Intl.DateTimeFormat(locale, options)); return FORMATS.get(key); };
const dayOf = (when, zone) => {
  if (typeof when === "string" && /^\d{4}-\d{2}-\d{2}([T ][\d:.]+)?$/.test(when)) return dayAt(+when.slice(0, 4), +when.slice(5, 7), +when.slice(8, 10));
  if (typeof when === "number" && Math.abs(when) < 1e7) return when;
  const date = new Date(typeof when === "number" && when >= 1e9 && when < 4e9 ? when * 1000 : when ?? NaN), p = {};
  if (isNaN(date)) return NaN;
  for (const { type, value } of formatOf("en-US", { timeZone: zone, year: "numeric", month: "numeric", day: "numeric" }).formatToParts(date)) p[type] = +value;
  return dayAt(p.year, p.month, p.day);
};
const partsOf = day => { const d = new Date(day * DAY); return { year: d.getUTCFullYear(), month: d.getUTCMonth() + 1, n: d.getUTCDate(), weekday: d.getUTCDay() }; };
const sayDay = (day, locale, options = { weekday: "short", month: "short", day: "numeric" }) => formatOf(locale, { ...options, timeZone: "UTC" }).format(new Date(day * DAY));
const daysInMonth = (year, month) => partsOf(dayAt(year, month + 1, 0)).n;

// The same day n months later. The 31st becomes the last day of a shorter month.
const addMonths = (day, n) => { const p = partsOf(day), k = p.month - 1 + n, y = p.year + Math.floor(k / 12), m = ((k % 12) + 12) % 12 + 1; return dayAt(y, m, Math.min(p.n, daysInMonth(y, m))); };
// "7", "19:30" and "7:30 pm" as minutes after midnight. Anything else is midnight.
const minutesOf = text => {
  const m = /^\s*(\d{1,2})(?:[:.](\d{2}))?\s*([ap])?\.?m?\.?\s*$/i.exec(text ?? "");
  if (!m) return 0;
  const h = m[3] ? +m[1] % 12 + (m[3].toLowerCase() === "p" ? 12 : 0) : +m[1];
  return h < 24 && +(m[2] ?? 0) < 60 ? h * 60 + +(m[2] ?? 0) : 0;
};
const momentOf = (day, minutes) => { const p = partsOf(day); return new Date(p.year, p.month - 1, p.n, 0, minutes).getTime(); };

// Everything that has passed. `turn` is the last moment at which a whole day was complete.
const passed = ctx => {
  const s = settingsOf(ctx), first = dayOf(s.date, ctx.timeZone), start = Number.isFinite(first) ? first : dayOf(START), minutes = minutesOf(s.time);
  const title = (s.title ?? "").trim() || "Amoremio", from = momentOf(start, minutes), begun = ctx.now >= from;
  let today = dayOf(ctx.now, ctx.timeZone);
  if (momentOf(today, minutes) > ctx.now) today--;
  if (!begun) today = start;
  const a = partsOf(start), b = partsOf(today);
  let months = (b.year - a.year) * 12 + b.month - a.month;
  if (addMonths(start, months) > today) months--;
  const year = Math.floor(months / 12), y0 = addMonths(start, year * 12), y1 = addMonths(start, year * 12 + 12);
  const total = today - start, days = today - addMonths(start, months), turn = momentOf(today, minutes);
  return { title, start, from, begun, today, months, days, total, turn, hours: ctx.now - turn >= 3600000, level: total > 0 && today === y0 ? 1 : (today - y0) / (y1 - y0) };
};
const nextDates = (p, n) => {
  const list = [1, 2, 3, 4].map(i => p.months + i).map(m => [addMonths(p.start, m), m % 12 ? m + " months" : m === 12 ? "1 year" : m / 12 + " years"]);
  if (p.months === 0) list[0][1] = "1 month";
  const hundred = (Math.floor(p.total / 100) + 1) * 100;
  for (const d of [hundred, hundred + 100]) if (!list.some(i => i[0] === p.start + d)) list.push([p.start + d, d + " days"]);
  return list.sort((x, y) => x[0] - y[0]).slice(0, n);
};

// The heart: its outline as points, cut off level at the share that is full
const OUTLINE = Array.from({ length: 72 }, (_, i) => { const t = i / 72 * 2 * Math.PI; return [0.5 + Math.sin(t) ** 3 / 2, (11.97 - (13 * Math.cos(t) - 5 * Math.cos(2 * t) - 2 * Math.cos(3 * t) - Math.cos(4 * t))) / 28.97]; });
const below = top => OUTLINE.flatMap((p, i) => {
  const q = OUTLINE[(i + 1) % OUTLINE.length], cut = [p[0] + (q[0] - p[0]) * (top - p[1]) / (q[1] - p[1]), top];
  return p[1] >= top ? (q[1] >= top ? [p] : [p, cut]) : q[1] >= top ? [cut] : [];
});
const shape = points => [...points.map(([x, y], i) => [i ? "L" : "M", x, y]), ["Z"]];
const P = (light, dark) => ({ light, dark });
const GROUND = P("#C2174A", "#6E0F2C"), INK = "#FFFFFF", SOFT = P("#FFFFFFD9", "#FFFFFFB3"), PINK = P("#FFC9D6", "#FF9DB5");
const heart = (p, width) => {
  const height = Math.round(width * 0.905), size = { width, height };
  return ZStack({ ...size, label: Math.round(p.level * 100) + "% of the year together" },
    Path({ d: shape(OUTLINE), ...size, fill: { color: PINK, opacity: 0.28 } }),
    p.level > 0 ? Path({ d: shape(below(1 - p.level)), ...size, fill: PINK }) : null);
};

const t = (s, font, weight = "regular", o = {}) => Text(String(s), { font, weight, color: INK, lineLimit: 1, ...o });
const soft = (s, font = 13, o = {}) => t(s, font, "regular", { color: SOFT, ...o });
const live = (p, at, font, o = {}) => p.begun ? Text({ date: at, style: "timer", font, weight: "bold", color: INK, monospacedDigit: true, lineLimit: 1, height: Math.ceil(font * 1.2), textAlign: "leading", ...LEFT, ...o }) : t("0:00:00", font, "bold", { ...LEFT, ...o });
const column = (value, unit, font, o = {}) => VStack({ align: "leading", spacing: 0, ...o }, t(value, font, "bold", { height: Math.ceil(font * 1.2), minScale: 0.6, contentTransition: "numericText", accentable: true }), soft(unit, font === 28 && o.width === 50 ? 13 : 15, { height: 18 }));
const months = (p, font, o) => column(p.months, p.months === 1 ? "month" : "months", font, o);
const days = (p, font, o) => column(p.days, p.days === 1 ? "day" : "days", font, o);
const clock = (p, font, o = {}) => VStack({ align: "leading", spacing: 0, ...LEFT, ...o }, live(p, p.turn, font), soft((p.hours || !p.begun ? "hours, " : "") + (font === 28 ? "min, sec" : "minutes, seconds"), 15, { height: 18 }));
const heading = (p, ctx, big, small) => VStack({ align: "leading", spacing: big > 15 ? 6 : 4, ...LEFT }, t(p.title, big, "semibold", { height: Math.ceil(big * 1.2), minScale: 0.65 }),
  soft((ctx.family === "small" ? "" : p.begun ? "Since " : "Starts ") + sayDay(p.start, ctx.locale, { year: "numeric", month: "short", day: "numeric" }), small, { height: Math.ceil(small * 1.2), minScale: 0.87 }));
const row = (name, value, height) => HStack({ spacing: 12, height, maxWidth: "infinity" }, t(name, 15, "semibold", LEFT), value);
const totals = (p, height) => [
  row("Days in total", t(p.total, 15, "semibold", { monospacedDigit: true }), height),
  row("Hours in total", live(p, p.from, 15, { weight: "semibold", width: 110, maxWidth: undefined, frameAlign: "trailing", textAlign: "trailing" }), height)];
const dates = (p, ctx, n, height) => List({ id: "next", spacing: 0 }, Header({ height: 32 }, soft("Coming up", 15, LEFT)),
  nextDates(p, n).map(([day, name]) => row(name, soft(sayDay(day, ctx.locale), 15), height)));

widget = {
  layout: 2,
  settings: {
    title: { title: "Title", type: "text", default: "Amoremio" },
    date: { title: "Date", type: "date", default: START },
    time: { title: "Time", type: "text", default: "00:00" },
  },
  initialState: {},
  refreshMinutes: 720,
  // One picture when each day is complete, and one an hour later, when the live clock gets its hours
  timeline(ctx) {
    const p = passed(ctx), minutes = minutesOf(settingsOf(ctx).time);
    return [0, 1, 2, 3].flatMap(i => { const at = momentOf(p.today + i, minutes); return [at + 1000, at + 3601000]; }).filter(at => at > ctx.now).map(at => ({ at, state: {} }));
  },
  render(ctx) {
    const p = passed(ctx), f = ctx.family, gap = min => Spacer({ minLength: min });
    const root = { align: "leading", spacing: 0, containerBackground: { linear: [GROUND, GROUND] }, tint: PINK, color: INK, design: "rounded", padding: 4, ...FULL };
    if (f === "small") return VStack(root,
      HStack({ align: "top", spacing: 4 }, heading(p, ctx, 15, 13), heart(p, 30)), gap(4),
      HStack({ spacing: 12 }, months(p, 28, { width: 50 }), days(p, 28, { width: 50 })), gap(4),
      live(p, p.turn, 20));
    if (f === "medium") return VStack(root,
      HStack({ align: "top", spacing: 12 }, heading(p, ctx, 20, 15), heart(p, 68)), gap(4),
      HStack({ align: "bottom", spacing: 12 }, months(p, 28, { width: 56 }), days(p, 28, { width: 48 }), clock(p, 28)));
    const hero = (w, big, mid, tall) => [
      HStack({ align: tall ? "center" : "top", spacing: 12 }, VStack({ align: "leading", spacing: tall ? 0 : 12, height: tall, ...LEFT }, heading(p, ctx, 20, 15), tall ? gap(12) : null,
        HStack({ spacing: 12 }, months(p, big, { width: 72 }), days(p, big, { width: 72 }))), heart(p, w)),
      gap(8), clock(p, mid)];
    if (f === "extraWide") return HStack({ ...root, spacing: 32 },
      VStack({ align: "leading", spacing: 0, ...FULL }, hero(160, 48, 48, 212)),
      VStack({ align: "leading", spacing: 0, ...FULL }, totals(p, 36), gap(8), dates(p, ctx, 5, 40)));
    if (f === "extraLarge") return VStack(root, hero(124, 48, 34), gap(12), totals(p, 36), gap(8), dates(p, ctx, 5, 36));
    const [day, name] = nextDates(p, 1)[0];
    return VStack(root, hero(124, 48, 34), gap(12), totals(p, 34), row("Next: " + name, soft(sayDay(day, ctx.locale), 15), 34));
  },
  extraWide: ctx => widget.render(ctx),
  lockScreen: {
    circular: ctx => { const p = passed(ctx); return VStack({ spacing: 0 }, Icon("heart", { font: 17, style: "fill", label: "Together" }), Text(String(p.total), { font: 17, weight: "bold", lineLimit: 1, minScale: 0.6 }), Text(p.total === 1 ? "day" : "days", { font: 11, lineLimit: 1 })); },
    rectangular: ctx => { const p = passed(ctx); return VStack({ align: "leading", spacing: 0, ...LEFT },
      HStack({ spacing: 4 }, Icon("heart", { font: 14, style: "fill" }), Text(p.title, { font: 15, weight: "semibold", lineLimit: 1, minScale: 0.6 })),
      Text(p.months + (p.months === 1 ? " month, " : " months, ") + p.days + (p.days === 1 ? " day" : " days"), { font: 15, lineLimit: 1, minScale: 0.6 }),
      p.begun ? Text({ date: p.turn, style: "timer", font: 15, monospacedDigit: true, lineLimit: 1, textAlign: "leading", ...LEFT }) : Text("0:00:00", { font: 15, lineLimit: 1 })); },
    inline: ctx => { const p = passed(ctx); return Text(p.title.slice(0, 9).trim() + ": " + p.months + " mo, " + p.days + (p.days === 1 ? " day" : " days")); },
  },
};
