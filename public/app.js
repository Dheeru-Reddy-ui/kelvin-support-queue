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
  b.addEventListener("click", () => { $("subject").value = subject; $("body").value = body; run(); });
  document.querySelector(".examples").append(b);
}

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
  $("now").hidden = $("now-label").hidden = $("now-hint").hidden = many;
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
  if (d.model && d.labelled === d.emails) return `Read by ${d.model}, then checked against the ticket data.`;
  if (d.model && d.labelled) return `The AI model read ${d.labelled} of ${d.emails}. The rest used strict rules.`;
  return "The AI model isn't available right now, so strict rules were used. They pass more emails to a person.";
}

async function run() {
  controller?.abort();
  const mine = controller = new AbortController();
  const timer = setTimeout(() => mine.abort("slow"), 60000);
  const single = !many;
  $("error").textContent = "";
  try {
    const body = JSON.stringify(await payload());
    $("results").replaceChildren();
    $("status").textContent = "Reading and checking…";
    $("go").disabled = true;
    const response = await fetch("api/sort", { method: "POST", headers: { "content-type": "application/json" }, body, signal: mine.signal });
    const data = await response.json().catch(() => ({ error: "Something went wrong on our side. Try again." }));
    if (!response.ok) throw new Error(data.error);
    $("results").className = single ? "single" : "";
    $("results").innerHTML = data.html;  // built and escaped by the server
    wireReview($("results"), data.run);
    $("status").textContent = (single ? "" : `${data.emails} emails sorted into ${data.cases} cases. `) + readBy(data);
    $("status").scrollIntoView({ behavior: matchMedia("(prefers-reduced-motion: reduce)").matches ? "auto" : "smooth" });
  } catch (error) {
    if (mine !== controller) return;  // a newer run replaced this one
    $("status").textContent = "";
    $("error").textContent = mine.signal.aborted ? "That took too long. Try again."
      : error instanceof TypeError ? "We couldn't reach the server. Check your connection and try again." : error.message;
  } finally {
    clearTimeout(timer);
    if (mine === controller) $("go").disabled = false;
  }
}
$("form").addEventListener("submit", e => { e.preventDefault(); run(); });

fetch("api/sort").then(r => r.json()).then(({ tickets }) => {
  for (const t of tickets) {
    const row = document.querySelector("tbody").insertRow();
    const day = t.visit_date && new Date(t.visit_date + "T00:00").toLocaleDateString("en-GB", { weekday: "short", day: "numeric", month: "short" });
    for (const text of [t.ticket, t.product, t.status.replaceAll("_", " "), day ? `${day}, ${t.slot}` : "None"]) row.insertCell().textContent = text;
  }
}).catch(() => { document.querySelector(".tickets").hidden = true; });
