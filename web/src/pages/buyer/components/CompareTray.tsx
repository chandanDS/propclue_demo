// The compare tray: a bar at the bottom of the page while projects are waiting to be compared.
import { Link } from "react-router";
import { useQuery } from "@tanstack/react-query";
import { http } from "../../../lib/http";
import { LIVE_LISTINGS } from "../../../lib/listingFreshness";
import { TRAY_MAX, useTray } from "./data";

interface Head { id: number; name: string; photo: string | null }

export function useTrayHeads(ids: number[]) {
  return useQuery({
    ...LIVE_LISTINGS,
    queryKey: ["compare", "projects", ids.join(",")],
    queryFn: () => http.get<{ projects: Head[] }>(`/api/compare/projects?ids=${ids.join(",")}`),
    enabled: ids.length > 0,
  });
}

export function CompareTray() {
  const { tray, toggle, clear } = useTray();
  const heads = useTrayHeads(tray);
  if (!tray.length) return null;
  const byId = new Map((heads.data?.projects ?? []).map((p) => [p.id, p]));
  return (
    <div className="b-tray" role="region" aria-label="Projects to compare">
      <div className="b-tray-inner">
        <div className="b-tray-items">
          {tray.map((id) => {
            const p = byId.get(id);
            return (
              <span key={id} className="b-tray-item">
                {p?.photo ? <img src={p.photo} alt="" referrerPolicy="no-referrer" /> : <i />}
                <span>{p?.name ?? (heads.isPending ? "Loading" : "No longer available")}</span>
                <button type="button" aria-label={`Remove ${p?.name ?? "project"} from compare`} onClick={() => toggle(id)}>×</button>
              </span>
            );
          })}
          {tray.length < TRAY_MAX && <span className="b-tray-slot">{TRAY_MAX - tray.length} more can go here</span>}
        </div>
        <div className="b-tray-actions">
          <button type="button" className="link-button" onClick={clear}>Clear</button>
          {tray.length >= 2
            ? <Link className="btn btn-primary btn-md" to={`/compare?projects=${tray.join(",")}`}>Compare {tray.length} projects</Link>
            : <span className="b-tray-hint">Add one more to compare</span>}
        </div>
      </div>
    </div>
  );
}
