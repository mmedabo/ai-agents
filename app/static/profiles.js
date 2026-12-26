// The three profiles, and what goes between them: requests, and yes or no.
const PEOPLE = {
  employee: ["Employee", "Sorts resumes with the shared rules.", ["Own desk, own results", "Can ask for a new job or other rules", "Sends the best people to HR"]],
  hr: ["HR", "Runs the jobs and decides who goes on.", ["Makes jobs and rules for everybody", "Says yes or no to requests", "Puts people on the shortlist"]],
  ceo: ["CEO", "Meets the best people, and follows the open positions.", ["Sees only people that HR chose", "Says who to meet", "Says yes or no to requests"]],
}
// One line drawing for each profile, in the style of the chairs.
function face(key) {
  const s = document.createElementNS("http://www.w3.org/2000/svg", "svg"), pen = 'fill="none" stroke="#0f2233" stroke-width="3.4" stroke-linecap="round" stroke-linejoin="round"'
  s.setAttribute("viewBox", "0 0 150 104"); s.setAttribute("aria-hidden", "true"); s.setAttribute("class", "face")
  const person = (x, hue) => `<circle cx="${x}" cy="26" r="13" fill="${hue}" stroke="#0f2233" stroke-width="3.4"/><path d="M${x - 23} 78V66q0-19 23-19t23 19v12" fill="${hue}" stroke="#0f2233" stroke-width="3.4" stroke-linejoin="round"/>`
  s.innerHTML = person(52, {employee: "#ffe45c", hr: "#a6f0ae", ceo: "#ffb3c4"}[key]) + `<path d="M8 80h134M20 80v20M130 80v20" ${pen}/>` + {
    employee: `<g ${pen}><rect x="92" y="38" width="32" height="40" rx="3" fill="#fff" transform="rotate(5 108 58)"/><rect x="88" y="34" width="32" height="42" rx="3" fill="#fff"/><path d="M95 45h18M95 54h18M95 63h11"/></g>`,
    hr: `<g ${pen}><rect x="86" y="32" width="34" height="45" rx="3" fill="#fff"/><path d="M94 43h18"/><path d="M94 55h18" stroke="#a6f0ae" stroke-width="8"/><path d="M94 55h18M94 67h10"/><path d="M118 58l12-22 8 4-12 22-9 5z" fill="#a6f0ae"/></g>`,
    ceo: `<g ${pen}><path d="M92 56h26v12q0 10-10 10h-6q-10 0-10-10z" fill="#fff"/><path d="M118 60h5q5 0 5 5t-5 5h-6M99 47q-3-5 0-9M108 47q-3-5 0-9"/></g>`,
  }[key]
  return s
}
const sit = guard(async (key, stay) => {
  await api("profile", "POST", {name: key})
  if (!stay || /^#(who|job-\d+-seen)/.test(location.hash)) history.pushState(null, "", "#home")
  await arrive()
})
function chooseProfile(m) {
  S = job = null; people = []; view = "who"
  const waits = p => [p.meet && `${plural(p.meet, "person", "people")} to meet`, p.key !== "employee" && p.requests && plural(p.requests, "request"), p.read && `${plural(p.read, "resume")} to read`].filter(Boolean)
  document.title = "Resume desk"; $("pen").hidden = true
  $("top").replaceChildren(h("span.home", {}, "Resume desk"))
  $("desk").replaceChildren(h("section.who", {}, h("h1", {}, "Who sits at the desk?"),
    h("div.seats", {}, m.profiles.map(p => h("button.seat", {onclick: () => sit(p.key), "aria-label": `Open as ${p.label}`}, face(p.key), h("h2", {}, p.label), h("p", {}, PEOPLE[p.key][1]), h("ul", {}, PEOPLE[p.key][2].map(t => h("li", {}, t))),
      waits(p).length > 0 && h("p.waits", {}, h("span.pen.c-ask", {}, waits(p).join(" · ")))))),
    h("p.fine", {}, m.empty ? [h("button.btn", {onclick: examples}, "Fill the desk with examples"), " Invented jobs and people, so that each profile has something to see."] : "There is no sign-in for now. Each profile has an own desk and own results. The jobs are shared.")))
}
const examples = guard(async e => { e.target.disabled = true; e.target.textContent = "One moment…"; try { await api("examples", "POST") } finally { await begin() } })
// Always in the top bar: one click shows the same place with other eyes.
const seats = () => h("div.seats-small", {role: "group", "aria-label": "Profile"}, Object.entries(PEOPLE).map(([key, [label]]) => h("button", {"aria-pressed": String(S.me.profile === key), onclick: () => S.me.profile !== key && sit(key, true)}, label)))

// ---------- requests ----------
const HUES = {"+": "yes", "-": "no", "=": "ask"}, sign = c => ({"+": "+ ", "-": "− "}[c.sign] || "")
const changeList = cs => h("ul.changes", {}, cs.map(c => h("li", {}, h("span.pen.c-" + HUES[c.sign], {}, sign(c) + c.text))))
function requestList() {
  const mine = S.me.role === "employee", list = S.requests || []
  if (!list.length) return
  const settle = (r, yes) => yes ? guard(async () => { await api("requests/" + r.id, "POST", {yes: true}); await refresh(); tell(r.job ? `${r.title}: the change works for everybody now.` : `${r.title} is an open job now.`) })() : sayNo(r)
  const forget = r => guard(async () => { await api("requests/" + r.id, "DELETE"); await refresh() })()
  return h("section.asks", {}, h("h2", {}, mine ? "What you asked for" : plural(list.length, "request waits", "requests wait") + " for your yes"),
    list.map(r => h("div.ask", {}, h("div", {}, h("h3", {}, mine ? r.title : r.job ? `${r.name} wants to change ${r.title}` : `${r.name} asks for a new job: ${r.title}`),
        r.note && h("p", {}, `“${r.note}”`), r.changes.length > 0 && changeList(r.changes), r.description && h("details", {}, h("summary", {}, "Read the job description"), h("div.jobtext", {}, r.description))),
      h("div.acts", {}, !mine ? [h("button.btn", {onclick: () => settle(r, true)}, "Yes"), h("button.btn.pale", {onclick: () => settle(r, false)}, "No…")]
        : r.state === "waiting" ? [h("span.pen.c-ask", {}, "Waits for HR or the CEO"), h("button.link", {onclick: () => forget(r)}, "Take it back")]
          : [h("span.pen.c-" + (r.state === "yes" ? "yes" : "no"), {}, `${r.answered_by} said ${r.state}`), r.answer && h("p", {}, `“${r.answer}”`), h("button.link", {onclick: () => forget(r)}, "Put away")]))))
}
function sayNo(r) {
  const why = h("textarea", {id: "why", style: "min-height:90px", placeholder: "For example: not before March"})
  box(h("h2", {}, "Say no"), h("p", {}, `${r.name} reads your answer. The shared job stays as it is.`), h("label.f", {htmlFor: "why"}, "Why? One sentence helps"), why,
    foot("Say no", async () => { await api("requests/" + r.id, "POST", {yes: false, text: why.value}); close(); await refresh() }))
}
