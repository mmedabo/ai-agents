// The page Admin. Everybody can read every rule, every request, and what the app learned. One person says yes or no.
let tab = "requests", wordSearch = "", department = 0
const TABS = {requests: "Requests", rules: "Rules", words: "Words", learned: "What I learned", ai: "AI"}
async function adminData(name) {
  tab = TABS[name] ? name : "requests"
  const [data, guide] = await Promise.all([api("admin"), tab === "words" ? api("words") : null])
  return {...data, guide}
}
function admin() {
  const open = k => guard(() => { history.pushState(null, "", "#admin-" + k); return arrive() }), mine = page.requests.filter(q => q.may).length
  return [h("section.guide.admin", {}, h("h1", {}, "Admin"), h("p.lead", {}, "Everybody can read the rules and ask for a change. One person says yes or no: HR. When HR asks, the CEO says yes or no. After the yes, the rule works for everybody at once."),
    h("div.tabs", {role: "tablist"}, Object.entries(TABS).map(([k, t]) => h("button", {role: "tab", "aria-selected": String(k === tab), onclick: open(k)}, t, k === "requests" && mine > 0 && h("b.count", {}, mine)))),
    {requests: requestsTab, rules: rulesTab, words: wordsTab, learned: learnedTab, ai: aiTab}[tab]())]
}

// ---------- requests ----------
const day = at => at.slice(0, 10)
function requestsTab() {
  const waiting = page.requests.filter(q => q.state === "waiting"), old = page.requests.filter(q => q.state !== "waiting")
  return [h("h2", {}, waiting.length ? `${plural(waiting.length, "request waits", "requests wait")}` : "Nothing waits"), waiting.length ? waiting.map(oneRequest) : h("p.lead", {}, "Do you want another rule? Open a job and click “No, change it”, or open Rules on this page."),
    old.length > 0 && [h("h2", {}, "Answered"), h("ul.log", {}, old.map(q => h("li", {}, h("span.pen.c-" + (q.state === "yes" ? "yes" : "no"), {}, q.state === "yes" ? "Yes" : "No"), h("div", {}, h("b", {}, q.title), h("p.clamp", {title: q.what}, q.what), h("small", {}, `${q.name} asked on ${day(q.made)}${q.note ? `: “${q.note}”` : ""}. ${q.answered_by} said ${q.state} on ${day(q.answered)}${q.answer ? `: “${q.answer}”` : ""}.`)))))]]
}
// One request, on this page and on the home page.
function oneRequest(q) {
  const forget = guard(async () => { await api("requests/" + q.id, "DELETE"); await refresh() })
  const yes = guard(async () => { await api("requests/" + q.id, "POST", {yes: true}); await refresh(); tell(q.kind === "new" ? `${q.title} is an open job now.` : `${q.title}: the change works for everybody now.`) })
  return h("div.ask", {}, h("div", {}, h("h3", {}, q.mine ? q.title : q.kind === "new" ? `${q.name} asks for a new job: ${q.title}` : `${q.name} wants to change: ${q.title}`),
      q.note && h("p", {}, `“${q.note}”`), q.changes.length > 0 && changeList(q.changes), q.description && h("details", {}, h("summary", {}, "Read the job description"), h("div.jobtext", {}, q.description))),
    h("div.acts", {}, q.may ? [h("button.btn", {onclick: yes}, "Yes"), h("button.btn.pale", {onclick: () => sayNo(q)}, "No…")]
      : q.state === "waiting" ? [h("span.pen.c-ask", {}, `Waits for ${q.who === "CEO" ? "the CEO" : q.who}`), q.mine && h("button.link", {onclick: forget}, "Take it back")]
        : [h("span.pen.c-" + (q.state === "yes" ? "yes" : "no"), {}, `${q.answered_by} said ${q.state}`), q.answer && h("p", {}, `“${q.answer}”`), h("button.link", {onclick: forget}, "Put away")]))
}
function sayNo(q) {
  const why = h("textarea", {id: "why", style: "min-height:90px", placeholder: "For example: not before March"})
  box(h("h2", {}, "Say no"), h("p", {}, `${q.name} reads your answer. The shared rules stay as they are.`), h("label.f", {htmlFor: "why"}, "Why? One sentence helps"), why,
    foot("Say no", async () => { await api("requests/" + q.id, "POST", {yes: false, text: why.value}); close(); await refresh() }))
}

// ---------- the rules in use ----------
function rulesTab() {
  const c = S.company, edu = ["", "Secondary school", "Diploma", "Degree", "Master's degree", "PhD"][c.education]
  const row = (a, b) => h("tr", {}, h("th", {scope: "row"}, a), h("td", {}, b)), needs = (j, g) => j.needs.filter(n => n.group === g).map(n => h("span.fact", {}, n.label))
  return [h("h2", {}, "Company rules"), h("p.lead", {}, "They count for every job."), h("table.plain", {}, h("tbody", {}, row("Location: the person lives in", c.places.join(", ")), row("The resume is written in", c.written_in.join(" or ")), row("Education", `${edu} or higher`), row("The person speaks and writes", c.speaks.join(" and ") || "any language"))),
    h("button.btn.pale", {onclick: companyRules}, S.alone ? "Change them" : "Ask for a change"),
    h("h2", {}, "The rules of each job"), page.jobs.length ? page.jobs.map(j => h("div.ruleset", {}, h("div", {}, h("h3", {}, j.title), h("small", {}, [j.department, j.place, j.trainable && "also people who can learn the job", j.off.length > 0 && `${plural(j.off.length, "company rule")} off`].filter(Boolean).join(" · "))),
      h("div", {}, h("p", {}, h("b", {}, "Must have "), needs(j, "must").length ? needs(j, "must") : "nothing yet"), needs(j, "nice").length > 0 && h("p", {}, h("b", {}, "It helps "), needs(j, "nice"))), h("button.link", {onclick: guard(() => go(j.id, "-all"))}, "Open"))) : h("p.lead", {}, "There is no open job."),
    h("h2", {}, "How I make the groups"), h("dl.groups", {}, GROUPS.map(([k, t]) => [h("dt", {}, h("span.pen.c-" + TINT[k], {}, SAID[k])), h("dd", {}, t)])),
    h("p.lead", {}, "These lines are fixed. The points only set the order inside a group: 50 for the must-haves, 30 for what helps, 20 for the work background."),
    h("a.link", {href: "/api/rules", "data-name": "rules-for-resumes.md"}, "All rules as one text file, for Copilot or another assistant")]
}

// ---------- words ----------
function wordsTab() {
  const guide = page.guide, find = wordSearch.trim().toLowerCase(), hit = g => [g.name, ...g.english, ...g.chinese, ...g.added.map(a => a.word)].some(w => w.toLowerCase().includes(find))
  department = Math.min(department, guide.length - 1)
  const list = find ? guide.flatMap(d => d.groups).filter(hit) : guide[department].groups
  return [h("p.lead", {}, "“Purchasing”, “sourcing” and “采购” all count as Procurement. The app looks for all of them before it says that something is missing. A word that you add works for your results first."), ownWords(),
    h("div.filters", {}, h("input", {type: "search", id: "find", value: wordSearch, placeholder: "Find a word, in English or Chinese", "aria-label": "Find a word", oninput: e => { wordSearch = e.target.value; clearTimeout(finding); finding = setTimeout(() => { draw(); const f = $("find"); f?.focus(); f?.setSelectionRange(f.value.length, f.value.length) }, 250) }}),
      h("button.btn", {onclick: addNeed}, "Add a need")),
    !find && h("div.tabs.small", {role: "tablist"}, guide.map((d, i) => h("button", {role: "tab", "aria-selected": String(i === department), onclick: () => { department = i; draw() }}, d.name))),
    h("div.wordlist", {}, list.length ? list.map(wordRow) : h("p.nobody", {}, "Nothing found."))]
}
const ownWords = () => Object.keys(page.mine).length > 0 && h("div.noticed", {}, h("h2", {}, "Only you have these words"), h("div", {}, h("div", {}, changeList(Object.entries(page.mine).flatMap(([label, ws]) => ws.map(w => ({sign: "=", text: `“${w}” counts as ${label}`}))))), h("div.acts", {}, h("button.btn.small", {onclick: guard(() => shareWords(page.mine))}, "Everybody shall have them"))))
const changeWord = (label, word, forget) => guard(async () => { await api("words", "POST", {label, word, forget}); await refresh() })()
const wordRow = g => h("div.wordrow", {}, h("h3", {}, g.name), h("p", {}, g.english.join(", ")), h("p", {lang: "zh"}, g.chinese.join("、")),
  h("div.words", {}, g.added.map(a => h("span" + (a.mine ? ".mine" : ""), {}, a.word, h("button", {"aria-label": "Remove " + a.word, title: a.mine ? "Only you have this word" : "Everybody has this word", onclick: () => a.mine || !S.asks ? changeWord(g.name, a.word, true) : guard(() => shareWords({}, {[g.name]: [a.word]}))()}, "×"))), h("button.link", {onclick: () => addWord(g.name)}, "Add a word")))
function addWord(name) {
  const word = h("input", {type: "text", id: "cw", autocomplete: "off"})
  box(h("h2", {}, name), h("label.f", {htmlFor: "cw"}, `Another word that means ${name}`), word, foot("Add word", async () => { if (!word.value.trim()) throw new Error("Please write a word."); await api("words", "POST", {label: name, word: word.value}); close(); await refresh() }))
  word.addEventListener("keydown", e => { if (e.key === "Enter" && !composing(e)) $("box").querySelector(".go").click() }); word.focus()
}
function addNeed() {
  const name = h("input", {type: "text", id: "cn", autocomplete: "off", placeholder: "For example: LoRaWAN"}), more = h("input", {type: "text", id: "cw", autocomplete: "off", placeholder: "For example: LoRa, low power network, 低功耗广域网"})
  box(h("h2", {}, "Add a need"), h("p", {}, "For a skill that the guide does not have."), h("label.f", {htmlFor: "cn"}, "Name"), name, h("label.f", {htmlFor: "cw"}, "Words that mean the same, with a comma between two words"), more,
    foot("Add", async () => {
      const list = more.value.split(/[,，、;]/).map(w => w.trim()).filter(Boolean)
      if (!name.value.trim() || !list.length) throw new Error("Please write a name and one word or more.")
      for (const word of list) await api("words", "POST", {label: name.value.trim(), word})
      close(); department = 0; wordSearch = ""; await refresh()
    }))
}

// ---------- what the app learned ----------
function learnedTab() {
  const a = page.agreement, all = a.same + a.other, learned = page.requests.filter(q => q.state === "yes" && q.kind !== "new"), notes = page.feedback.filter(f => f.note)
  return [h("div.score", {}, h("b", {}, all ? `${Math.round(100 * a.same / all)}%` : "–"), h("p.lead", {}, all ? `People decided the same as my result ${a.same} of ${all} times. Each better rule brings this number up. ` : "People did not decide anything yet. ", a.helps + a.not > 0 && `“This sorting helps me”: ${a.helps} yes, ${a.not} no.`)),
    h("h2", {}, "I noticed something"), page.noticed.length ? h("div.noticed", {}, page.noticed.map(n => proposal(n, n.job, n.title))) : h("p.lead", {}, "Nothing now. I compare my results with what people choose. When two people or more show the same thing, I propose a better rule here."),
    h("h2", {}, "The knowledge of the company"), h("p.lead", {}, "People asked for these rules, and one person said yes. They work without AI, and new jobs of the same kind start from them."),
    learned.length ? h("ul.log", {}, learned.map(q => h("li", {}, h("span.pen.c-yes", {}, "Rule"), h("div", {}, h("b", {}, q.what), h("small", {}, `${q.title}. ${q.name} asked${q.note ? `: “${q.note}”` : ""}. ${q.answered_by} said yes on ${day(q.answered)}.`))))) : h("p.nobody", {}, "Nothing yet."),
    notes.length > 0 && [h("h2", {}, "What people say about the sorting"), h("ul.log", {}, notes.map(f => h("li", {}, h("span.pen.c-" + (f.helps ? "yes" : "ask"), {}, f.helps ? "Helps" : "Change it"), h("div", {}, h("b", {}, `“${f.note}”`), h("small", {}, `${f.name}, ${f.title}, ${day(f.at)}`)))))]]
}

// ---------- AI ----------
function aiTab() {
  const lines = (...t) => h("pre.lines", {}, t.join("\n")), way = (title, text, ...t) => h("div.ruleset", {}, h("div", {}, h("h3", {}, title), h("small", {}, text)), lines(...t))
  return [h("h2", {}, S.ai ? `${S.ai.name === "the AI" ? S.ai.model : S.ai.name} is connected` : "The rules do the work. AI is off."),
    h("p.lead", {}, "The rules sort every resume, make the summary and the questions, and learn from your decisions. A connected model helps only where they stop: it looks for a line that answers an open point, it reads a scan, and it writes a message in a nicer way. It never changes a result."),
    S.ai && h("p.lead", {}, S.ai.local ? `The model ${S.ai.model} runs on this computer. Nothing leaves it.` : `Model: ${S.ai.model}. The text goes to ${S.ai.company} only when a person clicks “Ask ${S.ai.name}” or “Let ${S.ai.name} write it”.`),
    h("h2", {}, S.ai ? "Connect another model" : "Connect a model"), h("p.lead", {}, "Write these lines into the file .env beside README.md. Then start the app again. Never write a key into a chat or an email."),
    way("A small model on this computer", "Nothing leaves the computer. For example with Ollama or LM Studio. It reads text only, no scans.", "HR_AI=openai", "HR_AI_URL=http://localhost:11434/v1", "HR_AI_MODEL=qwen3:4b-instruct"),
    way("Claude", "Cloud service of Anthropic. Run “pip install anthropic” one time.", "HR_AI=claude", "HR_AI_KEY=your-key"),
    way("Gemini", "Cloud service of Google.", "HR_AI=gemini", "HR_AI_KEY=your-key"),
    way("Another service", "Every service that has the OpenAI format.", "HR_AI=openai", "HR_AI_URL=https://address-of-the-service/v1", "HR_AI_MODEL=name-of-the-model", "HR_AI_KEY=your-key")]
}
