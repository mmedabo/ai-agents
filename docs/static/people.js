// All people of one job: the needs, the numbers, the table, the shared shortlist, people side by side, the feedback and the quick replies.
let mode = "table", topN = 3, sort = {by: "rank", down: false}, opened = new Set(), hints = null
const NOTHING = {text: "", tier: "", need: "", choice: "", points: 0}
let pick = {...NOTHING}
const plain = () => { mode = "table"; pick = {...NOTHING}; only = versus = null; answer = ""; sort = {by: "rank", down: false} }

function all() {
  const some = people.length > 0
  return [needsPart(), h("section.everyone", {}, some && !onList && numbers(), some && !onList && page.note && h("p.summary", {}, page.note), some && onList && h("p.summary", {}, onTheWay()), proposals(), tools(), some ? body() : emptyDesk(), some && !onList && mode !== "board" && mode !== "compare" && bestPart(), some && !job.filled && helps()),
    some && !job.filled && !looks && !onList && replies()]
}
const emptyDesk = () => onList ? h("div.dropzone", {}, h("h2", {}, "Nobody is on the shortlist"), h("p", {}, "Put good people here. Then a technical colleague checks them, and the CEO says who to meet."), h("button.btn.big", {onclick: guard(() => go(job.id, "-all"))}, looks ? "Look at all people" : "Go to my resumes"))
  : h("div.dropzone", {}, h("h2", {}, looks ? "Nobody here yet" : reading?.job === job.id ? "Reading…" : "Drop the resumes here"), h("p", {}, looks ? "HR has no resumes for this job yet." : reading?.job === job.id ? "The people show here in a moment." : "PDF and Word files, or a whole folder. English or Chinese."),
    mayEdit() && reading?.job !== job.id && h("button.btn.big", {onclick: () => $("files").click()}, "Choose files"))
// "4 people are on the shortlist: 2 in the technical check, 2 wait for the CEO."
function onTheWay() {
  const n = t => people.filter(p => p.turn === t).length, parts = [[n("check"), "in the technical check"], [n("ceo"), n("ceo") === 1 ? "waits for the CEO" : "wait for the CEO"], [n("invite"), "to invite"], [n("invited"), n("invited") === 1 ? "is invited" : "are invited"], [n("stopped"), "stopped"]].filter(([x]) => x)
  return `${plural(people.length, "person is", "people are")} on the shortlist: ${parts.map(([x, t]) => `${x} ${t}`).join(", ")}. Everybody sees the same list.`
}

// ---------- what the job needs ----------
function needsPart() {
  const edit = mayEdit() && !onList, some = g => job.criteria.some(c => c.group === g)
  const chips = g => job.criteria.map((c, i) => c.group === g && [edit ? h("button.chip", {draggable: true, title: "Click to change. Drag to make it more or less important.", ondragstart: e => e.dataTransfer.setData("text/need", i), onclick: () => editCriterion(i)}, h("sup", {title: `Quick reply: R${i + 1} = …`}, `R${i + 1}`), c.label) : h("span.chip", {}, c.label), " "])
  const zone = g => h("span.zone", {ondragover: e => { if (e.dataTransfer.types.includes("text/need")) { e.preventDefault(); e.currentTarget.classList.add("over") } }, ondragleave: e => e.currentTarget.classList.remove("over"),
    ondrop: e => { const i = e.dataTransfer.getData("text/need"); if (i !== "") { e.preventDefault(); e.stopPropagation(); tryRules({criteria: job.criteria.map((c, n) => n === +i ? {...c, group: g} : c)}) } }}, chips(g), edit && h("button.plus", {"aria-label": g === "must" ? "Add a must-have" : "Add a nice-to-have", onclick: () => addCriterion(g)}, "+"))
  const speaks = S.company.speaks.join(" and "), checked = {U1: "Location", U2: "Resume language", U3: "Education", ...(speaks && {U4: "Speaks " + speaks})}
  return h("section.wish", {},
    job.filled && h("p", {style: "font-size:18px;margin-bottom:16px"}, `This job is in the archive: ${S.reasons[job.reason]}. ${job.filled_by} closed it on ${job.filled}. `, isHR() && h("button.link", {onclick: guard(async () => { await fill(false); await refresh() })}, "Open again")),
    h("p.say", {}, "We look for someone with ", zone("must"), (some("nice") || edit) && [" and it helps to have ", zone("nice")]),
    edit && tryBar(),
    h("div.about-job", {}, h("button.jobline", {onclick: jobText}, h("b", {}, "Job description"), h("span", {}, firstWords() || "Nothing here yet."), h("u", {}, job.description ? "Read it" : edit ? "Add it" : "")),
      [job.department, job.place].filter(Boolean).map(t => h("span.fact", {}, t)), edit && h("button.link", {onclick: jobSettings}, "Job details"), edit && h("button.link", {onclick: () => { hints = {job: job.id, lines: hints?.job === job.id ? hints.lines : []}; draw() }}, "Ideas")),
    edit && h("div.rules", {}, h("span", {}, "Always checked:"), Object.entries(checked).map(([k, v]) => h("label", {}, h("input", {type: "checkbox", checked: !job.off.includes(k), onchange: e => tryRules({off: e.target.checked ? job.off.filter(x => x !== k) : [...job.off, k]})}), v)),
      h("label", {title: "A person who misses something, but shows that they learn, is Maybe"}, h("input", {type: "checkbox", checked: job.trainable, onchange: e => tryRules({trainable: e.target.checked})}), "Also people who can learn the job"),
      h("button.link", {onclick: companyRules}, "Company rules")),
    edit && hintBox())
}
// The job text without the lines that this page shows already.
const firstWords = () => job.description.split("\n").map(l => l.trim()).filter(l => l && l !== job.title && !/^\W*(?:job title|position|location|department|responsibilit\w*|requirements?|about\b.*|job description)\b\s*(?::.*)?$/i.test(l)).map(l => l.replace(/^[-•*]\s*/, "")).join(" · ").slice(0, 200)
// Other rules work for this person first. Then this person asks for them. One yes is enough, and the rules work for everybody.
function tryBar() {
  if (!job.changes.length) return
  const asks = page.asked && job.changes.every(c => page.asked.changes.some(a => a.sign + a.text === c.sign + c.text)) && page.asked
  return h("div.try", {}, h("div", {}, h("b", {}, asks ? `You asked ${S.asks === "CEO" ? "the CEO" : "HR"} for this change. Until the yes, only you see it.` : "Only you see these other rules."), changeList(job.changes)),
    h("div.acts", {}, asks ? h("button.link", {onclick: guard(async () => { await api("requests/" + asks.id, "DELETE"); await refresh() })}, "Take the request back")
      : h("button.btn", {onclick: S.asks ? askForRules : guard(async () => { await api(`jobs/${job.id}/rules`, "POST", {}); await refresh(); tell("Everybody has these rules now.") })}, S.asks ? `Ask ${S.asks === "CEO" ? "the CEO" : "HR"}` : "Use them for everybody"),
      h("button.link", {onclick: guard(async () => { await api(`jobs/${job.id}/rules`, "DELETE"); await refresh() })}, "Back to the shared rules")))
}
function askForRules() {
  const why = h("textarea", {id: "why", style: "min-height:90px", placeholder: "For example: all new projects use this"})
  box(h("h2", {}, `Ask ${S.asks === "CEO" ? "the CEO" : "HR"}`), h("p", {}, "After the yes, these rules work for everybody at once."), changeList(job.changes), h("label.f", {htmlFor: "why"}, "Why? One sentence helps"), why,
    foot("Send", async () => { await api(`jobs/${job.id}/rules`, "POST", {note: why.value}); close(); await refresh(); tell(`${asked()} sees your request now.`) }))
}
// Lines of the job text that were not used, and what is usual for such a job.
function hintBox() {
  if (hints?.job !== job.id) return
  const idea = (group, text, sure) => h("div", {}, h("span", {}, text), [["must", "+ Must have"], ["nice", "+ It helps"]].map(([g, t]) => h("button.btn.small" + (sure && g === group ? ".pale.sure" : ".pale"), {onclick: guard(async () => { await putRules({criteria: [...job.criteria, {group: g, text, new: true}]}); hints.lines = hints.lines.filter(x => x !== text); draw() })}, t)))
  const {must, nice, ours} = page.ideas, nothing = !hints.lines.length && !must.length && !nice.length && !ours.length
  return h("div.unused", {}, hints.lines.length > 0 && [h("b", {}, "I did not use these lines of the text. Do you need one?"), hints.lines.map(l => idea("", l))],
    ours.length > 0 && [h("b", {}, `What you learned from ${[...new Set(ours.map(o => o.from))].join(" and ")}:`), ours.map(o => idea(o.group, o.text, true))],
    (must.length > 0 || nice.length > 0) && [h("b", {}, `Usual for ${job.title}:`), must.map(t => idea("must", t, true)), nice.map(t => idea("nice", t, true))],
    nothing && h("span", {}, "I have no more ideas for this job."), h("button.link", {onclick: () => { hints = null; draw() }}, "Close"))
}

// ---------- the numbers: each one is also a filter ----------
function numbers() {
  const n = t => people.filter(p => p.tier === t).length, read = people.length - n("unread"), scored = people.filter(p => p.score !== null)
  const average = scored.length ? Math.round(scored.reduce((s, p) => s + p.score, 0) / scored.length) : 0
  const tile = (tier, big, label, share, hue) => h("button.tile", {"aria-pressed": String(!!tier && pick.tier === tier), onclick: () => { pick.tier = tier && pick.tier !== tier ? tier : ""; if (mode !== "top") mode = "table"; draw() }}, h("b", {}, big), h("span", {}, label), h("i", {}, h("i.c-" + hue, {style: `width:${Math.round(share * 100)}%`})))
  return h("div.numbers", {}, tile("", `${read} of ${people.length}`, `checked, ${average} points on average`, read / people.length, "all"), ["good", "maybe", "few", "no"].map(t => tile(t, n(t), SAID[t], n(t) / people.length, TINT[t])))
}

// ---------- tabs and filters ----------
const filtered = () => pick.text || pick.tier || pick.need || pick.choice || pick.points || only
function tools() {
  const tab = (key, text) => h("button", {role: "tab", "aria-selected": String(mode === key), onclick: () => { mode = key; only = null; if (key === "top") topN = 3; if (key === "compare") versus ||= people.slice(0, 2).map(p => p.id); draw() }}, text)
  const place = (list, text) => list === onList ? tab("table", text) : h("button", {role: "tab", "aria-selected": "false", onclick: guard(() => go(job.id, list ? "-list" : "-all"))}, text), n = S.jobs.find(j => j.id === job.id) || {count: 0, listed: 0}
  const lists = [place(false, `${looks ? "All people" : isHR() ? "All people" : "My resumes"} ${n.count}`), !job.filled && place(true, `Shortlist ${n.listed}`)]
  const select = (key, label, options) => h("select", {"aria-label": label, onchange: e => { pick[key] = e.target.value; draw() }}, h("option", {value: ""}, label), options.map(o => Array.isArray(o[1]) ? h("optgroup", {label: o[0]}, o[1].map(([v, t]) => h("option", {value: v, selected: String(pick[key]) === v}, t))) : h("option", {value: o[0], selected: String(pick[key]) === o[0]}, o[1])))
  const needs = people.find(p => p.checks.length)?.checks || [], list = needs.map(c => [c.id, c.label]), shown = chosen().length
  return h("div.tools", {}, h("div.tabline", {}, h("div.tabs", {role: "tablist"}, looks ? lists.reverse() : lists, !onList && people.length > 0 && tab("top", "Top 3"), people.length > 1 && tab("compare", "Side by side"), !onList && !looks && people.length > 0 && tab("board", "By decision")),
      people.length > 0 && h("div.acts", {}, aiButton(people), h("button.link", {onclick: copyTable}, "Copy table"), h("a.link", {href: `/api/jobs/${job.id}/excel${onList ? "?which=shortlist" : ""}`, "data-name": "results.xlsx"}, "Excel file"))),
    /table|top/.test(mode) && people.length > 0 && h("div.filters", {}, h("input", {type: "search", id: "find", value: pick.text, placeholder: "Find a name or a word in the resumes", "aria-label": "Find", oninput: e => { pick.text = e.target.value; clearTimeout(finding); finding = setTimeout(() => { draw(); const f = $("find"); f?.focus(); f?.setSelectionRange(f.value.length, f.value.length) }, 250) }}),
      select("need", "Every need", [["Is met", list.map(([id, l]) => ["yes:" + id, l])], ["Is open or not met", list.map(([id, l]) => ["not:" + id, l])]]),
      onList ? select("choice", "Every step", Object.entries(WAITS)) : select("choice", "Every decision", [["none", "To read"], ...Object.keys(CHOICE).reverse().map(k => [k, choice(k)])]), select("points", "All points", [["80", "80 or more"], ["60", "60 or more"], ["40", "40 or more"]]),
      filtered() && h("span.shown", {}, `${shown} of ${people.length} `, h("button.link", {onclick: () => { pick = {...NOTHING}; only = null; answer = ""; draw() }}, "Show all"))))
}
let finding = 0
function chosen() {
  const words = pick.text.trim().toLowerCase(), [want, need] = pick.need.split(":"), base = mode === "top" ? people.filter(p => /good|maybe/.test(p.tier)).slice(0, topN) : people
  const met = p => p.checks.find(c => c.id === need)?.status === "yes"
  const value = {rank: p => p.rank, tier: p => p.rank, name: p => p.name.toLowerCase(), points: p => -(p.score ?? -1), met: p => -(p.musts ? p.met / p.musts : 0), firm: p => -p.firm, choice: p => onList ? Object.keys(WAITS).indexOf(p.turn) : ["shortlist", "ask", null, "no"].indexOf(p.decision)}[sort.by]
  return base.filter(p => (!only || only.includes(p.id)) && (!pick.tier || p.tier === pick.tier) && (!pick.choice || (onList ? p.turn : p.decision || "none") === pick.choice) && (!pick.points || (p.score || 0) >= +pick.points)
      && (!need || met(p) === (want === "yes")) && (!words || [p.name, p.file, p.line, p.top, p.gap, p.verdict, p.text].join("\n").toLowerCase().includes(words)))
    .sort((a, b) => { const x = value(a), y = value(b); return (x < y ? -1 : x > y ? 1 : a.rank - b.rank) * (sort.down ? -1 : 1) })
}
const copyTable = guard(async e => {
  const cell = x => { const t = String(x ?? "").replace(/[\t\r\n]+/g, " "); return /^[=+\-@]/.test(t) ? "'" + t : t }  // a resume must not add a formula to a sheet
  const rows = [["No.", "Name", "Result", "Points", "Must-haves", "Company rules", "Strong point", "Open point", "Suggestion", "Decision", "Technical check", "CEO", "File"], ...chosen().map(p => [p.rank, p.name, SAID[p.tier], p.score, `${p.met} of ${p.musts}`, `${p.firm} of ${p.firms}`, p.top, p.gap, p.action, p.decision ? choice(p.decision) : "", inWords(p.opinions.check), inWords(p.opinions.ceo), p.file])]
  await navigator.clipboard.writeText(rows.map(r => r.map(cell).join("\t")).join("\n"))
  tell("The table is copied. Paste it into Excel or an email.")
})

// ---------- the table ----------
function body() {
  if (mode === "board") return board()
  if (mode === "compare") return sideBySide()
  const list = chosen(), head = (key, text, cls = "") => h("th" + cls, {scope: "col", "aria-sort": sort.by === key ? (sort.down ? "descending" : "ascending") : "none"}, h("button", {onclick: () => { sort = {by: key, down: sort.by === key && !sort.down}; draw() }}, text))
  if (!list.length) return h("p.nobody", {}, mode === "top" && !filtered() ? "Nobody in this list fits yet." : "Nobody fits this filter.")
  return h("table.people" + (onList ? ".listed" : ""), {}, h("thead", {}, h("tr", {}, head("rank", "No.", ".n"), head("name", "Person", ".who"), head("tier", "Result", ".tier"), head("points", "Points", ".points"), head("met", "Must-haves", ".num.met"), onList ? [h("th.say", {scope: "col"}, "Technical check"), h("th.say", {scope: "col"}, "CEO"), head("choice", "Next step", ".end")] : [head("firm", "Company rules", ".num.wide"), h("th.wide", {scope: "col"}, "Strong point"), h("th.wide", {scope: "col"}, "Open point"), head("choice", "Your decision", ".end")])),
    list.map(p => h("tbody" + (opened.has(p.id) ? ".open" : ""), {id: "p" + p.id}, row(p), opened.has(p.id) && h("tr.more", {}, h("td", {colSpan: 9}, fullCard(p))))))
}
const toggle = p => { opened.has(p.id) ? opened.delete(p.id) : opened.add(p.id); draw() }
const partsOf = p => p.breakdown.map(b => `${b.label}: ${b.points} of ${b.of}`).join(" · ")
function row(p) {
  return h("tr", {onclick: e => { if (!e.target.closest("button,a") && getSelection().isCollapsed) toggle(p) }}, h("td.n", {}, p.rank), h("td.who", {}, h("button.name", {"aria-expanded": String(opened.has(p.id)), onclick: () => toggle(p)}, p.name), h("small", {}, p.line || p.verdict), onList ? h("small", {}, `Chosen by ${p.by}`) : sentence(p)),
    h("td.tier", {}, h("span.pen.c-" + TINT[p.tier], {}, SAID[p.tier]), p.trainable && h("span.pen.c-ask", {title: p.trainable}, "Can learn")),
    h("td.points", {title: partsOf(p)}, p.score, p.score !== null && h("span.bar", {"aria-hidden": "true"}, p.breakdown.map(b => h("i." + b.label[0].toLowerCase(), {style: `width:${b.points}%`})))),
    h("td.num.met", {}, p.musts > 0 && `${p.met} of ${p.musts}`), ...(onList ? [opinion(p.opinions.check, "Check"), opinion(p.opinions.ceo, "CEO"), h("td.end", {}, h("small", {}, WAITS[p.turn]), nextStep(p))] : [h("td.num.wide", {}, p.firms > 0 && `${p.firm} of ${p.firms}`), h("td.wide", {}, h("div.clamp", {title: p.top}, p.top)), h("td.wide", {}, h("div.clamp", {title: p.gap}, p.gap || "Nothing")), h("td.end", {}, marks(p))]))
}
const inWords = o => o ? `${{...CHECK, ...MEET}[o.value]}${o.note ? `. ${o.note}` : ""}` : ""
const opinion = (o, who) => h("td.say", {"data-who": who}, o ? [h("span.pen.c-" + MOOD[o.value], {}, {...CHECK, ...MEET}[o.value]), o.note && h("small", {}, `“${o.note}”`)] : h("span.none", {}, "–"))
// On the own desk: what the others said about a person that this person put on the shortlist.
function sentence(p) {
  if (!p.turn) return
  const last = p.opinions.hr || p.opinions.ceo || p.opinions.check
  return h("small", {}, h("span.pen.c-" + (last ? MOOD[last.value] : "ask"), {}, last && p.turn !== "invite" ? `${last.name}: ${{...CHECK, ...MEET, invited: "is invited", out: "off the list"}[last.value].toLowerCase()}${last.note ? `. “${last.note}”` : ""}` : p.turn === "invite" ? "The CEO wants to meet this person" : WAITS[p.turn]))
}
// The one button for the person whose turn it is.
function nextStep(p) {
  const small = (text, act, hue = "pale") => h(`button.btn.${hue}.small`, {onclick: guard(act)}, text), at = p.turn, m = (v, sign) => h("button.c-" + MOOD[v], {title: MEET[v], "aria-label": `${MEET[v]}: ${p.name}`, "aria-pressed": String(p.opinions.ceo?.value === v), onclick: guard(() => v === "pass" ? passOn(p) : opine(p, "ceo", p.opinions.ceo?.value === v ? null : v))}, sign)
  if (looks) return h("div.marks", {role: "group", "aria-label": `Your answer about ${p.name}`}, m("pass", "✕"), m("meet", "✓"))
  if (S.me.role === "employee") return small(at === "check" ? "Check" : "Look again", () => read(p), at === "check" ? "go" : "pale")
  return at === "invite" ? small("Invite", () => message(p, "invite"), "go") : at === "check" ? small("Skip the check", () => opine(p, "check", "skip")) : at === "stopped" ? small("Polite no", () => message(p, "no")) : at === "invited" ? small("Message", () => message(p, "invite")) : null
}
const marks = p => job.filled ? p.decision && h("span.pen.c-" + HUE[p.decision], {}, choice(p.decision))
  : looks ? h("div.marks", {}, h("button.c-yes", {title: "Put on the shortlist", "aria-label": `Shortlist: ${p.name}`, "aria-pressed": String(p.decision === "shortlist"), onclick: guard(() => p.decision === "shortlist" ? go(job.id, "-list") : putOnList(p))}, "✓"))
  : h("div.marks", {role: "group", "aria-label": `Your decision about ${p.name}`}, Object.keys(CHOICE).map(k => h("button.c-" + HUE[k], {title: choice(k), "aria-label": `${choice(k)}: ${p.name}`, "aria-pressed": String(p.decision === k), onclick: guard(() => mark(p, p.decision === k ? null : k))}, {no: "✕", ask: "?", shortlist: "✓"}[k])))
async function mark(p, what) {
  const before = p.decision
  await api(`resumes/${p.id}/decide`, "POST", {decision: what})
  await refresh()
  tell(what === "shortlist" ? `${p.name} is on the shortlist. The technical check starts.` : what ? `${p.name}: ${choice(what).toLowerCase()}.` : `${p.name}: no decision.`, "Undo", guard(async () => { await api(`resumes/${p.id}/decide`, "POST", {decision: before}); await refresh() }), false, surprise(p, what))
}
function fullCard(p) {
  const line = c => h("li.c-" + PEN[c.status], {}, h("span.m", {title: WORD[c.status]}, SIGN[c.status]), h("div", {}, h("b", {}, c.label), c.group === "nice" && h("small", {}, " nice to have"), h("span", {}, c.why), aiSays(p, c)))
  const list = (title, items, mark) => items.length > 0 && [h("h3", {}, title), h("ul" + mark, {}, items.map(t => h("li", {}, t)))], of = g => p.checks.filter(c => c.group === g)
  return h("div.detail", {}, p.checks.length > 0 && h("div", {}, h("h3", {}, "What the job needs"), h("ul.proof", {}, [...of("must"), ...of("nice")].map(line)), h("h3", {}, "Company rules"), h("ul.proof", {}, of("company").map(line))),
    h("div", {}, h("p.verdict", {}, p.verdict), said(p), list("Strong points", p.strong, ".good"), list("Open points", [...p.gaps, ...p.flags], ".open"), p.tier !== "no" && list(`Ask ${p.name}`, p.asks.slice(0, 4), ".questions"),
      p.breakdown.length > 0 && h("p.fine", {}, partsOf(p)),
      h("div.acts", {}, h("button.btn", {onclick: () => read(p)}, p.text ? "Read the resume" : "Look at it"), aiButton([p]), p.asks.length > 0 && p.tier !== "no" && h("button.link", {onclick: e => copy(p.asks.join("\n"), e.target)}, "Copy the questions"), p.asks.length > 0 && p.tier !== "no" && !looks && h("button.link", {onclick: guard(() => message(p, "ask"))}, "Write them as an email"), !job.filled && h("button.link", {onclick: () => wrong(p)}, "This result is wrong"))))
}
const read = guard(async p => { const id = p.id; if (!job.filled) { history.pushState(null, "", `#job-${job.id}${onList ? "-next" : ""}`); view = "one" } open = id; full = true; unfold = null; details = false; await swap(draw); scrollTo(0, 0) })
async function copy(text, button) {
  try { await navigator.clipboard.writeText(text); button.textContent = "Copied" } catch { tell("The browser did not copy. Mark the text and copy it by hand.") }
}

// ---------- the AI helper, and messages ----------
// The rules work first. A connected model helps only where they stop, and only when a person asks for it.
const Ai = () => S.ai.name[0].toUpperCase() + S.ai.name.slice(1)
const canAsk = p => p.text ? p.tier !== "no" && p.checks.some(c => c.group !== "company" && c.kind !== "ask" && /partly|missing/.test(c.status) && !c.found) : S.ai.scans && /\.pdf$/i.test(p.file)
function aiButton(some, kind = "link") {
  if (!S.ai || looks || job.filled) return
  const ps = some.filter(canAsk)
  return ps.length > 0 && h("button." + kind, {onclick: () => askAI(ps)}, some.length > 1 ? `Ask ${S.ai.name} about ${plural(ps.length, "person", "people")}` : ps[0].text ? `Ask ${S.ai.name} about the open points` : `Let ${S.ai.name} read it`)
}
function askAI(ps) {
  const scans = ps.filter(p => !p.text).length, texts = ps.length - scans, to = job
  const goes = S.ai.local ? [h("li", {}, "The model runs on this computer. Nothing leaves it."), h("li", {}, "It needs some time for each person.")]
    : [texts > 0 && h("li", {}, `The text of ${plural(texts, "resume")} goes to ${S.ai.company}, without the name, the email address and the phone number.`), scans > 0 && h("li", {}, `${plural(scans, "scan goes", "scans go")} to ${S.ai.company} as a whole file, with the name.`),
      h("li", {}, `For real people, first ask the person who looks after data protection in your company.${S.ai.name === "Gemini" ? " With a free key, Google can use this text for its own products: use a key with billing." : ""}`)]
  box(h("h2", {}, ps.length > 1 ? `Ask ${S.ai.name} about ${ps.length} people?` : `Ask ${S.ai.name} about ${ps[0].name}?`), h("p", {}, `${Ai()} looks for lines in the resume that answer the open points. It decides nothing: you say yes or no to each line.`), h("ul.sends", {}, goes),
    foot(S.ai.local ? "Start" : ps.length > 1 ? `Send ${ps.length} resumes` : "Send this resume", async () => {
      if (reading) throw new Error("I still read other files. Please wait a moment.")
      close()
      let done = 0, lines = 0
      const some = [], here = () => job?.id === to.id && !looks
      reading = {job: to.id}
      try {
        for (const p of ps) {
          tell(`${Ai()} reads ${p.name}: ${done + 1} of ${ps.length}…`, null, null, true)
          const send = () => api(`resumes/${p.id}/ai`, "POST"), r = await send(), found = r.read ? (await send()).found : r.found  // a scan: first the text, then the open points
          done++; lines += found; if (found || r.read) some.push(p.id)
        }
      } catch (e) { throw new Error(ps.length > 1 ? `${e.message} ${done} of ${ps.length} people are done.` : e.message) } finally {
        reading = null
        if (here() && view === "all" && ps.length > 1 && some.length) { plain(); only = some; answer = lines ? `${Ai()} found ${plural(lines, "line")} for ${plural(some.length, "person", "people")}. Open a row. Say yes, or say that the line proves nothing.` : `${Ai()} read the scans. Compare important lines with the original files.` }
        if (here()) await refresh()
      }
      if (only && here()) $("toast").hidden = true  // the answer stands over the quick replies
      else tell(lines ? `${Ai()} found ${plural(lines, "line")}. Say yes, or say that it proves nothing.` : some.length ? `${Ai()} read the scan. Compare important lines with the original file.` : `${Ai()} found no proof for the open points. Ask the person.`)
    }))
}
const aiSays = (p, c) => c.found?.quote && !looks && !job.filled && h("div.found", {}, h("p", {}, h("b", {}, `${S.ai ? Ai() : "The AI"} found this line: `), h("q", {}, c.found.quote), " ", c.found.why), h("div.acts", {},
  h("button.btn.small", {onclick: guard(async () => { await api(`resumes/${p.id}/confirm`, "POST", {key: c.key, value: true, shortlist: onList}); await refresh() })}, "Yes, it is met"),
  h("button.btn.quiet.small", {onclick: guard(async () => { await api(`resumes/${p.id}/ai?key=${encodeURIComponent(c.key)}`, "DELETE"); await refresh() })}, "This proves nothing")))
// A message to the person. Nothing is sent from here: read it, change it, copy it.
async function message(p, kind) {
  const m = await api(`resumes/${p.id}/letter`, "POST", {kind}), subject = h("input", {type: "text", id: "ls", value: m.subject}), text = h("textarea", {id: "lt", value: m.text, style: "min-height:300px"}), by = h("p.fine", {id: "by"}, "Written with fixed sentences. Read it, and change what you want.")
  const nicer = S.ai && h("button.btn.pale.away", {type: "button", onclick: guard(async e => { const b = e.target; b.disabled = true; b.textContent = "One moment…"; try { const n = await api(`resumes/${p.id}/letter`, "POST", {kind, nicer: true}); subject.value = n.subject; text.value = n.text; by.textContent = `Written by ${S.ai.name === "the AI" ? S.ai.model : S.ai.name}. Read every sentence before you send it.` } finally { b.disabled = false; b.textContent = `Let ${S.ai.name} write it` } })}, `Let ${S.ai.name} write it`)
  const copied = h("button.btn.pale", {type: "button", onclick: e => copy(`${subject.value}\n\n${text.value}`, e.target)}, "Copy")
  box(h("h2", {}, {invite: `Invite ${p.name}`, ask: `Questions for ${p.name}`, no: `A polite no to ${p.name}`}[kind]), h("p", {}, "The app sends nothing. Copy the text into your email."), h("label.f", {htmlFor: "ls"}, "Subject"), subject, h("label.f", {htmlFor: "lt"}, "Message"), text, by,
    kind === "invite" && onList && p.turn === "invite" ? h("div.foot", {}, nicer, copied, h("button.btn.go", {onclick: guard(async () => { await opine(p, "hr", "invited"); close() })}, "This person is invited")) : h("div.foot", {}, nicer, copied, h("button.btn", {type: "button", onclick: close}, "Close")))
}

// ---------- by decision ----------
function board() {
  const column = (k, title) => { const ps = people.filter(p => p.decision === k); return h("div", {}, h("h2", {}, title, " ", h("span", {}, ps.length)), ps.length ? ps.map(card) : h("p.nobody", {}, "Nobody")) }
  return h("div.columns", {}, column(null, "To read"), column("shortlist", choice("shortlist")), column("ask", CHOICE.ask), column("no", CHOICE.no))
}
const card = p => h("button.card", {style: glide(p), onclick: () => read(p)}, h("b", {}, h("span", {}, `${p.rank} `), p.name), h("span.pen.c-" + TINT[p.tier], {}, SAID[p.tier]), h("p", {}, p.verdict), sentence(p))

// ---------- side by side ----------
function sideBySide() {
  const pair = (versus || people.slice(0, 2).map(p => p.id)).map(id => people.find(p => p.id === id)).filter(Boolean)
  if (pair.length < 2) return h("p.nobody", {}, "Two people are necessary for this.")
  const choose = i => h("select", {"aria-label": i ? "Second person" : "First person", onchange: e => { versus = pair.map((p, n) => n === i ? +e.target.value : p.id); draw() }}, people.map(p => h("option", {value: p.id, selected: p.id === pair[i].id}, `${p.rank}. ${p.name}`)))
  return [h("div.pair", {}, choose(0), h("span", {}, "and"), choose(1)), compare(pair)]
}
const compare = ps => h("div.versus", {}, h("table", {}, h("thead", {}, h("tr", {}, h("td"), ps.map(p => h("th", {scope: "col"}, h("button.name", {onclick: () => read(p)}, p.name), h("small", {}, p.line))))),
  h("tbody", {}, h("tr", {}, h("th", {scope: "row"}, "Result"), ps.map(p => h("td", {}, h("span.pen.c-" + TINT[p.tier], {}, SAID[p.tier]), p.verdict, sentence(p)))),
    h("tr", {}, h("th", {scope: "row"}, "Strong points"), ps.map(p => h("td", {}, h("ul", {}, p.strong.map(t => h("li", {}, t)))))),
    ps[0].checks.map(c => h("tr", {}, h("th", {scope: "row"}, c.label, c.group === "nice" && h("small", {}, "nice to have")), ps.map(p => { const x = p.checks.find(y => y.id === c.id); return h("td", {}, x && [h("span.pen.c-" + PEN[x.status], {}, WORD[x.status]), x.why]) }))),
    h("tr", {}, h("th", {scope: "row"}, "Open points"), ps.map(p => h("td", {}, p.gaps.length ? h("ul", {}, p.gaps.map(t => h("li", {}, t))) : "Nothing"))),
    ps[0].breakdown.length > 0 && h("tr", {}, h("th", {scope: "row"}, "Points"), ps.map(p => h("td", {}, p.score !== null && `${p.score} of 100. ${partsOf(p)}`))))))

// ---------- feedback, and what I noticed ----------
// "Does this sorting help you?" One click says yes. "No" leads to a better rule.
const helps = () => h("div.helps", {}, h("span", {}, "Does this sorting help you?"), h("button.btn.pale.small", {onclick: guard(async e => { e.target.closest(".helps").replaceChildren("Thank you."); await api("feedback", "POST", {job: job.id, helps: true}) })}, "Yes"), h("button.btn.pale.small", {onclick: () => wrong()}, "No, change it"))
// What the decisions say about the rules. Nothing changes before the yes of one person.
function proposals() {
  const list = page.noticed.slice(0, 2)
  return list.length > 0 && h("div.noticed", {}, h("h2", {}, "I noticed something"), list.map(n => proposal(n, job.id)))
}
const proposal = (n, id, title) => h("div", {}, h("div", {}, h("b", {}, title ? `${title}: ${n.text}` : n.text), h("p", {}, n.why)), h("div.acts", {}, h("button.btn.small", {onclick: guard(async () => { const r = await api("feedback", "POST", {job: id, helps: false, note: n.why, change: n.change}); await refresh(); tell(r.done ? "The rule is changed for everybody." : `${asked()} sees this now. After the yes, it works for everybody.`) })}, S.asks ? `Ask ${S.asks === "CEO" ? "the CEO" : "HR"}` : "Change the rule"),
  h("button.btn.pale.small", {onclick: guard(async () => { await api("keep", "POST", {job: id, what: n.key, people: n.people}); await refresh() })}, "Keep the rule")))
// A person decides differently from the result: ask for the reason, one time, in the message.
const surprise = (p, what) => !p.trainable && (p.tier === "good" && what === "no" || /few|no/.test(p.tier) && what === "shortlist") ? ["Tell me why", () => wrong(p)] : null
function wrong(p) {
  const open_ = p ? p.checks.filter(c => c.group !== "company" && c.status !== "yes" && c.kind !== "ask") : [], needs = p ? open_ : job.criteria.map(c => ({key: c.text, label: c.label, group: c.group, kind: "skill"})), broken = p ? p.checks.filter(c => c.group === "company" && c.status === "no") : []
  const musts = needs.filter(c => c.group === "must"), teach = needs.filter(c => c.kind === "skill" || c.kind === "years"), field = (id, placeholder) => h("input", {type: "text", id, autocomplete: "off", placeholder}), choose = (id, list) => h("select", {id, "aria-label": "Which need?"}, list.map(c => h("option", {value: c.key}, c.label)))
  const which = choose("wn", musts), other = choose("wo", teach), words = field("ww", "The words in the resume"), more = field("wm", "For example: 5G projects"), rule = choose("wr", broken), why = h("textarea", {id: "wy", style: "min-height:80px", placeholder: "One sentence helps"})
  const lines = [musts.length && ["less", "One need is not that important:", which], teach.length && ["word", p ? "The resume says it with other words:" : "Resumes say it with other words:", other, words], broken.length && ["off", "This company rule is not right for this job:", rule], ["more", "Something is missing. The person must also have:", more], ["note", "Something else. I write it below."]].filter(Boolean)
  const form = h("div.reasons", {}, lines.map(([k, t, ...fields], i) => h("div", {}, h("label", {}, h("input", {type: "radio", name: "reason", value: k, checked: !i}), t), fields.length > 0 && h("div.fields", {onfocusin: e => e.currentTarget.parentNode.querySelector("input[type=radio]").checked = true}, fields))))
  box(h("h2", {}, p ? "What is wrong with this result?" : "What must change?"), h("p", {}, p ? `${p.name}: ${SAID[p.tier]}. ${p.verdict}` : `${job.title}: tell me, and I propose a better rule.`), form, h("label.f", {htmlFor: "wy"}, "Why?"), why,
    foot(S.asks ? `Ask ${S.asks === "CEO" ? "the CEO" : "HR"}` : "Change it", async () => {
      const k = form.querySelector(":checked").value, body = {job: job.id, helps: false, note: why.value, resume: p?.id}, key = {less: which, word: other, off: rule}[k]?.value
      const own = job.criteria.map(({group, text}) => ({group, text}))
      if (k === "less") body.change = {criteria: own.map(c => c.text === key ? {...c, group: "nice"} : c)}
      if (k === "off") body.change = {off: [...job.off, key]}
      if (k === "more") { if (!more.value.trim()) throw new Error("Please write what the person must have."); body.change = {criteria: [...own, {group: "must", text: more.value, new: true}]} }
      if (k === "word") { if (words.value.trim().length < 2) throw new Error("Please write the words of the resume."); body.word = {label: (job.criteria.find(c => c.text === key)?.teach) || key, word: words.value.trim()} }
      if (k === "note" && !why.value.trim()) throw new Error("Please write one sentence.")
      const r = await api("feedback", "POST", body); close(); await refresh()
      tell(k === "note" ? "Thank you. Everybody can read it on the page Admin." : r.done ? "The rule is changed for everybody." : `${looks ? "" : "You see the effect now. "}${asked()} says yes or no. After the yes, it works for everybody.`)
    }))
}
const shareWords = async (words, forget = {}) => { const r = await api("words/ask", "POST", {words, forget}); await refresh(); tell(r.done ? "The words are changed for everybody." : `${asked()} sees your request now.`) }

// ---------- why the first ones are first ----------
function bestPart() {
  if (!page.best.length || filtered() || looks) return
  return h("section.best", {}, h("h2", {}, page.best.length === 1 ? "Why this person comes first" : `Why these ${page.best.length} come first`), page.best.map(b => { const p = people.find(p => p.id === b.id); return p && h("div", {}, h("h3", {}, h("button.name", {onclick: () => read(p)}, p.name), h("span.pen.c-" + TINT[p.tier], {}, SAID[p.tier])),
    [["Why this person fits", b.match], ["What is special", b.stand], ["What to check", b.check]].map(([t, x]) => h("div", {}, h("b", {}, t), h("p", {}, x)))) }))
}

// ---------- quick replies ----------
const QUICK = [["0", "Check again"], ["1", "Top 3"], ["2", "Compare 1 and 2"], ["3", "Excel file"], ["4", "Ideas"], ["5", "Show all"]]
const replies = () => h("div.replies", {}, answer && h("p.answer", {role: "status"}, h("span", {}, answer), h("button.link", {onclick: () => { answer = ""; only = null; draw() }}, only ? "Show everyone" : "Close")),
  h("form", {id: "ask", onsubmit: guard(asking)}, h("div.quick", {}, QUICK.map(([k, t]) => h("button.btn.quiet.small", {type: "button", onclick: guard(() => say(k))}, h("kbd", {}, k), t))),
    h("div.line", {}, h("input", {id: "say", autocomplete: "off", "aria-label": "Quick reply", placeholder: "+ Mandarin   ~ Telecom   - Excel   why 4   who has SAP"}), h("button.btn", {}, "Send"))))
const asking = async e => { e.preventDefault(); const text = $("say").value.trim(); if (text) await say(text, true) }
async function say(text, typed) {
  const r = await api(`jobs/${job.id}/ask`, "POST", {text}), id = r.open || r.compare?.[0]
  only = r.show ?? null; answer = r.reply
  if (r.all) { plain(); answer = r.reply }
  if (r.ideas) hints = {job: job.id, lines: hints?.job === job.id ? hints.lines : []}
  if (r.compare) { mode = "compare"; versus = r.compare } else if (r.show || r.open) mode = "table"
  if (r.open) opened.add(r.open)
  await (r.changed ? refresh() : swap(draw))
  if (r.ideas) document.querySelector(".unused")?.scrollIntoView({block: "center", behavior: "smooth"})
  else if (id) (r.compare ? document.querySelector(".versus") : $("p" + id))?.scrollIntoView({block: "start", behavior: "smooth"})
  if (typed) $("say")?.focus({preventScroll: true})
  if (r.download) saveFile(`/api/jobs/${job.id}/excel`, "results.xlsx")
}
