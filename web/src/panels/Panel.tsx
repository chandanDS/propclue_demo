import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useNavigate } from "react-router";
import { http } from "../lib/http";
import { Button, useToast } from "../ui/kit";
import { AREA_TRAY_MAX, readAreaTray, useBuyerAction, writeAreaTray } from "../pages/buyer/components/data";
import { LIVE_LISTINGS } from "../lib/listingFreshness";
import { api, type Crumb, type Field, type LocalityDetail, type PlaceDetail, type ProjectDetail } from "../api";
import { count, fieldText, km, LEVEL_NAME, rupees } from "../format";
import type { Selection } from "../map/MapView";
import type { Amenity } from "../lib/profile";
import { AreaFit, Fit } from "./Fit";
import { Disclaimer } from "../pages/Legal";
import { ProjectHero } from "./ProjectHero";
import { scoreHome } from "../lib/score";

interface Props {
  selection: Selection;
  onSelect: (selection: Selection, fly?: boolean) => void;
  onClose: () => void;
  amenities: Amenity[];
  onLinks: (fc: GeoJSON.FeatureCollection | null) => void;
  workplace?: { name: string; lat: number; lon: number } | null;
}

type FitProps = Pick<Props, "amenities" | "onLinks" | "workplace">;

const METHOD_LABEL: Record<string, string> = {
  measured: "Measured", derived: "Derived", estimated: "Estimated", builder: "From builder",
  unverified: "Unverified", sample: "Sample", generated: "Generated",
};

function useMethods() {
  return useQuery({ queryKey: ["methods"], queryFn: api.methods, staleTime: Infinity }).data ?? {};
}

function Method({ method }: { method: string | null }) {
  const methods = useMethods();
  if (!method) return null;
  return <span className={`method m-${method}`} title={methods[method] ?? method}>{METHOD_LABEL[method] ?? method}</span>;
}

function sourceNote(f: Field): string | undefined {
  if (!f.source) return undefined;
  return `Source: ${f.source}${f.as_of ? ` · as of ${f.as_of}` : ""}`;
}

function FieldRows({ fields, skip = [] }: { fields: Field[]; skip?: string[] }) {
  return (
    <dl className="fields">
      {fields.filter((f) => !skip.includes(f.key)).map((f) => {
        const text = fieldText(f.type, f.value, f.key);
        const link = typeof f.value === "string" && /^https?:\/\//.test(f.value) ? f.value : null;
        return (
          <div className={`row ${text ? "" : "na"}`} key={f.key} title={sourceNote(f)}>
            <dt>{f.label}</dt>
            <dd>
              {text ? (link ? <a href={link} target="_blank" rel="noreferrer">Open</a> : text) : "Not available"}
              {text && <Method method={f.method} />}
            </dd>
          </div>
        );
      })}
    </dl>
  );
}

function Crumbs({ chain, onSelect }: { chain: Crumb[]; onSelect: Props["onSelect"] }) {
  if (!chain.length) return null;
  return (
    <nav className="crumbs" aria-label="Where this is">
      {chain.map((c, i) => (
        <span key={c.id}>
          {i > 0 && <span className="sep" aria-hidden="true">›</span>}
          <button type="button" onClick={() => onSelect({ kind: c.level, id: c.id }, true)}>{c.name}</button>
        </span>
      ))}
    </nav>
  );
}

function Header({ eyebrow, name, chain, onSelect, onClose }: { eyebrow: string; name: string; chain: Crumb[] } & Pick<Props, "onSelect" | "onClose">) {
  return (
    <header className="panel-head">
      <div className="panel-top">
        <span className="eyebrow">{eyebrow}</span>
        <button type="button" className="icon-button" onClick={onClose} aria-label="Close panel">×</button>
      </div>
      <h2>{name}</h2>
      <Crumbs chain={chain} onSelect={onSelect} />
    </header>
  );
}

function Stat({ label, value, note }: { label: string; value: string | null; note?: string }) {
  return (
    <div className={`stat ${value ? "" : "na"} ${value && value.length > 22 ? "long" : ""}`}>
      <span>{label}</span>
      <b>{value ?? "Not available"}</b>
      {note && <small>{note}</small>}
    </div>
  );
}

function PlaceBody({ data, onSelect, fit }: { data: PlaceDetail; fit: FitProps } & Pick<Props, "onSelect">) {
  const c = data.counts;
  const price = data.median_locality_price_psf;
  const childLevel = { country: "states", state: "districts", district: "areas", corporation: "wards" }[data.level as string] ?? null;
  const people = data.fields.find((f) => f.key === "population")?.value as number | null;
  const deep = data.level === "ward" || data.level === "corporation";
  return (
    <>
      {data.attrs && Object.keys(data.attrs).length > 0 && (
        <p className="meta-line">
          {[data.attrs.ward_number && `Ward ${data.attrs.ward_number}`, data.attrs.zone && `${data.attrs.zone} zone`,
            data.attrs.assembly && `Assembly ${data.attrs.assembly}`].filter(Boolean).join(" · ")}
        </p>
      )}
      <div className="stats">
        {deep && <Stat label="Population" value={people ? count(people) : null} note={people ? "As given in the GBA ward map" : undefined} />}
        <Stat label="Localities" value={c.localities ? count(c.localities) : null} />
        <Stat label="Projects" value={c.projects ? count(c.projects) : null} />
        <Stat label="Metro stations" value={c.metro_stations ? count(c.metro_stations) : null} />
        <Stat label="Median locality price" value={price ? `${rupees(price.value)}/sq ft` : null}
          note={price ? `Generated estimate across ${price.localities} localities` : undefined} />
      </div>
      <section>
        <h3>Places nearby, counted</h3>
        <dl className="fields">
          {[["Schools", c.schools], ["Hospitals", c.hospitals], ["Malls", c.malls], ["Offices and tech parks", c.offices],
            ["Places to eat", c.dining], ["Parks", c.parks], ["Major road segments", c.major_roads]].map(([label, n]) => (
            <div className={`row ${n ? "" : "na"}`} key={label as string}>
              <dt>{label}</dt><dd>{n ? count(n as number) : "Not available"}{n ? <Method method="measured" /> : null}</dd>
            </div>
          ))}
        </dl>
        <p className="fine">From OpenStreetMap, inside the regions we have loaded so far.</p>
      </section>
      <section>
        <h3>{LEVEL_NAME[data.level]} facts</h3>
        <FieldRows fields={data.fields} skip={["name", "level", "parent", "boundary"]} />
      </section>
      {deep && data.lat != null && data.lon != null && data.level === "ward" && <AreaFit kind="place" id={data.id} name={data.name} {...fit} />}
      {deep && (data.localities?.length ?? 0) > 0 && (
        <section>
          <h3>Localities here</h3>
          <ul className="chips">
            {data.localities!.map((l) => (
              <li key={l.id}><button type="button" onClick={() => onSelect({ kind: "locality", id: l.id }, true)}>{l.name}</button></li>
            ))}
          </ul>
        </section>
      )}
      {deep && (data.projects?.length ?? 0) > 0 && (
        <section>
          <h3>Projects here</h3>
          <ul className="chips">
            {data.projects!.map((p) => (
              <li key={p.id}><button type="button" onClick={() => onSelect({ kind: "project", id: p.id }, true)}>{p.name}</button></li>
            ))}
          </ul>
        </section>
      )}
      {data.level === "ward" && <p className="fine">Boundary: GBA ward map, December 2025, published on OpenCity.</p>}
      {childLevel && data.children.length > 0 && (
        <section>
          <h3>{data.children.length} {childLevel}</h3>
          <ul className="chips">
            {data.children.map((child) => (
              <li key={child.id}><button type="button" onClick={() => onSelect({ kind: child.level, id: child.id }, true)}>{child.name}</button></li>
            ))}
          </ul>
        </section>
      )}
    </>
  );
}

const NEARBY_LABEL: Record<string, string> = {
  metro: "Metro station", school: "School", hospital: "Hospital", mall: "Mall", dining: "Places to eat", park: "Park",
  office: "Office or tech park", major_road: "Major road",
};

function ProjectBody({ data, fit }: { data: ProjectDetail; fit: FitProps }) {
  const scored = data.nearby ? scoreHome(Object.fromEntries(Object.entries(data.nearby.places).filter(([, v]) => v)) as never, fit.amenities) : null;
  const get = (k: string) => data.fields.find((f) => f.key === k);
  const nearby = data.nearby?.places ?? {};
  return (
    <>
      <ProjectHero pipelineId={data.id} score={scored?.score ?? null} />
      <div className="stats">
        <Stat label="Builder" value={fieldText("text", get("builder")?.value)} />
        <Stat label="RERA" value={fieldText("text", get("rera_number")?.value)} />
      </div>
      {data.lat != null && data.lon != null && <Fit lat={data.lat} lon={data.lon} {...fit} />}
      <section>
        <h3>Nearby</h3>
        <dl className="fields">
          {Object.entries(NEARBY_LABEL).map(([key, label]) => {
            const place = nearby[key];
            return (
              <div className={`row ${place ? "" : "na"}`} key={key}>
                <dt>{label}</dt>
                <dd>
                  {place ? <>{place.name || "Unnamed"} · {km(place.road_km ?? place.km)}{place.road_km != null ? " by road" : ""}{place.minutes ? ` · ${place.minutes} min` : ""}</> : "Not available"}
                  {place && <Method method={place.method === "routed" ? "derived" : "estimated"} />}
                </dd>
              </div>
            );
          })}
        </dl>
        <p className="fine">
          {data.nearby ? data.nearby.method : "Nearby places haven't been worked out for this project yet."}
        </p>
      </section>
      <section>
        <h3>Project facts</h3>
        <FieldRows fields={data.fields} skip={["name", "location", ...Object.keys(NEARBY_LABEL).map((k) => `nearest_${k}`)]} />
      </section>
      <Disclaimer />
    </>
  );
}

function AreaActions({ slug, name }: { slug: string; name: string }) {
  const navigate = useNavigate();
  const guard = useBuyerAction();
  const toast = useToast();
  const client = useQueryClient();
  const compare = () => {
    const now = readAreaTray().filter((s) => s !== slug);
    const next = [...now.slice(-(AREA_TRAY_MAX - 1)), slug];
    writeAreaTray(next);
    navigate(`/compare?areas=${next.map(encodeURIComponent).join(",")}`);
  };
  const save = () => guard(async () => {
    try {
      await http.put(`/api/me/saved-areas/${encodeURIComponent(slug)}`);
      toast(`Saved ${name} to your areas.`);
      client.invalidateQueries({ queryKey: ["saved"] });
    } catch (e) { toast((e as Error).message, "bad"); }
  });
  return (
    <div className="panel-actions">
      <Button tone="secondary" size="sm" onClick={compare}>Compare with other areas</Button>
      <Button tone="ghost" size="sm" onClick={save}>Save area</Button>
    </div>
  );
}

function LocalityBody({ data, onSelect, fit }: { data: LocalityDetail; fit: FitProps } & Pick<Props, "onSelect">) {
  const get = (k: string) => data.fields.find((f) => f.key === k);
  const price = get("price_psf")?.value as number | null;
  const yieldPct = get("rental_yield")?.value as number | null;
  const generated = data.fields.some((f) => f.method === "generated");
  return (
    <>
      {generated && <p className="notice">Most figures for this locality are generated estimates. Check them before you rely on them.</p>}
      {data.boundary && <p className="fine">Area on the map: {data.boundary.note}</p>}
      <AreaActions slug={data.id} name={data.name} />
      <div className="stats">
        <Stat label="Price per sq ft" value={price ? rupees(price) : null} />
        <Stat label="Rental yield" value={yieldPct ? `${yieldPct}%` : null} />
        <Stat label="Projects on PropClue" value={data.projects.length ? count(data.projects.length) : "None yet"} />
      </div>
      <AreaFit kind="locality" id={data.id} name={data.name} {...fit} />
      {data.projects.length > 0 && (
        <section>
          <h3>Projects here</h3>
          <ul className="chips">
            {data.projects.map((p) => (
              <li key={p.id}><button type="button" onClick={() => onSelect({ kind: "project", id: p.id }, true)}>{p.name}</button></li>
            ))}
          </ul>
        </section>
      )}
      <section>
        <h3>Locality facts</h3>
        <FieldRows fields={data.fields} skip={["name", "location"]} />
      </section>
      <Disclaimer />
    </>
  );
}

export function Panel({ selection, onSelect, onClose, amenities, onLinks, workplace }: Props) {
  const fit: FitProps = { amenities, onLinks, workplace };
  const { kind, id } = selection;
  const query = useQuery({
    ...(kind === "project" ? LIVE_LISTINGS : {}),
    queryKey: [kind, id],
    queryFn: (): Promise<PlaceDetail | LocalityDetail | ProjectDetail> =>
      kind === "project" ? api.project(id) : kind === "locality" ? api.locality(id) : api.place(id),
  });

  let body = null;
  if (query.isPending) body = <div className="skeleton" aria-label="Loading" />;
  else if (query.isError) body = <p className="notice error">{query.error.message}</p>;
  else {
    const data = query.data;
    const eyebrow = LEVEL_NAME[kind] ?? kind;
    body = (
      <>
        <Header eyebrow={eyebrow} name={data.name} chain={data.chain.filter((c) => c.id !== data.id)} onSelect={onSelect} onClose={onClose} />
        <div className="panel-body">
          {kind === "project" ? <ProjectBody data={data as ProjectDetail} fit={fit} />
            : kind === "locality" ? <LocalityBody data={data as LocalityDetail} onSelect={onSelect} fit={fit} />
              : <PlaceBody data={data as PlaceDetail} onSelect={onSelect} fit={fit} />}
        </div>
      </>
    );
  }
  return <aside className="panel" aria-live="polite">{body}</aside>;
}
