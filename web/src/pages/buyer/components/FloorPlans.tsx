import { useState } from "react";
import type { ListingDetail } from "./data";

export function FloorPlans({ listing }: { listing: ListingDetail }) {
  const files = listing.media_files?.floor_plans ?? [];
  return <section className="stack"><h3>Builder floor plans</h3>
    {files.length ? files.map((file, i) => <Plan key={file.url} file={file} number={i + 1} project={listing.name} />)
      : <p className="muted">Floor plans not available. The builder has not published them yet.</p>}
  </section>;
}

function Plan({ file, number, project }: { file: { url: string; name: string; content_type: string }; number: number; project: string }) {
  const [failed, setFailed] = useState(false);
  return <figure className="stack tight" style={{ margin: 0 }}>
    <figcaption><b>Floor plan {number}: {file.name}</b></figcaption>
    {file.content_type.startsWith("image/") && !failed && <a href={file.url} target="_blank" rel="noreferrer">
      <img src={`${file.url}/content`} alt={`Builder floor plan ${number} for ${project}`} loading="lazy"
        style={{ display: "block", maxWidth: "100%", maxHeight: "520px", objectFit: "contain" }} onError={() => setFailed(true)} />
    </a>}
    {file.content_type === "application/pdf" && <iframe className="b-frame" loading="lazy"
      src={`${file.url}/content`} title={`Builder floor plan ${number} for ${project}`} />}
    {failed && <p className="muted" role="status">The plan preview could not load. Try opening the file below.</p>}
    <a className="link" href={file.url} target="_blank" rel="noreferrer">Open or download {file.name} ↗</a>
  </figure>;
}
