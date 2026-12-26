// All people of one job: the needs, the numbers, the table, people side by side, and the quick replies.
let mode = "table", topN = 3, sort = {by: "rank", down: false}, opened = new Set(), hints = null
const NOTHING = {text: "", tier: "", need: "", choice: "", points: 0}
let pick = {...NOTHING}
const plain = () => { mode = "table"; pick = {...NOTHING}; only = versus = null; answer = ""; sort = {by: "rank", down: false} }

function all() {
  if (looks) return [needsPart(), h("section.everyone", {}, people.length ? finalists() : emptyDesk())]
  return [needsPart(), h("section.everyone", {}, people.length ? [numbers(), page.note && h("p.summary", {}, page.note), tools(), body(), mode !== "board" && mode !== "compare" && bestPart()] : emptyDesk()), people.length > 0 && !job.filled && replies()]
}
const emptyDesk = () => h("div.dropzone", {}, h("h2", {}, looks ? "Nobody here yet" : reading?.job === job.id ? "Reading…" : "Drop the resumes here"), h("p", {}, looks ? "HR did not send anybody for this job yet." : reading?.job === job.id ? "The people show here in a moment." : "PDF and Word files, or a whole folder. English or Chinese."),
  mayEdit() && reading?.job !== job.id && h("button.btn.big", {onclick: () => $("files").click()}, "Choose files"))

// ---------- what the job needs ----------
function needsPart() {
  const edit = mayEdit(), some = g => job.criteria.some(c => c.group === g)
  const chips = g => job.criteria.map((c, i) => c.group === g && [edit ? h("button.chip", {draggable: true, title: "Click to change. Drag to make it more or less important.", ondragstart: e => e.dataTransfer.setData("text/need", i), onclick: () => editCriterion(i)}, h("sup", {title: `Quick reply: R${i + 1} = …`}, `R${i + 1}`), c.label) : h("span.chip", {}, c.label), " "])
  const zone = g => h("span.zone", {ondragover: e => { if (e.dataTransfer.types.includes("text/need")) { e.preventDefault(); e.currentTarget.classList.add("over") } }, ondragleave: e => e.currentTarget.classList.remove("over"),
    ondrop: e => { const i = e.dataTransfer.getData("text/need"); if (i !== "") { e.preventDefault(); e.stopPropagation(); tryRules({criteria: job.criteria.map((c, n) => n === +i ? {...c, group: g} : c)}) } }}, chips(g), edit && h("button.plus", {"aria-label": g === "must" ? "Add a must-have" : "Add a nice-to-have", onclick: () => addCriterion(g)}, "+"))
  const speaks = S.company.speaks.join(" and "), checked = {U1: "Location", U2: "Resume language", U3: "Education", ...(speaks && {U4: "Speaks " + speaks})}
  return h("section.wish", {},
    job.filled && h("p", {style: "font-size:18px;margin-bottom:16px"}, `This job is in the archive: ${S.reasons[job.reason]}. ${job.filled_by} closed it on ${job.filled}. `, isHR() && h("button.link", {onclick: guard(async () => { await fill(false); await refresh() })}, "Open again")),
    h("p.say", {}, "We look for someone with ", zone("must"), (some("nice") || edit) && [" and it helps to have ", zone("nice")]),
    edit && tryBar(),
    h("div.about-job", {}, h("button.jobline", {onclick: jobText}, h("b", {}, "Job description"), h("span", {}, firstWords() || "Nothing here yet."), h("u", {}, job.description ? "Read it" : edit ? "Add it" : "")),
      [job.department, job.place].filter(Boolean).map(t => h("span.fact", {}, t)), edit && h("button.link", {onclick: jobSettings}, "Job details"), edit && h("button.link", {onclick: () => { hints = {job: job.id, lines: hints?.job === job.id ? hints.lines : []}; draw() }}, "Ideas"), seeButton("link")),
    edit && h("div.rules", {}, h("span", {}, "Always checked:"), Object.entries(checked).map(([k, v]) => h("label", {}, h("input", {type: "checkbox", checked: !job.off.includes(k), onchange: e => tryRules({off: e.target.checked ? job.off.filter(x => x !== k) : [...job.off, k]})}), v)),
      h("label", {title: "A person who misses something, but shows that they learn, is Maybe"}, h("input", {type: "checkbox", checked: job.trainable, onchange: e => tryRules({trainable: e.target.checked})}), "Also people who can learn the job"),
      isHR() && h("button.link", {onclick: companyRules}, "Company rules")),
    edit && hintBox())
}
// The job text without the lines that this page shows already.
const firstWords = () => job.description.split("\n").map(l => l.trim()).filter(l => l && l !== job.title && !/^\W*(?:job title|position|location|department|responsibilit\w*|requirements?|about\b.*|job description)\b\s*(?::.*)?$/i.test(l)).map(l => l.replace(/^[-•*]\s*/, "")).join(" · ").slice(0, 200)
// Other rules work for this person first. Then HR shares them, or an employee asks for that.
function tryBar() {
  if (!job.changes.length) return
  const asks = page.asked && job.changes.every(c => page.asked.changes.some(a => a.sign + a.text === c.sign + c.text)) && page.asked
  return h("div.try", {}, h("div", {}, h("b", {}, asks ? "You asked for this change. Until the answer, only you see it." : "Only you see these other rules."), changeList(job.changes)),
    h("div.acts", {}, asks ? h("button.link", {onclick: guard(async () => { await api("requests/" + asks.id, "DELETE"); await refresh() })}, "Take the request back")
      : h("button.btn", {onclick: isHR() ? guard(async () => { await api(`jobs/${job.id}/rules`, "POST", {}); await refresh(); tell("Everybody has these rules now.") }) : askForRules}, isHR() ? "Use them for everybody" : "Ask for approval"),
      h("button.link", {onclick: guard(async () => { await api(`jobs/${job.id}/rules`, "DELETE"); await refresh() })}, "Back to the shared rules")))
}
function askForRules() {
  const why = h("textarea", {id: "why", style: "min-height:90px", placeholder: "For example: all new projects use this"})
  box(h("h2", {}, "Ask for approval"), h("p", {}, "HR or the CEO says yes or no. After a yes, the rules work for everybody."), changeList(job.changes), h("label.f", {htmlFor: "why"}, "Why? One sentence helps"), why,
    foot("Send", async () => { await api(`jobs/${job.id}/rules`, "POST", {note: why.value}); close(); await refresh(); tell("HR and the CEO see your request now.") }))
}
// Lines of the job text that were not used, and what is usual for such a job.
function hintBox() {
  if (hints?.job !== job.id) return
  const idea = (group, text, sure) => h("div", {}, h("span", {}, text), [["must", "+ Must have"], ["nice", "+ It helps"]].map(([g, t]) => h("button.btn.small" + (sure && g === group ? ".pale.sure" : ".pale"), {onclick: guard(async () => { await putRules({criteria: [...job.criteria, {group: g, text, new: true}]}); hints.lines = hints.lines.filter(x => x !== text); draw() })}, t)))
  const {must, nice} = page.ideas, nothing = !hints.lines.length && !must.length && !nice.length
  return h("div.unused", {}, hints.lines.length > 0 && [h("b", {}, "I did not use these lines of the text. Do you need one?"), hints.lines.map(l => idea("", l))],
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
  const select = (key, label, options) => h("select", {"aria-label": label, onchange: e => { pick[key] = e.target.value; draw() }}, h("option", {value: ""}, label), options.map(o => Array.isArray(o[1]) ? h("optgroup", {label: o[0]}, o[1].map(([v, t]) => h("option", {value: v, selected: String(pick[key]) === v}, t))) : h("option", {value: o[0], selected: String(pick[key]) === o[0]}, o[1])))
  const needs = people.find(p => p.checks.length)?.checks || [], list = needs.map(c => [c.id, c.label]), shown = chosen().length
  return h("div.tools", {}, h("div.tabline", {}, h("div.tabs", {role: "tablist"}, tab("table", `All ${people.length}`), tab("top", "Top 3"), tab("compare", "Side by side"), tab("board", "By decision")),
      h("div.acts", {}, geminiButton(people), h("button.link", {onclick: copyTable}, "Copy table"), h("a.link", {href: `/api/jobs/${job.id}/excel`, "data-name": "results.xlsx"}, "Excel file"))),
    /table|top/.test(mode) && h("div.filters", {}, h("input", {type: "search", id: "find", value: pick.text, placeholder: "Find a name or a word in the resumes", "aria-label": "Find", oninput: e => { pick.text = e.target.value; clearTimeout(finding); finding = setTimeout(() => { draw(); const f = $("find"); f?.focus(); f?.setSelectionRange(f.value.length, f.value.length) }, 250) }}),
      select("need", "Every need", [["Is met", list.map(([id, l]) => ["yes:" + id, l])], ["Is open or not met", list.map(([id, l]) => ["not:" + id, l])]]),
      select("choice", "Every decision", [["none", "To read"], ...Object.keys(CHOICE).reverse().map(k => [k, choice(k)])]), select("points", "All points", [["80", "80 or more"], ["60", "60 or more"], ["40", "40 or more"]]),
      filtered() && h("span.shown", {}, `${shown} of ${people.length} `, h("button.link", {onclick: () => { pick = {...NOTHING}; only = null; answer = ""; draw() }}, "Show all"))))
}
let finding = 0
function chosen() {
  const words = pick.text.trim().toLowerCase(), [want, need] = pick.need.split(":"), base = mode === "top" ? people.filter(p => /good|maybe/.test(p.tier)).slice(0, topN) : people
  const met = p => p.checks.find(c => c.id === need)?.status === "yes"
  const value = {rank: p => p.rank, tier: p => p.rank, name: p => p.name.toLowerCase(), points: p => -(p.score ?? -1), met: p => -(p.musts ? p.met / p.musts : 0), firm: p => -p.firm, choice: p => ["shortlist", "ask", null, "no"].indexOf(p.decision)}[sort.by]
  return base.filter(p => (!only || only.includes(p.id)) && (!pick.tier || p.tier === pick.tier) && (!pick.choice || (p.decision || "none") === pick.choice) && (!pick.points || (p.score || 0) >= +pick.points)
      && (!need || met(p) === (want === "yes")) && (!words || [p.name, p.file, p.line, p.top, p.gap, p.verdict, p.text].join("\n").toLowerCase().includes(words)))
    .sort((a, b) => { const x = value(a), y = value(b); return (x < y ? -1 : x > y ? 1 : a.rank - b.rank) * (sort.down ? -1 : 1) })
}
const copyTable = guard(async e => {
  const cell = x => { const t = String(x ?? "").replace(/[\t\r\n]+/g, " "); return /^[=+\-@]/.test(t) ? "'" + t : t }  // a resume must not add a formula to a sheet
  const rows = [["No.", "Name", "Result", "Points", "Must-haves", "Company rules", "Strong point", "Open point", "Suggestion", "Decision", "File"], ...chosen().map(p => [p.rank, p.name, SAID[p.tier], p.score, `${p.met} of ${p.musts}`, `${p.firm} of ${p.firms}`, p.top, p.gap, p.action, p.decision ? choice(p.decision) : "", p.file])]
  await navigator.clipboard.writeText(rows.map(r => r.map(cell).join("\t")).join("\n"))
  tell("The table is copied. Paste it into Excel or an email.")
})

// ---------- the table ----------
function body() {
  if (mode === "board") return board()
  if (mode === "compare") return sideBySide()
  const list = chosen(), head = (key, text, cls = "") => h("th" + cls, {scope: "col", "aria-sort": sort.by === key ? (sort.down ? "descending" : "ascending") : "none"}, h("button", {onclick: () => { sort = {by: key, down: sort.by === key && !sort.down}; draw() }}, text))
  if (!list.length) return h("p.nobody", {}, mode === "top" && !filtered() ? "Nobody in this list fits yet." : "Nobody fits this filter.")
  return h("table.people", {}, h("thead", {}, h("tr", {}, head("rank", "No.", ".n"), head("name", "Person", ".who"), head("tier", "Result", ".tier"), head("points", "Points", ".points"), head("met", "Must-haves", ".num.met"), head("firm", "Company rules", ".num.wide"), h("th.wide", {scope: "col"}, "Strong point"), h("th.wide", {scope: "col"}, "Open point"), head("choice", "Your decision", ".end"))),
    list.map(p => h("tbody" + (opened.has(p.id) ? ".open" : ""), {id: "p" + p.id}, row(p), opened.has(p.id) && h("tr.more", {}, h("td", {colSpan: 9}, fullCard(p))))))
}
const toggle = p => { opened.has(p.id) ? opened.delete(p.id) : opened.add(p.id); draw() }
const partsOf = p => p.breakdown.map(b => `${b.label}: ${b.points} of ${b.of}`).join(" · ")
function row(p) {
  return h("tr", {onclick: e => { if (!e.target.closest("button,a") && getSelection().isCollapsed) toggle(p) }}, h("td.n", {}, p.rank), h("td.who", {}, h("button.name", {"aria-expanded": String(opened.has(p.id)), onclick: () => toggle(p)}, p.name), h("small", {}, p.line || p.verdict), sentence(p)),
    h("td.tier", {}, h("span.pen.c-" + TINT[p.tier], {}, SAID[p.tier]), p.trainable && h("span.pen.c-ask", {title: p.trainable}, "Can learn")),
    h("td.points", {title: partsOf(p)}, p.score, p.score !== null && h("span.bar", {"aria-hidden": "true"}, p.breakdown.map(b => h("i." + b.label[0].toLowerCase(), {style: `width:${b.points}%`})))),
    h("td.num.met", {}, p.musts > 0 && `${p.met} of ${p.musts}`), h("td.num.wide", {}, p.firms > 0 && `${p.firm} of ${p.firms}`), h("td.wide", {}, h("div.clamp", {title: p.top}, p.top)), h("td.wide", {}, h("div.clamp", {title: p.gap}, p.gap || "Nothing")), h("td.end", {}, marks(p)))
}
// What the others did with this person.
const SENT = {waiting: "HR has not read it yet", shortlist: "HR sent this person to the CEO", ask: "HR calls first", no: "HR said: not now", gone: "HR has not got this resume any more"}
function sentence(p) {
  const a = p.answer, text = a ? `${a.name}: ${a.value === "meet" ? "I want to meet" : "not this one"}${a.note ? `. “${a.note}”` : ""}` : p.sent ? SENT[p.sent] : p.sender && !looks ? `Sent by ${p.sender}` : ""
  return text && h("small", {}, h("span.pen.c-" + (a ? a.value === "meet" ? "yes" : "no" : {shortlist: "yes", no: "no"}[p.sent] || "ask"), {}, text))
}
const marks = p => job.filled ? p.decision && h("span.pen.c-" + HUE[p.decision], {}, choice(p.decision)) : h("div.marks", {role: "group", "aria-label": `Your decision about ${p.name}`}, Object.keys(CHOICE).map(k =>
  h("button.c-" + HUE[k], {title: choice(k), "aria-label": `${choice(k)}: ${p.name}`, "aria-pressed": String(p.decision === k), onclick: guard(() => mark(p, p.decision === k ? null : k))}, {no: "✕", ask: "?", shortlist: "✓"}[k])))
async function mark(p, what) {
  const before = p.decision
  await api(`resumes/${p.id}/decide`, "POST", {decision: what})
  await refresh()
  tell(what ? `${p.name}: ${choice(what).toLowerCase()}.` : `${p.name}: no decision.`, "Undo", guard(async () => { await api(`resumes/${p.id}/decide`, "POST", {decision: before}); await refresh() }))
}
function fullCard(p) {
  const line = c => h("li.c-" + PEN[c.status], {}, h("span.m", {title: WORD[c.status]}, SIGN[c.status]), h("div", {}, h("b", {}, c.label), c.group === "nice" && h("small", {}, " nice to have"), h("span", {}, c.why), geminiSays(p, c)))
  const list = (title, items, mark) => items.length > 0 && [h("h3", {}, title), h("ul" + mark, {}, items.map(t => h("li", {}, t)))], of = g => p.checks.filter(c => c.group === g)
  return h("div.detail", {}, p.checks.length > 0 && h("div", {}, h("h3", {}, "What the job needs"), h("ul.proof", {}, [...of("must"), ...of("nice")].map(line)), h("h3", {}, "Company rules"), h("ul.proof", {}, of("company").map(line))),
    h("div", {}, h("p.verdict", {}, p.verdict), list("Strong points", p.strong, ".good"), list("Open points", [...p.gaps, ...p.flags], ".open"), p.tier !== "no" && list(`Ask ${p.name}`, p.asks.slice(0, 4), ".questions"),
      p.breakdown.length > 0 && h("p.fine", {}, partsOf(p)),
      h("div.acts", {}, h("button.btn", {onclick: () => read(p)}, p.text ? "Read the resume" : "Look at it"), geminiButton([p]), p.asks.length > 0 && p.tier !== "no" && h("button.link", {onclick: e => copy(p.asks.join("\n"), e.target)}, "Copy the questions"))))
}
const read = guard(async p => { const id = p.id; history.pushState(null, "", `#job-${job.id}`); view = job.filled ? "all" : "one"; open = id; unfold = null; details = false; await swap(draw); scrollTo(0, 0) })
async function copy(text, button) {
  try { await navigator.clipboard.writeText(text); button.textContent = "Copied" } catch { tell("The browser did not copy. Mark the text and copy it by hand.") }
}

// ---------- a second opinion from Gemini ----------
// Only with a key, and only when a person asks for it. Gemini shows a line of the resume. The person says yes, or that it proves nothing.
const canAsk = p => p.text ? p.tier !== "no" && p.checks.some(c => c.group !== "company" && c.kind !== "ask" && /partly|missing/.test(c.status) && !c.gemini) : /\.pdf$/i.test(p.file)
function geminiButton(some, kind = "link") {
  const ps = some.filter(canAsk)
  return S.gemini && mayEdit() && ps.length > 0 && h("button." + kind, {onclick: () => askGemini(ps)}, some.length > 1 ? `Ask Gemini about ${plural(ps.length, "person", "people")}` : ps[0].text ? "Ask Gemini about the open points" : "Let Gemini read it")
}
function askGemini(ps) {
  const scans = ps.filter(p => !p.text).length, texts = ps.length - scans, to = job
  box(h("h2", {}, ps.length > 1 ? `Ask Gemini about ${ps.length} people?` : `Ask Gemini about ${ps[0].name}?`), h("p", {}, "Gemini is an AI service of Google. It looks for lines in the resume that answer the open points. It decides nothing: you say yes or no to each line."),
    h("ul.sends", {}, texts > 0 && h("li", {}, `The text of ${plural(texts, "resume")} goes to Google, without the name, the email address and the phone number.`), scans > 0 && h("li", {}, `${plural(scans, "scan goes", "scans go")} to Google as a whole file, with the name.`),
      h("li", {}, "With a free key, Google can use this text for its own products. For real people, use a key with billing, and first ask the person who looks after data protection in your company.")),
    foot(ps.length > 1 ? `Send ${ps.length} resumes` : "Send this resume", async () => {
      if (reading) throw new Error("I still read other files. Please wait a moment.")
      close()
      let done = 0, lines = 0
      const some = [], here = () => job?.id === to.id && !looks
      reading = {job: to.id}
      try {
        for (const p of ps) {
          tell(`Gemini reads ${p.name}: ${done + 1} of ${ps.length}…`, null, null, true)
          const send = () => api(`resumes/${p.id}/gemini`, "POST"), r = await send(), found = r.read ? (await send()).found : r.found  // a scan: first the text, then the open points
          done++; lines += found; if (found || r.read) some.push(p.id)
        }
      } catch (e) { throw new Error(ps.length > 1 ? `${e.message} ${done} of ${ps.length} people are done.` : e.message) } finally {
        reading = null
        if (here() && view === "all" && ps.length > 1 && some.length) { plain(); only = some; answer = lines ? `Gemini found ${plural(lines, "line")} for ${plural(some.length, "person", "people")}. Open a row. Say yes, or say that the line proves nothing.` : "Gemini read the scans. Compare important lines with the original files." }
        if (here()) await refresh()
      }
      if (only && here()) $("toast").hidden = true  // the answer stands over the quick replies
      else tell(lines ? `Gemini found ${plural(lines, "line")}. Say yes, or say that it proves nothing.` : some.length ? "Gemini read the scan. Compare important lines with the original file." : "Gemini found no proof for the open points. Ask the person.")
    }))
}
const geminiSays = (p, c) => c.gemini?.quote && mayEdit() && h("div.found", {}, h("p", {}, h("b", {}, "Gemini found this line: "), h("q", {}, c.gemini.quote), " ", c.gemini.why), h("div.acts", {},
  h("button.btn.small", {onclick: guard(async () => { await api(`resumes/${p.id}/confirm`, "POST", {key: c.key, value: true}); await refresh() })}, "Yes, it is met"),
  h("button.btn.quiet.small", {onclick: guard(async () => { await api(`resumes/${p.id}/gemini?key=${encodeURIComponent(c.key)}`, "DELETE"); await refresh() })}, "This proves nothing")))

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
// The CEO compares the few people that HR chose.
const finalists = () => [h("h2", {}, people.length === 1 ? "The person that HR chose" : `The ${people.length} people that HR chose`), people.length <= 4 ? compare(people) : h("div.columns.one", {}, people.map(card))]

// ---------- why the first ones are first ----------
function bestPart() {
  if (!page.best.length || filtered()) return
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
