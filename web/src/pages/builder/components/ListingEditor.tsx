// The listing editor from portfolio_editor.py: details, units and prices, amenities, banks, media
// and what buyers see. Supporting documents are stored for staff review.
import { useState } from "react";
import { http } from "../../../lib/http";
import { Button, Checkbox, Chip, Field, Input, Modal, Select, Tabs, Textarea } from "../../../ui/kit";
import { Meter } from "./bits";
import { useAct } from "./useAct";
import { ListingFiles } from "./ListingFiles";

export interface Unit { Configuration?: string; "Carpet area (sq ft)"?: number | null; "Price from (₹ L)"?: number | null; "Units available"?: number | null }
export interface ListingData {
  city?: string; latitude?: number | null; longitude?: number | null;
  name: string; type: string; stage: string; rera: string; possession: string; address: string; locality: string;
  land_acres: number | null; towers: number | null; floors: string; units_total: number | null; description: string;
  units: Unit[]; amenities: string[]; banks: string[]; maintenance: string; video_url: string; tour_url: string;
  show_price: boolean; take_visits: boolean; take_enquiries: boolean; featured: boolean;
  floor_plans?: string[]; model_3d?: string[]; brochure?: string[]; documents?: Record<string, string>;
  [key: string]: unknown;
}
export interface Listing {
  id: number; listing_id: number | null; name: string; status: string; data: ListingData; updated_at: string | null;
  photo_count: number; cover: string | null; photos: { thumb: string; label: string }[]; representative: boolean;
  score: number; missing: string[]; activity: { requests?: number; visits?: number; campaign?: number };
  review: { status: string; revision_id: number | null; note: string; reviewed_at: string | null;
    submitted_at: string | null; approved_at: string | null; live: boolean; has_approved_version: boolean; legacy_catalogue: boolean };
  document_files: Record<string, { name: string; url: string }>;
}
export interface ListingOptions { stages: string[]; types: string[]; amenities: string[]; banks: string[]; documents: string[]; configurations: string[] }

type Tab = "basics" | "units" | "amenities" | "photos" | "plans" | "documents" | "buyers";

/** Same completeness checks as the portfolio editor; supporting documents are stored. */
function completeness(d: ListingData, photos: number): [number, string[]] {
  const checks: [string, boolean][] = [
    ["Basics", !!(d.name && d.stage && d.locality)], ["RERA number", !!d.rera], ["Units and prices", !!d.units?.length],
    ["Amenities", (d.amenities?.length ?? 0) >= 3], ["Photos", photos >= 6], ["Floor plans", !!d.floor_plans?.length],
    ["3D model", !!d.model_3d?.length], ["Brochure", !!d.brochure?.length], ["RERA certificate", !!d.documents?.["RERA certificate"]],
  ];
  return [Math.round((100 * checks.filter((c) => c[1]).length) / checks.length), checks.filter((c) => !c[1]).map((c) => c[0])];
}

const num = (v: string) => (v === "" ? null : Number(v));

export function ListingEditor({ item, blank, options, onClose }: {
  item: Listing | null; blank: ListingData; options: ListingOptions; onClose: () => void;
}) {
  const [data, setData] = useState<ListingData>(() => ({ ...blank, ...(item?.data ?? {}) }));
  const [editingId, setEditingId] = useState<number | null>(item?.id ?? null);
  const [uploads, setUploads] = useState(false);
  const [uploadError, setUploadError] = useState("");
  const [tab, setTab] = useState<Tab>("basics");
  const { run, busy } = useAct([["builder", "listings"], ["builder", "portfolio"]]);
  const set = <K extends keyof ListingData>(key: K, value: ListingData[K]) => setData((d) => ({ ...d, [key]: value }));
  const toggle = (key: "amenities" | "banks", value: string) =>
    set(key, data[key].includes(value) ? data[key].filter((x) => x !== value) : [...data[key], value]);
  const setUnit = (i: number, key: keyof Unit, value: string) =>
    set("units", data.units.map((u, j) => (j === i ? { ...u, [key]: key === "Configuration" ? value : num(value) } : u)));
  const [score, missing] = completeness(data, (data.photos as string[] | undefined)?.length || item?.photo_count || 0);

  const save = async (submit: boolean) => {
    const body = { status: submit ? "Active" : "Draft", data };
    const ok = await run("save", () => editingId ? http.put(`/api/builder/listings/${editingId}`, body) : http.post("/api/builder/listings", body),
      submit ? `${data.name} submitted for PropClue review.` : `${data.name} saved. Buyer controls are updated.`);
    if (ok) onClose();
  };

  const fileSection = (kinds: string[]) => editingId
    ? <ListingFiles listingId={editingId} kinds={kinds} data={data} onChange={setData} onBusy={setUploads} disabled={uploads || !!busy} />
    : <div className="stack"><p>Save a draft with a project name before uploading files.</p>
      <Button disabled={!data.name.trim() || !!busy || uploads} onClick={async () => {
        setUploads(true); setUploadError("");
        try { const saved = await http.post<Listing>("/api/builder/listings", { status: "Draft", data }); setEditingId(saved.id); }
        catch (error) { setUploadError((error as Error).message); }
        finally { setUploads(false); }
      }}>Save draft to enable uploads</Button></div>;

  return (
    <Modal open wide title={item ? `Edit ${item.name}` : "Add a project"} onClose={onClose}
      footer={<>
        <Button tone="ghost" onClick={onClose}>Cancel</Button>
        <Button disabled={!data.name.trim() || !!uploads || !!busy} onClick={() => save(false)}>{tab === "buyers" ? "Save buyer controls" : "Save draft"}</Button>
        <Button tone="primary" busy={busy === "save"} disabled={!data.name.trim() || !!uploads} onClick={() => save(true)}>Submit for review</Button>
      </>}>
      <div className="stack">
        <p className="muted small">PropClue staff check your RERA number and documents before publishing. Buyers keep seeing the existing live version while you edit.</p>
        {item?.review.note && <p className="bw-files-note"><b>Staff note: </b>{item.review.note}</p>}
        <Tabs value={tab} onChange={setTab} tabs={[["basics", "Basics"], ["units", "Units and prices"], ["amenities", "Amenities"],
          ["photos", "Photos"], ["plans", "Floor plans and 3D"], ["documents", "Documents"], ["buyers", "What buyers see"]]} />

        {tab === "basics" && (
          <div className="stack">
            <div className="bw-grid2">
              <Field label="Project name"><Input value={data.name} maxLength={200} onChange={(e) => set("name", e.target.value)} /></Field>
              <Field label="Type"><Select options={options.types} value={data.type} onChange={(e) => set("type", e.target.value)} /></Field>
            </div>
            <div className="bw-grid3">
              <Field label="Stage"><Select options={options.stages} value={data.stage} onChange={(e) => set("stage", e.target.value)} /></Field>
              <Field label="Possession"><Input value={data.possession} placeholder="For example: Dec 2027" onChange={(e) => set("possession", e.target.value)} /></Field>
              <Field label="RERA number"><Input value={data.rera} onChange={(e) => set("rera", e.target.value)} /></Field>
            </div>
            <div className="bw-grid2">
              <Field label="Area"><Input value={data.locality} onChange={(e) => set("locality", e.target.value)} /></Field>
              <Field label="Site address"><Input value={data.address} onChange={(e) => set("address", e.target.value)} /></Field>
            </div>
            <Field label="City"><Input value={data.city ?? ""} onChange={(e) => set("city", e.target.value)} placeholder="For example: Bengaluru" /></Field>
            <div className="bw-grid2">
              <Field label="Map latitude (optional)" hint="Provide both coordinates for the actual project location. New projects need a location to appear on the map.">
                <Input type="number" min={-90} max={90} step="any" value={data.latitude ?? ""} onChange={(e) => set("latitude", num(e.target.value))} /></Field>
              <Field label="Map longitude (optional)"><Input type="number" min={-180} max={180} step="any" value={data.longitude ?? ""} onChange={(e) => set("longitude", num(e.target.value))} /></Field>
            </div>
            <div className="bw-grid4">
              <Field label="Land (acres)"><Input type="number" min={0} step={0.5} value={data.land_acres ?? ""} onChange={(e) => set("land_acres", num(e.target.value))} /></Field>
              <Field label="Towers"><Input type="number" min={0} value={data.towers ?? ""} onChange={(e) => set("towers", num(e.target.value))} /></Field>
              <Field label="Floors"><Input value={data.floors} placeholder="G + 22" onChange={(e) => set("floors", e.target.value)} /></Field>
              <Field label="Total units"><Input type="number" min={0} value={data.units_total ?? ""} onChange={(e) => set("units_total", num(e.target.value))} /></Field>
            </div>
            <Field label="About the project"><Textarea rows={4} maxLength={2000} value={data.description}
              placeholder="What makes it a good home: the layout, the views, the neighbourhood." onChange={(e) => set("description", e.target.value)} /></Field>
          </div>
        )}

        {tab === "units" && (
          <div className="stack">
            <p className="muted small">One row per unit type.</p>
            <div className="table-wrap">
              <table className="table bw-units">
                <thead><tr><th>Configuration</th><th>Carpet area (sq ft)</th><th>Price from (₹ L)</th><th>Units available</th><th><span className="bw-sr">Remove</span></th></tr></thead>
                <tbody>
                  {data.units.map((u, i) => (
                    <tr key={i}>
                      <td><Select aria-label="Configuration" options={options.configurations} value={u.Configuration ?? "2 BHK"} onChange={(e) => setUnit(i, "Configuration", e.target.value)} /></td>
                      <td><Input aria-label="Carpet area" type="number" min={0} value={u["Carpet area (sq ft)"] ?? ""} onChange={(e) => setUnit(i, "Carpet area (sq ft)", e.target.value)} /></td>
                      <td><Input aria-label="Price from in lakhs" type="number" min={0} value={u["Price from (₹ L)"] ?? ""} onChange={(e) => setUnit(i, "Price from (₹ L)", e.target.value)} /></td>
                      <td><Input aria-label="Units available" type="number" min={0} value={u["Units available"] ?? ""} onChange={(e) => setUnit(i, "Units available", e.target.value)} /></td>
                      <td><Button size="sm" tone="ghost" aria-label="Remove this row" onClick={() => set("units", data.units.filter((_, j) => j !== i))}>Remove</Button></td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            <div><Button size="sm" onClick={() => set("units", [...data.units, { Configuration: "2 BHK" }])}>Add a unit type</Button></div>
            <Field label="Maintenance per sq ft each month"><Input value={data.maintenance} placeholder="₹4" onChange={(e) => set("maintenance", e.target.value)} /></Field>
          </div>
        )}

        {tab === "amenities" && (
          <div className="stack">
            <Field label="Amenities"><div className="chips-row">
              {[...new Set([...options.amenities, ...data.amenities])].sort().map((a) => <Chip key={a} on={data.amenities.includes(a)} onClick={() => toggle("amenities", a)}>{a}</Chip>)}
            </div></Field>
            <Field label="Banks that have approved the project"><div className="chips-row">
              {[...new Set([...options.banks, ...data.banks])].sort().map((b) => <Chip key={b} on={data.banks.includes(b)} onClick={() => toggle("banks", b)}>{b}</Chip>)}
            </div></Field>
          </div>
        )}

        {tab === "photos" && (
          <div className="stack">
            {item?.photos.length ? (
              <>
                <p className="muted small">{item.photo_count} photos are on the project page now{item.representative ? ". These are representative photos, not taken at this project" : ""}.</p>
                <div className="bw-thumbs">{item.photos.map((p, i) => <figure key={i}><img src={p.thumb} alt={p.label} loading="lazy" /><figcaption>{p.label}</figcaption></figure>)}</div>
              </>
            ) : <p className="muted small">No photos on the project page yet.</p>}
            {fileSection(["photos"])}
          </div>
        )}

        {tab === "plans" && (
          <div className="stack">
            {fileSection(["floor_plans", "model_3d"])}
            <div className="bw-grid2">
              <Field label="Walkthrough video link"><Input value={data.video_url} placeholder="YouTube or Vimeo link" onChange={(e) => set("video_url", e.target.value)} /></Field>
              <Field label="Virtual tour link"><Input value={data.tour_url} placeholder="Matterport or similar" onChange={(e) => set("tour_url", e.target.value)} /></Field>
            </div>

          </div>
        )}

        {tab === "documents" && <div className="stack">
          <p className="muted small">A RERA certificate is required for review. Approved files become available to buyers.</p>
          {fileSection(["brochure", ...options.documents])}
        </div>}

        {tab === "buyers" && (
          <div className="stack">
            <p className="muted small">These three buyer switches take effect as soon as you save. Listing details still need staff approval before publishing. You can hide the whole listing from your portfolio.</p>
            <div className="bw-grid2">
              <Checkbox label="Show prices" checked={data.show_price} onChange={(e) => set("show_price", e.target.checked)} />
              <Checkbox label="Take site visit requests" checked={data.take_visits} onChange={(e) => set("take_visits", e.target.checked)} />
              <Checkbox label="Take enquiries" checked={data.take_enquiries} onChange={(e) => set("take_enquiries", e.target.checked)} />
              <Checkbox label="Feature this project" checked={data.featured} onChange={(e) => set("featured", e.target.checked)} />
            </div>
          </div>
        )}

        <div className="bw-complete">
          <Meter pct={score} />
          <small className="muted">{missing.length ? `Still to add: ${missing.join(", ").toLowerCase()}.` : "Everything is in."}</small>
        </div>
        {uploadError && <p className="error-note" role="alert">{uploadError}</p>}
        <p className="muted small">Files are stored privately. Save your draft to retain the file selections, then submit for review to publish them. Uploads remain in this listing’s file library for reuse.</p>
      </div>
    </Modal>
  );
}
