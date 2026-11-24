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
  const activeId = tabIds.includes(clicked) ? clicked : tabIds[0];
  const active = {};
  const hidden = {};
  for (const id of tabIds) {
    active[id] = id === activeId;
    hidden[id] = id !== activeId;
  }
  return { active: active, hidden: hidden };
}

function tabOf(header) {
  return header.getAttribute("data-tab");
}

function cellTexts(row) {
  return Array.from(row.querySelectorAll("td")).map(function (cell) {
    return cell.textContent;
  });
}

export function init(document) {
  const headers = Array.from(document.querySelectorAll(".dmt-tab-header"));
  const tabIds = headers.map(tabOf);
  headers.forEach(function (header) {
    header.addEventListener("click", function () {
      const state = tabState(tabIds, tabOf(header));
      headers.forEach(function (h) {
        h.classList.toggle("active", state.active[tabOf(h)]);
      });
      tabIds.forEach(function (id) {
        document.getElementById(id).hidden = state.hidden[id];
      });
    });
  });

  const filter = document.getElementById("dmt-dictionary-filter");
  filter.addEventListener("input", function () {
    const rows = Array.from(document.querySelectorAll("#dmt-dictionary-body tr"));
    const hidden = rowsHidden(rows.map(cellTexts), filter.value);
    rows.forEach(function (row, i) {
      row.hidden = hidden[i];
    });
  });

  document.getElementById("dmt-export").addEventListener("click", function () {
    document.dispatchEvent(new CustomEvent("dmt:export"));
  });
}
