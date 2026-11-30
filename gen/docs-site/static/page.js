// Docs page script: tabs, the dictionary filter and the export button.

export function rowsHidden(rows, text) {
  const t = String(text).trim().toLowerCase();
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
  const current = tabIds.includes(clicked) ? clicked : tabIds[0];
  const active = {};
  const hidden = {};
  for (const id of tabIds) {
    active[id] = id === current;
    hidden[id] = id !== current;
  }
  return { active: active, hidden: hidden };
}

export function init(document) {
  const headers = Array.from(document.querySelectorAll(".dmt-tab-header"));
  const ids = headers.map(function (h) {
    return h.getAttribute("data-tab");
  });
  function applyTabs(clicked) {
    const state = tabState(ids, clicked);
    headers.forEach(function (h) {
      h.classList.toggle("active", state.active[h.getAttribute("data-tab")]);
    });
    ids.forEach(function (id) {
      document.getElementById(id).hidden = state.hidden[id];
    });
  }
  headers.forEach(function (h) {
    h.addEventListener("click", function () {
      applyTabs(h.getAttribute("data-tab"));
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
