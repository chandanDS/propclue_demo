import { careState, type CareJob } from "../lib/care";

export function CareHistory({ jobs }: { jobs: CareJob[] }) {
  return <section className="stack tight"><h3>Assistance status</h3>
    {!jobs.length && <p className="muted small">No delivery or partner action has been requested yet.</p>}
    {jobs.map((job) => <div className="stack tight" key={job.id} style={{ padding: "10px 0", borderBottom: "1px solid var(--line-2)" }}>
      <b>{job.action.replaceAll("_", " ")} · {careState[job.state] ?? job.state}</b>
      <small>{job.channel}{job.scheduled_at && ` · Scheduled ${new Date(job.scheduled_at).toLocaleString("en-IN", { timeZone: "Asia/Kolkata" })} IST`}</small>
      {job.provider_id && <small>Provider reference: {job.provider_id}</small>}
      {job.result.pickup_at && <span>Pickup: {new Date(job.result.pickup_at).toLocaleString("en-IN", { timeZone: "Asia/Kolkata" })} IST</span>}
      {job.result.driver_name && <span>Driver: {job.result.driver_name}{job.result.driver_phone ? ` · ${job.result.driver_phone}` : ""}</span>}
      {(job.result.vehicle || job.result.plate) && <span>{job.result.vehicle} {job.result.plate}</span>}
      {job.last_error && <p className="error-note">{job.last_error}</p>}
      {job.materials.lines?.map((line, i) => <p key={i} className="small">{line}</p>)}
      {job.materials.links?.map((link) => <a className="link" key={link.url} href={link.url} target="_blank" rel="noreferrer">{link.label} ↗</a>)}
    </div>)}
  </section>;
}
