// The three profiles, and what goes between them: requests, and yes or no.
const PEOPLE = {
  employee: ["Employee", "Checks the technical details.", ["Looks closely at the shortlist", "Can add own resumes too", "Can ask for other rules"]],
  hr: ["HR", "Skims the resumes and makes the shortlist.", ["Runs the jobs", "Says yes or no to other rules", "Invites the people"]],
  ceo: ["CEO", "Skims the people and says who to meet.", ["Reads a short text, not the resume", "Follows the open positions", "Says yes or no when HR wants other rules"]],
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
  if (!stay || /^#(who|job-\d+-next)/.test(location.hash)) history.pushState(null, "", stay ? location.hash.replace("-next", "-list") : "#home")
  await arrive()
})
function chooseProfile(m) {
  S = job = null; people = []; view = "who"
  const waits = p => [p.people && `${plural(p.people, "person", "people")} to ${{ceo: "meet", check: "check", invite: "invite"}[p.step]}`, p.requests && plural(p.requests, "request"), p.read && `${plural(p.read, "resume")} to read`].filter(Boolean)
  document.title = "Resume desk"; $("pen").hidden = true
  $("top").replaceChildren(h("span.home", {}, "Resume desk"))
  $("desk").replaceChildren(h("section.who", {}, h("h1", {}, "Who sits at the desk?"),
    h("div.seats", {}, m.profiles.map(p => h("button.seat", {onclick: () => sit(p.key), "aria-label": `Open as ${p.label}`}, face(p.key), h("h2", {}, p.label), h("p", {}, PEOPLE[p.key][1]), h("ul", {}, PEOPLE[p.key][2].map(t => h("li", {}, t))),
      waits(p).length > 0 && h("p.waits", {}, h("span.pen.c-ask", {}, waits(p).join(" · ")))))),
    h("p.fine", {}, m.empty ? [h("button.btn", {onclick: examples}, "Fill the desk with examples"), " Invented jobs and people, so that each profile has something to see."] : "There is no sign-in for now. The jobs, the rules and the shortlist are shared. Each profile has an own desk for resumes.")))
}
const examples = guard(async e => { e.target.disabled = true; e.target.textContent = "One moment…"; try { await api("examples", "POST") } finally { await begin() } })
// Always in the top bar: one click shows the same place with other eyes.
const seats = () => h("div.seats-small", {role: "group", "aria-label": "Profile"}, Object.entries(PEOPLE).map(([key, [label]]) => h("button", {"aria-pressed": String(S.me.profile === key), onclick: () => S.me.profile !== key && sit(key, true)}, label)))

// ---------- requests ----------
const HUES = {"+": "yes", "-": "no", "=": "ask"}, sign = c => ({"+": "+ ", "-": "− "}[c.sign] || "")
const changeList = cs => h("ul.changes", {}, cs.map(c => h("li", {}, h("span.pen.c-" + HUES[c.sign], {}, sign(c) + c.text))))
const requestList = () => {
  const forMe = S.requests.filter(q => q.may), mine = S.requests.filter(q => q.mine)
  return [forMe.length > 0 && h("section.asks", {}, h("h2", {}, plural(forMe.length, "request waits", "requests wait") + " for your yes"), forMe.map(oneRequest)), mine.length > 0 && h("section.asks.mine", {}, h("h2", {}, "What you asked for"), mine.map(oneRequest))]
}
