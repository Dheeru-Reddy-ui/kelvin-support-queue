const $ = id => document.getElementById(id);
const EXAMPLES = {
  "Visit date": ["Service visit", "Hi, when is the technician visit for SR-40087? Thank you."],
  "Hinglish": ["", "SR-40133 microwave service kab hoga? Please batao."],
  "Danger": ["AC problem", "When is my visit for SR-40087? There is a burning smell every time I switch the AC on."],
  "Two requests": ["Status", "When is SR-40099? Also, please bring a new door seal."],
  "Cancel": ["No longer needed", "Please cancel SR-40126, my cousin fixed the washer."],
  "ID number": ["Warranty documents", "My Aadhaar is 4521 8890 1234 for the warranty claim, ticket SR-40141."],
};
let many = false, controller = null;

for (const [name, [subject, body]] of Object.entries(EXAMPLES)) {
  const b = document.createElement("button");
  b.type = "button";
  b.textContent = name;
  b.setAttribute("aria-pressed", "false");
  b.addEventListener("click", () => { $("subject").value = subject; $("body").value = body; unpress(); b.setAttribute("aria-pressed", "true"); run(); });
  document.querySelector(".examples").append(b);
}

function unpress() { document.querySelectorAll(".examples button").forEach(b => b.setAttribute("aria-pressed", "false")); }
["subject", "body"].forEach(id => $(id).addEventListener("input", unpress));

function choose(isMany, focus) {
  many = isMany;
  for (const [tab, panel, on] of [["tab-one", "panel-one", !many], ["tab-many", "panel-many", many]]) {
    $(tab).setAttribute("aria-selected", on);
    $(tab).tabIndex = on ? 0 : -1;
    $(panel).hidden = !on;
    if (on && focus) $(tab).focus();
  }
  refresh();
}
function refresh() {
  const file = many && document.querySelector("[name=source]:checked").value === "file";
  $("upload").hidden = !file;
  $("go").textContent = many ? "Sort the inbox" : "Sort this email";
  $("error").textContent = "";
}
$("tab-one").addEventListener("click", () => choose(false));
$("tab-many").addEventListener("click", () => choose(true));
document.querySelector(".tabs").addEventListener("keydown", e => {
  if (e.key === "ArrowLeft" || e.key === "ArrowRight") choose(!many, true);
});
document.querySelectorAll("[name=source]").forEach(r => r.addEventListener("change", refresh));

async function upload(id) {
  const file = $(id).files[0];
  if (!file) return undefined;
  if (file.size > 350000) throw new Error(`${file.name} is too big for this demo. The limit is 350 KB.`);
  return { name: file.name, text: await file.text() };
}

async function payload() {
  if (!many) {
    if (!$("body").value.trim()) { $("body").focus(); throw new Error("Paste an email first, or pick an example."); }
    if (!$("now").value) { $("now").focus(); throw new Error("Choose a date and time."); }
    return { emails: [{ subject: $("subject").value, body: $("body").value }], now: $("now").value };
  }
  if (document.querySelector("[name=source]:checked").value === "sample") return { sample: true };
  const inbox_file = await upload("inbox-file");
  if (!inbox_file) { $("inbox-file").focus(); throw new Error("Choose a file of emails first."); }
  return { inbox_file, tickets_file: await upload("tickets-file") };
}

function readBy(d) {
  const name = d.model?.includes("nemotron-3-ultra") ? "NVIDIA Nemotron 3 Ultra" : d.model;
  if (d.model && d.labelled === d.emails) return `Read by ${name}, then checked against the ticket data.`;
  if (d.model && d.labelled) return `The AI model read ${d.labelled} of ${d.emails}. The rest used strict rules.`;
  return "The AI model isn't available right now, so strict rules were used. They pass more emails to a person.";
}

function reveal(element) {
  const { top } = element.getBoundingClientRect();
  if (top > innerHeight * 0.6 || top < 0) element.scrollIntoView();
}

async function run() {
  const single = !many;
  $("error").textContent = "";
  let body;
  try { body = JSON.stringify(await payload()); }
  catch (error) { $("error").textContent = error.message; return; }

  controller?.abort();
  const mine = controller = new AbortController();
  let slow = false;
  const timer = setTimeout(() => { slow = true; mine.abort(); }, 60000);
  const panel = document.querySelector(".decision");
  $("single").replaceChildren();
  $("queue").replaceChildren();
  $("empty").hidden = true;
  $("status").textContent = single ? "Reading the email…" : "Reading the emails. This can take up to half a minute…";
  panel.classList.add("busy");
  reveal(panel);
  try {
    const response = await fetch("api/sort", { method: "POST", headers: { "content-type": "application/json" }, body, signal: mine.signal });
    const data = await response.json().catch(() => ({ error: "Something went wrong on our side. Try again." }));
    if (!response.ok) throw new Error(data.error);
    const place = $(single ? "single" : "queue");
    place.innerHTML = data.html;  // built and escaped by the server
    wireReview(place, data.run);
    $("status").textContent = (single ? "" : `${data.emails} emails sorted into ${data.cases} cases, listed below. `) + readBy(data);
    if (!single) { $("empty").hidden = false; place.scrollIntoView(); }
  } catch (error) {
    if (mine !== controller) return;  // a newer run replaced this one
    $("status").textContent = "";
    $("empty").hidden = false;
    $("error").textContent = slow ? "That took too long. Try again."
      : error instanceof TypeError ? "We couldn't reach the server. Check your connection and try again." : error.message;
    reveal($("error"));
  } finally {
    clearTimeout(timer);
    if (mine === controller) panel.classList.remove("busy");
  }
}
$("form").addEventListener("submit", e => { e.preventDefault(); run(); });

fetch("api/sort").then(r => r.json()).then(({ tickets }) => {
  for (const t of tickets) {
    const row = document.querySelector("tbody").insertRow();
    const day = t.visit_date && new Date(t.visit_date + "T00:00").toLocaleDateString("en-GB", { weekday: "short", day: "numeric", month: "short" });
    const pick = document.createElement("button");
    pick.type = "button";
    pick.textContent = t.ticket;
    pick.setAttribute("aria-label", `Ask about ${t.ticket}`);
    pick.addEventListener("click", () => {
      choose(false);
      const box = $("body");
      box.value = /SR-\d+/.test(box.value) ? box.value.replace(/SR-\d+/g, t.ticket) : box.value.trim() ? `${box.value.trim()} ${t.ticket}` : `Hi, when is the visit for ${t.ticket}?`;
      unpress();
      box.focus();
      reveal(box);
    });
    row.insertCell().append(pick);
    for (const text of [t.product, (t.status[0].toUpperCase() + t.status.slice(1)).replaceAll("_", " "), day ? `${day}, ${t.slot}` : "None"]) row.insertCell().textContent = text;
  }
}).catch(() => { document.querySelector(".tickets").hidden = true; });
