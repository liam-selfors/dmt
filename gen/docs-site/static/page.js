// Docs page script: tabs, the dictionary filter and the export button.

export function rowsHidden(rows, text) {
  const t = String(text).trim().toLowerCase();
  return rows.map(
    (row) =>
      !(t === "" || row.some((cell) => String(cell).toLowerCase().includes(t)))
  );
}

export function tabState(tabIds, clicked) {
  const activeId = tabIds.includes(clicked) ? clicked : tabIds[0];
  const active = {};
  const hidden = {};
  for (const id of tabIds) {
    active[id] = id === activeId;
    hidden[id] = id !== activeId;
  }
  return { active: active, hidden: hidden };
}

export function init(document) {
  const headers = Array.from(document.querySelectorAll(".dmt-tab-header"));
  const ids = headers.map((h) => h.getAttribute("data-tab"));
  headers.forEach((header) => {
    header.addEventListener("click", () => {
      const st = tabState(ids, header.getAttribute("data-tab"));
      headers.forEach((h) => {
        h.classList.toggle("active", st.active[h.getAttribute("data-tab")]);
      });
      ids.forEach((id) => {
        document.getElementById(id).hidden = st.hidden[id];
      });
    });
  });
  const filter = document.getElementById("dmt-dictionary-filter");
  filter.addEventListener("input", () => {
    const rows = Array.from(document.querySelectorAll("#dmt-dictionary-body tr"));
    const cells = rows.map((r) =>
      Array.from(r.querySelectorAll("td")).map((c) => c.textContent)
    );
    const flags = rowsHidden(cells, filter.value);
    rows.forEach((r, i) => {
      r.hidden = flags[i];
    });
  });
  document.getElementById("dmt-export").addEventListener("click", () => {
    document.dispatchEvent(new CustomEvent("dmt:export"));
  });
}
