/** Anton himself. His eyes and lights show the state of a run, so never pick a mood for decoration on a result. */
export type Mood = "proved" | "working" | "unresolved" | "failed" | "idle";

const SAYS: Record<Mood, string> = {
  proved: "Anton, with green eyes: everything is proved", working: "Anton, with violet eyes: still working",
  unresolved: "Anton, with amber eyes: something is unresolved", failed: "Anton, with red crosses for eyes: there is no verdict",
  idle: "Anton, waiting",
};
const COLOUR: Record<Mood, string> = { proved: "#14f195", working: "#a874ff", unresolved: "#ffb84d", failed: "#ff6b7d", idle: "#c9efee" };
type Box = [x: number, y: number, w: number, h: number];
const cross = (x: number): Box[] => [0, 1, 3, 4].flatMap((i): Box[] => [[x + 5 * i, 48 + 5 * i, 5, 5], [x + 20 - 5 * i, 48 + 5 * i, 5, 5]]).concat([[x + 10, 58, 5, 5]]);
const EYES: Record<Mood, Box[]> = {
  proved: [[74, 46, 14, 24], [104, 46, 14, 24]],
  working: [[74, 40, 14, 14], [104, 40, 14, 14], [74, 64, 8, 5], [92, 64, 8, 5], [110, 64, 8, 5]],
  unresolved: [[74, 56, 14, 14], [72, 48, 18, 4], [104, 56, 14, 14], [102, 42, 18, 4]],
  failed: [...cross(69), ...cross(99)],
  idle: [[74, 60, 14, 6], [104, 60, 14, 6]],
};
const TAIL = "M50 62C40 63 31 65 24 67C19 52 12 39 2 29C5 46 8 60 13 71C9 80 7 91 6 102C14 94 21 86 26 78C33 80 42 83 50 88Z";
const BAYS = [18, 10, 26, 14, 8, 22, 12, 18];

/** The whole figure. Give it at least 80 pixels of height, and a light ground: his body is nearly black. */
export function Anton({ mood, label = SAYS[mood] }: { mood: Mood; label?: string }) {
  const light = mood === "idle" ? "#4a4a5e" : COLOUR[mood];
  const box = ([x, y, width, height]: Box, fill: string) => <rect key={`${x},${y}`} {...{ x, y, width, height, fill }} />;
  return (
    <svg className="anton" viewBox="0 0 140 200" role="img" aria-label={label}>
      <path d={TAIL} transform="translate(0 34) scale(1.06)" fill="#fff" />
      <path d="M50 14 60 6V196L50 184Z" fill="#23232f" />
      {box([60, 6, 76, 190], "#0b0b12")}{box([60, 6, 76, 3], "#3a3a4b")}{box([66, 28, 60, 54], "#15151f")}
      {EYES[mood].map((b) => box(b, COLOUR[mood]))}
      {box([130, 16, 2.5, 170], light)}
      {BAYS.map((w, i) => (
        <g key={i} transform={`translate(0 ${94 + 12 * i})`}>
          {box([66, -0.75, 60, 1.5], "#262634")}{box([68, 4, w, 3], "#34344a")}{i % 3 !== 1 && box([120, 4, 4, 3], light)}
        </g>
      ))}
    </svg>
  );
}

/** The logo takes the text colour. The eyes are holes, so it works on any ground. */
export function Logo() {
  return (
    <svg className="logo" viewBox="0 0 459 128" fill="currentColor" aria-hidden="true">
      <path d={TAIL} />
      <path fillRule="evenodd" d="M48 4H114V124H48ZM61 34V56H74V34ZM88 34V56H101V34Z" />
      <path d="M136.05 124 147.64 4H188.34L199.73 124H177.02L175.32 104.64H160.86L159.36 124ZM162.57 85.48H173.48L168.23 24.45H167.14ZM207.68 124V21.73H232.09V34.75Q233.45 28.89 237.17 24.76Q240.89 20.64 247.5 20.64Q258.14 20.64 262.94 27.18Q267.75 33.73 267.75 45.11V124H243.68V47.64Q243.68 44.64 242.45 42.08Q241.23 39.52 238.23 39.52Q235.43 39.52 234.1 41.47Q232.77 43.41 232.43 46.31Q232.09 49.2 232.09 52.07V124ZM299.3 125.09Q289.41 125.09 285.97 120.9Q282.52 116.7 282.52 108.05V44.3H275.64V25.68H282.52V4H306.25V25.68H313.14V44.3H306.25V102.32Q306.25 104.84 307.07 105.86Q307.89 106.89 310.2 106.89Q311.84 106.89 313.14 106.61V123.25Q312.32 123.52 308.02 124.31Q303.73 125.09 299.3 125.09ZM351.64 125.09Q321.09 125.09 321.09 93.39V52.34Q321.09 37.89 329.2 29.26Q337.32 20.64 351.64 20.64Q366.02 20.64 374.14 29.26Q382.25 37.89 382.25 52.34V93.39Q382.25 125.09 351.64 125.09ZM351.64 106.27Q354.7 106.27 356.03 104.06Q357.36 101.84 357.36 98.43V48.45Q357.36 39.52 351.64 39.52Q345.91 39.52 345.91 48.45V98.43Q345.91 101.84 347.24 104.06Q348.57 106.27 351.64 106.27ZM392.25 124V21.73H416.66V34.75Q418.02 28.89 421.74 24.76Q425.45 20.64 432.07 20.64Q442.7 20.64 447.51 27.18Q452.32 33.73 452.32 45.11V124H428.25V47.64Q428.25 44.64 427.02 42.08Q425.8 39.52 422.8 39.52Q420 39.52 418.67 41.47Q417.34 43.41 417 46.31Q416.66 49.2 416.66 52.07V124Z" />
    </svg>
  );
}
