// PropClue's own illustrations for the landing pages. Each one is a small, quiet picture of the
// product: a piece of map, a card of facts, the labels a buyer would read. Drawn as SVG so they
// load instantly and stay sharp. Decorative: each has aria-hidden and the text beside it carries
// the meaning.
import { useId, type ReactNode } from "react";

export const C = {
  ink: "#1f2a30", muted: "#6b7a80", faint: "#9aa8ae", line: "#e2e8ea", white: "#ffffff",
  teal: "#0d9488", tealDark: "#0f766e", tealSoft: "#e3f4f0", tealMid: "#9fd8cb",
  land: "#eef2f0", road: "#ffffff", roadEdge: "#dde4e2", park: "#d9ebdc", water: "#d5e5ee",
  purple: "#7b2d8e", purpleSoft: "#f2e8f5", green: "#1f8a4c", greenSoft: "#e4f3ea",
  amber: "#9a6700", amberSoft: "#fdf1d8", red: "#d93f45", redSoft: "#fde8e8",
  blue: "#2563eb", blueSoft: "#e6eefd", coral: "#e8663d", coralSoft: "#fde9e1",
};
const FONT = "Inter, system-ui, sans-serif";

/** Ids for one picture, so two of the same picture on a page don't share filters. */
export function useIds() {
  const id = useId().replace(/:/g, "");
  return { shadow: `sh${id}`, clip: `cl${id}`, dots: `dt${id}`, fade: `fd${id}` };
}
export type Ids = ReturnType<typeof useIds>;

/** The 240 by 180 canvas every card picture sits on: a pale panel with a faint dot grid. */
export function Frame({ ids, children, tint = "#f4f7f6", w = 240, h = 180 }: { ids: Ids; children: ReactNode; tint?: string; w?: number; h?: number }) {
  return (
    <svg viewBox={`0 0 ${w} ${h}`} className="illo" aria-hidden="true" focusable="false">
      <defs>
        <filter id={ids.shadow} x="-20%" y="-20%" width="140%" height="150%">
          <feDropShadow dx="0" dy="3" stdDeviation="4" floodColor="#0f1a1e" floodOpacity=".10" />
        </filter>
        <pattern id={ids.dots} width="10" height="10" patternUnits="userSpaceOnUse">
          <circle cx="1" cy="1" r=".8" fill="#0f1a1e" opacity=".07" />
        </pattern>
      </defs>
      <rect width={w} height={h} rx="14" fill={tint} />
      <rect width={w} height={h} rx="14" fill={`url(#${ids.dots})`} />
      {children}
    </svg>
  );
}

export function T({ x, y, size = 8, weight = 500, fill = C.ink, anchor = "start", children }: {
  x: number; y: number; size?: number; weight?: number; fill?: string; anchor?: "start" | "middle" | "end"; children: ReactNode;
}) {
  return <text x={x} y={y} fontSize={size} fontWeight={weight} fill={fill} textAnchor={anchor} fontFamily={FONT}>{children}</text>;
}

/** A white card with a soft shadow. */
export function Card({ ids, x, y, w, h, r = 10, children }: { ids: Ids; x: number; y: number; w: number; h: number; r?: number; children?: ReactNode }) {
  return (
    <g transform={`translate(${x} ${y})`}>
      <rect width={w} height={h} rx={r} fill={C.white} stroke={C.line} filter={`url(#${ids.shadow})`} />
      {children}
    </g>
  );
}

/** A rounded label. Width follows the text unless given. */
export function Pill({ x, y, text, fill, color, w, size = 6.8 }: { x: number; y: number; text: string; fill: string; color: string; w?: number; size?: number }) {
  const width = w ?? text.length * size * 0.56 + 12;
  return (
    <g transform={`translate(${x} ${y})`}>
      <rect width={width} height={size + 7} rx={(size + 7) / 2} fill={fill} />
      <T x={width / 2} y={size + 2.2} size={size} weight={650} fill={color} anchor="middle">{text}</T>
    </g>
  );
}

/** A small square badge with an icon in it, as used at the start of a row. */
export function Badge({ x, y, fill, children, s = 18 }: { x: number; y: number; fill: string; children: ReactNode; s?: number }) {
  return (
    <g transform={`translate(${x} ${y})`}>
      <rect width={s} height={s} rx={s * 0.28} fill={fill} />
      <g transform={`translate(${s / 2} ${s / 2})`}>{children}</g>
    </g>
  );
}

// Icons, drawn around (0, 0) at roughly 10 units across.
export const Icon = {
  school: (c: string) => <path d="M-5.5 -1 L0 -4 L5.5 -1 L0 2 Z M-3 0.5 V3 C-1.5 4.5 1.5 4.5 3 3 V0.5" fill="none" stroke={c} strokeWidth="1.3" strokeLinejoin="round" />,
  cross: (c: string) => <path d="M0 -4.5 V4.5 M-4.5 0 H4.5" stroke={c} strokeWidth="2.2" strokeLinecap="round" />,
  metro: (c: string) => <T x={0} y={3} size={8} weight={800} fill={c} anchor="middle">M</T>,
  home: (c: string) => <path d="M-4.5 0 L0 -4 L4.5 0 V4.5 H-4.5 Z" fill="none" stroke={c} strokeWidth="1.4" strokeLinejoin="round" />,
  check: (c: string) => <path d="M-3.5 0 L-1 2.5 L3.5 -2.5" fill="none" stroke={c} strokeWidth="1.6" strokeLinecap="round" strokeLinejoin="round" />,
  pill: (c: string) => <path d="M-3.5 2.5 L2.5 -3.5 M-1 -1 L1 1" stroke={c} strokeWidth="1.8" strokeLinecap="round" />,
  work: (c: string) => <path d="M-4.5 -1.5 H4.5 V4 H-4.5 Z M-2 -1.5 V-3.5 H2 V-1.5" fill="none" stroke={c} strokeWidth="1.3" strokeLinejoin="round" />,
  calendar: (c: string) => <path d="M-4.5 -3 H4.5 V4.5 H-4.5 Z M-4.5 -0.5 H4.5 M-2 -4.5 V-2 M2 -4.5 V-2" fill="none" stroke={c} strokeWidth="1.3" strokeLinejoin="round" />,
  search: (c: string) => <path d="M-1 -1 m-3 0 a3 3 0 1 0 6 0 a3 3 0 1 0 -6 0 M1.3 1.3 L4.5 4.5" fill="none" stroke={c} strokeWidth="1.4" strokeLinecap="round" />,
};

/** A map pin: a filled circle with an icon, and a small stem. */
export function Pin({ x, y, fill, icon }: { x: number; y: number; fill: string; icon: ReactNode }) {
  return (
    <g transform={`translate(${x} ${y})`}>
      <ellipse cx="0" cy="11" rx="4" ry="1.4" fill="#0f1a1e" opacity=".15" />
      <path d="M0 11 L-3.5 6 H3.5 Z" fill={fill} />
      <circle r="8.5" fill={fill} stroke={C.white} strokeWidth="2" />
      {icon}
    </g>
  );
}

/** A piece of street map: land, a park, water and a grid of roads, clipped to a rounded box. */
export function MapBase({ ids, x, y, w, h, children }: { ids: Ids; x: number; y: number; w: number; h: number; children?: ReactNode }) {
  return (
    <g transform={`translate(${x} ${y})`}>
      <defs><clipPath id={ids.clip}><rect width={w} height={h} rx="10" /></clipPath></defs>
      <g clipPath={`url(#${ids.clip})`}>
        <rect width={w} height={h} fill={C.land} />
        <path d={`M${w * 0.62} ${h * 0.58} h${w * 0.3} v${h * 0.5} h-${w * 0.3} Z`} fill={C.park} />
        <path d={`M-10 ${h * 0.12} C${w * 0.12} ${h * 0.02} ${w * 0.22} ${h * 0.3} ${w * 0.08} ${h * 0.42} C-2 ${h * 0.5} -10 ${h * 0.45} -10 ${h * 0.45} Z`} fill={C.water} />
        {[0.22, 0.5, 0.78].map((f) => <line key={`h${f}`} x1="0" x2={w} y1={h * f} y2={h * f} stroke={C.roadEdge} strokeWidth="5" />)}
        {[0.3, 0.58, 0.86].map((f) => <line key={`v${f}`} y1="0" y2={h} x1={w * f} x2={w * f} stroke={C.roadEdge} strokeWidth="5" />)}
        {[0.22, 0.5, 0.78].map((f) => <line key={`hh${f}`} x1="0" x2={w} y1={h * f} y2={h * f} stroke={C.road} strokeWidth="3.4" />)}
        {[0.3, 0.58, 0.86].map((f) => <line key={`vv${f}`} y1="0" y2={h} x1={w * f} x2={w * f} stroke={C.road} strokeWidth="3.4" />)}
        <path d={`M0 ${h * 0.95} L${w} ${h * 0.05}`} stroke={C.roadEdge} strokeWidth="7" />
        <path d={`M0 ${h * 0.95} L${w} ${h * 0.05}`} stroke="#fbf6e9" strokeWidth="5" />
        {children}
      </g>
      <rect width={w} height={h} rx="10" fill="none" stroke={C.line} />
    </g>
  );
}

export function SchoolScene() {
  const ids = useIds();
  return (
    <Frame ids={ids}>
      <MapBase ids={ids} x={12} y={12} w={216} h={156}>
        <path d="M54 118 V78 H125 L150 46" fill="none" stroke={C.teal} strokeWidth="2.4" strokeDasharray="1 4.5" strokeLinecap="round" />
      </MapBase>
      <Pin x={66} y={118} fill={C.teal} icon={Icon.home(C.white)} />
      <Pin x={162} y={52} fill={C.blue} icon={Icon.school(C.white)} />
      <Card ids={ids} x={112} y={112} w={110} h={44}>
        <Badge x={9} y={13} fill={C.blueSoft}>{Icon.school(C.blue)}</Badge>
        <T x={34} y={20} size={7.4} weight={700}>Nearest school</T>
        <T x={34} y={32} size={6.8} fill={C.muted}>350 m · 5 min walk</T>
      </Card>
    </Frame>
  );
}

export function CommuteScene() {
  const ids = useIds();
  const stations: [number, number][] = [[30, 128], [86, 104], [140, 76], [196, 46]];
  return (
    <Frame ids={ids}>
      <MapBase ids={ids} x={12} y={12} w={216} h={156}>
        <path d="M-10 124 C50 110 70 98 128 66 S200 32 230 26" fill="none" stroke={C.purple} strokeWidth="4" strokeLinecap="round" />
        <path d="M62 140 V100 H74" fill="none" stroke={C.teal} strokeWidth="2.4" strokeDasharray="1 4.5" strokeLinecap="round" />
      </MapBase>
      {stations.map(([x, y]) => <circle key={x} cx={x} cy={y} r="4" fill={C.white} stroke={C.purple} strokeWidth="2" />)}
      <Pin x={74} y={146} fill={C.teal} icon={Icon.home(C.white)} />
      <Card ids={ids} x={18} y={18} w={118} h={44}>
        <Badge x={9} y={13} fill={C.purpleSoft}>{Icon.metro(C.purple)}</Badge>
        <T x={34} y={20} size={7.4} weight={700}>Nearest open station</T>
        <T x={34} y={32} size={6.8} fill={C.muted}>400 m · 6 min walk</T>
      </Card>
      <Card ids={ids} x={144} y={116} w={78} h={28} r={14}>
        <Badge x={6} y={6} s={16} fill={C.tealSoft}>{Icon.work(C.tealDark)}</Badge>
        <T x={27} y={17.5} size={7} weight={700}>Work 32 min</T>
      </Card>
    </Frame>
  );
}

export function CareScene() {
  const ids = useIds();
  const rows: [string, string, ReactNode, string][] = [
    ["Multispeciality hospital", "1.2 km", Icon.cross(C.red), C.redSoft],
    ["Children's clinic", "650 m", Icon.cross(C.red), C.redSoft],
    ["24-hour pharmacy", "300 m", Icon.pill(C.green), C.greenSoft],
  ];
  return (
    <Frame ids={ids}>
      <MapBase ids={ids} x={12} y={12} w={120} h={156} />
      <Pin x={46} y={62} fill={C.red} icon={Icon.cross(C.white)} />
      <Pin x={92} y={118} fill={C.teal} icon={Icon.home(C.white)} />
      <Card ids={ids} x={74} y={26} w={154} h={128}>
        <T x={12} y={20} size={8} weight={700}>Care near this home</T>
        <T x={12} y={31} size={6.6} fill={C.muted}>Distances by road</T>
        {rows.map(([name, km, icon, bg], i) => (
          <g key={name} transform={`translate(12 ${42 + i * 27})`}>
            {i > 0 && <line x1="0" x2="130" y1="-4" y2="-4" stroke={C.line} />}
            <Badge x={0} y={0} fill={bg}>{icon}</Badge>
            <T x={25} y={12} size={7} weight={600}>{name}</T>
            <T x={130} y={12} size={7} weight={700} fill={C.tealDark} anchor="end">{km}</T>
          </g>
        ))}
      </Card>
    </Frame>
  );
}

export function InvestScene() {
  const ids = useIds();
  const pts = [[0, 46], [26, 42], [52, 44], [78, 34], [104, 30], [130, 22], [156, 14], [176, 10]];
  const line = pts.map(([x, y], i) => `${i ? "L" : "M"}${x} ${y}`).join(" ");
  return (
    <Frame ids={ids}>
      <defs>
        <linearGradient id={ids.fade} x1="0" x2="0" y1="0" y2="1">
          <stop offset="0" stopColor={C.teal} stopOpacity=".22" /><stop offset="1" stopColor={C.teal} stopOpacity="0" />
        </linearGradient>
      </defs>
      <Card ids={ids} x={16} y={16} w={208} h={148}>
        <T x={14} y={20} size={7} fill={C.muted}>Price per sq ft, this area</T>
        <T x={14} y={38} size={15} weight={750}>₹10,250</T>
        <Pill x={94} y={27} text="Four-year trend" fill={C.tealSoft} color={C.tealDark} />
        <g transform="translate(16 52)">
          {[0, 18, 36].map((y) => <line key={y} x1="0" x2="176" y1={y + 4} y2={y + 4} stroke={C.line} strokeDasharray="2 3" />)}
          <path d={`${line} L176 56 L0 56 Z`} fill={`url(#${ids.fade})`} />
          <path d={line} fill="none" stroke={C.teal} strokeWidth="2" strokeLinejoin="round" />
          <circle cx="176" cy="10" r="3" fill={C.white} stroke={C.teal} strokeWidth="2" />
          <T x={0} y={66} size={6} fill={C.faint}>2022</T>
          <T x={176} y={66} size={6} fill={C.faint} anchor="end">2026</T>
        </g>
        <line x1="14" x2="194" y1="126" y2="126" stroke={C.line} />
        <T x={14} y={141} size={7} fill={C.muted}>Rental yield</T>
        <T x={66} y={141} size={7.4} weight={700}>3.8%</T>
        <Pill x={150} y={132} text="Estimate" fill={C.amberSoft} color={C.amber} />
      </Card>
    </Frame>
  );
}

export function NeighbourhoodScene() {
  const ids = useIds();
  const wards: [string, string][] = [
    ["M0 0 L70 0 L64 52 L0 60 Z", "#d6efe8"], ["M70 0 L150 0 L146 46 L64 52 Z", "#b9e3d8"],
    ["M150 0 L216 0 L216 58 L146 46 Z", "#e3f4f0"], ["M0 60 L64 52 L72 112 L0 120 Z", "#c7e9df"],
    ["M64 52 L146 46 L150 104 L72 112 Z", "#9fd8cb"], ["M146 46 L216 58 L216 120 L150 104 Z", "#d6efe8"],
    ["M0 120 L72 112 L78 156 L0 156 Z", "#e3f4f0"], ["M72 112 L150 104 L156 156 L78 156 Z", "#c7e9df"],
    ["M150 104 L216 120 L216 156 L156 156 Z", "#b9e3d8"],
  ];
  return (
    <Frame ids={ids}>
      <MapBase ids={ids} x={12} y={12} w={216} h={156}>
        {wards.map(([d, fill]) => <path key={d} d={d} fill={fill} fillOpacity=".85" stroke={C.white} strokeWidth="1.5" />)}
        <path d="M64 52 L146 46 L150 104 L72 112 Z" fill="none" stroke={C.tealDark} strokeWidth="2.4" strokeLinejoin="round" />
        <path d="M-6 132 C60 120 120 96 222 30" fill="none" stroke={C.purple} strokeWidth="3.4" strokeLinecap="round" />
        <path d="M40 -6 C52 50 60 100 66 162" fill="none" stroke={C.green} strokeWidth="3.4" strokeLinecap="round" />
      </MapBase>
      <Card ids={ids} x={128} y={100} w={94} h={60}>
        <T x={10} y={16} size={7.2} weight={700}>Inside this ward</T>
        {[["Schools", "12"], ["Hospitals", "4"], ["Metro stations", "2"]].map(([k, v], i) => (
          <g key={k}>
            <T x={10} y={29 + i * 10.5} size={6.6} fill={C.muted}>{k}</T>
            <T x={84} y={29 + i * 10.5} size={6.6} weight={700} anchor="end">{v}</T>
          </g>
        ))}
      </Card>
      <Pill x={20} y={20} text="Official ward boundary" fill={C.white} color={C.tealDark} />
    </Frame>
  );
}

export function TrustScene() {
  const ids = useIds();
  const rows: [string, string, string, string, string][] = [
    ["Metro station", "400 m", "Measured", C.greenSoft, C.green],
    ["Units available", "48", "From builder", C.blueSoft, C.blue],
    ["Price per sq ft", "₹10,250", "Estimate", C.amberSoft, C.amber],
  ];
  return (
    <Frame ids={ids}>
      <Card ids={ids} x={20} y={22} w={200} h={136}>
        <T x={14} y={21} size={8} weight={700}>Where each figure comes from</T>
        {rows.map(([label, value, source, bg, fg], i) => (
          <g key={label} transform={`translate(14 ${36 + i * 33})`}>
            <line x1="0" x2="172" y1="0" y2="0" stroke={C.line} />
            <T x={0} y={14} size={6.6} fill={C.muted}>{label}</T>
            <T x={0} y={25} size={8.4} weight={700}>{value}</T>
            <Pill x={172 - (source.length * 6.6 * 0.56 + 12)} y={9} text={source} fill={bg} color={fg} />
          </g>
        ))}
      </Card>
    </Frame>
  );
}
