// Jobx: type-ahead suggestions from your history, shared by the dashboard pages.
// autocomplete(input, getItems, opts): items are {kind, value, n, last, note, boost}
//   opts.kinds  : only these kinds (e.g. ["Company"])
//   opts.onPick : called with the picked item after the input is filled
(function () {
  let uid = 0;
  const escH = (s) => String(s ?? "").replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
  const mark = (text, q) => { const i = text.toLowerCase().indexOf(q.toLowerCase());
    return i < 0 ? escH(text) : escH(text.slice(0, i)) + "<mark>" + escH(text.slice(i, i + q.length)) + "</mark>" + escH(text.slice(i + q.length)); };
  const ORDER = { Company: 0, Position: 1, Round: 2, Email: 3 };

  window.autocomplete = function (input, getItems, opts = {}) {
    const id = "ac" + ++uid;
    let wrap = input.parentElement;
    if (!wrap.classList.contains("search-wrap")) {
      wrap = document.createElement("span"); wrap.className = "search-wrap ac-wrap";
      input.parentNode.insertBefore(wrap, input); wrap.appendChild(input);
    }
    const list = document.createElement("ul");
    list.className = "suggest"; list.id = id; list.setAttribute("role", "listbox"); list.hidden = true;
    wrap.appendChild(list);
    Object.entries({ role: "combobox", "aria-autocomplete": "list", "aria-expanded": "false", "aria-controls": id, autocomplete: "off" })
      .forEach(([k, v]) => input.setAttribute(k, v));
    let items = [], active = -1;
    const open = (on) => { list.hidden = !on; input.setAttribute("aria-expanded", String(on)); if (!on) input.removeAttribute("aria-activedescendant"); };
    function show() {
      const q = input.value.trim(), ql = q.toLowerCase();
      if (!q) { open(false); return; }
      items = getItems().filter((s) => (!opts.kinds || opts.kinds.includes(s.kind)) && s.value &&
          s.value.toLowerCase().includes(ql) && s.value.toLowerCase() !== ql)
        .sort((a, b) => (!!b.boost - !!a.boost) || (b.value.toLowerCase().startsWith(ql) - a.value.toLowerCase().startsWith(ql)) ||
          (ORDER[a.kind] ?? 9) - (ORDER[b.kind] ?? 9) || b.n - a.n || a.value.localeCompare(b.value))
        .slice(0, 8);
      active = -1;
      const oneKind = new Set(items.map((s) => s.kind)).size <= 1;
      list.innerHTML = items.length
        ? items.map((s, i) => `<li role="option" id="${id}-${i}" data-i="${i}" aria-selected="false">
            ${oneKind ? "" : `<span class="kind">${escH(s.kind)}</span>`}
            <span class="ac-text"><span class="ac-val">${mark(s.value, q)}</span>
            ${s.note ? `<span class="ac-note">${escH(s.note)}</span>` : ""}</span></li>`).join("")
        : `<li class="none" aria-disabled="true">No match in your history</li>`;
      open(true);
    }
    function move(d) {
      if (!items.length) return;
      active = (active + d + items.length) % items.length;
      list.querySelectorAll("li[role=option]").forEach((li, i) => li.setAttribute("aria-selected", String(i === active)));
      input.setAttribute("aria-activedescendant", `${id}-${active}`);
      document.getElementById(`${id}-${active}`)?.scrollIntoView({ block: "nearest" });
    }
    function pick(i) {
      const s = items[i]; if (!s) return;
      input.value = s.value; open(false);
      input.dispatchEvent(new Event("input", { bubbles: true }));
      open(false);
      opts.onPick && opts.onPick(s);
    }
    input.addEventListener("input", (e) => { if (e.isTrusted) show(); });
    input.addEventListener("focus", show);
    input.addEventListener("keydown", (e) => {
      if (e.key === "ArrowDown") { e.preventDefault(); if (list.hidden) show(); move(1); }
      else if (e.key === "ArrowUp") { e.preventDefault(); move(-1); }
      else if (e.key === "Enter" && !list.hidden && active >= 0) { e.preventDefault(); e.stopPropagation(); pick(active); }
      else if (e.key === "Escape" && !list.hidden) { e.preventDefault(); open(false); }
      else if (e.key === "Tab") open(false);
    });
    list.addEventListener("mousedown", (e) => { const li = e.target.closest("li[role=option]"); if (li) { e.preventDefault(); pick(+li.dataset.i); } });
    input.addEventListener("blur", () => setTimeout(() => open(false), 120));
  };
})();
