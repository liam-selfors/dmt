// Docs page script: tabs, the dictionary filter and the export button.

export function rowsHidden(rows, text) {
  const t = text.trim().toLowerCase();
  return rows.map(function (row) {
    if (t === "") {
      return false;
    }
    return !row.some(function (cell) {
      return String(cell).toLowerCase().includes(t);
    });
  });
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
  const ids = headers.map(function (h) {
    return h.getAttribute("data-tab");
  });
  headers.forEach(function (header) {
    header.addEventListener("click", function () {
      const st = tabState(ids, header.getAttribute("data-tab"));
      headers.forEach(function (h) {
        h.classList.toggle("active", st.active[h.getAttribute("data-tab")]);
      });
      ids.forEach(function (id) {
        document.getElementById(id).hidden = st.hidden[id];
      });
    });
  });

  const filter = document.getElementById("dmt-dictionary-filter");
  const body = document.getElementById("dmt-dictionary-body");
  filter.addEventListener("input", function () {
    const rows = Array.from(body.rows);
    const texts = rows.map(function (r) {
      return Array.from(r.cells).map(function (c) {
        return c.textContent;
      });
    });
    const flags = rowsHidden(texts, filter.value);
    rows.forEach(function (r, i) {
      r.hidden = flags[i];
    });
  });

  document.getElementById("dmt-export").addEventListener("click", function () {
    document.dispatchEvent(new CustomEvent("dmt:export"));
  });
}
