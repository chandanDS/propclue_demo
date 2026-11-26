// PropClue's own illustrations for the landing page. Flat shapes in the brand palette, drawn as
// SVG so they load instantly and stay sharp. Decorative: each has aria-hidden and the text
// beside it carries the meaning.
import type { ReactNode } from "react";

export const C = {
  ink: "#1f2a30", teal: "#0d9488", tealDark: "#0f766e", tealSoft: "#d6f1ec", mint: "#bfe9df",
  coral: "#ff8a65", coralSoft: "#ffe4da", sun: "#f6c453", sunSoft: "#fff1d2", sky: "#eef7f5",
  purple: "#7b2d8e", green: "#20a04b", yellow: "#f2c400", pink: "#e8559a", blue: "#2563eb", red: "#e5484d",
  white: "#ffffff", line: "#d9e3e6", grey: "#9aa8ae",
  skin: ["#f2c6a0", "#d7a07a", "#a86f4c"], hair: ["#2b2b2b", "#5a3825", "#d9d9d9"],
};

export function Frame({ children, bg }: { children: ReactNode; bg: string }) {
  return (
    <svg viewBox="0 0 240 180" className="illo" aria-hidden="true" focusable="false">
      <ellipse cx="120" cy="96" rx="104" ry="78" fill={bg} />
      <ellipse cx="120" cy="166" rx="92" ry="7" fill={C.ink} opacity=".07" />
      {children}
    </svg>
  );
}

interface PersonProps { x: number; y: number; s?: number; skin?: string; shirt: string; pants?: string; hair?: string; long?: boolean; old?: boolean; children?: ReactNode }

/** A friendly standing figure. (x, y) is the top of the head; s scales it. */
export function Person({ x, y, s = 1, skin = C.skin[0], shirt, pants = C.ink, hair = C.hair[0], long, old, children }: PersonProps) {
  return (
    <g transform={`translate(${x} ${y}) scale(${s})`}>
      {children}
      <rect x="-9" y="62" width="7.5" height="34" rx="3.7" fill={pants} />
      <rect x="1.5" y="62" width="7.5" height="34" rx="3.7" fill={pants} />
      <ellipse cx="-6" cy="96" rx="6" ry="3" fill={C.ink} />
      <ellipse cx="6" cy="96" rx="6" ry="3" fill={C.ink} />
      <rect x="-19" y="31" width="7" height="30" rx="3.5" fill={shirt} transform="rotate(8 -15 31)" />
      <rect x="12" y="31" width="7" height="30" rx="3.5" fill={shirt} transform="rotate(-8 15 31)" />
      <circle cx="-17" cy="62" r="4" fill={skin} />
      <circle cx="17" cy="62" r="4" fill={skin} />
      <rect x="-14" y="26" width="28" height="42" rx="12" fill={shirt} />
      <rect x="-3.5" y="20" width="7" height="9" rx="3" fill={skin} />
      <circle cx="0" cy="12" r="12.5" fill={skin} />
      {long
        ? <path d="M-13 12 C-14 -4 14 -4 13 12 L13 26 C10 22 9 16 9 10 C4 7 -4 7 -9 10 C-9 16 -10 22 -13 26 Z" fill={hair} />
        : <path d={old ? "M-12.5 9 C-12 -3 12 -3 12.5 9 C8 5 -8 5 -12.5 9 Z" : "M-12.5 10 C-13 -5 13 -5 12.5 10 C10 4 4 2 0 3 C-5 2 -10 5 -12.5 10 Z"} fill={hair} />}
      <circle cx="-4.2" cy="13" r="1.3" fill={C.ink} />
      <circle cx="4.2" cy="13" r="1.3" fill={C.ink} />
      <path d="M-3.5 18 Q0 21 3.5 18" stroke={C.ink} strokeWidth="1.3" fill="none" strokeLinecap="round" />
      {old && <path d="M-7 8.5 h5 M2 8.5 h5" stroke={C.ink} strokeWidth="1.1" />}
    </g>
  );
}

export function Tag({ x, y, text, fill = C.white, color = C.ink, w }: { x: number; y: number; text: string; fill?: string; color?: string; w?: number }) {
  const width = w ?? text.length * 5.6 + 14;
  return (
    <g transform={`translate(${x} ${y})`}>
      <rect x={-width / 2} y="-9" width={width} height="18" rx="9" fill={fill} stroke={C.line} />
      <text x="0" y="3.6" textAnchor="middle" fontSize="9.5" fontWeight="700" fill={color} fontFamily="Inter, sans-serif">{text}</text>
    </g>
  );
}

export function SchoolScene() {
  return (
    <Frame bg={C.tealSoft}>
      {/* school */}
      <rect x="142" y="70" width="70" height="56" rx="4" fill={C.white} stroke={C.line} />
      <path d="M136 72 L177 44 L218 72 Z" fill={C.coral} />
      <rect x="170" y="100" width="14" height="26" rx="2" fill={C.tealDark} />
      <rect x="150" y="82" width="12" height="11" rx="2" fill={C.sky} stroke={C.line} />
      <rect x="192" y="82" width="12" height="11" rx="2" fill={C.sky} stroke={C.line} />
      <circle cx="177" cy="60" r="6" fill={C.white} />
      <path d="M177 56 v4 l3 2" stroke={C.ink} strokeWidth="1.2" fill="none" />
      <line x1="214" y1="44" x2="214" y2="22" stroke={C.ink} strokeWidth="1.6" />
      <path d="M214 22 h14 l-4 5 l4 5 h-14 Z" fill={C.sun} />
      {/* path */}
      <path d="M70 150 C100 150 120 136 150 132" stroke={C.teal} strokeWidth="2.5" strokeDasharray="5 5" fill="none" />
      <Tag x={160} y={150} text="350 m · 5 min" fill={C.white} color={C.tealDark} />
      {/* parent and child */}
      <Person x={52} y={52} s={0.95} shirt={C.teal} skin={C.skin[1]} long hair={C.hair[1]} />
      <Person x={86} y={88} s={0.62} shirt={C.sun} pants={C.tealDark}>
        <rect x="-19" y="28" width="16" height="22" rx="5" fill={C.coral} />
      </Person>
    </Frame>
  );
}

export function CommuteScene() {
  return (
    <Frame bg={C.coralSoft}>
      <line x1="22" y1="128" x2="222" y2="128" stroke={C.purple} strokeWidth="6" strokeLinecap="round" />
      <line x1="22" y1="128" x2="222" y2="128" stroke={C.white} strokeWidth="1.5" strokeDasharray="4 6" />
      {/* train */}
      <rect x="118" y="96" width="92" height="30" rx="12" fill={C.purple} />
      {[130, 150, 170, 190].map((x) => <rect key={x} x={x} y="103" width="13" height="11" rx="3" fill={C.white} opacity=".9" />)}
      <circle cx="134" cy="128" r="4" fill={C.ink} /><circle cx="194" cy="128" r="4" fill={C.ink} />
      {/* station sign */}
      <line x1="104" y1="128" x2="104" y2="70" stroke={C.ink} strokeWidth="2" />
      <circle cx="104" cy="62" r="12" fill={C.purple} />
      <text x="104" y="66.5" textAnchor="middle" fontSize="13" fontWeight="800" fill={C.white} fontFamily="Inter, sans-serif">M</text>
      {/* person with bag and clock */}
      <Person x={58} y={42} shirt={C.blue} skin={C.skin[0]}>
        <rect x="10" y="44" width="18" height="14" rx="3" fill={C.ink} />
      </Person>
      <g transform="translate(34 30)">
        <circle r="15" fill={C.white} stroke={C.line} />
        <path d="M0 -8 V0 L6 4" stroke={C.teal} strokeWidth="2.2" fill="none" strokeLinecap="round" />
      </g>
      <Tag x={168} y={74} text="Metro 400 m" color={C.purple} />
    </Frame>
  );
}

export function CareScene() {
  return (
    <Frame bg={C.mint}>
      {/* hospital */}
      <rect x="140" y="58" width="76" height="70" rx="5" fill={C.white} stroke={C.line} />
      <rect x="166" y="40" width="24" height="24" rx="5" fill={C.red} />
      <path d="M178 45 v14 M171 52 h14" stroke={C.white} strokeWidth="4" strokeLinecap="round" />
      {[[150, 74], [196, 74], [150, 96], [196, 96]].map(([x, y]) => <rect key={`${x}${y}`} x={x} y={y} width="12" height="10" rx="2" fill={C.sky} stroke={C.line} />)}
      <rect x="170" y="106" width="16" height="22" rx="2" fill={C.tealDark} />
      {/* older parent with stick, adult child */}
      <Person x={56} y={50} s={0.92} shirt={C.coral} skin={C.skin[2]} hair={C.hair[2]} old>
        <line x1="20" y1="60" x2="26" y2="98" stroke={C.ink} strokeWidth="3" strokeLinecap="round" />
      </Person>
      <Person x={100} y={44} shirt={C.teal} skin={C.skin[1]} long hair={C.hair[0]} />
      <Tag x={120} y={152} text="Hospital 1.2 km" color={C.red} />
    </Frame>
  );
}

export function InvestScene() {
  return (
    <Frame bg={C.sunSoft}>
      <rect x="112" y="40" width="108" height="88" rx="10" fill={C.white} stroke={C.line} />
      {[[126, 98, 18], [148, 86, 30], [170, 74, 42], [192, 58, 58]].map(([x, y, h]) => (
        <rect key={x} x={x} y={y} width="14" height={h} rx="3" fill={x === 192 ? C.teal : C.mint} />
      ))}
      <path d="M124 92 L150 80 L172 70 L204 50" stroke={C.coral} strokeWidth="3" fill="none" strokeLinecap="round" />
      <path d="M198 46 L206 49 L202 57" stroke={C.coral} strokeWidth="3" fill="none" strokeLinecap="round" strokeLinejoin="round" />
      {/* coins */}
      {[0, 1, 2, 3].map((i) => <ellipse key={i} cx="74" cy={148 - i * 6} rx="15" ry="5" fill={C.sun} stroke="#d9a51f" />)}
      <Person x={60} y={36} s={0.95} shirt={C.tealDark} skin={C.skin[0]} hair={C.hair[1]}>
        <rect x="14" y="30" width="7" height="28" rx="3.5" fill={C.tealDark} transform="rotate(-60 17 32)" />
      </Person>
      <Tag x={166} y={142} text="Yield 3.8% · estimate" color="#8a5a00" />
    </Frame>
  );
}

export function NeighbourhoodScene() {
  return (
    <Frame bg={C.sky}>
      <g transform="translate(36 30)">
        <rect width="168" height="118" rx="12" fill={C.white} stroke={C.line} />
        <path d="M10 18 L70 12 L80 56 L22 64 Z" fill={C.tealSoft} stroke={C.white} strokeWidth="2" />
        <path d="M70 12 L150 16 L156 50 L80 56 Z" fill={C.mint} stroke={C.white} strokeWidth="2" />
        <path d="M22 64 L80 56 L88 106 L14 104 Z" fill="#a8ddd0" stroke={C.white} strokeWidth="2" />
        <path d="M80 56 L156 50 L158 106 L88 106 Z" fill={C.tealSoft} stroke={C.white} strokeWidth="2" />
        <path d="M80 56 L156 50 L158 106 L88 106 Z" fill="none" stroke={C.tealDark} strokeWidth="3" />
        <path d="M6 90 C50 70 110 80 162 32" stroke={C.purple} strokeWidth="4" fill="none" strokeLinecap="round" />
        <path d="M30 6 C40 50 60 80 70 116" stroke={C.green} strokeWidth="4" fill="none" strokeLinecap="round" opacity=".85" />
        <circle cx="122" cy="80" r="5" fill={C.coral} stroke={C.white} strokeWidth="2" />
      </g>
      <g transform="translate(160 112)">
        <circle r="22" fill={C.white} fillOpacity=".55" stroke={C.ink} strokeWidth="5" />
        <line x1="16" y1="16" x2="34" y2="34" stroke={C.ink} strokeWidth="7" strokeLinecap="round" />
      </g>
      <Tag x={92} y={22} text="Official ward boundary" color={C.tealDark} />
    </Frame>
  );
}

export function TrustScene() {
  return (
    <Frame bg={C.tealSoft}>
      <rect x="98" y="30" width="110" height="128" rx="10" fill={C.white} stroke={C.line} />
      <rect x="133" y="22" width="40" height="16" rx="5" fill={C.teal} />
      {[{ y: 58, label: "Measured", fill: "#e5f4ec", color: C.green }, { y: 86, label: "From builder", fill: "#e5f4ec", color: C.green },
        { y: 114, label: "Estimate", fill: "#fdf3dc", color: "#8a5a00" }].map((r) => (
        <g key={r.y}>
          <rect x="110" y={r.y - 4} width="40" height="6" rx="3" fill={C.line} />
          <rect x="110" y={r.y + 6} width="26" height="5" rx="2.5" fill={C.line} />
          <rect x="152" y={r.y - 6} width="46" height="16" rx="8" fill={r.fill} />
          <text x="175" y={r.y + 5} textAnchor="middle" fontSize="7.6" fontWeight="700" fill={r.color} fontFamily="Inter, sans-serif">{r.label}</text>
        </g>
      ))}
      <Person x={58} y={44} shirt={C.coral} skin={C.skin[1]} long hair={C.hair[0]}>
        <rect x="12" y="32" width="7" height="26" rx="3.5" fill={C.coral} transform="rotate(-50 15 34)" />
      </Person>
      <g transform="translate(206 140)">
        <circle r="13" fill={C.teal} />
        <path d="M-6 0 L-1 5 L7 -5" stroke={C.white} strokeWidth="3" fill="none" strokeLinecap="round" strokeLinejoin="round" />
      </g>
    </Frame>
  );
}

/** The map, as a picture: wards, metro lines in their colours and projects with fit scores. */
export function MapPreview() {
  const pill = (x: number, y: number, name: string, score: number, tone: string) => (
    <g transform={`translate(${x} ${y})`}>
      <rect x="0" y="0" width={name.length * 6.4 + 52} height="24" rx="12" fill={C.white} stroke="#cfe7e3" />
      <circle cx="12" cy="12" r="4" fill={C.teal} />
      <text x="22" y="16" fontSize="10.5" fontWeight="700" fill={C.ink} fontFamily="Inter, sans-serif">{name}</text>
      <rect x={name.length * 6.4 + 22} y="5" width="26" height="14" rx="7" fill={tone} />
      <text x={name.length * 6.4 + 35} y="15" textAnchor="middle" fontSize="8.5" fontWeight="800" fill={C.white} fontFamily="Inter, sans-serif">{score}%</text>
    </g>
  );
  return (
    <svg viewBox="0 0 640 400" className="illo illo-wide" aria-hidden="true" focusable="false">
      <rect width="640" height="400" rx="18" fill="#eef2ef" />
      <path d="M0 300 C120 270 160 340 300 320 S520 350 640 300 V400 H0 Z" fill="#cfe3ee" />
      <path d="M470 40 C500 60 520 90 512 120 C500 150 460 150 452 120 C444 90 446 60 470 40 Z" fill="#cfe3ee" />
      {/* wards */}
      <g stroke="#ffffff" strokeWidth="2.5">
        <path d="M60 60 L180 50 L200 140 L80 160 Z" fill="#c9ece3" />
        <path d="M180 50 L320 56 L330 150 L200 140 Z" fill="#9fd8ca" />
        <path d="M320 56 L440 70 L430 170 L330 150 Z" fill="#d6f1ec" />
        <path d="M80 160 L200 140 L220 250 L90 270 Z" fill="#7cc7b5" />
        <path d="M200 140 L330 150 L340 260 L220 250 Z" fill="#c9ece3" />
        <path d="M330 150 L430 170 L450 270 L340 260 Z" fill="#a8ddd0" />
      </g>
      <path d="M200 140 L330 150 L340 260 L220 250 Z" fill="none" stroke={C.tealDark} strokeWidth="4" />
      {/* metro lines */}
      <path d="M20 210 C140 190 240 200 340 180 S520 120 620 110" stroke={C.purple} strokeWidth="7" fill="none" strokeLinecap="round" />
      <path d="M250 20 C260 100 270 200 300 380" stroke={C.green} strokeWidth="7" fill="none" strokeLinecap="round" opacity=".5" />
      <path d="M380 380 C390 300 420 240 520 200" stroke={C.yellow} strokeWidth="7" fill="none" strokeLinecap="round" opacity=".5" />
      {[[110, 198], [220, 196], [340, 180], [460, 146], [560, 116]].map(([x, y]) => <circle key={x} cx={x} cy={y} r="6" fill={C.purple} stroke={C.white} strokeWidth="2.5" />)}
      {/* nearest lines */}
      <path d="M280 205 L340 180" stroke={C.purple} strokeWidth="2" strokeDasharray="5 4" />
      <path d="M280 205 L240 232" stroke={C.blue} strokeWidth="2" strokeDasharray="5 4" />
      <path d="M280 205 L312 236" stroke={C.red} strokeWidth="2" strokeDasharray="5 4" />
      <circle cx="240" cy="232" r="6" fill={C.blue} stroke={C.white} strokeWidth="2" />
      <circle cx="312" cy="236" r="6" fill={C.red} stroke={C.white} strokeWidth="2" />
      {pill(206, 168, "Maple Court", 82, "#16a06a")}
      {pill(380, 96, "Hill View", 64, "#d99a00")}
      {pill(90, 102, "Riverside", 48, "#e5484d")}
      {/* panel */}
      <g transform="translate(470 180)">
        <rect width="150" height="200" rx="14" fill={C.white} stroke={C.line} />
        <rect x="10" y="10" width="130" height="70" rx="8" fill="#b9d8d2" />
        <path d="M20 80 L50 40 L66 58 L84 30 L130 80 Z" fill="#8fc4b8" />
        <circle cx="114" cy="28" r="8" fill={C.sun} />
        <rect x="12" y="92" width="80" height="9" rx="4" fill={C.ink} />
        <rect x="12" y="107" width="56" height="7" rx="3.5" fill={C.line} />
        <circle cx="122" cy="102" r="14" fill="none" stroke="#16a06a" strokeWidth="4" />
        <text x="122" y="106" textAnchor="middle" fontSize="10" fontWeight="800" fill="#0e6b45" fontFamily="Inter, sans-serif">82</text>
        {[128, 146, 164].map((y, i) => (
          <g key={y}>
            <circle cx="16" cy={y} r="4" fill={[C.blue, C.red, C.purple][i]} />
            <rect x="26" y={y - 3} width="60" height="6" rx="3" fill={C.line} />
            <rect x="92" y={y - 3} width={[46, 40, 24][i]} height="6" rx="3" fill={[C.blue, C.red, C.purple][i]} />
          </g>
        ))}
        <rect x="12" y="178" width="126" height="14" rx="7" fill={C.teal} />
      </g>
    </svg>
  );
}

export function StepAnswer() {
  return (
    <svg viewBox="0 0 160 110" className="illo illo-step" aria-hidden="true">
      <rect x="20" y="10" width="120" height="90" rx="12" fill={C.white} stroke={C.line} />
      <rect x="32" y="24" width="70" height="8" rx="4" fill={C.ink} />
      {[[32, 44, 1], [86, 44, 0], [32, 66, 0], [86, 66, 1]].map(([x, y, on]) => (
        <rect key={`${x}${y}`} x={x} y={y} width="44" height="16" rx="8" fill={on ? C.tealSoft : C.white} stroke={on ? C.teal : C.line} />
      ))}
      <rect x="96" y="86" width="34" height="8" rx="4" fill={C.teal} />
    </svg>
  );
}

export function StepMap() {
  return (
    <svg viewBox="0 0 160 110" className="illo illo-step" aria-hidden="true">
      <rect x="10" y="10" width="140" height="90" rx="12" fill="#eef2ef" stroke={C.line} />
      <path d="M10 70 C60 50 100 76 150 40" stroke={C.purple} strokeWidth="5" fill="none" />
      <path d="M40 20 L90 16 L96 60 L46 66 Z" fill={C.mint} stroke={C.white} strokeWidth="2" />
      <rect x="62" y="40" width="70" height="20" rx="10" fill={C.white} stroke="#cfe7e3" />
      <circle cx="73" cy="50" r="3.5" fill={C.teal} />
      <rect x="80" y="46" width="26" height="7" rx="3.5" fill={C.ink} />
      <rect x="110" y="44" width="18" height="11" rx="5.5" fill="#16a06a" />
    </svg>
  );
}

export function StepCompare() {
  return (
    <svg viewBox="0 0 160 110" className="illo illo-step" aria-hidden="true">
      {[18, 86].map((x, i) => (
        <g key={x}>
          <rect x={x} y="14" width="56" height="84" rx="10" fill={C.white} stroke={i ? C.teal : C.line} strokeWidth={i ? 2 : 1} />
          <rect x={x + 6} y="20" width="44" height="28" rx="6" fill={i ? "#b9d8d2" : C.line} />
          <rect x={x + 6} y="56" width="34" height="6" rx="3" fill={C.ink} />
          <rect x={x + 6} y="68" width="44" height="5" rx="2.5" fill={C.line} />
          <rect x={x + 6} y="78" width="26" height="5" rx="2.5" fill={C.line} />
        </g>
      ))}
      <circle cx="136" cy="18" r="11" fill={C.teal} />
      <path d="M131 18 L135 22 L142 14" stroke={C.white} strokeWidth="2.6" fill="none" strokeLinecap="round" strokeLinejoin="round" />
    </svg>
  );
}
