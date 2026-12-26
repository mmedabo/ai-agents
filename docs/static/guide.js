// The word guide, and the page that explains the app.
let wordSearch = "", department = 0
function words() {
  const find = wordSearch.trim().toLowerCase(), hit = g => [g.name, ...g.english, ...g.chinese, ...g.added.map(a => a.word)].some(w => w.toLowerCase().includes(find))
  department = Math.min(department, page.length - 1)
  const list = find ? page.flatMap(d => d.groups).filter(hit) : page[department].groups
  return [h("section.guide", {}, h("h1", {}, "Words that mean the same"),
    h("p.lead", {}, "“Purchasing”, “sourcing” and “采购” all count as Procurement. The app looks for all of them before it says that something is missing. ", isHR() ? "Words that you add work for everybody." : "Words that you add work only for your results."),
    h("div.filters", {}, h("input", {type: "search", id: "find", value: wordSearch, placeholder: "Find a word, in English or Chinese", "aria-label": "Find a word", oninput: e => { wordSearch = e.target.value; clearTimeout(finding); finding = setTimeout(() => { draw(); const f = $("find"); f?.focus(); f?.setSelectionRange(f.value.length, f.value.length) }, 250) }}),
      h("button.btn", {onclick: addNeed}, "Add a need"), h("a.link", {href: "/api/rules", "data-name": "rules-for-resumes.md"}, "Rules file for Copilot")),
    !find && h("div.tabs", {role: "tablist"}, page.map((d, i) => h("button", {role: "tab", "aria-selected": String(i === department), onclick: () => { department = i; draw() }}, d.name))),
    h("div.wordlist", {}, list.length ? list.map(wordRow) : h("p.nobody", {}, "Nothing found.")))]
}
const changeWord = (label, word, forget) => guard(async () => { await api("words", "POST", {label, word, forget}); await refresh() })()
const wordRow = g => h("div.wordrow", {}, h("h3", {}, g.name), h("p", {}, g.english.join(", ")), h("p", {lang: "zh"}, g.chinese.join("、")),
  h("div.words", {}, g.added.map(a => h("span.mine", {}, a.word, a.mine && h("button", {"aria-label": "Remove " + a.word, onclick: () => changeWord(g.name, a.word, true)}, "×"))), h("button.link", {onclick: () => addWord(g.name)}, "Add a word")))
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

const REPLIES = [["0", "Reads the rules again and checks everybody"], ["1 or top 5", "Shows the best three, or the best five"], ["2 or 1 vs 3", "Puts two people side by side"], ["3 or excel", "Makes the Excel file"], ["4 or suggest", "Gives ideas for needs"], ["5", "Shows everybody again"],
  ["+ Mandarin", "Adds a must-have"], ["~ Telecom", "Adds something that helps"], ["- Excel", "Takes a need away"], ["R2 = 1-3y", "Changes the second need"], ["off U3, on U3", "Switches a company rule off or on: U1 location, U2 resume language, U3 education, U4 spoken language"],
  ["trainable on", "Also shows people who can learn the job"], ["why 4", "Says why person 4 has this result"], ["who has SAP", "Finds the people whose resume mentions it"]]
const GROUPS = [["good", "The resume shows every company rule and every must-have."], ["maybe", "Something is not clear. The app gives the questions for a short call."], ["few", "The resume says too little about the must-haves. Nothing is proved against the person."], ["no", "The resume shows that a company rule or a must-have is not met."], ["unread", "A scan, a photo or an old Word file. Ask for a PDF."]]
function howItWorks() {
  const steps = {employee: [["Choose a job", "HR made the rules for it. You can try other rules: first only you see them, then you can ask for approval."], ["Drop the resumes", "PDF or Word, English or Chinese. A whole folder is fine."], ["Look at the results", "The best people stand first. Each result shows its proof."], ["Send people to HR", "You see what HR and the CEO say."]],
    hr: [["Make a job", "Paste the job description. The app reads the needs out of it."], ["Drop the resumes", "PDF or Word, English or Chinese. A whole folder is fine. Employees and Outlook can bring people too."], ["Look at the results", "The best people stand first. Each result shows its proof, and you can correct it."], ["Decide", "Shortlist: the CEO sees the person. Ask first: call. Not now: the person stays in the list."]],
    ceo: [["See who HR chose", "Two people or more stand side by side."], ["Say yes or no", "“I want to meet” or “Not this one”. HR sees it at once."], ["Follow the positions", "Each chair is a position. A green person sits on a filled one."], ["Say yes to requests", "Employees ask for new jobs and other rules. One yes is enough, from HR or from you."]]}
  return [h("section.guide", {}, h("h1", {}, "How it works"),
    h("ol.steps", {}, (steps[S.me.profile] || steps[S.me.role === "viewer" ? "ceo" : S.me.role === "employee" ? "employee" : "hr"]).map(([t, x], i) => h("li", {}, h("b", {}, i + 1), h("h3", {}, t), h("p", {}, x)))),
    h("h2", {}, "The groups"), h("dl.groups", {}, GROUPS.map(([k, t]) => [h("dt", {}, h("span.pen.c-" + TINT[k], {}, SAID[k])), h("dd", {}, t)])),
    h("p.lead", {}, "The app never decides. It reads what the resume says, and a person decides. It does not use age, gender, race, religion, marital status, nationality or a photo."),
    h("p.lead", {}, "The points only set the order inside a group: 50 for the must-haves, 30 for what helps, 20 for the work background."),
    h("h2", {}, "Where the resumes stay"), h("p.lead", {}, "The resumes stay in this app. Fixed rules read them. " + (S.gemini ? "Only when a person clicks “Ask Gemini”, the text of that resume goes to Google, without the name, the email address and the phone number. A scan goes as a whole file." : "No outside AI service sees them.")),
    S.me.role !== "viewer" && [h("h2", {}, "Quick replies"), h("p.lead", {}, "Type them at the bottom of the page with all people."), h("dl.replylist", {}, REPLIES.map(([k, t]) => [h("dt", {}, h("kbd", {}, k)), h("dd", {}, t)]))])]
}
