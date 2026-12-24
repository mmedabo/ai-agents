// The desk. Three views: home (the pile), one person at a time, and everyone.
const $ = id => document.getElementById(id)
// All text goes in as text, never as HTML, because resumes come from strangers.
function h(tag, props = {}, ...kids) {
  const [name, ...cls] = tag.split("."), el = document.createElement(name)
  if (cls.length) el.className = cls.join(" ")
  for (const [k, v] of Object.entries(props)) k.startsWith("on") ? el.addEventListener(k.slice(2), v) : k in el && k !== "list" ? el[k] = v : el.setAttribute(k, v)
  el.append(...kids.flat(Infinity).filter(k => k !== null && k !== undefined && k !== false && k !== ""))
  return el
}
const SAID = {good: "Good fit", maybe: "Maybe", few: "Few matches", no: "Not a fit", unread: "Could not read"}, TINT = {good: "yes", maybe: "ask", few: "few", no: "no", unread: "few"}
const SIGN = {yes: "✓", partly: "?", missing: "?", no: "✕"}, WORD = {yes: "Yes", partly: "Check", missing: "Not stated", no: "No"}, PEN = {yes: "yes", partly: "ask", missing: "ask", no: "no"}
const CHOICE = {no: "Not now", ask: "Ask first", shortlist: "Shortlist"}, HUE = {no: "no", ask: "ask", shortlist: "yes"}, LEAVE = {no: "-110%,6%) rotate(-9deg", ask: "0,105%) rotate(2deg", shortlist: "110%,-14%) rotate(10deg"}
const ROLE = {admin: "HR, and adds people", hr: "HR", viewer: "Management: sees the people to meet"}
const plural = (n, one, many = one + "s") => `${n} ${n === 1 ? one : many}`
const calm = () => matchMedia("(prefers-reduced-motion:reduce)").matches
let S = null, job = null, people = [], view = "home", open = null, only = null, versus = null, answer = "", looks = false, next = null, unfold = null, details = false, unused = null, reading = null

async function api(path, method = "GET", body) {
  const opt = {method}
  if (body instanceof FormData) opt.body = body
  else if (body) { opt.body = JSON.stringify(body); opt.headers = {"Content-Type": "application/json"} }
  let r
  try { r = await fetch("/api/" + path, opt) } catch { throw new Error("The app does not answer. Check that it is running.") }
  const data = await r.json().catch(() => ({}))
  if (r.status === 401) { gate(false); throw new Error("Please sign in.") }
  if (!r.ok) throw new Error(typeof data.detail === "string" ? data.detail : "That did not work. Please try again.")
  return data
}
let toastTimer
function tell(text, label, act, stay) {
  clearTimeout(toastTimer)
  $("toast").hidden = true
  $("toast").replaceChildren(h("span", {}, text), h("button.link", {onclick: () => { $("toast").hidden = true; act?.() }}, label || "Close"))
  $("toast").hidden = false
  if (!stay) toastTimer = setTimeout(() => $("toast").hidden = true, 9000)
}
const guard = fn => async (...a) => { try { return await fn(...a) } catch (e) { $("box").open ? fail(e) : tell(e.message) } }

// ---------- where am I ----------
// #home, #job-3 (one person at a time), #job-3-all (everyone). The Back button of the browser works.
async function go(id, all) {
  const to = id ? `#job-${id}${all ? "-all" : ""}` : "#home"
  if (location.hash === to) return refresh()
  history.pushState(null, "", to)
  await arrive()
}
async function arrive() {
  open = only = versus = unfold = null; answer = ""; details = false
  if (!reading) $("toast").hidden = true
  await refresh()
  scrollTo(0, 0)
}
// still: for a refresh that nobody asked for. If the person started something meanwhile, the page stays as it is.
async function refresh(still) {
  const state = await api("state"), place = location.hash.match(/^#job-(\d+)/), now = place && state.jobs.find(j => j.id === +place[1]), seen = state.me.role === "admin" && /-seen$/.test(location.hash), page = now && await api(`jobs/${now.id}${seen ? "?view=management" : ""}`)
  if (still && !still()) return
  S = state
  looks = S.me.role === "viewer" || !!now && seen  // the administrator can look at the page of management
  known = toRead(S)
  document.title = known ? `(${known}) Resume desk` : "Resume desk"
  const mail = location.hash.match(/^#outlook-?(.*)$/)  // back from the sign-in page of Microsoft
  if (mail) { history.replaceState(null, "", "#home"); setTimeout(guard(async () => { await mailbox(); if (mail[1]) fail(new Error(decodeURIComponent(mail[1]))) })) }
  const at = location.hash.match(/^#job-(\d+)(-all)?(-seen)?$/), found = at && S.jobs.find(j => j.id === +at[1])
  next = null
  if (found) {
    const d = page || await api("jobs/" + found.id)
    job = d.job; people = d.people; view = at[2] || (job.filled && !looks) ? "all" : "one"
    if (!people.some(p => p.id === open)) open = (looks ? people[0] : people.find(p => !p.decision))?.id ?? null
  } else {
    job = null; people = []; view = "home"
    const start = S.jobs.filter(j => !j.filled && (looks ? j.listed : j.waiting)).sort((a, b) => b.today - a.today || b.waiting - a.waiting)[0]
    if (start) { const d = await api("jobs/" + start.id); next = {job: start, person: looks ? d.people[0] : d.people.find(p => !p.decision)} }
  }
  await swap(draw)
}
// The same paper glides from one view to the next, when the browser can do this.
async function swap(fn) {
  if (!document.startViewTransition || calm() || document.hidden) return fn()
  const t = document.startViewTransition(fn)
  t.finished.catch(() => {}); t.ready.catch(() => {})
  await t.updateCallbackDone
}
const glide = p => people.length > 60 && view === "all" ? "" : `view-transition-name:p${p.id}`

function draw() {
  $("pen").hidden = true
  document.body.classList.toggle("can-mark", view === "one" && !looks && !job?.filled)
  $("top").replaceChildren(...bar().flat(Infinity).filter(Boolean))
  $("desk").replaceChildren(...{home, one, all}[view]().flat(Infinity).filter(Boolean))
}
function bar() {
  const account = !S.me.demo && h("button.btn.quiet.small" + (job ? ".wide" : ""), {onclick: myAccount}, S.me.name), home = h("button.home", {onclick: guard(() => go())}, "Resume desk")
  if (!job) return [home, h("span.gap"), account]
  return [home, h("h1", {}, job.title), view === "one" && people.length > 1 ? strip() : "", h("span.gap"),
    S.me.role !== "viewer" && looks ? h("button.btn.quiet.small", {onclick: guard(() => go(job.id, true))}, "Back to my page") : people.length > 0 && !job.filled && h("button.btn.quiet.small", {onclick: guard(() => go(job.id, view === "one"))}, view === "one" ? ["Everyone", !looks && h("span.wide", {}, " and settings")] : "One by one"),
    !looks && !job.filled && h("button.btn.small", {onclick: () => $("files").click()}, "Add resumes"), account]
}
const strip = () => h("div.strip", {role: "group", "aria-label": "People in this pile"}, people.map(p =>
  h("button" + (p.decision && !looks ? ".d-" + p.decision : ""), {title: p.name, "aria-label": `${p.name}${p.decision ? ", " + CHOICE[p.decision] : ""}`, "aria-current": String(p.id === open), onclick: () => show(p.id)}, h("i"))))
const show = async id => { open = id; unfold = null; details = false; await swap(draw); scrollTo(0, 0) }
const seenBy = guard(async () => { history.pushState(null, "", `#job-${job.id}-seen`); await arrive() })

// ---------- home ----------
// A closed highlighter at rest, after its last stroke: nothing is left to read.
function rest() {
  const s = document.createElementNS("http://www.w3.org/2000/svg", "svg")
  s.setAttribute("viewBox", "0 0 520 380"); s.setAttribute("class", "rest"); s.setAttribute("aria-hidden", "true")
  s.innerHTML = `<path class="stroke" d="M34 300C120 268 214 300 300 276S430 262 486 280" pathLength="1"/>
    <ellipse cx="262" cy="236" rx="196" ry="13" fill="#0f2233" opacity=".13" transform="rotate(-19 262 236)"/>
    <g transform="rotate(-19 260 190)" stroke="#0f2233" stroke-width="5" stroke-linejoin="round" stroke-linecap="round">
      <rect x="196" y="156" width="246" height="68" rx="15" fill="#fff"/><path d="M228 158v64" fill="none"/><rect x="262" y="174" width="132" height="32" rx="7" fill="#ffe45c"/>
      <path d="M196 163h-88q-24 0-24 27t24 27h88z" fill="#a6f0ae"/><path d="M118 163v-15h92q9 0 9 9" fill="none"/><path d="M420 157v66" fill="none"/>
    </g>`
  return s
}
const chair = taken => {
  const s = document.createElementNS("http://www.w3.org/2000/svg", "svg")
  s.setAttribute("viewBox", "0 0 32 40"); s.setAttribute("class", taken ? "taken" : "")
  s.innerHTML = taken ? '<circle class="who" cx="15" cy="8" r="5"/><path class="who" d="M9 27v-7q0-4 6-4t6 4v7z"/><path d="M6 14v13h19M8 27v9M23 27v9"/>' : '<path d="M7 10v17h18M9 27v9M23 27v9M7 18h0"/>'
  return s
}
const days = n => n === 0 ? "today" : plural(n, "day")
function jobCard(j) {
  const left = j.positions - j.hired
  const inside = [h("h3", {}, j.title),
    h("div.chairs", {"aria-hidden": "true"}, j.positions <= 14 && Array.from({length: j.positions}, (_, i) => chair(i < j.hired))),
    h("p", {}, j.filled ? `${plural(j.hired, "position")} filled` : left ? `${left} of ${plural(j.positions, "position")} open` : `All ${j.positions} filled`),
    !j.filled && !looks && j.waiting > 0 && h("span.wait.pen.c-ask", {}, `${plural(j.waiting, "resume")} to read`), !j.filled && !looks && j.asking > 0 && h("span.wait.pen.c-yes", {}, `${plural(j.asking, "person", "people")} to call`), !j.filled && looks && j.listed > 0 && h("span.wait.pen.c-yes", {}, `${plural(j.listed, "person", "people")} to meet`),
    h("small", {}, j.filled ? `Filled on ${j.filled}, after ${days(j.days)}` : [`Open ${j.days ? "for " + days(j.days) : "since today"}`, plural(j.received, "resume"), !looks && `${j.listed} on the shortlist`].filter(Boolean).join(" · "))]
  return j.filled && looks || !j.filled && looks && !j.listed ? h("div.job" + (j.filled ? ".old" : ""), {}, inside) : h("button.job" + (j.filled ? ".old" : ""), {onclick: guard(() => go(j.id, j.filled))}, inside)
}
function home() {
  const now = S.jobs.filter(j => !j.filled), old = S.jobs.filter(j => j.filled), free = now.reduce((n, j) => n + j.positions - j.hired, 0)
  const waiting = now.reduce((n, j) => n + (looks ? j.listed : j.waiting), 0), hour = new Date().getHours(), hello = `Good ${hour < 12 ? "morning" : hour < 18 ? "afternoon" : "evening"}${S.me.demo ? "" : ", " + S.me.name.split(" ")[0]}.`
  const start = next && guard(() => go(next.job.id)), calls = now.reduce((n, j) => n + (j.asking || 0), 0)
  const [big, small] = waiting ? looks ? [plural(waiting, "person", "people") + " to meet.", `HR chose ${waiting === 1 ? "this person" : "these people"} for you. Look at the proof, one person at a time.`]
      : [`${plural(waiting, "resume is", "resumes are")} waiting.`, "I put the best ones first and marked the proof. You decide."]
    : !S.jobs.length ? [looks ? "Nothing here yet." : "Who do you want to hire?", looks ? "HR sends people here. Come back later." : "Describe the job in one line. Then drop the resumes on the desk."]
    : [looks ? "Nobody to meet now." : "Your desk is clear.", looks ? `${plural(free, "position is", "positions are")} open. HR sends people here.` : calls ? `${plural(calls, "person waits", "people wait")} for your call. Open the job below.` : S.outlook?.say === "good" ? "New resumes from Outlook show here by themselves." : "Open a job and drop the resumes there."]
  const pile = Math.min(waiting, 7), lean = [[9, 7, 3], [-8, 10, -4], [12, 14, 5.5], [-11, 4, -6.5], [5, 18, 2], [-4, 20, -2.5]]
  return [h("section.hero", {}, h("div", {}, h("h1", {}, big), h("p", {}, `${hello} ${small}`), mailLine(), h("div.row", {},
      next ? h("button.btn.big", {onclick: start}, looks ? "Meet them" : `Start with ${next.job.title}`) : !looks && h("button.btn.big", {onclick: newJob}, S.jobs.length ? "New job" : "Add your first job"),
      !looks && S.outlook?.ready && !S.outlook.on && S.jobs.length > 0 && h("button.btn.big.quiet", {onclick: guard(mailbox)}, "Connect Outlook"))),
    next ? h("button.pile", {onclick: start, "aria-label": `Start with ${next.person.name}`}, lean.slice(0, pile - 1).reverse().map(([x, y, r]) => h("span.under", {style: `--x:${x}px;--y:${y}px;--r:${r}deg`})), h("div.sheet", {style: glide(next.person)}, paper(next.person))) : rest()),
  S.jobs.length || !looks ? h("section.jobs", {}, h("div", {}, S.loose?.length > 0 && sorting(now),
    h("div.titleline", {}, h("h2", {}, now.length ? `${plural(free, "chair")} to fill` : "Jobs"), now.length > 0 && h("a.link", {href: "/api/positions/excel", "data-name": "open-positions.xlsx"}, "Excel file of all positions")),
    h("div.grid", {}, now.map(jobCard), !looks && h("button.job.new", {onclick: newJob}, h("h3", {}, "New job"), h("span", {}, "One line is enough."))),
    S.week?.reviewed > 0 && h("p.foot-note", {}, `In the last 7 days you read ${plural(S.week.reviewed, "resume")}. ` + (S.week.differed ? `${S.week.differed === 1 ? "One time" : S.week.differed + " times"} you chose differently from me. If I missed something, mark the words in the resume and I will learn them.` : "Your choices and my results agreed each time.")),
    old.length > 0 && h("details.archive", {}, h("summary", {}, `Archive, ${plural(old.length, "job")}`), h("div.grid", {}, old.map(jobCard))))) : ""]
}

// Does Outlook work? One honest line, always in the same place.
function mailLine() {
  const m = S.outlook, day = new Date().toLocaleDateString("sv"), at = m?.checked && (m.checked.startsWith(day) ? m.checked.slice(11, 16) : m.checked.slice(0, 16).replace("T", " "))
  if (looks || !m?.ready || !m.say) return
  const [hue, text] = {good: ["yes", at ? `Outlook works. Last look at ${at}.` : "Outlook is connected. The first look comes soon."], folder: ["ask", "Outlook needs one more step: choose the folder."], late: ["ask", `Outlook is late. Last look at ${at}.`],
    problem: ["ask", `Outlook has a problem. ${m.problem}`], ended: ["no", `Outlook stopped, new resumes do not come. ${m.problem || ""}`]}[m.say]
  return h("p.mail", {}, h("span.pen.c-" + hue, {}, text), " ", h("button.link", {onclick: guard(mailbox)}, {good: "Open", folder: "Choose the folder", ended: "Connect again"}[m.say] || "Look at it"))
}
// Resumes that came by email, when the email did not name the job.
function sorting(jobs) {
  const put = (ids, job) => guard(async () => { await api("loose", "POST", {ids, job}); await refresh() })()
  const pick = (ids, label) => h("select", {"aria-label": label, onchange: e => put(ids, +e.target.value)}, h("option", {value: "", selected: true, disabled: true}, label), jobs.map(j => h("option", {value: j.id}, j.title)))
  const all = S.loose.map(f => f.id)
  return h("section.loose", {}, h("div.titleline", {}, h("h2", {}, `Which job? ${plural(all.length, "resume")} from your email`), all.length > 1 && jobs.length > 0 && pick(all, "Put all in one job")),
    S.loose.map(f => h("div.letter", {}, h("div", {}, h("b", {}, f.filename), h("span", {}, "From " + f.origin)), h("div.acts", {}, jobs.length > 0 && pick([f.id], "Choose the job"), mailLink(f), h("button.link", {onclick: () => put([f.id], null)}, "Not needed")))))
}
const mailLink = f => /^https:\/\//.test(f.link || "") && h("a.link", {href: f.link, target: "_blank", rel: "noopener"}, "Open the email")

// ---------- one person at a time ----------
// The resume with a highlighter stroke on each line that proves something.
function paper(p) {
  if (!p.text) return [h("div.nm", {}, p.name), h("div", {}, p.verdict)]
  const heads = new Set(p.heads), proof = p.checks.filter(c => c.start !== null), rows = []
  let at = 0, stroke = 0, named = false
  for (const line of p.text.split("\n")) {
    const start = at, end = at + line.length, hits = line.trim() ? proof.filter(c => c.start <= start && c.end >= end) : []
    at = end + 1
    const first = hits.find(c => c.group === "must") || hits.find(c => c.group === "nice") || hits[0]
    const isName = !named && line.trim().toLowerCase().startsWith(p.name.toLowerCase()); named ||= isName
    const inside = first ? h("mark.c-" + PEN[first.status], {"data-ids": hits.map(c => c.id).join(" "), title: hits.map(c => c.label).join(", "), style: `--i:${stroke++}`}, line) : line
    rows.push(h("div" + (isName ? ".nm" : heads.has(start) ? ".hd" : /^[-•·*▪]/.test(line) ? ".li" : ""), {}, inside))
  }
  return rows
}
function need(p, c) {
  const on = unfold === c.id, answerIt = v => guard(async () => { await api(`resumes/${p.id}/confirm`, "POST", {key: c.key, value: v}); await refresh() })
  return h("li.need.c-" + PEN[c.status] + (on ? ".open" : ""), {}, h("button", {"aria-expanded": String(on), onclick: () => { unfold = on ? null : c.id; draw(); if (!on) point(c.id) }},
      h("span.m", {title: WORD[c.status]}, SIGN[c.status]), h("span", {}, c.label), c.group === "nice" && h("small", {}, "nice to have")),
    on && h("div.more", {}, c.why, !looks && !job.filled && (c.confirmed !== null ? h("div.acts", {}, h("button.link", {onclick: answerIt(null)}, "Undo my answer"))
      : h("div.acts", {}, c.status === "yes" || c.status === "no" ? "Is this wrong?" : "Do you know?", c.status !== "yes" && h("button.btn.pale.small", {onclick: answerIt(true)}, "Yes, it is met"), c.status !== "no" && h("button.btn.pale.small", {onclick: answerIt(false)}, c.status === "yes" ? "It is not met" : "No")))))
}
function point(id) {
  const all = [...document.querySelectorAll(".sheet mark")], m = all.filter(m => m.dataset.ids.split(" ").includes(id))
  all.forEach(x => x.classList.toggle("on", m.includes(x)))
  if (innerWidth > 1020) m[0]?.scrollIntoView({block: "center", behavior: calm() ? "auto" : "smooth"})
}
const seeButton = kind => S.me.role === "admin" && !S.me.demo && !looks && !job.filled && S.jobs.find(j => j.id === job.id)?.listed > 0 && h("button." + kind, {onclick: seenBy}, "What management sees")
function one() {
  if (!people.length) return [h("section.done", {}, h("h1", {}, looks ? "Nobody here yet." : reading?.job === job.id ? "Reading…" : "An empty desk."), h("p", {}, looks ? "HR did not send anybody for this job yet." : reading?.job === job.id ? "I read your files now. The people show here in a moment." : "Drop the resumes for this job here. PDF and Word files are fine."),
    h("div.row", {}, !looks && h("button.btn.big", {onclick: () => $("files").click()}, "Add resumes"), !looks && h("button.btn.big.quiet", {onclick: guard(() => go(job.id, true))}, "What do we look for?"), seeButton("btn.big.quiet")))]
  const p = people.find(p => p.id === open)
  if (!p) return [finished()]
  const broken = c => c.group === "company" && !looks && (c.status === "no" || c.confirmed !== null)  // the reason stands with the other lines
  const own = p.checks.filter(c => c.group !== "company" || broken(c)), firm = p.checks.filter(c => c.group === "company" && !broken(c)), at = people.indexOf(p)
  const ask = p.checks.map(c => c.ask).filter(Boolean), left = people.filter(q => !q.decision && q !== p).length
  return [h("section.review", {},
    h("div.stack" + ((looks ? at === people.length - 1 : !left) ? ".last" : ""), {}, h("article.sheet", {id: "sheet", tabIndex: 0, "aria-label": `Resume of ${p.name}`, style: glide(p)}, paper(p))),
    h("div.note", {},
      h("div", {}, h("p.said", {}, h("span.pen.c-" + TINT[p.tier], {}, SAID[p.tier]), p.sender && ` sent by ${p.sender}`),
        h("h1", {id: "name", tabIndex: -1}, p.name)),
      h("p.verdict", {}, p.verdict),
      !p.text && h("p", {}, h("a.btn", {href: `/api/resumes/${p.id}/file`, target: "_blank", rel: "noopener", "data-name": p.file, style: "display:inline-block;text-decoration:none"}, "Open the file")),
      own.length > 0 && h("ul.needs", {}, own.map(c => need(p, c))),
      job.description && h("p", {}, h("button.link", {onclick: jobText}, "Read the job description")),
      ask.length > 0 && p.tier !== "no" && h("div.sticky", {}, h("h3", {}, `Ask ${p.name}`), h("ul", {}, ask.slice(0, 4).map(q => h("li", {}, q))),
        h("button.link", {onclick: async e => { try { await navigator.clipboard.writeText(ask.join("\n")); e.target.textContent = "Copied" } catch { tell("The browser did not copy. Mark the text and copy it by hand.") } }}, "Copy the questions")),
      !looks && !localStorage.taught && p.text && !ask.length && h("p", {}, h("span.pen", {}, "Try this:"), " mark any words in the resume to teach me what they mean."),
      h("details.about", {open: details, ontoggle: e => details = e.target.open}, h("summary", {}, "More about this person"),
        p.stands_out && h("p", {style: "margin-top:12px"}, p.stands_out),
        p.origin && !looks && h("p", {style: "margin-top:12px"}, "Came by email from " + p.origin),
        !looks && firm.length > 0 && [h("h3", {}, "Company rules"), h("ul.needs", {}, firm.map(c => need(p, c)))],
        p.flags.length > 0 && [h("h3", {}, "Good to know"), h("ul", {}, p.flags.map(f => h("li", {}, f))), h("p", {}, "This does not change the result.")],
        p.breakdown.length > 0 && [h("h3", {}, `Points: ${p.score} of 100`), h("p", {}, "The points only set the order inside a group."), h("table", {}, p.breakdown.map(b => h("tr", {}, h("td", {}, b.label), h("td", {}, `${b.points} of ${b.of}`)))), h("ul", {}, p.notes.map(n => h("li", {}, n)))],
        h("p", {style: "display:flex;gap:18px;flex-wrap:wrap;margin-top:18px"}, h("a.link", {href: `/api/resumes/${p.id}/file`, target: "_blank", rel: "noopener", "data-name": p.file}, "Open the original file"),
          !looks && h("button.link", {onclick: () => sure(`Delete the resume of ${p.name}?`, "This removes the file and its text from this app.", () => api("resumes/" + p.id, "DELETE"))}, "Delete this resume"))),
      looks ? people.length > 1 && h("div.choose.two", {}, h("button", {onclick: () => step(-1)}, "Back"), h("button", {onclick: () => step(1)}, at === people.length - 1 ? "First person" : "Next person"))
        : h("div.choose", {role: "group", "aria-label": "Your decision"}, Object.entries(CHOICE).map(([k, t]) => h("button.c-" + HUE[k], {"aria-pressed": String(p.decision === k), onclick: guard(() => decide(p, k))}, t, h("kbd", {}, `key ${t[0]}`))))))]
}
const step = n => { const i = people.findIndex(p => p.id === open); if (people.length) show(people[(i + n + people.length) % people.length].id) }
let busy = false
async function decide(p, what) {
  if (busy) return
  busy = true
  const before = p.decision, i = people.indexOf(p), after = [...people.slice(i + 1), ...people.slice(0, i)].find(q => !q.decision)
  try {
    const saved = api(`resumes/${p.id}/decide`, "POST", {decision: what}), sheet = $("sheet")
    saved.catch(() => {})  // handled below, after the paper has moved
    if (sheet && !calm()) await sheet.animate([{}, {transform: `translate(${LEAVE[what]})`, opacity: 0}], {duration: 300, easing: "cubic-bezier(.5,0,.9,.6)", fill: "forwards"}).finished
    await saved
    p.decision = what; open = after?.id ?? null; unfold = null; details = false
    draw(); scrollTo(0, 0)
    $("sheet")?.animate(calm() ? [] : [{transform: "scale(.96) translateY(16px)"}, {}], {duration: 260, easing: "cubic-bezier(.2,.9,.3,1.2)"})
    $("name")?.focus({preventScroll: true})
    tell({shortlist: `${p.name} is on the shortlist. Management can see this resume.`, ask: `${p.name}: ask first.`, no: `${p.name}: not now.`}[what], "Undo", guard(async () => {
      await api(`resumes/${p.id}/decide`, "POST", {decision: before}); open = p.id; await refresh()
    }))
  } catch (e) { draw(); throw e } finally { busy = false }  // the paper comes back when the choice was not saved
}
function finished() {
  const n = k => people.filter(p => p.decision === k).length, more = S.jobs.find(j => j.id !== job.id && !j.filled && j.waiting)
  const line = (i, hue, count, text) => count > 0 && h("li", {}, h(`span.pen.c-${hue}`, {style: `--i:${i}`}, `${count} ${text}`))
  return h("section.done", {}, rest(), h("h1", {}, "Your desk is clear."), h("ul", {}, line(0, "yes", n("shortlist"), "on the shortlist"), line(1, "ask", n("ask"), "to call first"), line(2, "no", n("no"), "not now")),
    h("div.row", {}, more && h("button.btn.big", {onclick: guard(() => go(more.id))}, `Next: ${more.title}`), h("button.btn.big" + (more ? ".quiet" : ""), {onclick: guard(() => go(job.id, true))}, "See everyone"), !more && h("button.btn.big.quiet", {onclick: guard(() => go())}, "Home")))
}

// ---------- everyone ----------
function all() {
  const chips = g => job.criteria.map((c, i) => c.group === g && [looks || job.filled ? h("span.chip", {}, c.label) : h("button.chip", {draggable: true, title: "Click to change. Drag to make it more or less important.", ondragstart: e => e.dataTransfer.setData("text/need", i), onclick: () => editCriterion(i)}, c.label), " "])
  const zone = g => h("span.zone", {ondragover: e => { if (e.dataTransfer.types.includes("text/need")) { e.preventDefault(); e.currentTarget.classList.add("over") } }, ondragleave: e => e.currentTarget.classList.remove("over"),
    ondrop: e => { const i = e.dataTransfer.getData("text/need"); if (i !== "") { e.preventDefault(); e.stopPropagation(); saveJob({criteria: job.criteria.map((c, n) => n === +i ? {...c, group: g} : c)}) } }}, chips(g), !looks && !job.filled && h("button.plus", {"aria-label": g === "must" ? "Add a must-have" : "Add a nice-to-have", onclick: () => addCriterion(g)}, "+"))
  const some = g => job.criteria.some(c => c.group === g), rules = !looks && {U1: "Location", U2: "Resume language", U3: "Education", U4: "Speaks " + (S.company.speaks.join(" and ") || "(any)")}
  const say = t => () => { $("say").value = t; $("ask").requestSubmit() }
  const wish = h("section.wish", {},
    job.filled && h("p", {style: "font-size:18px;margin-bottom:16px"}, `This job is in the archive. ${job.filled_by} marked it as filled on ${job.filled}. `, h("button.link", {onclick: guard(async () => { await fill(false); await refresh() })}, "Open again")),
    h("p.say", {}, "We look for someone with ", zone("must"), (some("nice") || !looks && !job.filled) && [" and it helps to have ", zone("nice")]),
    job.description ? h("button.jobbox", {onclick: jobText}, h("b", {}, "Job description"), h("span", {}, job.description), h("u", {}, mayEdit() ? "Read or change it" : "Read it"))
      : mayEdit() && h("p", {style: "margin-top:16px"}, h("button.link", {onclick: jobText}, "Add the job description")),
    !looks && !job.filled && [h("div.rules", {}, h("span", {}, "Always checked:"), Object.entries(rules).map(([k, v]) => h("label", {}, h("input", {type: "checkbox", checked: !job.off.includes(k), onchange: e => saveJob({off: e.target.checked ? job.off.filter(x => x !== k) : [...job.off, k]})}), v)),
        h("button.link", {onclick: companyRules}, "Change these rules"), h("button.link", {onclick: jobSettings}, "Positions and settings")),
      h("form.asking", {id: "ask", onsubmit: guard(asking)}, h("input", {id: "say", autocomplete: "off", "aria-label": "Ask or change something", placeholder: "Ask me: who has SAP? why 4? add Mandarin"}), h("button.btn", {}, "Ask"))],
    unused?.job === job.id && unused.lines.length > 0 && mayEdit() && h("div.unused", {}, h("b", {}, "I did not use these lines of the text. Do you need one?"), unused.lines.map(l => h("div", {}, h("span", {}, l),
      [["must", "+ Must have"], ["nice", "+ It helps"]].map(([group, t]) => h("button.btn.pale.small", {onclick: guard(async () => { await putJob({criteria: [...job.criteria, {group, text: l, new: true}]}, () => unused.lines = unused.lines.filter(x => x !== l)) })}, t)))), h("button.link", {onclick: () => { unused = null; draw() }}, "I need none of them")),
    answer && h("div.answer", {role: "status"}, h("span", {}, answer), h("button.link", {onclick: () => { answer = ""; only = versus = null; swap(draw) }}, only || versus ? "Show everyone" : "Close")),
    people.length > 0 && h("div.quick", {}, !looks && !job.filled && people.length > 2 && [h("button.btn.quiet.small", {onclick: say("top 3")}, "Top 3"), h("button.btn.quiet.small", {onclick: say("compare 1 and 2")}, "Compare 1 and 2")], seeButton("btn.quiet.small"),
      h("a.btn.quiet.small", {href: `/api/jobs/${job.id}/excel`, "data-name": "results.xlsx", style: "text-decoration:none"}, "Excel file")))
  const shown = people.filter(p => !only || only.includes(p.id)), column = (k, title) => { const ps = shown.filter(p => p.decision === k); return h("div", {}, h("h2", {}, title, " ", h("span", {}, ps.length)), ps.length ? ps.map(card) : h("p.nobody", {}, "Nobody")) }
  const pair = versus?.map(id => people.find(p => p.id === id)).filter(Boolean)
  return [wish, h("section.everyone", {}, pair?.length === 2 && compare(pair),
    !people.length ? h("div.dropzone", {}, h("h2", {}, looks ? "Nobody here yet" : "Drop the resumes here"), h("p", {}, looks ? "HR did not send anybody for this job yet." : "PDF and Word files. English or Chinese."), !looks && !job.filled && h("button.btn.big", {onclick: () => $("files").click()}, "Choose files")) : looks ? h("div.columns.one", {}, shown.map(card)) : h("div.columns", {}, column(null, "To read"), column("shortlist", "Shortlist"), column("ask", "Ask first"), column("no", "Not now")))]
}
const card = p => h("button.card", {style: glide(p), onclick: guard(async () => { const id = p.id; history.pushState(null, "", `#job-${job.id}`); view = job.filled ? "all" : "one"; open = id; unfold = null; if (view === "all") { versus = null; tell(p.verdict) } else { await swap(draw); scrollTo(0, 0) } })},
  h("b", {}, h("span", {}, `${p.rank} `), p.name), h("span.pen.c-" + TINT[p.tier], {}, SAID[p.tier]), h("p", {}, p.verdict))
const compare = two => h("div.versus", {}, h("table", {}, h("thead", {}, h("tr", {}, h("td"), two.map(p => h("th", {}, p.name)))),
  h("tbody", {}, h("tr", {}, h("th", {}, "Result"), two.map(p => h("td", {}, h("span.pen.c-" + TINT[p.tier], {}, SAID[p.tier]), p.verdict))),
    two[0].checks.map(c => h("tr", {}, h("th", {}, c.label), two.map(p => { const x = p.checks.find(y => y.id === c.id); return h("td", {}, x && [h("span.pen.c-" + PEN[x.status], {}, WORD[x.status]), x.why]) }))))))
async function asking(e) {
  e.preventDefault()
  const text = $("say").value.trim(); if (!text) return
  const r = await api(`jobs/${job.id}/ask`, "POST", {text})
  only = r.show ?? null; versus = r.compare ?? null; answer = r.reply
  if (r.open) { const p = people.find(p => p.id === r.open); if (p) only = [p.id] }
  await (r.changed ? refresh() : swap(draw))
  $("say")?.focus()
  if (r.download) location.href = `/api/jobs/${job.id}/excel`
}
async function putJob(change, then) {
  const r = await api("jobs/" + job.id, "PUT", {title: job.title, criteria: job.criteria, off: job.off, positions: job.positions, hired: job.hired, ...change})
  then?.(r); await refresh()
}
const saveJob = guard(async change => { try { await putJob(change) } catch (e) { draw(); throw e } })  // after a refused save, show what is true

// ---------- the job description ----------
const mayEdit = () => !looks && !job.filled
function jobText() {
  const text = h("textarea", {id: "jx", value: job.description, placeholder: "Paste the job description here."})
  const save = again => async () => {
    if (again && !text.value.trim()) throw new Error("Please paste the job description first.")
    await putJob({description: text.value, read_again: again}, r => { if (again) unused = {job: job.id, lines: r.unused} })
    close(); tell(again ? "I read the requirements again. Look at them under Everyone." : "The job description is saved.")
  }
  if (!mayEdit()) return box(h("h2", {}, "Job description"), h("p", {}, job.title), h("div.jobtext", {tabIndex: 0}, job.description), h("div.foot", {}, h("button.btn", {onclick: close}, "Close")))
  box(h("h2", {}, "Job description"), h("p", {}, job.title), h("label.f", {htmlFor: "jx"}, "Everyone in HR and management can read this"), text,
    foot("Save", save(false), h("button.btn.pale.away", {title: "This replaces the present requirements", onclick: guard(save(true))}, "Save and read the requirements again")))
}

// ---------- teach: mark words in the resume ----------
document.addEventListener("pointerup", () => setTimeout(() => {
  const s = getSelection(), text = s.toString().replace(/\s+/g, " ").replace(/^[\s\-•.,;:]+|[\s.,;:]+$/g, "")
  if (!document.body.classList.contains("can-mark") || s.isCollapsed || !$("sheet")?.contains(s.anchorNode)) return $("pen").hidden = true
  const groups = [...new Set(job.criteria.map(c => c.teach).filter(Boolean))], r = s.getRangeAt(0).getBoundingClientRect()
  if (text.length < 2 || text.length > 60) $("pen").replaceChildren("Mark a few words only, up to one short line.")
  else if (!groups.length) $("pen").replaceChildren("Add a skill to this job first. Then you can teach me words for it.")
  else $("pen").replaceChildren(`“${text}” counts as`, h("div", {}, groups.map(g => h("button", {onclick: guard(() => learn(g, text))}, g))))
  $("pen").hidden = false
  $("pen").style.left = Math.max(12, Math.min(innerWidth - $("pen").offsetWidth - 12, r.left)) + "px"
  $("pen").style.top = scrollY + r.bottom + 10 + "px"
}))
async function learn(label, word) {
  const send = forget => api("words", "POST", {label, word, forget})
  await send(false)
  localStorage.taught = 1
  getSelection().removeAllRanges()
  await refresh()
  tell(`I learned it. “${word}” counts as ${label} in all your resumes.`, "Undo", guard(async () => { await send(true); await refresh() }))
}

// ---------- sign in ----------
async function begin() {
  let m
  try { m = await api("me") } catch (e) {
    $("top").replaceChildren(); $("desk").replaceChildren(h("section.done", {}, h("h1", {}, "The desk does not answer."), h("p", {}, "I try again every few seconds. If this stays, start the app again.")))
    return setTimeout(guard(begin), 4000)
  }
  if (!m.user) return gate(m.first)
  if (m.user.temporary) return ownPassword(true)
  await refresh()
}
function gate(first) {
  S = job = null; people = []
  if ($("box").open) $("box").close()
  const field = (id, label, type = "text", auto = "off") => [h("label.f", {htmlFor: id}, label), h("input", {id, type, autocomplete: auto, required: true})]
  const form = h("form.gate", {onsubmit: async e => {
    e.preventDefault()
    const v = Object.fromEntries([...form.querySelectorAll("input")].map(x => [x.id, x.value])), b = form.querySelector("button")
    b.disabled = true
    try { await api(first ? "setup" : "login", "POST", v); await begin() } catch (x) { form.querySelector(".err").textContent = x.message } finally { b.disabled = false }
  }},
    h("h1", {}, h("span.pen", {}, first ? "Welcome" : "Hello")), h("p", {}, first ? "Make the first account. It can add other people later." : "Sign in to your desk. Ask your HR administrator if you have no account."),
    first ? [field("code", "Setup code, from the window where the app started"), field("name", "Your name", "text", "name")] : [],
    field("email", "Email address", "email", "username"), field("password", first ? "Password, 10 characters or more" : "Password", "password", first ? "new-password" : "current-password"),
    h("p.err", {role: "alert"}), h("button.btn.big", {}, first ? "Make account" : "Sign in"))
  $("top").replaceChildren(); $("desk").replaceChildren(form)
  form.querySelector("input").focus()
}

// ---------- boxes ----------
const box = (...kids) => { $("box").replaceChildren(...kids.flat(Infinity).filter(Boolean), h("p.err", {id: "err", role: "alert"})); if (!$("box").open) $("box").showModal() }
const fail = e => { $("err").textContent = e.message }
const close = () => $("box").close()
const foot = (label, act, ...left) => h("div.foot", {}, left, h("button.btn.pale", {type: "button", onclick: close}, "Cancel"), h("button.btn.go", {onclick: guard(async e => { e.target.disabled = true; try { await act() } finally { e.target.disabled = false } })}, label))

function newJob() {
  const title = h("input", {type: "text", id: "jt", placeholder: "I read it from the text if you leave this empty"}), many = h("input", {type: "number", id: "jn", min: 1, max: 999, value: 1}), text = h("textarea", {id: "jd", placeholder: "Buyer, Singapore, 2 to 5 years, must have Excel and procurement, nice to have Mandarin"}), file = h("input", {type: "file", accept: ".pdf,.docx,.txt", id: "jdf"})
  box(h("h2", {}, "New job"), h("p", {}, "Paste the job description, or write one short line. I will suggest the requirements. You can change them after."),
    h("label.f", {htmlFor: "jt"}, "Job title"), title, h("label.f", {htmlFor: "jd"}, "Job description"), text, h("label.f", {htmlFor: "jdf"}, "Or choose a file"), file, h("label.f", {htmlFor: "jn"}, "Number of positions"), many,
    foot("Create job", async () => {
      const f = new FormData(); f.append("text", text.value); f.append("title", title.value); f.append("positions", many.value || 1); if (file.files[0]) f.append("file", file.files[0])
      const j = await api("jobs", "POST", f); unused = {job: j.id, lines: j.unused}; close(); await go(j.id, true)
      tell(j.criteria.length ? "This is what I read in your text. Click a word to change it." : "I found no clear requirements. Use + to add one.")
    }))
}
const composing = e => e.isComposing || e.keyCode === 229  // Enter that ends a Chinese word is not "Add"
function addCriterion(group) {
  const text = h("input", {type: "text", id: "ct", placeholder: "e.g. Excel, 3 years in sales, Mandarin, Degree in Accounting"})
  box(h("h2", {}, group === "must" ? "What must the person have?" : "What helps?"), h("p", {}, "Write a skill, a number of years, a language or a qualification. Use a comma between two items."),
    h("label.f", {htmlFor: "ct"}, "Requirement"), text,
    foot("Add", async () => { if (!text.value.trim()) throw new Error("Please write a requirement."); await putJob({criteria: [...job.criteria, {group, text: text.value, new: true}]}); close() }))
  text.addEventListener("keydown", e => { if (e.key === "Enter" && !composing(e)) $("box").querySelector(".go").click() })
  text.focus()
}
function editCriterion(i) {
  const c = job.criteria[i], text = h("input", {type: "text", id: "ct", value: c.text}), group = h("select", {id: "cg"}, h("option", {value: "must"}, "Must have"), h("option", {value: "nice", selected: c.group === "nice"}, "Nice to have"))
  const word = h("input", {type: "text", id: "cw", placeholder: "Another word that means the same"})
  const teach = (w, forget) => guard(async () => { if (w) { await api("words", "POST", {label: c.name, word: w, forget}); await refresh(); editCriterion(i) } })()
  box(h("h2", {}, c.label), h("label.f", {htmlFor: "ct"}, "Requirement"), text, h("label.f", {htmlFor: "cg"}, "How important is it?"), group,
    c.words && [h("label.f", {htmlFor: "cw"}, `These words also count as ${c.name}`),
      h("div.words", {}, c.words.map(w => h(c.learned.includes(w) ? "span.mine" : "span", {}, w, c.learned.includes(w) && h("button", {"aria-label": "Remove " + w, onclick: () => teach(w, true)}, "×")))),
      h("div.add-word", {}, word, h("button.btn.pale", {style: "white-space:nowrap", onclick: () => teach(word.value.trim())}, "Add word"))],
    foot("Save", async () => { const cs = job.criteria.map((x, n) => n === i ? {group: group.value, text: text.value.trim() || x.text} : x); await putJob({criteria: cs}); close() },
      h("button.btn.pale.away", {onclick: guard(async () => { await putJob({criteria: job.criteria.filter((_, n) => n !== i)}); close() })}, "Remove")))
}
function companyRules() {
  const c = S.company, ticks = (all, on) => h("div.pick", {}, all.map(x => h("label", {}, h("input", {type: "checkbox", value: x, checked: on.includes(x)}), x)))
  const places = ticks(S.places, c.places), written = ticks(["English", "Chinese"], c.written_in), speaks = ticks(S.languages, c.speaks), got = el => [...el.querySelectorAll(":checked")].map(x => x.value)
  const edu = h("select", {id: "edu"}, [[1, "Secondary school"], [2, "Diploma"], [3, "Degree"], [4, "Master's degree"]].map(([v, t]) => h("option", {value: v, selected: v === c.education}, t)))
  box(h("h2", {}, "Company rules"), h("p", {}, "These rules apply to every job. Location means where the person lives now, not nationality."),
    h("label.f", {}, "The person lives in"), places, h("label.f", {}, "The resume is written in"), written, h("label.f", {htmlFor: "edu"}, "Lowest education"), edu, h("label.f", {}, "The person speaks and writes all of these"), speaks,
    foot("Save", async () => { await api("company", "PUT", {places: got(places), written_in: got(written), education: +edu.value, speaks: got(speaks)}); await refresh(); close() }))
}
function jobSettings() {
  const title = h("input", {type: "text", id: "jt", value: job.title}), number = (id, value, min) => h("input", {type: "number", id, value, min, max: 999})
  const all = number("jp", job.positions, 1), hired = number("jh", job.hired, 0)
  box(h("h2", {}, "Job settings"), h("p", {}, `Everyone in HR sees this job and can change it. Your resumes and results stay private.${S.me.demo ? "" : ` Made by ${job.creator === S.me.id ? "you" : job.creator_name || "a person who left"}.`}`), h("label.f", {htmlFor: "jt"}, "Job title"), title,
    h("div.two-up", {}, h("div", {}, h("label.f", {htmlFor: "jp"}, "Number of positions"), all), h("div", {}, h("label.f", {htmlFor: "jh"}, "Positions filled"), hired)),
    job.creator === S.me.id && [h("label.f", {}, "Resume folder"), h("p", {style: "overflow-wrap:anywhere"}, `${S.inbox}/${job.folder}`), h("p", {}, "New files in this folder show in your list by themselves.")],
    foot("Save", async () => {
      const change = {title: title.value, positions: +all.value, hired: +hired.value}
      await api("jobs/" + job.id, "PUT", {title: job.title, criteria: job.criteria, off: job.off, ...change}); await refresh()
      job.hired === job.positions ? archive() : close()
    },
      h("button.btn.pale.away", {onclick: guard(async () => { const j = await api(`jobs/${job.id}/copy`, "POST"); close(); await go(j.id, true) })}, "Copy job"),
      job.hired === job.positions && h("button.btn.pale", {onclick: archive}, "Move to archive")))
}
const ask4 = (title, text, label, act) => box(h("h2", {}, title), h("p", {}, text), foot(label, async () => { await act(); close(); await refresh() }))
const sure = (title, text, act) => ask4(title, text, "Delete", act)
const archive = () => ask4(`All positions are filled. Move “${job.title}” to the archive?`, "The results stay, and HR can open the job again. Management no longer sees its shortlist.", "Move to archive", async () => { await fill(true); go() })
const fill = filled => api(`jobs/${job.id}/filled`, "POST", {filled})

// ---------- accounts ----------
function myAccount() {
  box(h("h2", {}, S.me.name), h("p", {}, `${S.me.email} · ${ROLE[S.me.role]}`),
    h("div.foot", {style: "justify-content:start"}, !!S.me.mail && h("button.btn.pale", {onclick: guard(mailbox)}, "Outlook"), S.me.role === "admin" && h("button.btn.pale", {onclick: guard(everyone)}, "People who can sign in"),
      h("button.btn.pale", {onclick: () => ownPassword(false)}, "Change password"),
      h("button.btn", {onclick: guard(async () => { await api("logout", "POST"); history.replaceState(null, "", "#home"); gate(false) })}, "Sign out")))
}
async function mailbox() {
  const m = await api("outlook"), b = m.box, end = h("button.btn.pale", {type: "button", onclick: close}, "Close")
  if (!m.ready) return box(h("h2", {}, "Outlook"), h("p", {}, "The app can take resumes out of your email by itself. Your IT administrator must set this up one time. The file INSTALL.md shows how."), h("div.foot", {}, end))
  if (!b?.connected) {
    const shared = h("input", {id: "os", type: "email", placeholder: "careers@company.com"}), days = h("select", {id: "od"}, [[1, "Since yesterday"], [7, "The last 7 days"], [30, "The last 30 days"]].map(([v, t]) => h("option", {value: v, selected: v === 7}, t)))
    return box(h("h2", {}, "Let the resumes come to you"), b?.problem && h("p.err", {}, b.problem),
      h("p", {}, "Sign in at Microsoft. I can then read the attachments in one folder that you choose. I cannot send, change or delete an email, and I never see your password."),
      h("label.f", {htmlFor: "od"}, "Start with the emails from"), days, h("label.f", {htmlFor: "os"}, "A shared mailbox, if you use one"), shared,
      foot("Sign in at Microsoft", async () => {
        if (self !== top) throw new Error("Microsoft does not allow this sign-in inside Teams. Open the app in your browser, connect Outlook there, then come back.")
        location.href = (await api("outlook/connect", "POST", {shared: shared.value, days: +days.value})).url
      }))
  }
  box(h("h2", {}, "Outlook"), h("p", {}, "Opening your folders…"))
  const list = await api("outlook/folders").catch(e => { b.problem = e.message; return [] })
  const folder = h("select", {id: "of"}, !b.folder && h("option", {value: "", selected: true, disabled: true}, "Choose a folder"), list.map(f => h("option", {value: f.id, selected: f.id === b.folder}, f.name)))
  box(h("h2", {}, "Outlook"), h("p", {}, `Connected as ${b.address}${b.shared ? `, mailbox ${b.shared}` : ""}. `, b.checked && `Last look: ${b.checked.replace("T", " ").slice(0, 16)}.`), b.problem && h("p.err", {}, b.problem),
    list.length > 0 && [h("label.f", {htmlFor: "of"}, "I read only this folder"), folder],
    m.skipped.length > 0 && h("details", {style: "margin-top:20px"}, h("summary", {}, `${plural(m.skipped.length, "file")} that I did not use`), m.skipped.map(f => h("div.letter", {}, h("div", {}, h("b", {}, f.filename), h("span", {}, `${f.reason} From ${f.origin}`)), h("div.acts", {}, mailLink(f))))),
    h("div.foot", {}, h("button.btn.pale.away", {onclick: () => ask4("Disconnect Outlook?", "I forget your mailbox. The resumes that came already stay.", "Disconnect", () => api("outlook", "DELETE"))}, "Disconnect"), end,
      list.length > 0 && h("button.btn.go", {onclick: guard(async e => {
        if (!folder.value) throw new Error("Please choose a folder.")
        self.Notification?.requestPermission?.()  // to tell about new resumes when another window is in front
        e.target.disabled = true; e.target.textContent = "Reading…"
        try {
          if (folder.value !== b.folder) await api("outlook/folder", "PUT", {folder: folder.value})
          const r = await api("outlook/check", "POST"); close(); await go()
          tell(r.came || r.loose ? [r.came && `${plural(r.came, "new resume")} on your desk.`, r.loose && `${plural(r.loose, "resume")} without a clear job.`].filter(Boolean).join(" ") : `I looked at ${plural(r.emails, "new email")} in this folder. No new resume. ` + (r.emails ? "Open Outlook in this app to see the files that I did not use." : "I look again by myself."))
        } finally { e.target.disabled = false; e.target.textContent = "Save and look now" }
      })}, "Save and look now")))
}
const secret = (id, label, auto) => [h("label.f", {htmlFor: id}, label), h("input", {id, type: "password", autocomplete: auto})]
function ownPassword(first) {
  box(h("h2", {}, first ? "Choose your own password" : "Change password"), first && h("p", {}, "The password that you received works only one time."),
    secret("po", "Old password", "current-password"), secret("pn", "New password, 10 characters or more", "new-password"),
    foot("Save", async () => { await api("password", "POST", {old: $("po").value, new: $("pn").value}); close(); await refresh(); tell("Your password is changed.") }))
}
async function everyone() {
  const list = await api("users"), field = (id, label, type = "text") => [h("label.f", {htmlFor: id}, label), h("input", {id, type, autocomplete: "off"})]
  const roles = (props, now) => h("select", props, ["hr", "viewer", "admin"].map(r => h("option", {value: r, selected: r === now}, ROLE[r])))
  const change = (u, what) => guard(async () => { await api("users/" + u.id, "PUT", {role: u.role, mail: !!u.mail, ...what}); await everyone() })()
  const mayMail = (u, props) => h("label.may", {}, h("input", {type: "checkbox", ...props}), "May connect Outlook")
  const person = u => h("div.who-row", {}, h("b", {}, u.name),
    h("div", {}, u.id !== S.me.id && [h("button.link", {onclick: () => newSecret(u)}, "New password"), " ",
      h("button.link", {onclick: () => sure(`Remove ${u.name}?`, "This also deletes this person's private resumes and results. The shared jobs stay.", () => api("users/" + u.id, "DELETE"))}, "Remove")]),
    h("span", {}, [u.email, u.temporary && "must choose a password", u.address && `reads ${u.shared || u.address}${u.folder_name ? `, folder ${u.folder_name}` : ""}`].filter(Boolean).join(" · ")),
    h("div.rights", {}, roles({"aria-label": `What ${u.name} may do`, disabled: u.id === S.me.id, onchange: e => change(u, {role: e.target.value})}, u.role),
      u.role !== "viewer" && mayMail(u, {checked: !!u.mail, onchange: e => change(u, {mail: e.target.checked})})))
  const role = roles({id: "ur", onchange: () => may.hidden = role.value === "viewer"}, "hr"), may = mayMail(null, {id: "um"})
  box(h("h2", {}, "People who can sign in"), h("p", {}, "Only these email addresses can use the app. A change works at once."), list.map(person),
    h("h2", {style: "margin-top:32px"}, "Add a person"), field("un", "Name"), field("ue", "Email address", "email"), h("label.f", {htmlFor: "ur"}, "This person"), role, may,
    field("up", "First password, 10 characters or more. The person must change it."),
    foot("Add person", async () => { await api("users", "POST", {name: $("un").value, email: $("ue").value, role: role.value, mail: $("um").checked, password: $("up").value}); await everyone() }))
}
const newSecret = u => box(h("h2", {}, `New password for ${u.name}`), h("p", {}, "This person must change it after the next sign-in."), h("label.f", {htmlFor: "up"}, "First password, 10 characters or more"), h("input", {id: "up", type: "text", autocomplete: "off"}),
  foot("Save", async () => { await api(`users/${u.id}/reset`, "POST", {password: $("up").value}); await everyone() }))

// ---------- files and keys ----------
const upload = guard(async files => {
  if (!files.length || looks) return
  if (!job) return tell("Open a job first. Then drop the resumes there.")
  if (job.filled) return tell("This job is in the archive. Open it again first.")
  if (reading) return tell("I still read the last files. Please wait a moment.", null, null, true)
  const to = job, sum = {added: 0, same: 0, refused: []}, here = () => job?.id === to.id && !looks
  reading = {job: to.id}
  try {
    for (let i = 0; i < files.length; i += 6) {  // small groups: the numbers move, and nobody waits long
      tell(`Reading ${plural(files.length, "file")} for ${to.title}: ${i} done…`, null, null, true)
      if (!i && here() && !people.length) draw()
      const f = new FormData(); for (const x of files.slice(i, i + 6)) f.append("files", x)
      const r = await api(`jobs/${to.id}/resumes`, "POST", f)
      sum.added += r.added; sum.same += r.same; sum.refused.push(...r.refused)
    }
  } catch (e) { throw new Error(`${e.message} ${sum.added + sum.same} of ${files.length} files are read. Add the others again.`) } finally { reading = null; if (here() && !$("box").open) await (sum.added ? go(to.id) : refresh()) }  // new resumes: show the pile
  tell([sum.added && `${plural(sum.added, "resume")} added to ${to.title}${sum.added > 1 ? ", the best one first" : ""}.`, sum.same && `${plural(sum.same, "file is", "files are")} already here.`, sum.refused.length && `Not added: ${sum.refused.slice(0, 5).join(", ")}${sum.refused.length > 5 ? ` and ${sum.refused.length - 5} more` : ""}. Use PDF or Word files up to 15 MB.`].filter(Boolean).join(" "))
})
// People also drop a whole folder.
async function dropped(items) {
  const inside = async e => e.isFile ? [await new Promise((yes, no) => e.file(yes, no))] : (await Promise.all((await entries(e.createReader())).map(inside))).flat()
  const entries = async (r, all = []) => { const some = await new Promise((yes, no) => r.readEntries(yes, no)); return some.length ? entries(r, [...all, ...some]) : all }
  return (await Promise.all(items.map(inside))).flat().filter(f => !f.name.startsWith("."))
}
$("files").onchange = e => { upload([...e.target.files]); e.target.value = "" }
let drag = 0
const hasFiles = e => S && !looks && e.dataTransfer?.types.includes("Files")
addEventListener("dragenter", e => { if (hasFiles(e)) { drag++; document.body.classList.add("drop") } })
addEventListener("dragleave", e => { if (drag && hasFiles(e) && !--drag) document.body.classList.remove("drop") })
addEventListener("dragover", e => e.preventDefault())
addEventListener("drop", e => { e.preventDefault(); drag = 0; document.body.classList.remove("drop"); if (hasFiles(e)) guard(async items => upload(await dropped(items)))([...e.dataTransfer.items].map(i => i.webkitGetAsEntry()).filter(Boolean)) })
// One letter is a choice. Several letters are a word that somebody types by mistake: nothing happens.
let letter = 0, typed = 0
addEventListener("keydown", e => {
  if (view !== "one" || !job || $("box").open || e.ctrlKey || e.metaKey || e.altKey || e.repeat || /INPUT|TEXTAREA|SELECT/.test(e.target.tagName)) return
  const p = people.find(p => p.id === open), pick = {n: "no", a: "ask", s: "shortlist"}[e.key.toLowerCase()]
  if (e.key === "ArrowRight" || e.key === "ArrowLeft") step(e.key === "ArrowRight" ? 1 : -1)
  else if (/^[a-z]$/i.test(e.key)) {
    const alone = e.timeStamp - typed > 700
    typed = e.timeStamp; clearTimeout(letter)
    if (alone && p && pick && !looks) letter = setTimeout(() => open === p.id && !$("box").open && guard(decide)(p, pick), 350)
  }
})
addEventListener("popstate", guard(arrive))
// New resumes come by email or from the folder, also when this page is behind another window.
const toRead = s => s.jobs.reduce((n, j) => n + (j.filled ? 0 : looks ? j.listed : j.waiting), 0) + (s.loose?.length || 0)
let known = 0
function announce(n) {
  const text = looks ? `${plural(n, "new person", "new people")} to meet.` : `${plural(n, "new resume")} on your desk.`
  tell(text, "Show", guard(() => go()))
  if (document.hidden && self.Notification?.permission === "granted") new Notification("Resume desk", {body: text}).onclick = guard(async () => { focus(); await go() })
}
setInterval(async () => {
  if (!S) return
  try {
    const s = await api("state"), sum = x => x.jobs.map(j => `${j.id} ${j.count} ${j.asking} ${j.listed} ${j.hired} ${j.positions}`).join() + (x.loose?.length || 0), more = toRead(s) - known
    known = toRead(s)
    document.title = known ? `(${known}) Resume desk` : "Resume desk"
    const idle = () => !$("box").open && !busy && !reading && getSelection().isCollapsed && !$("say")?.value && document.activeElement?.tagName !== "SELECT"
    if (sum(s) !== sum(S) && idle()) await refresh(idle)
    if (more > 0) announce(more)
  } catch {}
}, 20000)
guard(begin)()
if (new URLSearchParams(location.search).has("teams")) document.head.append(h("script", {src: "static/MicrosoftTeams.min.js", onload: () => microsoftTeams.app.initialize().then(() => microsoftTeams.app.notifySuccess()).catch(console.error)}))
