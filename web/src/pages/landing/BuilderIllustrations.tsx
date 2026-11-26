// Illustrations for the builders' landing page. Same palette and figures as the buyers' page.
import { C, Frame, Person, Tag } from "./Illustrations";

/** A builder in a hard hat in front of a rising tower and a crane. */
export function BuilderHero() {
  return (
    <svg viewBox="0 0 520 380" className="illo" aria-hidden="true" focusable="false">
      <ellipse cx="270" cy="210" rx="240" ry="160" fill="#16463f" />
      <ellipse cx="270" cy="360" rx="210" ry="12" fill="#000" opacity=".18" />
      {/* crane */}
      <line x1="410" y1="352" x2="410" y2="70" stroke={C.sun} strokeWidth="8" />
      <line x1="300" y1="78" x2="470" y2="78" stroke={C.sun} strokeWidth="7" />
      <path d="M410 70 L300 78 M410 70 L470 78" stroke={C.sun} strokeWidth="3" />
      <line x1="330" y1="78" x2="330" y2="132" stroke="#9fb3bb" strokeWidth="2" />
      <rect x="318" y="132" width="24" height="16" rx="3" fill={C.coral} />
      {/* tower */}
      <rect x="230" y="110" width="150" height="242" rx="8" fill="#e8f4f1" />
      <rect x="230" y="110" width="150" height="34" rx="8" fill={C.teal} opacity=".25" />
      {Array.from({ length: 6 }).map((_, row) => Array.from({ length: 4 }).map((__, col) => (
        <rect key={`${row}-${col}`} x={244 + col * 34} y={156 + row * 30} width="22" height="18" rx="3"
          fill={row < 2 ? "#bfe9df" : C.white} stroke={C.line} />
      )))}
      <rect x="290" y="316" width="30" height="36" rx="3" fill={C.tealDark} />
      {/* scaffold on the unfinished top */}
      <path d="M230 110 V80 H380 V110" stroke="#9fb3bb" strokeWidth="3" fill="none" strokeDasharray="6 5" />
      {/* builder */}
      <Person x={140} y={208} s={1.35} shirt={C.coral} skin={C.skin[1]} hair={C.hair[0]}>
        <rect x="14" y="30" width="20" height="26" rx="3" fill={C.white} stroke={C.line} transform="rotate(-8 24 43)" />
      </Person>
      <path d="M121 216 C122 196 158 196 159 216 Z" fill={C.sun} />
      <rect x="116" y="214" width="48" height="6" rx="3" fill="#d9a51f" />
      <Tag x={160} y={150} text="3 new site visit requests" color={C.tealDark} />
      <Tag x={110} y={182} text="Buyer interest nearby" color="#8a5a00" />
    </svg>
  );
}

export function EnquiriesScene() {
  const card = (y: number, name: string, status: string, colour: string) => (
    <g transform={`translate(112 ${y})`}>
      <rect width="104" height="30" rx="8" fill={C.white} stroke={C.line} />
      <circle cx="14" cy="15" r="7" fill={C.tealSoft} />
      <rect x="27" y="8" width="38" height="6" rx="3" fill={C.ink} />
      <rect x="27" y="18" width="26" height="5" rx="2.5" fill={C.line} />
      <rect x="68" y="9" width="30" height="12" rx="6" fill={colour} />
      <text x="83" y="18" textAnchor="middle" fontSize="6.5" fontWeight="700" fill={C.white} fontFamily="Inter, sans-serif">{status}</text>
      <title>{name}</title>
    </g>
  );
  return (
    <Frame bg={C.tealSoft}>
      {card(42, "Visit", "New", C.coral)}
      {card(80, "Visit", "Booked", C.teal)}
      {card(118, "Question", "Replied", C.purple)}
      <Person x={60} y={46} shirt={C.tealDark} skin={C.skin[0]} long hair={C.hair[1]}>
        <rect x="14" y="30" width="7" height="26" rx="3.5" fill={C.tealDark} transform="rotate(-55 17 32)" />
      </Person>
    </Frame>
  );
}

export function DemandScene() {
  return (
    <Frame bg={C.sunSoft}>
      <g transform="translate(44 30)">
        <rect width="160" height="118" rx="12" fill={C.white} stroke={C.line} />
        <path d="M8 20 L64 14 L72 56 L16 62 Z" fill="#fde2c8" stroke={C.white} strokeWidth="2" />
        <path d="M64 14 L150 18 L152 54 L72 56 Z" fill="#fbb98a" stroke={C.white} strokeWidth="2" />
        <path d="M16 62 L72 56 L80 108 L12 104 Z" fill="#fde2c8" stroke={C.white} strokeWidth="2" />
        <path d="M72 56 L152 54 L154 108 L80 108 Z" fill={C.coral} stroke={C.white} strokeWidth="2" />
        {[[110, 80], [124, 70], [100, 92], [132, 90], [96, 36]].map(([x, y]) => <circle key={`${x}${y}`} cx={x} cy={y} r="5" fill={C.ink} stroke={C.white} strokeWidth="2" />)}
      </g>
      <Tag x={120} y={160} text="Where buyers are looking" color="#8a5a00" />
    </Frame>
  );
}

export function ListingScene() {
  return (
    <Frame bg={C.mint}>
      <g transform="translate(58 26)">
        <rect width="124" height="130" rx="12" fill={C.white} stroke={C.line} />
        <rect x="10" y="10" width="104" height="46" rx="8" fill="#b9d8d2" />
        <path d="M18 56 L44 28 L58 42 L74 22 L106 56 Z" fill="#8fc4b8" />
        <rect x="12" y="66" width="62" height="8" rx="4" fill={C.ink} />
        {["2 BHK", "3 BHK"].map((t, i) => (
          <g key={t} transform={`translate(${12 + i * 44} 82)`}>
            <rect width="38" height="14" rx="7" fill={C.tealSoft} />
            <text x="19" y="10" textAnchor="middle" fontSize="7" fontWeight="700" fill={C.tealDark} fontFamily="Inter, sans-serif">{t}</text>
          </g>
        ))}
        <text x="12" y="118" fontSize="8.5" fontWeight="700" fill={C.ink} fontFamily="Inter, sans-serif">Live for buyers</text>
        <rect x="80" y="108" width="32" height="14" rx="7" fill={C.teal} />
        <circle cx="105" cy="115" r="5" fill={C.white} />
      </g>
    </Frame>
  );
}

export function CampaignScene() {
  return (
    <Frame bg={C.coralSoft}>
      <g transform="translate(90 22)">
        <rect width="70" height="136" rx="14" fill={C.ink} />
        <rect x="6" y="12" width="58" height="112" rx="8" fill={C.white} />
        <rect x="12" y="20" width="46" height="38" rx="6" fill="#b9d8d2" />
        <rect x="12" y="64" width="40" height="6" rx="3" fill={C.ink} />
        <rect x="12" y="75" width="30" height="5" rx="2.5" fill={C.line} />
        <rect x="12" y="104" width="46" height="12" rx="6" fill={C.coral} />
      </g>
      <g transform="translate(176 54)">
        <circle r="16" fill={C.white} stroke={C.line} />
        <path d="M-6 -2 L-6 4 L-2 4 L6 9 L6 -9 L-2 -4 L-6 -4 Z" fill={C.coral} />
      </g>
      <Tag x={62} y={70} text="Draft" color={C.ink} />
      <Tag x={60} y={98} text="Live" color={C.green} />
    </Frame>
  );
}

export function PartnerScene() {
  return (
    <Frame bg={C.sky}>
      <Person x={84} y={44} shirt={C.blue} skin={C.skin[0]} />
      <Person x={156} y={44} shirt={C.teal} skin={C.skin[2]} long hair={C.hair[0]} />
      {/* arms meeting in a handshake */}
      <rect x="96" y="96" width="26" height="7" rx="3.5" fill={C.blue} transform="rotate(-18 96 99)" />
      <rect x="118" y="88" width="26" height="7" rx="3.5" fill={C.teal} transform="rotate(18 144 92)" />
      <ellipse cx="120" cy="90" rx="8" ry="6" fill={C.skin[1]} />
      <Tag x={120} y={150} text="Referral logged with consent" color={C.tealDark} />
    </Frame>
  );
}

export function ConsentScene() {
  return (
    <Frame bg={C.tealSoft}>
      <path d="M120 30 L168 48 V92 C168 124 146 144 120 154 C94 144 72 124 72 92 V48 Z" fill={C.white} stroke={C.teal} strokeWidth="4" />
      <path d="M100 92 L114 106 L142 76" stroke={C.teal} strokeWidth="8" fill="none" strokeLinecap="round" strokeLinejoin="round" />
      <Tag x={120} y={168} text="Buyer said yes to contact" color={C.tealDark} />
    </Frame>
  );
}

/** The builder workspace, as a picture: requests by stage and a demand map. */
export function DashboardPreview() {
  const col = (x: number, title: string, colour: string, n: number) => (
    <g transform={`translate(${x} 70)`}>
      <text x="0" y="0" fontSize="11" fontWeight="800" fill={C.ink} fontFamily="Inter, sans-serif">{title}</text>
      <rect x="0" y="8" width="120" height="4" rx="2" fill={colour} />
      {Array.from({ length: n }).map((_, i) => (
        <g key={i} transform={`translate(0 ${22 + i * 52})`}>
          <rect width="120" height="44" rx="9" fill={C.white} stroke={C.line} />
          <circle cx="16" cy="16" r="7" fill={C.tealSoft} />
          <rect x="30" y="10" width="56" height="7" rx="3.5" fill={C.ink} />
          <rect x="30" y="22" width="40" height="6" rx="3" fill={C.line} />
          <rect x="10" y="32" width="70" height="5" rx="2.5" fill={C.line} />
        </g>
      ))}
    </g>
  );
  return (
    <svg viewBox="0 0 640 400" className="illo illo-wide" aria-hidden="true" focusable="false">
      <rect width="640" height="400" rx="18" fill="#f4f6f7" />
      <rect x="0" y="0" width="640" height="44" rx="18" fill={C.white} />
      <rect x="0" y="26" width="640" height="18" fill={C.white} />
      <circle cx="26" cy="22" r="10" fill={C.teal} />
      {["Enquiries", "Portfolio", "Campaigns", "Buyer demand", "Leads"].map((t, i) => (
        <text key={t} x={52 + i * 86} y="27" fontSize="11" fontWeight={i === 0 ? 800 : 600} fill={i === 0 ? C.tealDark : "#7b8a92"} fontFamily="Inter, sans-serif">{t}</text>
      ))}
      {col(24, "New", C.coral, 3)}
      {col(158, "Visit booked", C.teal, 2)}
      {col(292, "Visited", C.purple, 1)}
      <g transform="translate(430 62)">
        <rect width="190" height="316" rx="14" fill={C.white} stroke={C.line} />
        <text x="14" y="24" fontSize="11" fontWeight="800" fill={C.ink} fontFamily="Inter, sans-serif">Buyer demand</text>
        <path d="M14 40 L90 34 L98 98 L20 104 Z" fill="#fde2c8" stroke={C.white} strokeWidth="2" />
        <path d="M90 34 L176 38 L178 96 L98 98 Z" fill={C.coral} stroke={C.white} strokeWidth="2" />
        <path d="M20 104 L98 98 L104 166 L16 162 Z" fill="#fbb98a" stroke={C.white} strokeWidth="2" />
        <path d="M98 98 L178 96 L178 166 L104 166 Z" fill="#fde2c8" stroke={C.white} strokeWidth="2" />
        {[[130, 66], [150, 74], [60, 130], [140, 120]].map(([x, y]) => <circle key={`${x}${y}`} cx={x} cy={y} r="5" fill={C.ink} stroke={C.white} strokeWidth="2" />)}
        {[0, 1, 2].map((i) => (
          <g key={i} transform={`translate(14 ${188 + i * 36})`}>
            <rect width="80" height="7" rx="3.5" fill={C.ink} opacity=".8" />
            <rect y="13" width={[150, 110, 70][i]} height="8" rx="4" fill={[C.coral, "#fbb98a", "#fde2c8"][i]} />
          </g>
        ))}
        <rect x="14" y="290" width="162" height="14" rx="7" fill={C.teal} />
      </g>
    </svg>
  );
}

export function BuilderStepAccount() {
  return (
    <svg viewBox="0 0 160 110" className="illo illo-step" aria-hidden="true">
      <rect x="30" y="10" width="100" height="90" rx="12" fill={C.white} stroke={C.line} />
      <circle cx="80" cy="36" r="13" fill={C.tealSoft} />
      <path d="M71 34 C71 24 89 24 89 34 Z" fill={C.sun} />
      <rect x="46" y="58" width="68" height="9" rx="4.5" fill={C.line} />
      <rect x="46" y="74" width="68" height="12" rx="6" fill={C.teal} />
    </svg>
  );
}

export function BuilderStepList() {
  return (
    <svg viewBox="0 0 160 110" className="illo illo-step" aria-hidden="true">
      <rect x="30" y="10" width="100" height="90" rx="12" fill={C.white} stroke={C.line} />
      <rect x="40" y="20" width="80" height="34" rx="7" fill="#b9d8d2" />
      <rect x="40" y="62" width="50" height="8" rx="4" fill={C.ink} />
      <rect x="40" y="78" width="30" height="12" rx="6" fill={C.tealSoft} />
      <rect x="96" y="78" width="24" height="12" rx="6" fill={C.teal} />
    </svg>
  );
}

export function BuilderStepReply() {
  return (
    <svg viewBox="0 0 160 110" className="illo illo-step" aria-hidden="true">
      <rect x="16" y="16" width="86" height="34" rx="12" fill={C.white} stroke={C.line} />
      <rect x="26" y="26" width="58" height="6" rx="3" fill={C.ink} />
      <rect x="26" y="37" width="40" height="5" rx="2.5" fill={C.line} />
      <rect x="58" y="60" width="86" height="34" rx="12" fill={C.teal} />
      <rect x="68" y="70" width="58" height="6" rx="3" fill={C.white} />
      <rect x="68" y="81" width="40" height="5" rx="2.5" fill="#bfe9df" />
    </svg>
  );
}
