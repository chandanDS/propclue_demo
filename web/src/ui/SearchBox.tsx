import { useEffect, useId, useRef, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { api, type SearchHit } from "../api";
import { LEVEL_NAME } from "../format";
import { useAuth } from "../lib/auth";
import { http } from "../lib/http";

interface Props { onPick: (hit: SearchHit) => void }

export function SearchBox({ onPick }: Props) {
  const { user } = useAuth();
  const [text, setText] = useState("");
  const [query, setQuery] = useState("");
  const [open, setOpen] = useState(false);
  const [active, setActive] = useState(0);
  const listId = useId();
  const input = useRef<HTMLInputElement>(null);

  useEffect(() => {
    const t = window.setTimeout(() => setQuery(text.trim()), 160);
    return () => window.clearTimeout(t);
  }, [text]);

  const results = useQuery({
    queryKey: ["search", query], queryFn: () => api.search(query),
    enabled: query.length >= 2, staleTime: 60_000, retry: 1,
  });
  const hits = query.length >= 2 ? results.data ?? [] : [];

  useEffect(() => setActive(0), [query]);
  useEffect(() => {
    const key = (e: KeyboardEvent) => {
      if (e.key === "/" && document.activeElement?.tagName !== "INPUT") { e.preventDefault(); input.current?.focus(); }
    };
    window.addEventListener("keydown", key);
    return () => window.removeEventListener("keydown", key);
  }, []);

  const pick = (hit: SearchHit) => {
    if (user?.role === "buyer" && (hit.kind === "locality" || hit.kind === "project")) {
      void http.post("/api/me/demand/selection", { kind: hit.kind, id: hit.id }).catch(() => {});
    }
    onPick(hit);
    setText(hit.name);
    setOpen(false);
    input.current?.blur();
  };

  return (
    <div className="search" role="search">
      <svg viewBox="0 0 24 24" aria-hidden="true"><circle cx="11" cy="11" r="7" /><path d="m20 20-3.5-3.5" /></svg>
      <input
        ref={input}
        type="search"
        value={text}
        placeholder="Search a state, district, locality or project"
        aria-label="Search the map"
        role="combobox"
        aria-expanded={open && query.length >= 2}
        aria-controls={listId}
        aria-activedescendant={open && hits[active] ? `${listId}-${active}` : undefined}
        autoComplete="off"
        onChange={(e) => { setText(e.target.value); setOpen(true); }}
        onFocus={() => setOpen(true)}
        onBlur={() => window.setTimeout(() => setOpen(false), 120)}
        onKeyDown={(e) => {
          if (e.key === "ArrowDown") { e.preventDefault(); setActive((a) => Math.min(a + 1, hits.length - 1)); }
          else if (e.key === "ArrowUp") { e.preventDefault(); setActive((a) => Math.max(a - 1, 0)); }
          else if (e.key === "Enter" && hits[active]) { e.preventDefault(); pick(hits[active]); }
          else if (e.key === "Escape") { setOpen(false); input.current?.blur(); }
        }}
      />
      {open && query.length >= 2 && (
        <ul className="results" id={listId} role="listbox">
          {hits.map((hit, i) => (
            <li key={`${hit.kind}-${hit.id}`} id={`${listId}-${i}`} role="option" aria-selected={i === active}
              className={i === active ? "active" : ""}
              onMouseDown={(e) => { e.preventDefault(); pick(hit); }} onMouseEnter={() => setActive(i)}>
              <span className="r-name">{hit.name}</span>
              <span className="r-hint">{LEVEL_NAME[hit.kind]}{hit.hint ? ` · ${hit.hint}` : ""}</span>
            </li>
          ))}
          {results.isFetching && hits.length === 0 && <li className="empty" role="status">Finding places…</li>}
          {results.isError && <li className="empty" role="alert">Search is unavailable right now. <button type="button" onMouseDown={(e) => e.preventDefault()} onClick={() => void results.refetch()}>Try again</button></li>}
          {!results.isFetching && !results.isError && hits.length === 0 && <li className="empty">Nothing matches "{query}". Try a district or locality name.</li>}
        </ul>
      )}
    </div>
  );
}
