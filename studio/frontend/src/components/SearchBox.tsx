// Quick search over every team and player of both competitions (Cmd+K / Ctrl+K).
import { useEffect, useMemo, useRef, useState } from "react";
import { useNavigate } from "react-router-dom";
import { getJSON } from "../analysisApi";

type Item = { kind: "team" | "player"; comp: string; team: string; label: string; crest?: string;
  team_label?: string; license?: string; photo?: string; number?: string | null };

const norm = (s: string) => s.normalize("NFD").replace(/[\u0300-\u036f]/g, "").toLowerCase();

export default function SearchBox() {
  const [items, setItems] = useState<Item[]>([]);
  const [q, setQ] = useState("");
  const [open, setOpen] = useState(false);
  const [i, setI] = useState(0);
  const box = useRef<HTMLInputElement>(null);
  const nav = useNavigate();

  useEffect(() => { getJSON<{ items: Item[] }>("/api/analysis/search").then((d) => setItems(d.items)).catch(() => {}); }, []);
  useEffect(() => {
    const k = (e: KeyboardEvent) => {
      if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === "k") { e.preventDefault(); box.current?.focus(); setOpen(true); }
    };
    window.addEventListener("keydown", k);
    return () => window.removeEventListener("keydown", k);
  }, []);

  const hits = useMemo(() => {
    const t = norm(q.trim());
    if (t.length < 2) return [];
    return items.filter((x) => norm(`${x.label} ${x.team_label ?? ""}`).includes(t)).slice(0, 10);
  }, [q, items]);

  const go = (x: Item) => {
    const c = encodeURIComponent(x.comp), t = encodeURIComponent(x.team);
    nav(x.kind === "team"
      ? (x.team === "CASADEMONT ZARAGOZA" ? `/?comp=${c}` : `/competitors?comp=${c}&team=${t}`)
      : `/player/${x.license}?comp=${c}&team=${t}`);
    setQ(""); setOpen(false); box.current?.blur();
  };

  return (
    <div className="search">
      <label className="search-field">
        <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" aria-hidden="true">
          <circle cx="11" cy="11" r="7" /><path d="m20 20-3.5-3.5" /></svg>
        <input ref={box} type="search" value={q} placeholder="Search a team or a player" aria-label="Search a team or a player"
          onChange={(e) => { setQ(e.target.value); setOpen(true); setI(0); }} onFocus={() => setOpen(true)}
          onBlur={() => setTimeout(() => setOpen(false), 150)}
          onKeyDown={(e) => {
            if (e.key === "ArrowDown") { e.preventDefault(); setI((v) => Math.min(v + 1, hits.length - 1)); }
            if (e.key === "ArrowUp") { e.preventDefault(); setI((v) => Math.max(v - 1, 0)); }
            if (e.key === "Enter" && hits[i]) go(hits[i]);
            if (e.key === "Escape") { setOpen(false); box.current?.blur(); }
          }} />
        <kbd>⌘K</kbd>
      </label>
      {open && hits.length > 0 && (
        <ul className="search-pop" role="listbox">
          {hits.map((x, k) => (
            <li key={`${x.kind}-${x.comp}-${x.team}-${x.license ?? ""}`} role="option" aria-selected={k === i}
              className={k === i ? "on" : ""} onMouseDown={() => go(x)} onMouseEnter={() => setI(k)}>
              <img src={x.kind === "team" ? x.crest : x.photo} alt="" className={x.kind} />
              <div><b>{x.label}{x.number ? <span> #{x.number}</span> : null}</b>
                <small>{x.kind === "team" ? "Team" : x.team_label} · {x.comp}</small></div>
            </li>
          ))}
        </ul>)}
    </div>
  );
}
