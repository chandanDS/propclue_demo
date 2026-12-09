// Illustrations for the builders' landing page, in the same quiet product style as the buyers' page.
// The people and projects in them are made up: Lakeview Developers and its buyers.
import type { ReactNode } from "react";
import { Badge, C, Card, Frame, Icon, MapBase, Pill, T, useIds } from "./Illustrations";

/** A tower going up, drawn in fine lines, with the two things a builder wants to hear about. */
export function BuilderHero() {
  const ids = useIds();
  const lineCol = "rgba(214, 240, 234, .55)";
  const faint = "rgba(214, 240, 234, .22)";
  return (
    <svg viewBox="0 0 520 400" className="illo" aria-hidden="true" focusable="false">
      <defs>
        <filter id={ids.shadow} x="-20%" y="-30%" width="140%" height="170%">
          <feDropShadow dx="0" dy="10" stdDeviation="12" floodColor="#000" floodOpacity=".35" />
        </filter>
        <pattern id={ids.dots} width="16" height="16" patternUnits="userSpaceOnUse">
          <circle cx="1" cy="1" r="1" fill="#d6f0ea" opacity=".14" />
        </pattern>
      </defs>
      <rect x="20" y="10" width="480" height="380" rx="24" fill={`url(#${ids.dots})`} />
      {/* ground */}
      <line x1="40" y1="360" x2="480" y2="360" stroke={lineCol} strokeWidth="1.2" />
      {/* tower: finished floors drawn solid, the top still open */}
      <g transform="translate(196 92)">
        <rect x="0" y="40" width="132" height="228" fill="rgba(214, 240, 234, .05)" stroke={lineCol} strokeWidth="1.2" />
        {Array.from({ length: 9 }).map((_, r) => (
          <line key={r} x1="0" x2="132" y1={64 + r * 24} y2={64 + r * 24} stroke={faint} />
        ))}
        {Array.from({ length: 4 }).map((_, c) => <line key={c} y1="40" y2="268" x1={26 + c * 26} x2={26 + c * 26} stroke={faint} />)}
        {Array.from({ length: 8 }).map((_, r) => Array.from({ length: 5 }).map((__, c) => (
          <rect key={`${r}${c}`} x={6 + c * 26} y={70 + r * 24} width="14" height="12" fill={r > 4 && (r + c) % 3 === 0 ? "rgba(246, 196, 83, .45)" : "rgba(214, 240, 234, .12)"} />
        )))}
        <path d="M0 40 V0 H132 V40 M0 20 H132 M33 0 V40 M66 0 V40 M99 0 V40 M0 0 L33 20 L0 40 M33 0 L66 20 L33 40 M66 0 L99 20 L66 40 M99 0 L132 20 L99 40" fill="none" stroke={faint} strokeWidth="1" />
        <rect x="52" y="236" width="28" height="32" fill="none" stroke={lineCol} />
      </g>
      {/* crane */}
      <g stroke={lineCol} strokeWidth="1.2" fill="none">
        <path d="M392 360 V60 M404 360 V60 M392 60 H404" />
        {Array.from({ length: 12 }).map((_, i) => <path key={i} d={`M392 ${360 - i * 25} L404 ${335 - i * 25}`} stroke={faint} />)}
        <path d="M250 60 H470 M250 70 H404 M398 60 L398 34 L250 60 M398 34 L470 60" />
        <path d="M300 70 V118" stroke={faint} />
        <rect x="290" y="118" width="20" height="12" stroke={lineCol} />
        <rect x="446" y="60" width="22" height="18" fill="rgba(214, 240, 234, .10)" />
      </g>
      {/* what the builder hears about */}
      <g filter={`url(#${ids.shadow})`}>
        <g transform="translate(30 104)">
          <rect width="232" height="62" rx="14" fill={C.white} />
          <Badge x={14} y={16} s={30} fill={C.tealSoft}><g transform="scale(1.5)">{Icon.calendar(C.tealDark)}</g></Badge>
          <T x={56} y={28} size={12} weight={700}>3 new site visit requests</T>
          <T x={56} y={45} size={10} fill={C.muted}>Lakeview Residences · this week</T>
        </g>
        <g transform="translate(260 262)">
          <rect width="222" height="62" rx="14" fill={C.white} />
          <Badge x={14} y={16} s={30} fill={C.amberSoft}><g transform="scale(1.5)">{Icon.search(C.amber)}</g></Badge>
          <T x={56} y={28} size={12} weight={700}>Buyer interest nearby</T>
          <T x={56} y={45} size={10} fill={C.muted}>3 BHK searches around your site</T>
        </g>
      </g>
    </svg>
  );
}

function Avatar({ x, y, text, fill, color }: { x: number; y: number; text: string; fill: string; color: string }) {
  return (
    <g transform={`translate(${x} ${y})`}>
      <circle r="9" fill={fill} />
      <T x={0} y={2.6} size={6.6} weight={700} fill={color} anchor="middle">{text}</T>
    </g>
  );
}

export function EnquiriesScene() {
  const ids = useIds();
  const rows: [string, string, string, string, string, string][] = [
    ["AI", "Ananya Iyer", "Site visit · 3 BHK", "New", C.coralSoft, C.coral],
    ["FK", "Farah Khan", "Enquiry · price sheet", "Details sent", C.blueSoft, C.blue],
    ["MN", "Meera Nair", "Visit Sun, 11:00", "Visit booked", C.purpleSoft, C.purple],
  ];
  return (
    <Frame ids={ids}>
      <Card ids={ids} x={18} y={20} w={204} h={140}>
        <T x={14} y={21} size={8} weight={700}>Requests</T>
        <Pill x={150} y={11} text="2 waiting" fill={C.coralSoft} color={C.coral} />
        {rows.map(([ini, name, what, status, bg, fg], i) => (
          <g key={name} transform={`translate(14 ${34 + i * 36})`}>
            <line x1="0" x2="176" y1="0" y2="0" stroke={C.line} />
            <Avatar x={9} y={18} text={ini} fill={bg} color={fg} />
            <T x={26} y={15} size={7.4} weight={700}>{name}</T>
            <T x={26} y={26} size={6.4} fill={C.muted}>{what}</T>
            <Pill x={176 - (status.length * 6.4 * 0.56 + 12)} y={11} text={status} fill={bg} color={fg} size={6.4} />
          </g>
        ))}
      </Card>
    </Frame>
  );
}

export function DemandScene() {
  const ids = useIds();
  const cells: [string, string][] = [
    ["M0 0 L70 0 L64 52 L0 60 Z", "#fde9df"], ["M70 0 L150 0 L146 46 L64 52 Z", "#f8c3a8"],
    ["M150 0 L216 0 L216 58 L146 46 Z", "#fde9df"], ["M0 60 L64 52 L72 112 L0 120 Z", "#fbd6c3"],
    ["M64 52 L146 46 L150 104 L72 112 Z", "#ef8a62"], ["M146 46 L216 58 L216 120 L150 104 Z", "#f6b090"],
    ["M0 120 L72 112 L78 156 L0 156 Z", "#fde9df"], ["M72 112 L150 104 L156 156 L78 156 Z", "#fbd6c3"],
    ["M150 104 L216 120 L216 156 L156 156 Z", "#fde9df"],
  ];
  return (
    <Frame ids={ids}>
      <MapBase ids={ids} x={12} y={12} w={216} h={156}>
        {cells.map(([d, fill]) => <path key={d} d={d} fill={fill} fillOpacity=".9" stroke={C.white} strokeWidth="1.5" />)}
      </MapBase>
      <Card ids={ids} x={20} y={20} w={104} h={46}>
        <T x={10} y={16} size={7.2} weight={700}>Buyer searches</T>
        <defs>
          <linearGradient id={ids.fade}><stop offset="0" stopColor="#fde9df" /><stop offset="1" stopColor="#e8663d" /></linearGradient>
        </defs>
        <rect x="10" y="23" width="84" height="6" rx="3" fill={`url(#${ids.fade})`} />
        <T x={10} y={39} size={6} fill={C.muted}>Fewer</T>
        <T x={94} y={39} size={6} fill={C.muted} anchor="end">More</T>
      </Card>
      <Pill x={120} y={146} text="3 BHK · ₹1 to 1.5 Cr" fill={C.white} color={C.ink} />
    </Frame>
  );
}

/** A project photo as fine lines: a tower front against a pale sky. */
function Facade({ x, y, w, h }: { x: number; y: number; w: number; h: number }) {
  return (
    <g transform={`translate(${x} ${y})`}>
      <rect width={w} height={h} fill="#dceee9" />
      <rect x={w * 0.18} y={h * 0.18} width={w * 0.36} height={h * 0.82} fill="#7fb3a8" />
      <rect x={w * 0.56} y={h * 0.34} width={w * 0.28} height={h * 0.66} fill="#a9cfc6" />
      {Array.from({ length: 6 }).map((_, r) => Array.from({ length: 4 }).map((__, c) => (
        <rect key={`a${r}${c}`} x={w * 0.21 + c * w * 0.082} y={h * 0.24 + r * h * 0.12} width={w * 0.05} height={h * 0.06} fill="#e9f5f2" opacity=".8" />
      )))}
      {Array.from({ length: 4 }).map((_, r) => Array.from({ length: 3 }).map((__, c) => (
        <rect key={`b${r}${c}`} x={w * 0.59 + c * w * 0.08} y={h * 0.42 + r * h * 0.13} width={w * 0.045} height={h * 0.06} fill="#f4faf8" opacity=".8" />
      )))}
    </g>
  );
}

function Toggle({ x, y, on }: { x: number; y: number; on: boolean }) {
  return (
    <g transform={`translate(${x} ${y})`}>
      <rect width="22" height="12" rx="6" fill={on ? C.teal : C.line} />
      <circle cx={on ? 16 : 6} cy="6" r="4.4" fill={C.white} />
    </g>
  );
}

export function ListingScene() {
  const ids = useIds();
  return (
    <Frame ids={ids}>
      <defs><clipPath id={ids.clip}><rect width="150" height="62" rx="10" /></clipPath></defs>
      <Card ids={ids} x={45} y={14} w={150} h={152}>
        <g clipPath={`url(#${ids.clip})`}><Facade x={0} y={0} w={150} h={62} /></g>
        <Pill x={8} y={8} text="Live" fill={C.white} color={C.green} />
        <T x={10} y={78} size={8} weight={700}>Lakeview Residences</T>
        <T x={10} y={89} size={6.4} fill={C.muted}>Hebbal · 3 unit types · RERA added</T>
        <rect x="10" y="98" width="106" height="4" rx="2" fill={C.line} />
        <rect x="10" y="98" width="97" height="4" rx="2" fill={C.green} />
        <T x={140} y={102.5} size={6.4} weight={700} anchor="end">92%</T>
        <line x1="10" x2="140" y1="114" y2="114" stroke={C.line} />
        <Toggle x={10} y={124} on />
        <T x={38} y={133} size={7} weight={600}>Live for buyers</T>
      </Card>
    </Frame>
  );
}

export function CampaignScene() {
  const ids = useIds();
  const rows: [string, string, string, string, string][] = [
    ["Weekend site visits", "Live", "9 enquiries", C.greenSoft, C.green],
    ["New tower preview", "Draft", "Not launched", C.amberSoft, C.amber],
    ["Festive offer", "Ended", "14 enquiries", "#eef1f2", C.muted],
  ];
  return (
    <Frame ids={ids}>
      <Card ids={ids} x={18} y={20} w={204} h={140}>
        <T x={14} y={21} size={8} weight={700}>Campaigns</T>
        <T x={190} y={21} size={6.4} weight={600} fill={C.tealDark} anchor="end">New campaign</T>
        {rows.map(([name, status, note, bg, fg], i) => (
          <g key={name} transform={`translate(14 ${34 + i * 36})`}>
            <line x1="0" x2="176" y1="0" y2="0" stroke={C.line} />
            <rect x="0" y="7" width="22" height="22" rx="5" fill="#dceee9" />
            <rect x="6" y="11" width="8" height="18" fill="#7fb3a8" />
            <rect x="14" y="16" width="5" height="13" fill="#a9cfc6" />
            <T x={30} y={16} size={7.4} weight={700}>{name}</T>
            <T x={30} y={27} size={6.4} fill={C.muted}>{note}</T>
            <Pill x={176 - (status.length * 6.4 * 0.56 + 12)} y={11} text={status} fill={bg} color={fg} size={6.4} />
          </g>
        ))}
      </Card>
    </Frame>
  );
}

export function PartnerScene() {
  const ids = useIds();
  return (
    <Frame ids={ids}>
      <Card ids={ids} x={26} y={20} w={188} h={140}>
        <T x={14} y={21} size={6.6} weight={700} fill={C.tealDark}>NEW REFERRAL</T>
        <T x={174} y={21} size={6.4} fill={C.muted} anchor="end">2 min ago</T>
        <Avatar x={23} y={42} text="RM" fill={C.blueSoft} color={C.blue} />
        <T x={38} y={40} size={8} weight={700}>Rohit Menon</T>
        <T x={38} y={51} size={6.6} fill={C.muted}>2 BHK · Lakeview Greens</T>
        <line x1="14" x2="174" y1="64" y2="64" stroke={C.line} />
        <T x={14} y={78} size={6.4} fill={C.muted}>Referred by</T>
        <T x={174} y={78} size={6.8} weight={600} anchor="end">Sunrise Realty, partner</T>
        <T x={14} y={92} size={6.4} fill={C.muted}>Budget</T>
        <T x={174} y={92} size={6.8} weight={600} anchor="end">₹95 L to 1.1 Cr</T>
        <g transform="translate(14 104)">
          <rect width="160" height="24" rx="7" fill={C.greenSoft} />
          <Badge x={5} y={4} s={16} fill={C.white}>{Icon.check(C.green)}</Badge>
          <T x={27} y={15} size={6.8} weight={600} fill={C.green}>Consent recorded, 12 Dec, 10:42</T>
        </g>
      </Card>
    </Frame>
  );
}

export function ConsentScene() {
  const ids = useIds();
  const rows: [string, string, boolean][] = [
    ["Ananya Iyer", "Agreed to calls", true], ["Farah Khan", "Agreed to email", true], ["Vikram Shetty", "No consent", false],
  ];
  const box = (on: boolean): ReactNode => (
    <g>
      <rect width="12" height="12" rx="3" fill={on ? C.teal : C.white} stroke={on ? C.teal : C.line} />
      {on && <g transform="translate(6 6) scale(.8)">{Icon.check(C.white)}</g>}
    </g>
  );
  return (
    <Frame ids={ids}>
      <Card ids={ids} x={22} y={18} w={196} h={144}>
        <T x={14} y={21} size={8} weight={700}>Export leads</T>
        <T x={182} y={21} size={6.4} fill={C.muted} anchor="end">Consent checked</T>
        {rows.map(([name, note, ok], i) => (
          <g key={name} transform={`translate(14 ${32 + i * 26})`} opacity={ok ? 1 : 0.55}>
            <line x1="0" x2="168" y1="0" y2="0" stroke={C.line} />
            <g transform="translate(0 7)">{box(ok)}</g>
            <T x={20} y={16} size={7.2} weight={600}>{name}</T>
            <T x={168} y={16} size={6.4} weight={600} fill={ok ? C.green : C.muted} anchor="end">{note}</T>
          </g>
        ))}
        <g transform="translate(14 116)">
          <rect width="168" height="18" rx="9" fill={C.teal} />
          <T x={84} y={12} size={7} weight={700} fill={C.white} anchor="middle">Export 2 leads</T>
        </g>
      </Card>
    </Frame>
  );
}
