import { createElement, useEffect, useRef, useState } from "react";
import type { ListingDetail } from "./data";
import { Button, Empty } from "../../../ui/kit";

async function loadViewer() {
  const { ModelViewerElement } = await import("@google/model-viewer");
  ModelViewerElement.dracoDecoderLocation = "/model-decoders/draco/";
  ModelViewerElement.ktx2TranscoderLocation = "/model-decoders/basis/";
  ModelViewerElement.meshoptDecoderLocation = "/model-decoders/meshopt_decoder.js";
}

export default function BuilderModel({ listing }: { listing: ListingDetail }) {
  const models = listing.media?.model_3d ?? [];
  const [index, setIndex] = useState(0);
  const [ready, setReady] = useState(false);
  const [error, setError] = useState("");
  const ref = useRef<HTMLElement>(null);
  const url = models[Math.min(index, models.length - 1)];
  useEffect(() => {
    if (!url) return;
    let active = true;
    loadViewer().then(() => { if (active) setReady(true); })
      .catch(() => { if (active) setError("The 3D viewer could not load. Try refreshing the page."); });
    return () => { active = false; };
  }, [url]);
  useEffect(() => {
    const node = ref.current;
    if (!node) return;
    const fail = () => setError("The builder model could not load. Try again or download the file below.");
    node.addEventListener("error", fail);
    return () => node.removeEventListener("error", fail);
  }, [url, ready, error]);
  if (!url) return <Empty title="3D model not available">The builder has not published a 3D model for this project.</Empty>;
  return <div className="stack">
    <p className="b-label">Builder-supplied 3D model for {listing.name}</p>
    {models.length > 1 && <label>Choose model <select className="input" value={index} onChange={(e) => { setIndex(Number(e.target.value)); setError(""); }}>
      {models.map((_, i) => <option key={i} value={i}>{listing.media_files?.model_3d?.find((f) => f.url === models[i])?.name ?? `Model ${i + 1}`}</option>)}
    </select></label>}
    {error ? <p role="alert" className="error-note">{error}</p> : ready
      ? createElement("model-viewer", { ref, src: `${url}/content`, alt: `Builder model of ${listing.name}`,
          "camera-controls": "", "touch-action": "pan-y", "shadow-intensity": "1",
          style: { width: "100%", height: "480px", background: "#f4f1ec", borderRadius: "12px" } })
      : <p role="status">Loading 3D viewer…</p>}
    {error && <Button onClick={() => { setError(""); setReady(false); loadViewer().then(() => setReady(true)).catch(() => setError("The viewer is unavailable.")); }}>Retry</Button>}
    <a className="link" href={url} target="_blank" rel="noreferrer">Download builder model ↗</a>
    <p className="fine">Drag to rotate; scroll or pinch to zoom. This is the builder’s published model.</p>
  </div>;
}
