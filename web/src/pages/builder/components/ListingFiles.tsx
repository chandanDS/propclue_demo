import { useEffect, useState } from "react";
import { http } from "../../../lib/http";
import { Button, Field } from "../../../ui/kit";
import type { ListingData } from "./ListingEditor";

interface Asset { id: string; name: string; url: string; kind: string; size: number; content_type: string }
const MEDIA = ["photos", "floor_plans", "brochure", "model_3d"];
const LABELS: Record<string, string> = { photos: "Photos", floor_plans: "Floor plans", brochure: "Brochures", model_3d: "3D models" };
const ACCEPT: Record<string, string> = { photos: ".jpg,.jpeg,.png,.webp", brochure: ".pdf", model_3d: ".glb,.gltf" };

export function ListingFiles({ listingId, kinds, data, onChange, onBusy, disabled }: {
  listingId: number; kinds: string[]; data: ListingData;
  onChange: React.Dispatch<React.SetStateAction<ListingData>>; onBusy: (busy: boolean) => void; disabled?: boolean;
}) {
  const [assets, setAssets] = useState<Asset[]>([]);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  useEffect(() => { let live = true;
    http.get<{ items: Asset[] }>(`/api/builder/listings/${listingId}/assets`)
      .then((r) => { if (live) setAssets(r.items); }).catch((e: Error) => { if (live) setError(e.message); });
    return () => { live = false; };
  }, [listingId]);
  const selected = (a: Asset) => MEDIA.includes(a.kind)
    ? ((data[a.kind] as string[] | undefined) ?? []).includes(a.url) : data.documents?.[a.kind] === a.url;
  const choose = (a: Asset, attach: boolean) => onChange((d) => {
    if (MEDIA.includes(a.kind)) {
      const urls = ((d[a.kind] as string[] | undefined) ?? []).filter((u) => u !== a.url);
      return { ...d, [a.kind]: attach ? [...urls, a.url] : urls };
    }
    const docs = { ...d.documents };
    if (attach) docs[a.kind] = a.url; else if (docs[a.kind] === a.url) delete docs[a.kind];
    return { ...d, documents: docs };
  });
  const task = async (action: () => Promise<void>) => {
    setBusy(true); onBusy(true); setError("");
    try { await action(); } catch (e) { setError((e as Error).message); }
    finally { setBusy(false); onBusy(false); }
  };
  return <div className="stack">
    <p className="muted small">Up to 25 MB per file. Photos: JPEG, PNG, WebP. Plans and documents: images or PDF. Brochures: PDF. Models: GLB or self-contained glTF 2.0 (embedded textures and buffers).</p>
    {kinds.map((kind) => <div key={kind} className="stack tight">
      <Field label={LABELS[kind] ?? kind}>
        <input className="input" type="file" multiple={MEDIA.includes(kind)} disabled={busy || disabled}
          accept={ACCEPT[kind] ?? ".jpg,.jpeg,.png,.webp,.pdf"} onChange={(e) => {
            const files = Array.from(e.target.files ?? []); e.target.value = "";
            void task(async () => {
              for (const file of files) {
                if (!file.size || file.size > 25 * 1024 * 1024) throw new Error(`${file.name}: choose a non-empty file up to 25 MB.`);
                const form = new FormData(); form.append("kind", kind); form.append("file", file);
                const asset = await http.post<Asset>(`/api/builder/listings/${listingId}/assets`, form);
                setAssets((old) => [...old, asset]); choose(asset, true);
              }
            });
          }} />
      </Field>
      {assets.filter((a) => a.kind === kind).map((a) => <div className="bw-row" key={a.id}>
        <a className="link" href={a.url} target="_blank" rel="noreferrer">{a.name} ↗</a>
        <small>{(a.size / 1024 / 1024).toFixed(2)} MB</small>
        <Button size="sm" tone="ghost" disabled={busy || disabled} onClick={() => choose(a, !selected(a))}>
          {selected(a) ? "Remove from draft" : "Use in draft"}</Button>
        <Button size="sm" tone="ghost" disabled={busy || disabled} onClick={() => void task(async () => {
          await http.del(`/api/builder/listings/${listingId}/assets/${a.id}`);
          choose(a, false); setAssets((old) => old.filter((v) => v.id !== a.id));
        })}>Delete file</Button>
      </div>)}
      {!MEDIA.includes(kind) && data.documents?.[kind]?.startsWith("/api/listing-documents/") && <div className="bw-row">
        <a className="link" href={data.documents[kind]} target="_blank" rel="noreferrer">Previously uploaded document ↗</a>
        <Button size="sm" tone="ghost" disabled={busy || disabled} onClick={() => onChange((d) => {
          const docs = { ...d.documents }; delete docs[kind]; return { ...d, documents: docs };
        })}>Remove from draft</Button>
      </div>}
    </div>)}
    {busy && <p role="status">Saving files…</p>}
    {error && <p className="error-note" role="alert">{error}</p>}
  </div>;
}
