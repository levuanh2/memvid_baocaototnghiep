// V93-F3 (N9/P7): a linear, keyboard- and screen-reader-friendly view of the map. Same nodes in
// tree order with their levels (from the map record, so it works without the canvas); choosing a
// row selects that node on the map. ARIA tree pattern: one tab stop, arrows/Home/End move focus.
import { useMemo, useRef, useState } from "react";
import { conceptRows } from "../../utils/conceptList";

export default function ConceptList({ nodes, selectedId = null, onSelect }) {
  const rows = useMemo(() => conceptRows(nodes), [nodes]);
  const [focusId, setFocusId] = useState(null);
  const refs = useRef(new Map());
  const tabId = rows.some((r) => r.id === focusId) ? focusId
    : rows.some((r) => r.id === selectedId) ? selectedId
      : rows[0]?.id;

  if (!rows.length) return <p className="concept-list__empty text-small text-text-secondary">Sơ đồ chưa có khái niệm nào.</p>;

  const move = (index) => {
    const row = rows[Math.max(0, Math.min(rows.length - 1, index))];
    setFocusId(row.id);
    refs.current.get(row.id)?.focus();
  };
  const onKeyDown = (e, index, id) => {
    if (e.key === "ArrowDown") move(index + 1);
    else if (e.key === "ArrowUp") move(index - 1);
    else if (e.key === "Home") move(0);
    else if (e.key === "End") move(rows.length - 1);
    else if (e.key === "Enter" || e.key === " ") onSelect?.(id);
    else return;
    e.preventDefault();
  };

  return (
    <ul role="tree" aria-label="Danh sách khái niệm" className="concept-list">
      {rows.map((row, index) => (
        <li key={row.id} role="treeitem" ref={(el) => { if (el) refs.current.set(row.id, el); else refs.current.delete(row.id); }}
          aria-level={row.level} aria-posinset={row.posinset} aria-setsize={row.setsize}
          aria-expanded={row.hasChildren ? "true" : undefined}
          aria-selected={row.id === selectedId ? "true" : "false"}
          tabIndex={row.id === tabId ? 0 : -1}
          className={`concept-list__item${row.id === selectedId ? " is-selected" : ""}`}
          style={{ paddingInlineStart: `${10 + (row.level - 1) * 16}px` }}
          onFocus={() => setFocusId(row.id)}
          onKeyDown={(e) => onKeyDown(e, index, row.id)}
          onClick={() => { setFocusId(row.id); onSelect?.(row.id); }}>
          {row.title}
        </li>
      ))}
    </ul>
  );
}
