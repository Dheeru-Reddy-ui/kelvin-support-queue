// The review buttons. Shared by the website and the offline report.
function wireReview(root, run) {
const KEY = "review:" + run;
const cards = [...root.querySelectorAll(".card")];
const LABEL = { approved: "Approved", handled: "Handled", wrong: "Marked as sorted wrongly" };
let saved = {};
try { saved = JSON.parse(localStorage.getItem(KEY)) || {}; } catch {}
const save = () => { try { localStorage.setItem(KEY, JSON.stringify(saved)); } catch {} };

async function copy(box) {
  try { await navigator.clipboard.writeText(box.value); return true; }
  catch { box.select(); return document.execCommand("copy"); }
}

function show(card, copied) {
  const s = saved[card.dataset.case] || {}, box = card.querySelector("[data-draft]"), gate = card.querySelector("[data-gate]");
  const done = Boolean(s.decision);
  card.classList.toggle("done", done);
  card.querySelectorAll("[data-do]").forEach(b => {
    b.hidden = b.dataset.do ? done : !done;
    if (b.dataset.do === "approved") b.disabled = Boolean(gate && !gate.checked);
  });
  if (box) box.readOnly = done;
  if (gate) gate.disabled = done;
  card.querySelector(".note").hidden = s.decision !== "wrong";
  const edited = s.edited ? " with edits" : "";
  const tail = copied === true ? ". Copied, ready to paste." : copied === false ? ". Could not copy; select the text and copy it yourself." : ".";
  card.querySelector(".state").textContent = done ? LABEL[s.decision] + edited + tail : "";
  root.querySelector("#progress").textContent =
    cards.filter(c => saved[c.dataset.case]?.decision).length + " of " + cards.length + " cases done";
}

for (const card of cards) {
  const id = card.dataset.case, box = card.querySelector("[data-draft]"), gate = card.querySelector("[data-gate]"), note = card.querySelector("[data-note]");
  const original = box?.value, s = saved[id];
  if (s) { if (box && s.text != null) box.value = s.text; if (gate) gate.checked = Boolean(s.gate); note.value = s.note || ""; }
  const set = change => { saved[id] = { ...saved[id], ...change }; save(); };
  box?.addEventListener("input", () => set({ text: box.value }));
  gate?.addEventListener("change", () => { set({ gate: gate.checked }); show(card); });
  note.addEventListener("input", () => set({ note: note.value }));
  card.querySelectorAll("[data-do]").forEach(b => b.addEventListener("click", async () => {
    const decision = b.dataset.do;
    const copied = decision === "approved" ? await copy(box) : undefined;
    set({ decision, edited: decision === "approved" && box.value !== original, at: new Date().toISOString() });
    show(card, copied);
    if (decision === "wrong") note.focus();
  }));
  show(card);
}

root.querySelector("#download").addEventListener("click", () => {
  // Quote every cell, and stop spreadsheets from running a note that starts like a formula.
  const cell = v => '"' + String(v ?? "").replace(/^[=+\-@\t\r]/, "'$&").replaceAll('"', '""') + '"';
  const rows = [["case", "emails", "lane", "kind", "decision", "edited", "note", "decided_at"]];
  for (const c of cards) {
    const s = saved[c.dataset.case] || {};
    rows.push([c.dataset.case, c.dataset.emails, c.dataset.lane, c.dataset.kind, s.decision || "open", s.edited ? "yes" : "no", s.note, s.decision ? s.at : ""]);
  }
  const link = document.createElement("a");
  link.href = URL.createObjectURL(new Blob(["\ufeff" + rows.map(r => r.map(cell).join(",")).join("\r\n")], { type: "text/csv" }));
  link.download = "review-log.csv";
  link.click();
  setTimeout(() => URL.revokeObjectURL(link.href), 1000);
});
}
