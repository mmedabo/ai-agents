// The desk: home (the pile), one person at a time, and the boxes. people.js: all people of a job, and the shared shortlist.
// profiles.js: who sits here. admin.js: rules, requests, words and what the app learned. guide.js: help.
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
const CHOICE = {no: "Not now", ask: "Ask first", shortlist: "Shortlist"}, choice = k => CHOICE[k], HUE = {no: "no", ask: "ask", shortlist: "yes"}, LEAVE = {no: "-110%,6%) rotate(-9deg", ask: "0,105%) rotate(2deg", shortlist: "110%,-14%) rotate(10deg"}
const ROLE = {admin: "HR, and adds people", hr: "HR", employee: "Employee: checks the technical details", viewer: "Management: says who to meet"}
// The steps of a person on the shortlist. The app says whose turn it is.
const CHECK = {good: "Technically good", unsure: "Not sure", no: "Not strong enough", skip: "No check needed"}, MEET = {meet: "I want to meet", pass: "Not this one"}
const WAITS = {check: "In the technical check", ceo: "Waits for the CEO", invite: "HR invites", invited: "Is invited", stopped: "Stopped"}, MOOD = {good: "yes", unsure: "ask", no: "no", skip: "few", meet: "yes", pass: "no", invited: "yes", out: "no"}
const myTurn = () => ({viewer: "ceo", employee: "check"})[S.me.role] || "invite", waitsForMe = p => onList ? p.turn === myTurn() : looks ? !p.turn && /good|maybe/.test(p.tier) : !p.decision
const isHR = () => /admin|hr/.test(S.me.role)
const plural = (n, one, many = one + "s") => `${n} ${n === 1 ? one : many}`
const calm = () => matchMedia("(prefers-reduced-motion:reduce)").matches
let S = null, job = null, people = [], page = null, view = "home", open = null, only = null, versus = null, answer = "", looks = false, next = null, unfold = null, details = false, reading = null, onList = false, full = null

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
function tell(text, label, act, stay, more) {
  clearTimeout(toastTimer)
  $("toast").hidden = true
  $("toast").replaceChildren(h("span", {}, text), ...(more ? [h("button.link", {onclick: () => { $("toast").hidden = true; more[1]() }}, more[0])] : []), h("button.link", {onclick: () => { $("toast").hidden = true; act?.() }}, label || "Close"))
  $("toast").hidden = false
  if (!stay) toastTimer = setTimeout(() => $("toast").hidden = true, 9000)
}
const guard = fn => async (...a) => { try { return await fn(...a) } catch (e) { $("box").open ? fail(e) : tell(e.message) } }

// ---------- where am I ----------
// #home, #job-3 (one person at a time), #job-3-all (all people), #job-3-list (the shared shortlist), #job-3-next (the shortlist, one person at a time), #admin, #admin-words, #guide, #who.
// The Back button of the browser works.
async function go(id, where = "") {
  const to = id ? `#job-${id}${where}` : "#home"
  if (location.hash === to) return refresh()
  history.pushState(null, "", to)
  await arrive()
}
async function arrive() {
  open = unfold = hints = full = null; details = false; opened.clear(); plain()
  if (!reading) $("toast").hidden = true
  await refresh()
  scrollTo(0, 0)
}
// still: for a refresh that nobody asked for. If the person started something meanwhile, the page stays as it is.
async function refresh(still) {
  const where = location.hash
  if (where === "#who") return chooseProfile(await api("me"))
  const state = await api("state"), at = where.match(/^#job-(\d+)(-all|-list|-next)?$/), found = at && state.jobs.find(j => j.id === +at[1]), short = /list|next/.test(at?.[2] || ""), other = where.match(/^#(admin|guide)(?:-(\w+))?$/)
  const d = found ? await api(`jobs/${found.id}${short ? "?which=shortlist" : ""}`) : other?.[1] === "admin" ? await adminData(other[2]) : null
  if (still && !still()) return
  S = state; page = d; next = null; onList = !!found && short; looks = S.me.role === "viewer"
  known = toRead(S)
  document.title = known ? `(${known}) Resume desk` : "Resume desk"
  const mail = where.match(/^#outlook-?(.*)$/)  // back from the sign-in page of Microsoft
  if (mail) { history.replaceState(null, "", "#home"); setTimeout(guard(async () => { await mailbox(); if (mail[1]) fail(new Error(decodeURIComponent(mail[1]))) })) }
  if (found) {
    job = d.job; people = d.people; view = /all|list/.test(at[2] || "") || job.filled ? "all" : "one"
    if (!people.some(p => p.id === open)) open = people.find(waitsForMe)?.id ?? null
  } else {
    job = null; people = []; view = other?.[1] || "home"
    if (view === "home") await whatIsNext()
  }
  await swap(draw)
}
// The first thing to do: for an employee and for the CEO the shortlist, for HR the new resumes.
async function whatIsNext() {
  const now = S.jobs.filter(j => !j.filled), step = myTurn(), most = key => now.filter(j => j[key]).sort((a, b) => b.today - a.today || b[key] - a[key])[0]
  const listed = step !== "invite" && most(step), start = listed || most("waiting")
  if (!start) return
  const d = await api(`jobs/${start.id}${listed ? "?which=shortlist" : ""}`)
  next = {job: start, where: listed ? "-next" : "", person: d.people.find(p => listed ? p.turn === step : !p.decision)}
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
  document.body.classList.toggle("can-mark", view === "one" && !looks && !job?.filled && isFull())
  $("top").replaceChildren(...bar().flat(Infinity).filter(Boolean))
  $("desk").replaceChildren(...{home, one, all, admin, guide: howItWorks}[view]().flat(Infinity).filter(Boolean))
}
function bar() {
  const who = S.me.profile ? seats() : h("button.btn.quiet.small" + (job ? ".wide" : ""), {onclick: myAccount}, S.me.name), home = h("button.home", {onclick: guard(() => go())}, "Resume desk"), quiet = (text, act) => h("button.btn.quiet.small", {onclick: guard(act)}, text)
  const mine = S.requests.filter(q => q.may).length, layout = view === "all" ? ["One by one", onList ? "-next" : ""] : [onList ? "The whole list" : "All people", onList ? "-list" : "-all"]
  if (!job) return [home, h("span.gap"), h("a.link", {href: "#admin", "aria-current": String(view === "admin")}, "Admin", mine > 0 && h("b.count", {"aria-label": `${mine} for you`}, mine)), h("a.link", {href: "#guide", "aria-current": String(view === "guide")}, "How it works"), S.me.profile && !!S.me.mail && S.outlook?.ready && quiet("Outlook", mailbox), who]
  return [home, h("h1", {}, job.title), view === "one" && people.length > 1 ? strip() : "", h("span.gap"), people.length > 0 && !job.filled && quiet(layout[0], () => go(job.id, layout[1])),
    !looks && !onList && !job.filled && h("button.btn.small", {onclick: () => $("files").click()}, "Add resumes"), who]
}
const mood = p => ({yes: "shortlist", ask: "ask", no: "no"})[onList ? MOOD[p.opinions[{ceo: "ceo", check: "check", invite: "hr"}[myTurn()]]?.value] : HUE[p.decision]]
const strip = () => h("div.strip", {role: "group", "aria-label": "People in this pile"}, people.map(p =>
  h("button" + (mood(p) ? ".d-" + mood(p) : ""), {title: p.name, "aria-label": p.name + (onList ? `, ${WAITS[p.turn]}` : p.decision ? ", " + choice(p.decision) : ""), "aria-current": String(p.id === open), onclick: () => show(p.id)}, h("i"))))
const show = async id => { open = id; unfold = null; details = false; await swap(draw); scrollTo(0, 0) }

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
  const left = j.positions - j.hired, note = (hue, n, one, many) => n > 0 && h("span.wait.pen.c-" + hue, {}, plural(n, one, many))
  const inside = [h("h3", {}, j.title), (j.department || j.place) && h("p.facts", {}, [j.department, j.place].filter(Boolean).join(" · ")),
    h("div.chairs", {"aria-hidden": "true"}, j.positions <= 14 && Array.from({length: j.positions}, (_, i) => chair(i < j.hired))),
    h("p", {}, j.filled ? j.reason ? `Closed: ${S.reasons[j.reason]}` : `${plural(j.hired, "position")} filled` : left ? `${left} of ${plural(j.positions, "position")} open` : `All ${j.positions} filled`),
    !j.filled && (looks ? [note("yes", j.ceo, "person to meet", "people to meet"), j.meet > 0 && h("span.wait.pen.c-few", {}, `You want to meet ${j.meet}`)]
      : isHR() ? [note("ask", j.waiting, "resume to read", "resumes to read"), note("ask", j.asking, "person to call", "people to call"), note("yes", j.invite, "person to invite", "people to invite")]
        : [note("yes", j.check, "person to check", "people to check"), note("ask", j.waiting, "own resume to read", "own resumes to read")]),
    !j.filled && j.changes.length > 0 && h("span.wait.pen.c-few", {}, "You try other rules"),
    h("small", {}, j.filled ? `Since ${j.filled}, after ${days(j.days)}` : [`Open ${j.days ? "for " + days(j.days) : "since today"}`, plural(j.received, "resume"), j.listed && `${j.listed} on the shortlist`, !/employee/.test(S.me.role) && j.check && `${j.check} in the technical check`].filter(Boolean).join(" · "))]
  return looks && j.filled ? h("div.job.old", {}, inside) : h("button.job" + (j.filled ? ".old" : ""), {onclick: guard(() => go(j.id, !j.filled && (j[myTurn()] && !j.waiting || looks && j.listed) ? "-list" : "-all"))}, inside)
}
function home() {
  const now = S.jobs.filter(j => !j.filled), old = S.jobs.filter(j => j.filled), sum = key => now.reduce((n, j) => n + (j[key] || 0), 0), free = sum("positions") - sum("hired"), mine = S.me.role === "employee"
  const waiting = sum("waiting"), turn = isHR() ? 0 : sum(myTurn()), calls = sum("asking"), hour = new Date().getHours(), hello = `Good ${hour < 12 ? "morning" : hour < 18 ? "afternoon" : "evening"}, ${S.me.name.split(" ")[0]}.`
  const start = next && guard(() => go(next.job.id, next.where)), add = isHR() ? "New job" : "Ask for a job"
  const [big, small] = !S.jobs.length ? [isHR() ? "Who do you want to hire?" : "Nothing here yet.", isHR() ? "Describe the job in one line. Then drop the resumes on the desk." : "HR makes the jobs. You can ask for one."]
    : turn && looks ? [plural(turn, "person", "people") + " to meet.", "They are on the shortlist, and the technical check is done. Read the short text, then say yes or no."]
    : turn ? [plural(turn, "person", "people") + " to check.", "They fit on paper. Look at the technical details: is the proof real? Then say what you think."]
    : waiting ? [`${plural(waiting, "resume is", "resumes are")} waiting.`, "I put the best ones first and marked the proof. You decide."]
    : [looks ? "Nobody to meet now." : "Your desk is clear.", looks ? `${plural(free, "position is", "positions are")} open. ${sum("check") ? `${plural(sum("check"), "person is", "people are")} in the technical check.` : "Open a job to look at all people."}` : calls ? `${plural(calls, "person waits", "people wait")} for your call. Open the job below.` : S.outlook?.say === "good" ? "New resumes from Outlook show here by themselves." : "Open a job and drop the resumes there."]
  const pile = Math.min(turn || waiting, 7), lean = [[9, 7, 3], [-8, 10, -4], [12, 14, 5.5], [-11, 4, -6.5], [5, 18, 2], [-4, 20, -2.5]]
  return [h("section.hero", {}, h("div", {}, h("h1", {}, big), h("p", {}, `${hello} ${small}`), mailLine(), h("div.row", {},
      next ? h("button.btn.big", {onclick: start}, `Start with ${next.job.title}`) : h("button.btn.big", {onclick: newJob}, S.jobs.length || !isHR() ? add : "Add your first job"),
      !looks && S.outlook?.ready && !S.outlook.on && S.jobs.length > 0 && h("button.btn.big.quiet", {onclick: guard(mailbox)}, "Connect Outlook"))),
    next?.person ? h("button.pile", {onclick: start, "aria-label": `Start with ${next.person.name}`}, lean.slice(0, pile - 1).reverse().map(([x, y, r]) => h("span.under", {style: `--x:${x}px;--y:${y}px;--r:${r}deg`})), h("div.sheet", {style: glide(next.person)}, paper(next.person))) : rest()),
  h("section.jobs", {}, h("div", {}, requestList(), inviteList(now), S.loose?.length > 0 && sorting(now),
    h("div.titleline", {}, h("h2", {}, now.length ? mine ? "The open jobs" : `${plural(free, "chair")} to fill` : "Jobs"), now.length > 0 && !mine && h("a.link", {href: "/api/positions/excel", "data-name": "open-positions.xlsx"}, "Excel file of all positions")),
    h("div.grid", {}, now.map(jobCard), h("button.job.new", {onclick: newJob}, h("h3", {}, add), h("span", {}, isHR() ? "One line is enough." : "HR says yes. Then the job is here for everybody."))),
    S.week?.reviewed > 0 && h("p.foot-note", {}, `In the last 7 days you read ${plural(S.week.reviewed, "resume")}. ` + (S.week.differed ? `${S.week.differed === 1 ? "One time" : S.week.differed + " times"} you chose differently from me. Tell me why, and I propose a better rule.` : "Your choices and my results agreed each time.")),
    old.length > 0 && h("details.archive", {}, h("summary", {}, `Archive, ${plural(old.length, "job")}`), h("div.grid", {}, old.map(jobCard)))))]
}
// The last step of HR: the CEO wants to meet these people.
const inviteList = now => isHR() && now.some(j => j.invite) && h("section.asks.go", {}, h("h2", {}, "The CEO wants to meet them"), now.filter(j => j.invite).map(j => h("div.ask", {}, h("div", {}, h("h3", {}, `${plural(j.invite, "person", "people")} for ${j.title}`)), h("div.acts", {}, h("button.btn", {onclick: guard(() => go(j.id, "-next"))}, "Invite")))))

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
  const heads = new Set(p.heads), proof = p.checks.map(c => c.found?.quote ? {...c, ...c.found} : c).filter(c => c.start !== null), rows = []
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
  const on = unfold === c.id, answerIt = v => guard(async () => { await api(`resumes/${p.id}/confirm`, "POST", {key: c.key, value: v, shortlist: onList}); await refresh() })
  return h("li.need.c-" + PEN[c.status] + (on ? ".open" : ""), {}, h("button", {"aria-expanded": String(on), onclick: () => { unfold = on ? null : c.id; draw(); if (!on) point(c.id) }},
      h("span.m", {title: WORD[c.status]}, SIGN[c.status]), h("span", {}, c.label), c.group === "nice" && h("small", {}, "nice to have")),
    on && h("div.more", {}, c.why, !looks && !job.filled && (c.confirmed !== null ? h("div.acts", {}, h("button.link", {onclick: answerIt(null)}, "Undo my answer"))
      : h("div.acts", {}, c.status === "yes" || c.status === "no" ? "Is this wrong?" : "Do you know?", c.status !== "yes" && h("button.btn.pale.small", {onclick: answerIt(true)}, "Yes, it is met"), c.status !== "no" && h("button.btn.pale.small", {onclick: answerIt(false)}, c.status === "yes" ? "It is not met" : "No")))), aiSays(p, c))
}
function point(id) {
  const all = [...document.querySelectorAll(".sheet mark")], m = all.filter(m => m.dataset.ids.split(" ").includes(id))
  all.forEach(x => x.classList.toggle("on", m.includes(x)))
  if (innerWidth > 1020) m[0]?.scrollIntoView({block: "center", behavior: calm() ? "auto" : "smooth"})
}
// HR and the CEO see the short text first. The technical colleagues see the whole resume.
const isFull = () => full ?? S.me.role === "employee"
const swapView = guard(async () => { full = !isFull(); unfold = null; await swap(draw); scrollTo(0, 0) })
function one() {
  if (!people.length) return [h("section.done", {}, h("h1", {}, onList ? "Nobody is on the shortlist." : looks ? "Nobody here yet." : reading?.job === job.id ? "Reading…" : "An empty desk."), h("p", {}, onList ? "Look at all people, and put the good ones on the shortlist." : looks ? "HR has no resumes for this job yet." : reading?.job === job.id ? "I read your files now. The people show here in a moment." : "Drop the resumes for this job here. PDF and Word files are fine."),
    h("div.row", {}, !looks && !onList && h("button.btn.big", {onclick: () => $("files").click()}, "Add resumes"), h("button.btn.big" + (looks || onList ? "" : ".quiet"), {onclick: guard(() => go(job.id, "-all"))}, onList ? "Look at all people" : "What do we look for?")))]
  const p = people.find(p => p.id === open)
  if (!p) return [finished()]
  const head = [h("p.said", {}, h("span.pen.c-" + TINT[p.tier], {}, SAID[p.tier]), p.trainable && [" ", h("span.pen.c-ask", {title: p.trainable}, "Can learn")], onList && ` chosen by ${p.by}`), h("h1", {id: "name", tabIndex: -1}, p.name), p.line && h("p.line", {}, p.line)]
  const strong = p.strong.length > 0 && h("div.strong", {}, h("h3", {}, "Strong points"), h("ul", {}, p.strong.slice(0, 3).map(t => h("li", {}, t))))
  if (!isFull() && p.text) return [h("section.brief", {}, h("article.sheet.short", {id: "sheet", tabIndex: 0, "aria-label": `Short text about ${p.name}`, style: glide(p)}, head, h("p.verdict", {}, p.verdict),
      h("ul.ticks", {}, p.checks.filter(c => c.group !== "company" || c.status === "no").map(c => h("li.c-" + PEN[c.status], {title: c.why}, h("span.m", {}, SIGN[c.status]), c.label))),
      h("div.twin", {}, strong, p.gaps.length > 0 && h("div.strong.open", {}, h("h3", {}, "Open points"), h("ul", {}, p.gaps.slice(0, 3).map(t => h("li", {}, t))))), said(p),
      h("div.acts", {}, h("button.btn.pale", {onclick: swapView}, "Read the whole resume"), h("button.link", {onclick: jobText}, "Job description"))), choices(p))]
  const broken = c => c.group === "company" && !looks && (c.status === "no" || c.confirmed !== null)  // the reason stands with the other lines
  const own = p.checks.filter(c => c.group !== "company" || broken(c)), firm = p.checks.filter(c => c.group === "company" && !broken(c)), last = onList ? people.at(-1) === p : !people.some(q => !q.decision && q !== p)
  return [h("section.review", {},
    h("div.stack" + (last ? ".last" : ""), {}, h("article.sheet", {id: "sheet", tabIndex: 0, "aria-label": `Resume of ${p.name}`, style: glide(p)}, paper(p))),
    h("div.note", {}, h("div", {}, head), said(p), h("p.verdict", {}, p.verdict),
      !p.text && h("div.row", {}, h("a.btn", {href: `/api/resumes/${p.id}/file`, target: "_blank", rel: "noopener", "data-name": p.file, style: "text-decoration:none"}, "Open the file"), aiButton([p], "btn.quiet")),
      strong,
      own.length > 0 && h("ul.needs", {}, own.map(c => need(p, c))),
      h("div.acts", {}, S.me.role !== "employee" && h("button.link", {onclick: swapView}, "Back to the short text"), job.description && h("button.link", {onclick: jobText}, "Read the job description"), p.text && aiButton([p])),
      p.asks.length > 0 && p.tier !== "no" && h("div.sticky", {}, h("h3", {}, `Ask ${p.name}`), h("ul", {}, p.asks.slice(0, 4).map(q => h("li", {}, q))), h("button.link", {onclick: e => copy(p.asks.join("\n"), e.target)}, "Copy the questions")),
      !looks && !localStorage.taught && p.text && !p.asks.length && h("p", {}, h("span.pen", {}, "Try this:"), " mark any words in the resume to teach me what they mean."),
      h("details.about", {open: details, ontoggle: e => details = e.target.open}, h("summary", {}, "More about this person"),
        p.stands_out && h("p", {style: "margin-top:12px"}, p.stands_out),
        p.origin && !looks && h("p", {style: "margin-top:12px"}, "Came by email from " + p.origin),
        p.gaps.length > 0 && [h("h3", {}, "Open points"), h("ul", {}, p.gaps.map(t => h("li", {}, t)))],
        !looks && firm.length > 0 && [h("h3", {}, "Company rules"), h("ul.needs", {}, firm.map(c => need(p, c)))],
        p.flags.length > 0 && [h("h3", {}, "Good to know"), h("ul", {}, p.flags.map(f => h("li", {}, f))), h("p", {}, "This does not change the result.")],
        p.breakdown.length > 0 && [h("h3", {}, `Points: ${p.score} of 100`), h("p", {}, "The points only set the order inside a group."), h("table", {}, p.breakdown.map(b => h("tr", {}, h("td", {}, b.label), h("td", {}, `${b.points} of ${b.of}`)))), h("ul", {}, p.notes.map(n => h("li", {}, n)))],
        h("p", {style: "display:flex;gap:18px;flex-wrap:wrap;margin-top:18px"}, h("a.link", {href: `/api/resumes/${p.id}/file`, target: "_blank", rel: "noopener", "data-name": p.file}, "Open the original file"), !job.filled && h("button.link", {onclick: () => wrong(p)}, "This result is wrong"),
          !looks && !onList && h("button.link", {onclick: () => sure(`Delete the resume of ${p.name}?`, "This removes the file and its text from this app.", () => api("resumes/" + p.id, "DELETE"))}, "Delete this resume"))),
      choices(p)))]
}
// What the others said about a person on the shortlist.
const said = p => p.turn && h("ul.opinions", {}, ["check", "ceo", "hr"].map(step => p.opinions[step]).map((o, i) => o && h("li", {}, h("span.pen.c-" + MOOD[o.value], {}, i ? {...MEET, invited: "Invited", out: "Off the list"}[o.value] : CHECK[o.value]), ` ${o.name}${o.note ? `: “${o.note}”` : ""}`)), h("li.now", {}, WAITS[p.turn] + "."))
// The buttons of the person whose turn it is.
function choices(p) {
  if (job.filled) return
  const button = (hue, text, act, on, key) => h("button.c-" + hue, {"aria-pressed": String(!!on), onclick: guard(act)}, text, key && h("kbd", {}, key)), arrow = (n, text, label) => people.length > 1 && h("button.arrow", {"aria-label": label, onclick: () => step(n)}, text)
  const row = (label, ...kids) => h("div.choose.ends", {role: "group", "aria-label": label}, arrow(-1, "‹", "Person before"), kids, arrow(1, "›", "Next person")), now = s => p.opinions[s]?.value
  if (!onList && !looks) return h("div.choose", {role: "group", "aria-label": "Your decision"}, Object.keys(CHOICE).map(k => button(HUE[k], choice(k), () => decide(p, k), p.decision === k, `key ${CHOICE[k][0]}`)))
  if (!onList) return row("Your choice", button("yes", p.decision === "shortlist" ? "On the shortlist" : "Put on the shortlist", () => p.decision === "shortlist" ? go(job.id, "-list") : putOnList(p), p.decision === "shortlist"))
  if (looks) return row("Your answer", button("no", MEET.pass, () => passOn(p), now("ceo") === "pass"), button("yes", MEET.meet, () => opine(p, "ceo", now("ceo") === "meet" ? null : "meet"), now("ceo") === "meet"))
  if (!isHR()) {
    const why = h("input", {type: "text", id: "tech", autocomplete: "off", value: p.opinions.check?.note || "", placeholder: "One sentence for HR and the CEO", "aria-label": "Your note about the technical details"})
    return h("div.verdict-box", {}, why, h("div.choose", {role: "group", "aria-label": "Your technical check"}, ["no", "unsure", "good"].map(v => button(MOOD[v], CHECK[v], () => opine(p, "check", v, why.value), now("check") === v))))
  }
  const off = button("no", now("hr") === "out" ? "Put back on the list" : "Take off the list", () => opine(p, "hr", now("hr") === "out" ? null : "out"))
  return row("Your step", off, p.turn === "check" ? button("few", "Skip the technical check", () => opine(p, "check", "skip")) : p.turn === "invite" ? button("yes", "Invite", () => message(p, "invite")) : p.turn === "invited" ? button("yes", "Invited", () => message(p, "invite"), true) : p.turn === "stopped" && button("few", "Write a polite no", () => message(p, "no")))
}
// One step on the shortlist. The next step starts by itself, and the next person comes.
async function opine(p, what, value, note = "") {
  const before = p.opinions[what], mine = p.turn === myTurn()
  await api(`resumes/${p.id}/opinion`, "POST", {step: what, value, note})
  if (view === "one" && value && mine) open = people.find(q => q !== p && q.turn === myTurn())?.id ?? null
  unfold = null; await refresh(); if (view === "one") scrollTo(0, 0)
  const text = !value ? "taken back" : {good: "technically good. Now the CEO decides", unsure: "not sure. The CEO reads your note", no: "not strong enough. HR and the CEO see it", skip: "no check needed. Now the CEO decides", meet: "you want to meet this person. HR invites", pass: "not this one. HR sees it", invited: "invited", out: "off the list"}[value]
  tell(`${p.name}: ${text}.`, "Undo", guard(async () => { await api(`resumes/${p.id}/opinion`, "POST", {step: what, value: before?.value ?? null, note: before?.note || ""}); open = p.id; await refresh() }))
}
// The CEO puts a person on the shortlist.
async function putOnList(p) {
  await api(`resumes/${p.id}/decide`, "POST", {decision: "shortlist"})
  if (view === "one") open = people.find(q => q !== p && waitsForMe(q))?.id ?? p.id
  await refresh()
  tell(`${p.name} is on the shortlist. The technical check starts.`, "Undo", guard(async () => { await api(`resumes/${p.id}/decide`, "POST", {decision: null}); open = p.id; await refresh() }))
}
function passOn(p) {
  if (p.opinions.ceo?.value === "pass") return opine(p, "ceo", null)
  const why = h("input", {type: "text", id: "why", autocomplete: "off", placeholder: "For example: more experience with key accounts"})
  box(h("h2", {}, `Not ${p.name}?`), h("p", {}, "HR and the technical colleague read your answer."), h("label.f", {htmlFor: "why"}, "Why? A few words help HR to find the right person"), why, foot("Say it", async () => { await opine(p, "ceo", "pass", why.value); close() }))
  why.addEventListener("keydown", e => { if (e.key === "Enter" && !composing(e)) $("box").querySelector(".go").click() })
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
    tell({shortlist: `${p.name} is on the shortlist. The technical check starts.`, ask: `${p.name}: ask first.`, no: `${p.name}: not now.`}[what], "Undo", guard(async () => {
      await api(`resumes/${p.id}/decide`, "POST", {decision: before}); open = p.id; await refresh()
    }), false, surprise(p, what))
  } catch (e) { draw(); throw e } finally { busy = false }  // the paper comes back when the choice was not saved
}
function finished() {
  const n = k => people.filter(p => (onList ? p.turn : p.decision) === k).length, key = isHR() || !onList ? "waiting" : myTurn(), more = S.jobs.find(j => j.id !== job.id && !j.filled && j[key])
  const line = (i, hue, count, text) => count > 0 && h("li", {}, h(`span.pen.c-${hue}`, {style: `--i:${i}`}, `${count} ${text}`)), whole = h("button.btn.big" + (more ? ".quiet" : ""), {onclick: guard(() => go(job.id, onList ? "-list" : "-all"))}, onList ? "See the shortlist" : "See all people")
  return h("section.done", {}, rest(), h("h1", {}, onList ? "Nobody waits for you." : "Your desk is clear."),
    h("ul", {}, onList ? [line(0, "ask", n("check"), "in the technical check"), line(1, "ask", n("ceo"), "wait for the CEO"), line(2, "yes", n("invite") + n("invited"), "to meet"), line(3, "no", n("stopped"), "stopped")] : [line(0, "yes", n("shortlist"), "on the shortlist"), line(1, "ask", n("ask"), "to call first"), line(2, "no", n("no"), "not now")]),
    h("div.row", {}, more && h("button.btn.big", {onclick: guard(() => go(more.id, key === "waiting" ? "" : "-next"))}, `Next: ${more.title}`), whole, !more && h("button.btn.big.quiet", {onclick: guard(() => go())}, "Home")))
}

// ---------- changes of a job ----------
// For everybody: HR only.
async function putJob(change) { await api("jobs/" + job.id, "PUT", change); await refresh() }
// The needs and the rules: first only for the person who changes them. people.js shows the way to everybody.
async function putRules(change, then) { const r = await api(`jobs/${job.id}/rules`, "PUT", change); then?.(r); await refresh() }
const tryRules = guard(async change => { try { await putRules(change) } catch (e) { draw(); throw e } })  // after a refused save, show what is true

// ---------- the job description ----------
const mayEdit = () => !looks && !job.filled
function jobText() {
  const text = h("textarea", {id: "jx", value: job.description, placeholder: "Paste the job description here."}), why = h("input", {type: "text", id: "jw", autocomplete: "off"})
  if (!mayEdit()) return box(h("h2", {}, "Job description"), h("p", {}, job.title), h("div.jobtext", {tabIndex: 0}, job.description || "There is no job description."), h("div.foot", {}, h("button.btn", {onclick: close}, "Close")))
  const again = guard(async () => {
    if (!text.value.trim()) throw new Error("Please paste the job description first.")
    if (isHR() && text.value !== job.description) await putJob({description: text.value})
    await putRules({read_again: true}, r => hints = {job: job.id, lines: r.unused})
    close(); tell("I read the needs again. Look at them before you share them.")
  })
  box(h("h2", {}, "Job description"), h("p", {}, job.title), h("label.f", {htmlFor: "jx"}, isHR() ? "Everybody can read this" : "Everybody can read this. HR says yes to a change"), text, !isHR() && [h("label.f", {htmlFor: "jw"}, "Why do you want to change it?"), why],
    isHR() ? foot("Save", async () => { await putJob({description: text.value}); close(); tell("The job description is saved.") }, h("button.btn.pale.away", {title: "First only you see the new needs", onclick: again}, "Read the needs again"))
      : foot("Ask for the change", async () => { await api("requests", "POST", {job: job.id, change: {description: text.value}, note: why.value}); close(); await refresh(); tell("HR sees your request now.") }))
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
  const r = await api("words", "POST", {label, word})
  localStorage.taught = 1
  getSelection().removeAllRanges()
  await refresh()
  tell(r.done ? `“${word}” counts as ${label} now, for everybody.` : `I learned it: “${word}” counts as ${label} in your results.`, "Undo", guard(async () => { await api("words", "POST", {label, word, forget: true}); await refresh() }), false, r.done ? null : [S.asks ? "Everybody shall have it" : "For everybody", guard(() => shareWords({[label]: [word]}))])
}

// ---------- sign in ----------
async function begin() {
  let m
  try { m = await api("me") } catch (e) {
    $("top").replaceChildren(); $("desk").replaceChildren(h("section.done", {}, h("h1", {}, "The desk does not answer."), h("p", {}, "I try again every few seconds. If this stays, start the app again.")))
    return setTimeout(guard(begin), 4000)
  }
  if (m.profiles && (!m.user || location.hash === "#who")) return chooseProfile(m)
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

const offices = now => { const all = [...S.company.offices, "Regional"]; return h("div.pick", {role: "radiogroup", "aria-label": "Place"}, [...all, ...(now && !all.includes(now) ? [now] : [])].map(o => h("label", {}, h("input", {type: "radio", name: "place", value: o, checked: o === now}), o))) }
const placeOf = el => el.querySelector(":checked")?.value || ""
function newJob() {
  const mine = !isHR(), field = (id, extra) => h("input", {type: "text", id, autocomplete: "off", ...extra})
  const title = field("jt", {placeholder: "For example: Sales Operations Executive"}), team = field("je", {placeholder: "I fill this in if you leave it empty"}), many = h("input", {type: "number", id: "jn", min: 1, max: 999, value: 1}), place = offices(), why = field("jw", {placeholder: "For example: two people leave in March"})
  const text = h("textarea", {id: "jd", placeholder: "Paste the job description here. Or write one line: Buyer, Singapore, 2 to 5 years, must have Excel and procurement, nice to have Mandarin"}), file = h("input", {type: "file", accept: ".pdf,.docx,.txt", id: "jdf"})
  box(h("h2", {}, mine ? "Ask for a new job" : "New job"), h("p", {}, "A title or a job description is enough. I read the needs out of the text, and you can change them after."),
    h("label.f", {htmlFor: "jt"}, "Job title"), title, h("label.f", {htmlFor: "jd"}, "Job description"), text, h("label.f", {htmlFor: "jdf"}, "Or choose a file"), file,
    h("label.f", {}, "Place"), place, h("div.two-up", {}, h("div", {}, h("label.f", {htmlFor: "je"}, "Department"), team), h("div", {}, h("label.f", {htmlFor: "jn"}, "Number of positions"), many)), mine && [h("label.f", {htmlFor: "jw"}, "Why do we need this person?"), why],
    foot(mine ? "Ask for this job" : "Create job", async () => {
      const f = new FormData(); for (const [k, v] of Object.entries({text: text.value, title: title.value, positions: many.value || 1, department: team.value, place: placeOf(place), note: why.value})) f.append(k, v)
      if (file.files[0]) f.append("file", file.files[0])
      const j = await api("jobs", "POST", f); close()
      if (j.asked) { await go(); return tell("HR sees your request now. You find the answer here.") }
      await go(j.id, "-all"); hints = {job: j.id, lines: j.unused}; draw()
      tell(j.criteria.length ? "This is what I read in your text. Click a need to change it." : "I found no clear needs in the text. Choose from the ideas, or use +.")
    }))
}
const composing = e => e.isComposing || e.keyCode === 229  // Enter that ends a Chinese word is not "Add"
function addCriterion(group) {
  const text = h("input", {type: "text", id: "ct", placeholder: "e.g. Excel, 3 years in sales, Mandarin, Degree in Accounting"})
  box(h("h2", {}, group === "must" ? "What must the person have?" : "What helps?"), h("p", {}, "Write a skill, a number of years, a language or a qualification. Use a comma between two items."),
    h("label.f", {htmlFor: "ct"}, "Requirement"), text,
    foot("Add", async () => { if (!text.value.trim()) throw new Error("Please write a requirement."); await putRules({criteria: [...job.criteria, {group, text: text.value, new: true}]}); close() }))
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
    foot("Save", async () => { const cs = job.criteria.map((x, n) => n === i ? {group: group.value, text: text.value.trim() || x.text} : x); await putRules({criteria: cs}); close() },
      h("button.btn.pale.away", {onclick: guard(async () => { await putRules({criteria: job.criteria.filter((_, n) => n !== i)}); close() })}, "Remove")))
}
function companyRules() {
  const c = S.company, ticks = (all, on) => h("div.pick", {}, all.map(x => h("label", {}, h("input", {type: "checkbox", value: x, checked: on.includes(x)}), x))), why = h("input", {type: "text", id: "why", autocomplete: "off"})
  const places = ticks(S.places, c.places), written = ticks(["English", "Chinese"], c.written_in), speaks = ticks(S.languages, c.speaks), got = el => [...el.querySelectorAll(":checked")].map(x => x.value)
  const edu = h("select", {id: "edu"}, [[1, "Secondary school"], [2, "Diploma"], [3, "Degree"], [4, "Master's degree"]].map(([v, t]) => h("option", {value: v, selected: v === c.education}, t)))
  box(h("h2", {}, "Company rules"), h("p", {}, "These rules apply to every job. Location means where the person lives now, not nationality."),
    h("label.f", {}, "The person lives in"), places, h("label.f", {}, "The resume is written in"), written, h("label.f", {htmlFor: "edu"}, "Lowest education"), edu, h("label.f", {}, "The person speaks and writes all of these"), speaks,
    !S.alone && [h("label.f", {htmlFor: "why"}, "Why? One sentence helps"), why],
    foot(S.alone ? "Save" : `Ask ${S.asks === "CEO" ? "the CEO" : "HR"}`, async () => { const r = await api("company?note=" + encodeURIComponent(why.value), "PUT", {places: got(places), written_in: got(written), education: +edu.value, speaks: got(speaks)}); await refresh(); close(); tell(r.done ? "The company rules are saved. They work for everybody." : `${asked()} sees your request now. Until the yes, the old rules work.`) }))
}
const asked = () => S.asks === "CEO" ? "The CEO" : "HR"
function jobSettings() {
  const hr = isHR(), title = h("input", {type: "text", id: "jt", value: job.title}), team = h("input", {type: "text", id: "je", value: job.department}), place = offices(job.place), why = h("input", {type: "text", id: "jw", autocomplete: "off"}), number = (id, value, min) => h("input", {type: "number", id, value, min, max: 999})
  const positions = number("jp", job.positions, 1), hired = number("jh", job.hired, 0)
  box(h("h2", {}, "Job details"), h("p", {}, `Made by ${job.creator === S.me.id ? "you" : job.creator_name || "a person who left"}. ${hr ? "A change works for everybody." : "HR says yes to a change."} Resumes stay on the desk of their owner, until somebody puts them on the shortlist.`), h("label.f", {htmlFor: "jt"}, "Job title"), title,
    h("label.f", {}, "Place"), place, h("label.f", {htmlFor: "je"}, "Department"), team,
    h("div.two-up", {}, h("div", {}, h("label.f", {htmlFor: "jp"}, "Number of positions"), positions), hr && h("div", {}, h("label.f", {htmlFor: "jh"}, "Positions filled"), hired)),
    !hr && [h("label.f", {htmlFor: "jw"}, "Why do you want to change it?"), why],
    job.creator === S.me.id && [h("label.f", {}, "Resume folder"), h("p", {style: "overflow-wrap:anywhere"}, `${S.inbox}/${job.folder}`), h("p", {}, "New files in this folder show in your list by themselves.")],
    page.history.length > 0 && h("details.history", {}, h("summary", {}, "What happened with this job"), h("ul", {}, page.history.map(x => h("li", {}, h("b", {}, x.what), h("small", {}, `${x.name}, ${x.at.slice(0, 16).replace("T", " ")}`))))),
    foot(hr ? "Save" : "Ask for the change", async () => {
      const change = {title: title.value, department: team.value, place: placeOf(place), positions: +positions.value}
      if (!hr) { await api("requests", "POST", {job: job.id, change, note: why.value}); close(); await refresh(); return tell("HR sees your request now.") }
      await putJob({...change, hired: +hired.value})
      job.hired === job.positions ? archive() : close()
    },
      hr && h("button.btn.pale.away", {onclick: guard(async () => { const j = await api(`jobs/${job.id}/copy`, "POST"); close(); await go(j.id, "-all") })}, "Copy job"),
      hr && h("button.btn.pale", {onclick: job.hired === job.positions ? archive : closeJob}, "Close this job")))
}
// Nobody deletes a job. A job that nobody needs goes to the archive too, with an honest reason.
function closeJob() {
  const why = h("div.pick", {}, Object.entries(S.reasons).filter(([k]) => k).map(([k, t], i) => h("label", {}, h("input", {type: "radio", name: "why", value: k, checked: !i}), t[0].toUpperCase() + t.slice(1))))
  box(h("h2", {}, `Close “${job.title}”?`), h("p", {}, "The job goes to the archive. The results stay, and HR can open it again. Nobody sees its shortlist any more."), h("label.f", {}, "Why"), why,
    foot("Close this job", async () => { await fill(true, why.querySelector(":checked").value); close(); await go() }))
}
const ask4 = (title, text, label, act) => box(h("h2", {}, title), h("p", {}, text), foot(label, async () => { await act(); close(); await refresh() }))
const sure = (title, text, act) => ask4(title, text, "Delete", act)
const archive = () => ask4(`All positions are filled. Move “${job.title}” to the archive?`, "The results stay, and HR can open the job again. Nobody sees its shortlist any more.", "Move to archive", async () => { await fill(true); go() })
const fill = (filled, reason = "") => api(`jobs/${job.id}/filled`, "POST", {filled, reason})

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
  const roles = (props, now) => h("select", props, ["hr", "employee", "viewer", "admin"].map(r => h("option", {value: r, selected: r === now}, ROLE[r])))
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
  const to = job, sum = {added: 0, same: 0, refused: []}, here = () => job?.id === to.id && !looks && !onList
  reading = {job: to.id}
  try {
    for (let i = 0; i < files.length; i += 6) {  // small groups: the numbers move, and nobody waits long
      tell(`Reading ${plural(files.length, "file")} for ${to.title}: ${i} done…`, null, null, true)
      if (!i && here() && !people.length) draw()
      const f = new FormData(); for (const x of files.slice(i, i + 6)) f.append("files", x)
      const r = await api(`jobs/${to.id}/resumes`, "POST", f)
      sum.added += r.added; sum.same += r.same; sum.refused.push(...r.refused)
    }
  } catch (e) { throw new Error(`${e.message} ${sum.added + sum.same} of ${files.length} files are read. Add the others again.`) } finally { reading = null; if (here() && !$("box").open) await (sum.added ? go(to.id, "-all") : refresh()) }  // new resumes: show the results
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
  if (view !== "one" || !job || onList || $("box").open || e.ctrlKey || e.metaKey || e.altKey || e.repeat || /INPUT|TEXTAREA|SELECT/.test(e.target.tagName)) return
  const p = people.find(p => p.id === open), pick = {n: "no", a: "ask", s: "shortlist"}[e.key.toLowerCase()]
  if (e.key === "ArrowRight" || e.key === "ArrowLeft") step(e.key === "ArrowRight" ? 1 : -1)
  else if (/^[a-z]$/i.test(e.key)) {
    const alone = e.timeStamp - typed > 700
    typed = e.timeStamp; clearTimeout(letter)
    if (alone && p && pick && !looks) letter = setTimeout(() => open === p.id && !$("box").open && guard(decide)(p, pick), 350)
  }
})
addEventListener("popstate", guard(arrive))
addEventListener("click", e => { const a = e.target.closest?.('a[href^="#"]'); if (a) { e.preventDefault(); history.pushState(null, "", a.getAttribute("href")); guard(arrive)() } })
// New resumes come by email or from the folder, also when this page is behind another window.
const toRead = s => { const turn = {viewer: "ceo", employee: "check"}[s.me.role] || "invite"; return s.jobs.reduce((n, j) => n + (j.filled ? 0 : j.waiting + j[turn]), 0) + (s.loose?.length || 0) }
let known = 0
function announce(n) {
  const text = looks ? `${plural(n, "new person", "new people")} to meet.` : `${n === 1 ? "Something new waits" : n + " new things wait"} for you.`
  tell(text, "Show", guard(() => go()))
  if (document.hidden && self.Notification?.permission === "granted") new Notification("Resume desk", {body: text}).onclick = guard(async () => { focus(); await go() })
}
setInterval(async () => {
  if (!S || view === "who") return
  try {
    const s = await api("state"), sum = x => x.jobs.map(j => `${j.id} ${j.count} ${j.asking} ${j.listed} ${j.hired} ${j.positions} ${j.check} ${j.ceo} ${j.invite} ${j.invited}`).join() + (x.loose?.length || 0) + x.requests.map(r => r.id + r.state), more = toRead(s) - known
    known = toRead(s)
    document.title = known ? `(${known}) Resume desk` : "Resume desk"
    const idle = () => !$("box").open && !busy && !reading && getSelection().isCollapsed && !$("say")?.value && !/SELECT|INPUT/.test(document.activeElement?.tagName)
    if (sum(s) !== sum(S) && idle()) await refresh(idle)
    if (more > 0) announce(more)
  } catch {}
}, 20000)
addEventListener("DOMContentLoaded", guard(begin))  // after the other files of the page
if (new URLSearchParams(location.search).has("teams")) document.head.append(h("script", {src: "static/MicrosoftTeams.min.js", onload: () => microsoftTeams.app.initialize().then(() => microsoftTeams.app.notifySuccess()).catch(console.error)}))
