// The side-by-side matrix for projects and areas, drawn from compare_ui.compare_rows on the API.
import type { ReactNode } from "react";
import type { MatrixSection } from "./data";

export function Matrix({ heads, sections, legend, generatedAll }: {
  heads: ReactNode[]; sections: MatrixSection[]; legend: ReactNode; generatedAll?: boolean;
}) {
  const columns = heads.length + 1;
  return (
    <>
      <div className="b-matrix-wrap">
        <table className="b-matrix">
          <thead>
            <tr><th scope="col">Side by side</th>{heads.map((h, i) => <th key={i} scope="col">{h}</th>)}</tr>
          </thead>
          <tbody>
            {sections.map((s) => (
              <SectionRows key={s.title} section={s} columns={columns} generated={generatedAll || s.generated} />
            ))}
          </tbody>
        </table>
      </div>
      <div className="b-legend">{legend}<span><i style={{ background: "var(--na-soft)", border: "1px solid var(--na)" }} />Not available means we have no value yet.</span></div>
    </>
  );
}

function SectionRows({ section, columns, generated }: { section: MatrixSection; columns: number; generated?: boolean }) {
  return (
    <>
      <tr className="b-sec"><td colSpan={columns}>{section.title}{generated && <span className="b-label">Generated</span>}</td></tr>
      {section.rows.map((row) => (
        <tr key={row.label}>
          <th scope="row" style={{ fontWeight: 400 }}>
            <span className="b-row-label">{row.label}</span>
            {row.hint && <span className="b-row-hint">{row.hint}</span>}
          </th>
          {row.cells.map((cell, i) => (
            <td key={i}>
              <span className={["b-cell", cell.mark, cell.missing ? "missing" : ""].filter(Boolean).join(" ")}>
                {cell.text}
                {cell.mark === "best" && <span className="b-tag">{row.tag}</span>}
              </span>
            </td>
          ))}
        </tr>
      ))}
    </>
  );
}
