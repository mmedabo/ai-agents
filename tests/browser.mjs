// Uses the app like a person: only real key presses and mouse clicks, in every field and on every button.
// Five apps run side by side: four for the profiles without sign-in, and one for the accounts with sign-in.
// Needs Node and Playwright.   node tests/browser.mjs        One part alone: node tests/browser.mjs fromDeskToDesk
import {createRequire} from "node:module"
import {spawn, execFileSync} from "node:child_process"
import {createServer} from "node:http"
import {mkdtempSync, readdirSync} from "node:fs"
import {tmpdir} from "node:os"
import {join} from "node:path"
const {chromium} = createRequire(import.meta.url)("playwright")
const python = process.env.PYTHON || "python", dir = mkdtempSync(join(tmpdir(), "desk-")), faults = [], browser = await chromium.launch()
execFileSync(python, ["samples.py", join(dir, "cv")])
let done = 0
const running = []
const ok = (what, good) => { good ? done++ : faults.push(what); console.log(good ? "ok   " : "FAULT", what) }
const settle = p => p.waitForTimeout(520), shut = async p => { await p.waitForSelector("dialog[open]", {state: "detached"}).catch(() => {}); await settle(p) }
const text = (p, where) => p.innerText(where)
// click into the field, clear it, type key by key, and read back what the field holds
const type = async (p, field, words) => {
  await p.click(field); await p.keyboard.press("ControlOrMeta+A"); await p.keyboard.press("Backspace"); await p.keyboard.type(words)
  if (await p.inputValue(field).catch(() => null) !== words) ok(`type into ${field}`, false)
}
async function app(port, env) {
  const url = `http://localhost:${port}`, server = spawn(python, ["-u", "-m", "app.server"], {env: {...process.env, HR_COMPANY: "/none", HR_MODEL: "/none", HR_AI: "", ...env, PORT: port, HR_DATA: join(dir, "data" + port)}}), it = {url, log: ""}
  running.push(server)
  server.stdout.on("data", d => it.log += d); server.stderr.on("data", d => it.log += d)
  for (let i = 0; i < 200; i++) try { await fetch(url); break } catch { await new Promise(r => setTimeout(r, 100)) }
  const pages = []
  it.visit = async (size = {width: 1440, height: 900}, phone = false) => {
    const p = await (await browser.newContext({viewport: size, isMobile: phone, hasTouch: phone, permissions: ["clipboard-read", "clipboard-write"]})).newPage()
    p.setDefaultTimeout(5000); pages.push(p)
    p.on("pageerror", e => faults.push("page error: " + e.message))
    p.on("console", m => m.type() === "error" && !/status of (40\d|500)|ERR_FAILED/.test(m.text()) && faults.push("console: " + m.text().slice(0, 200)))
    await p.goto(url)
    return p
  }
  it.stop = async () => { for (const p of pages) await p.close(); server.kill(); if (/Traceback/.test(it.log)) faults.push("server error: " + it.log.slice(it.log.indexOf("Traceback"), 1500)) }
  return it
}

// ---------- the three profiles ----------
async function office(port, env) {
  const desk = await app(port, {HR_LOGIN: "", HR_AI: "", ...env}), p = await desk.visit()
  const as = async who => { await p.click(`.seats-small button:has-text("${who}")`); await settle(p) }, home = async () => { await p.click(".home"); await p.waitForSelector(".jobs"); await settle(p) }
  const openJob = async (title, tab) => { await p.click(`button.job:has-text("${title}")`); await p.waitForSelector(".wish"); await settle(p); if (tab && await p.getAttribute(`.tabs button:has-text("${tab}")`, "aria-selected") !== "true") { await p.click(`.tabs button:has-text("${tab}")`); await settle(p); await settle(p) } }
  const say = async words => { await type(p, "#say", words); await p.keyboard.press("Enter"); await p.waitForTimeout(700) }, admin = async tab => { await home(); await p.click('#top a:has-text("Admin")'); await p.waitForSelector(".admin"); await settle(p); if (tab) { await p.click(`.admin .tabs button:has-text("${tab}")`); await settle(p) } }
  const zone = n => text(p, `.zone >> nth=${n}`), toast = () => text(p, "#toast"), names = () => p.locator(".people .name").allInnerTexts(), row = name => text(p, `tbody:has-text("${name}") >> nth=0`)
  await p.waitForSelector(".seat"); await p.click("text=Fill the desk with examples"); await p.waitForSelector(".seat .pen", {timeout: 20000}); await settle(p)
  return {desk, p, as, home, openJob, say, admin, zone, toast, names, row}
}
const seat = n => `.seat >> nth=${n}`
async function results() {
  const {desk, p, as, openJob, say, zone, toast, names} = await office(8047)
  ok("three profiles, no password", await p.locator(".seat").count() === 3 && !await p.isVisible("input[type=password]")); ok("each card says what waits", /2 people to check · 3 resumes/.test(await text(p, seat(0))) && /1 person to invite · 2 requests · 11 resumes/.test(await text(p, seat(1))) && /2 people to meet · 1 request/.test(await text(p, seat(2))))
  await p.click(seat(1)); await p.waitForSelector(".hero"); ok("HR sees the pile, the requests and the people to invite", (await text(p, ".hero h1")).includes("11 resumes") && (await text(p, ".asks >> nth=0")).includes("2 requests wait for your yes") && (await text(p, ".asks.go")).includes("1 person for Sales Operations Executive"))

  // the result page
  await openJob("Sales Operations"); ok("the numbers", /8 of 9[\s\S]*3\s*Good fit[\s\S]*1\s*Maybe/.test(await text(p, ".numbers"))); ok("the summary names the first choice", (await text(p, ".summary")).includes("Tan Wei Ling is the first choice"))
  await p.click('.tile:has-text("Not a fit")'); await settle(p); ok("a number is a filter", (await names()).length === 3); await p.click('.tile:has-text("Not a fit")'); await settle(p)
  await p.click("#find"); await p.keyboard.type("suppliers", {delay: 40}); await p.waitForTimeout(500); ok("search in the resumes, and the field keeps the keys", await p.inputValue("#find") === "suppliers" && (await names()).length === 3 && await p.evaluate(() => document.activeElement.id) === "find")
  await p.click(".shown .link"); await settle(p); ok("show all again", (await names()).length === 9 && await p.inputValue("#find") === "")
  await p.selectOption('select[aria-label="Every need"]', {label: "Mandarin"}); await settle(p); ok("filter by a need", (await names()).join() === "Tan Wei Ling,李明"); await p.click(".shown .link"); await settle(p)
  await p.click('.people th button:has-text("Person")'); await settle(p); ok("sort by name", (await names())[0] === "Aisyah Rahman"); await p.click('.people th button:has-text("Person")'); await settle(p); ok("sort the other way", (await names())[0] === "李明"); await p.click('.people th button:has-text("No.")'); await settle(p)
  await p.click(".people .name >> nth=1"); await p.waitForSelector(".detail"); ok("a row opens with proof, strong points and questions", /What the job needs[\s\S]*Company rules[\s\S]*Strong points[\s\S]*Ask Aisyah Rahman/.test(await text(p, ".detail")))
  await p.click("text=Copy the questions"); ok("copy the questions", (await p.evaluate(() => navigator.clipboard.readText())).includes("?")); await p.click("text=Write them as an email"); await p.waitForSelector("#lt"); ok("the questions as an email, without AI", (await p.inputValue("#lt")).startsWith("Dear Aisyah Rahman") && !await p.isVisible("dialog >> text=write it")); await p.click("dialog >> text=Close"); await shut(p)
  await p.click('.marks button[aria-label="Shortlist: Aisyah Rahman"]'); await p.waitForTimeout(700); ok("shortlist in the table", (await toast()).includes("The technical check starts") && (await text(p, "tbody:has-text('Aisyah')")).includes("In the technical check")); await p.click('#toast button:has-text("Undo")'); await p.waitForTimeout(700); ok("undo in the table", await p.getAttribute('.marks button[aria-label="Shortlist: Aisyah Rahman"]', "aria-pressed") === "false")
  await p.click("text=Copy table"); const sheet = await p.evaluate(() => navigator.clipboard.readText()); ok("copy the table for Excel", sheet.split("\n").length === 10 && sheet.includes("Tan Wei Ling\tGood fit\t98") && sheet.includes("I want to meet. Please find a time next week."))
  await p.click('.tabs >> text=Side by side'); await p.selectOption('select[aria-label="Second person"]', {label: "3. Marcus Lee"}); await settle(p); ok("two people side by side", /Tan Wei Ling[\s\S]*Marcus Lee[\s\S]*Strong points/.test(await text(p, ".versus")))
  await p.click('.tabs >> text=By decision'); await settle(p); ok("the columns by decision", /To read 6[\s\S]*Shortlist 1/.test(await text(p, ".columns"))); await p.click('.tabs >> text=/^All people/'); await settle(p)
  const [file] = await Promise.all([p.waitForEvent("download"), p.click(".tools a:has-text('Excel file')")]); ok("Excel file", file.suggestedFilename().endsWith(".xlsx"))

  // quick replies
  await p.click('.quick button:has-text("Top 3")'); await settle(p); ok("reply 1: top 3", (await names()).length === 3 && (await text(p, ".answer")).includes("Best matches")); await p.click('.quick button:has-text("Show all")'); await settle(p); ok("reply 5: show all", (await names()).length === 9)
  await say("why 5"); ok("why 5", (await text(p, ".answer")).startsWith("Nur Hidayah") && await p.isVisible("tbody.open:has-text('Nur Hidayah') .detail"))
  await say("1 vs 3"); ok("1 vs 3", (await text(p, ".versus thead")).includes("Marcus Lee")); await say("5")
  await say("who has SAP"); ok("who has SAP", (await names()).join() === "Tan Wei Ling"); await say("5")
  await say("+ SAP"); ok("+ SAP is only for me", (await zone(0)).includes("SAP") && (await text(p, ".try")).includes("Only you see these other rules"))
  await say("R4 = Negotiation"); ok("R4 = Negotiation", (await zone(0)).includes("Negotiation") && !(await zone(0)).includes("SAP")); await say("- negotiation"); ok("- negotiation", !(await zone(0)).includes("Negotiation") && !await p.isVisible(".try"))
  await say("off U3"); ok("off U3", !await p.isChecked(".rules label:has-text('Education') input")); await say("on U3"); await say("trainable on"); ok("trainable on", await p.isChecked(".rules label:has-text('learn the job') input")); await say("trainable off")
  await p.click('.quick button:has-text("Ideas")'); await p.waitForSelector(".unused"); await p.click('.unused div:has(> span:text-is("CRM")) >> text=+ It helps'); await p.waitForTimeout(700); ok("an idea becomes a need", (await zone(1)).includes("CRM"))

  // needs: with the button, with Enter, with Escape, by dragging. Then HR asks the CEO.
  await p.click(".plus >> nth=0"); await type(p, "#ct", "Negotiation"); await p.click("dialog .go"); await shut(p); ok("add a must-have with the button", (await zone(0)).includes("Negotiation"))
  await p.click(".plus >> nth=1"); await type(p, "#ct", "SAP, Quotation"); await p.keyboard.press("Enter"); await shut(p); ok("add two with Enter", /SAP[\s\S]*Quotation/.test(await zone(1)))
  await p.click(".plus >> nth=0"); await p.keyboard.type("Nothing"); await p.keyboard.press("Escape"); await shut(p); ok("Escape closes without a change", !(await text(p, ".wish")).includes("Nothing"))
  await p.click(".plus >> nth=0"); await p.click("dialog .go"); ok("an empty need gives a message", (await text(p, "#err")).includes("write a requirement")); await p.click("dialog >> text=Cancel"); await shut(p)
  await p.click(".chip:has-text('SAP')"); await type(p, "#cw", "ERP suite"); await p.click("text=Add word"); await p.waitForSelector(".words .mine"); ok("teach a word", (await text(p, ".words .mine")).startsWith("ERP suite")); await p.click(".words .mine button"); await p.waitForSelector(".words .mine", {state: "detached"}); ok("forget a word", true)
  await type(p, "#ct", "Oracle"); await p.selectOption("#cg", "must"); await p.click("dialog .go"); await shut(p); ok("change a need", (await zone(0)).includes("Oracle")); await p.click(".chip:has-text('Oracle')"); await p.click("dialog >> text=Remove"); await shut(p); ok("remove a need", !(await text(p, ".wish .say")).includes("Oracle"))
  await p.dragAndDrop(".chip:has-text('Quotation')", ".zone >> nth=0"); await p.waitForTimeout(700); ok("drag to the must-haves", (await zone(0)).includes("Quotation"))
  await p.route("**/rules", r => r.request().method() === "PUT" ? r.fulfill({status: 500, body: "{}"}) : r.continue()); await p.click(".plus >> nth=0"); await type(p, "#ct", "Python"); await p.click("dialog .go"); await settle(p); ok("a refused save keeps the text", await p.inputValue("#ct") === "Python" && (await text(p, "#err")).length > 5); await p.unroute("**/rules")
  await p.evaluate(() => document.querySelector("#ct").dispatchEvent(new KeyboardEvent("keydown", {key: "Enter", keyCode: 229, isComposing: true, bubbles: true}))); await settle(p); ok("Enter in a Chinese word does not add", await p.isVisible("#ct")); await p.click("dialog >> text=Cancel"); await shut(p)
  await p.click('.try button:has-text("Ask the CEO")'); await type(p, "#why", "The new projects need it"); await p.click("dialog .go"); await shut(p); ok("HR asks the CEO", (await text(p, ".try")).includes("You asked the CEO for this change"))
  await as("Employee"); ok("nothing changes before the yes", !(await text(p, ".wish .say")).includes("Quotation")); await as("CEO"); await p.click(".home"); await p.waitForSelector(".jobs"); await p.click('.ask:has-text("Sales Operations") >> text=/^Yes$/'); await p.waitForTimeout(800); ok("the CEO says yes", (await toast()).includes("works for everybody now"))
  await as("Employee"); await p.click(".home"); await p.waitForSelector(".jobs"); await openJob("Sales Operations"); ok("then everybody has the rule", (await text(p, ".wish .say")).includes("Quotation"))
  await desk.stop()
}
async function onePerson() {
  const {desk, p, home, openJob, zone, toast, names, admin} = await office(8049)
  await p.click(seat(1)); await p.waitForSelector(".hero")

  // the short text first, then the whole resume
  await openJob("Sales Operations"); await p.click("text=One by one"); await p.waitForSelector(".sheet.short"); await settle(p); const first = await text(p, "#name")
  ok("HR reads the short text", /Strong points[\s\S]*Open points/.test(await text(p, ".sheet.short")) && await p.locator(".ticks li").count() > 4 && !(await text(p, ".sheet.short")).includes("@example.com"))
  await p.click("text=Read the whole resume"); await p.waitForSelector(".review"); await settle(p); ok("then the whole resume", (await text(p, ".sheet")).includes("@example.com") && await text(p, "#name") === first)
  await p.click(".need >> nth=0 >> button"); ok("open a reason", await p.isVisible(".need .more")); await p.click(".about summary"); ok("open the details", (await text(p, ".about")).includes("The points only set the order"))
  await p.keyboard.press("ArrowRight"); await settle(p); ok("arrow key: next person", await text(p, "#name") !== first); await p.keyboard.press("ArrowLeft"); await settle(p)
  await p.click("text=Back to the short text"); await p.waitForSelector(".sheet.short"); await settle(p); await p.evaluate(() => document.activeElement.blur())
  await p.keyboard.press("s"); await p.waitForFunction(f => document.querySelector("#name")?.innerText !== f, first); await settle(p); ok("key S: shortlist", (await toast()).includes("The technical check starts")); await p.click('#toast button:has-text("Undo")'); await p.waitForTimeout(700); ok("undo", await text(p, "#name") === first)
  for (const [button, words] of [["Shortlist", "on the shortlist"], ["Ask first", "ask first"], ["Not now", "not now"]]) { await p.click(`.choose button:has-text("${button}")`); await p.waitForTimeout(750); ok(`button ${button}`, (await toast()).includes(words)) }

  // look closely, correct and teach
  await p.click('.strip button[title="Tan Wei Ling"]'); await p.waitForTimeout(700); await p.click("text=Read the whole resume"); await p.waitForSelector(".review"); await p.waitForTimeout(700); const green = p.locator(".need.c-yes >> nth=0"), what = await green.locator("button span >> nth=1").innerText(); await green.locator("button").click(); await p.click(".need.open >> text=It is not met"); await p.waitForTimeout(700)
  const fixed = p.locator(`.need:has-text("${what}") >> nth=0`); ok("correct a green line", /c-no/.test(await fixed.getAttribute("class"))); if (!await p.isVisible(".need.open")) await fixed.locator("button").first().click(); await p.click(".need.open >> text=Undo my answer"); await p.waitForTimeout(700)
  const line = await p.locator(".sheet div:not(.nm):not(.hd)").last().boundingBox(); await p.mouse.dblclick(line.x + 30, line.y + line.height / 2); await p.waitForSelector("#pen button"); await p.click("#pen button >> nth=0"); await p.waitForTimeout(700); ok("mark a word to teach it", (await toast()).includes("I learned it")); await p.click('#toast button:has-text("Everybody shall have it")'); await p.waitForTimeout(700); ok("share the word: ask the CEO", (await toast()).includes("The CEO sees your request"))
  const chosen = () => p.locator(".strip [class^=d-]").count(), before = await chosen(); await p.evaluate(() => { getSelection().removeAllRanges(); document.activeElement.blur() }); await p.keyboard.type("nassan", {delay: 90}); await p.waitForTimeout(900); ok("a typed word is no choice", await chosen() === before)
  await p.route("**/decide", r => r.abort()); await p.click('.choose button:has-text("Not now")'); await p.waitForTimeout(900); ok("a failed choice brings the paper back", await p.evaluate(() => { const s = document.querySelector(".sheet"); return s && getComputedStyle(s).opacity === "1" && s.getBoundingClientRect().left > 0 }) && (await toast()).includes("does not answer")); await p.unroute("**/decide")
  await p.click(".about summary").catch(() => {}); if (!await p.isVisible("text=Delete this resume")) await p.click(".about summary"); const many = await p.locator(".strip button").count(); await p.click("text=Delete this resume"); await p.click("dialog >> text=Cancel"); await shut(p); await p.click("text=Delete this resume"); await p.click("dialog .go"); await shut(p); ok("delete a resume", await p.locator(".strip button").count() === many - 1)
  await p.goBack(); await p.waitForSelector(".people"); ok("the Back button of the browser", true)
  await p.setInputFiles("#files", ["Tan Wei Ling.pdf", "Marcus Lee.pdf"].map(f => join(dir, "cv", f))); await p.waitForFunction(() => /added to|already here/.test(document.querySelector("#toast")?.innerText)); await settle(p); ok("add files, and see the results", (await names()).includes("Tan Wei Ling"))

  // boxes: job description, job details, the archive
  await p.click(".jobline"); await p.click("#jx"); await p.keyboard.press("ControlOrMeta+End"); for (const line of ["", "Requirements", "Class 3 driving licence"]) { await p.keyboard.press("Enter"); await p.keyboard.type(line) }
  await p.click("dialog >> text=Read the needs again"); await shut(p); ok("read the needs again, and show what is not used", (await text(p, ".unused")).includes("Class 3 driving licence")); await p.click('.unused div:has-text("driving") >> text=+ It helps'); await p.waitForTimeout(700); ok("add a line that was not used", (await zone(1)).includes("driving licence")); await p.click("text=Back to the shared rules"); await p.waitForTimeout(600)
  await p.uncheck(".rules label:has-text('Location') input"); await p.waitForTimeout(700); ok("switch a rule off", (await text(p, ".try")).includes("Company rule: Location")); await p.click("text=Back to the shared rules"); await p.waitForTimeout(700); ok("back to the shared rules", await p.isChecked(".rules label:has-text('Location') input"))
  await p.click("text=Job details"); await type(p, "#jt", "Senior Buyer"); await type(p, "#jp", "4"); await type(p, "#jh", "1"); await type(p, "#je", "Purchasing"); await p.check("dialog label:has-text('Regional') input"); await p.click("dialog .go"); await shut(p); ok("job details are saved", await text(p, "#top h1") === "Senior Buyer" && /Purchasing\s*Regional/.test(await text(p, ".about-job")))
  await p.click("text=Job details"); await p.click(".history summary"); ok("the history of the job", /Title: Sales Operations Executive → Senior Buyer/.test(await text(p, ".history"))); await p.click("dialog >> text=Copy job"); await shut(p); ok("copy a job", (await text(p, "#top h1")).endsWith("(copy)"))
  await p.click("text=Job details"); await p.click("dialog >> text=Close this job"); await p.check("dialog label:has-text('Made by mistake') input"); await p.click("dialog .go"); await shut(p); await p.click(".archive summary"); ok("close a job with a reason", (await text(p, ".archive")).includes("Closed: made by mistake")); await p.click(".archive .job:has-text('(copy)')"); await p.click("text=Open again"); await settle(p); ok("open it again", await p.isVisible("text=Job details"))
  await p.click("text=Job details"); await type(p, "#jh", "4"); await p.click("dialog .go"); await p.click("dialog >> text=Move to archive"); await shut(p); ok("all positions filled: to the archive", (await text(p, ".archive summary")).includes("2 jobs"))

  // a new job from a title alone. Before the first resume, HR sets the rules alone.
  await home(); await p.click("button.job.new"); await type(p, "#jt", "Key Account Manager"); await p.check("dialog label:has-text('Hong Kong') input"); await type(p, "#jn", "2"); await p.click("dialog .go"); await p.waitForSelector(".unused"); await settle(p); ok("a title alone gives ideas", (await text(p, ".unused")).includes("3 years in B2B sales") && (await text(p, ".about-job")).includes("Hong Kong"))
  await p.click(".unused .sure >> nth=0"); await p.waitForTimeout(700); ok("the first need of the new job, at once for everybody", (await zone(0)).includes("3+ years in B2B sales") && !await p.isVisible(".try"))
  await home(); await p.click("button.job.new"); await type(p, "#jt", "Senior Buyer"); await p.click("dialog .go"); await p.waitForSelector(".unused"); await settle(p); ok("a new job starts from what the company learned", (await text(p, ".unused")).includes("What you learned from"))

  // company rules: HR asks the CEO
  await p.click(".rules >> text=Company rules"); await p.check(".pick label:has-text('Vietnam') input"); await p.selectOption("#edu", "3"); await type(p, "#why", "New office"); ok("the button says who must agree", await text(p, "dialog .go") === "Ask the CEO"); await p.click("dialog .go"); await shut(p); ok("company rules need the CEO", (await toast()).includes("Until the yes, the old rules work")); await admin(); ok("the request is on the page Admin", /Lives in: Vietnam/.test(await text(p, ".admin")) && (await text(p, ".admin")).includes("New office"))
  await desk.stop()
}
async function fromDeskToDesk() {
  const {desk, p, as, home, openJob, admin, toast, names, row} = await office(8050)

  // the technical colleague
  await p.click(seat(0)); await p.waitForSelector(".hero"); ok("the employee has people to check", (await text(p, ".hero h1")).includes("2 people"))
  await openJob("Optical", "Shortlist"); ok("the app noticed something", (await text(p, ".noticed")).includes("no real must-have")); await p.click('.noticed >> text=Ask HR'); await p.waitForTimeout(800); ok("ask for the proposal", (await toast()).includes("HR sees this now")); await home()
  await p.click(".hero .btn"); await p.waitForSelector(".review"); await settle(p); const one = await text(p, "#name"); ok("the whole resume, with every need", await p.locator(".need").count() > 4 && (await text(p, ".said")).includes("chosen by HR"))
  await p.click('.need:has-text("Mandarin") >> button'); await p.click(".need.open >> text=Yes, it is met"); await p.waitForTimeout(700); ok("say that a need is met", /c-yes/.test(await p.getAttribute('.need:has-text("Mandarin")', "class")))
  await type(p, "#tech", "Real field work. Ask about OTN."); await p.click('.choose button:has-text("Technically good")'); await p.waitForTimeout(800); ok("technically good, with one sentence", (await toast()).includes("Now the CEO decides") && await text(p, "#name") !== one)
  const two = await text(p, "#name"); await p.click('.choose button:has-text("Not strong enough")'); await p.waitForTimeout(800); ok("nobody waits any more", (await text(p, ".done")).includes("Nobody waits for you")); await p.click("text=See the shortlist"); await p.waitForSelector(".people.listed"); await settle(p); ok("the shared list shows both opinions", (await row(one)).includes("Real field work") && (await row(two)).includes("Not strong enough") && (await row(two)).includes("Stopped"))

  // an employee puts an own person on the shortlist
  await p.click('.tabs button:has-text("My resumes")'); await p.waitForSelector('.marks'); await settle(p); await p.click('.marks button[aria-label="Shortlist: CHAN Ka Ho"]'); await p.waitForTimeout(700); await p.click('.tabs button:has-text("Shortlist")'); await p.waitForSelector(".people.listed"); await settle(p); ok("an employee can shortlist too", (await row("CHAN Ka Ho")).includes("Chosen by Employee"))

  // the CEO reads the short text
  await as("CEO"); await home(); ok("the CEO has people to meet", (await text(p, ".hero h1")).includes("3 people to meet")); await p.click(".hero .btn"); await p.waitForSelector(".sheet.short"); await settle(p); const seen = await text(p, "#name"); ok("the short text with the technical opinion", /Technically good|Not sure/.test(await text(p, ".opinions")))
  await p.click("text=I want to meet"); await p.waitForTimeout(800); ok("I want to meet", (await toast()).includes("HR invites") && await text(p, "#name") !== seen); const next = await text(p, "#name"); await p.click(".choose >> text=Not this one"); await type(p, "#why", "More experience, please"); await p.keyboard.press("Enter"); await shut(p); ok("not this one, with a reason", (await toast()).includes("not this one"))
  await home(); await openJob("Finance", "All people"); ok("the CEO skims all people of HR", (await names()).length === 5); await p.click('.marks button[aria-label="Shortlist: Shirley Ang"]'); await p.waitForTimeout(800); ok("the CEO puts a person on the shortlist", (await toast()).includes("The technical check starts") && /Shortlist 1/.test(await text(p, ".tabs")))

  // HR invites
  await as("HR"); await home(); ok("HR sees who to invite", (await text(p, ".asks.go")).includes("Optical Network Engineer")); await p.click('.asks.go .ask:has-text("Optical") >> text=Invite'); await p.waitForSelector(".sheet.short"); await settle(p); await p.click('.choose button:has-text("Invite")'); await p.waitForSelector("#lt"); ok("the invitation is written", (await p.inputValue("#lt")).startsWith(`Dear ${seen},`) && (await p.inputValue("#lt")).includes("We would like to meet you"))
  await p.click('dialog button:text-is("Copy")'); await p.waitForSelector('dialog button:text-is("Copied")'); ok("copy the invitation", true); await p.click("dialog >> text=This person is invited"); await shut(p); await home(); ok("then nothing waits for this job", !(await text(p, ".jobs")).includes("for Optical Network Engineer"))
  await openJob("Optical", "Shortlist"); ok("the reason of the CEO comes back", (await row(next)).includes("More experience, please")); await p.click(`tbody:has-text("${next}") >> text=Polite no`); await p.waitForSelector("#lt"); ok("a polite no gives no reason", !(await p.inputValue("#lt")).includes("experience")); await p.click("dialog >> text=Close"); await shut(p)

  // requests: HR answers the employee, and says why not
  await home(); await p.click('.ask:has-text("Data Center Technician") >> text=/^Yes$/'); await p.waitForTimeout(800); ok("HR says yes to a new job", await p.isVisible('button.job:has-text("Data Center Technician")')); await p.click('.ask:has-text("Optical") >> text=No…'); await type(p, "#why", "Not before March"); await p.click("dialog .go"); await shut(p)
  await as("Employee"); ok("the answers come back", /HR said no[\s\S]*Not before March/.test(await text(p, ".asks.mine"))); await p.click('.asks.mine .ask:has-text("Not before March") >> text=Put away'); await p.waitForTimeout(600); ok("put an answer away", !(await text(p, ".jobs")).includes("Not before March"))

  // the app learns
  await openJob("Optical", "Shortlist"); ok("after the technical check, the proposal is gone", !await p.isVisible(".noticed"))
  await p.click('.tabs button:has-text("My resumes")'); await p.waitForSelector(".try"); await settle(p); await p.click(".people .name >> nth=0"); await p.click(".detail >> text=This result is wrong"); await p.waitForSelector(".reasons"); await p.click(".reasons label:has-text('Something is missing')"); await type(p, "#wm", "Fibre testing"); await type(p, "#wy", "Every site needs it"); await p.click("dialog .go"); await shut(p); ok("this result is wrong: I see the effect at once", (await toast()).includes("You see the effect now") && /fibre testing/i.test(await text(p, ".wish .say")))
  await p.click('.helps >> text=Yes'); await p.waitForTimeout(500); ok("this sorting helps", (await text(p, ".helps")).includes("Thank you"))
  await as("HR"); await admin(); ok("HR has one request with both changes", /fibre testing/i.test(await text(p, ".admin")) && (await text(p, ".admin")).includes("only nice to have")); await p.click('.admin .ask:has-text("Optical") >> text=/^Yes$/'); await p.waitForTimeout(800)
  await admin("What I learned"); ok("the knowledge of the company grows", /fibre testing/i.test(await text(p, ".log >> nth=0")) && (await text(p, ".log >> nth=0")).includes("HR said yes"))

  // Admin: everybody can read it
  await as("CEO"); await p.click('.admin .tabs button:has-text("Rules")'); await settle(p); ok("all rules on one page", /Company rules[\s\S]*The rules of each job[\s\S]*Optical Network Engineer/.test(await text(p, ".admin"))); await p.click('.admin .tabs button:has-text("AI")'); await settle(p); ok("AI is off, and the page says how to connect it", /AI is off[\s\S]*HR_AI=claude/.test(await text(p, ".admin")))
  await p.click('.admin .tabs button:has-text("Words")'); await p.waitForSelector(".wordlist"); await p.click("#find"); await p.keyboard.type("采购", {delay: 50}); await p.waitForTimeout(500); ok("find a Chinese word", (await text(p, ".wordlist h3")).includes("Procurement")); await p.click("#find"); await p.keyboard.press("ControlOrMeta+A"); await p.keyboard.press("Backspace"); await p.waitForTimeout(500)
  await as("Employee"); await p.waitForSelector(".wordlist"); await p.click(".tabs.small button >> nth=3"); await settle(p); await p.click(".wordrow >> nth=0 >> text=Add a word"); await type(p, "#cw", "hunter"); await p.keyboard.press("Enter"); await shut(p); ok("add a word: only I have it", (await text(p, ".wordrow >> nth=0")).includes("hunter") && (await text(p, ".noticed")).includes("Only you have these words")); await p.click("text=Everybody shall have them"); await p.waitForTimeout(700); ok("ask to share the word", (await toast()).includes("HR sees your request"))
  await p.click("text=Add a need"); await type(p, "#cn", "LoRaWAN"); await type(p, "#cw", "LoRa, 低功耗"); await p.click("dialog .go"); await shut(p); ok("add an own need", /LoRaWAN[\s\S]*LoRa/.test(await text(p, ".wordlist"))); await p.click('.admin .tabs button:has-text("Rules")'); await settle(p); const [md] = await Promise.all([p.waitForEvent("download"), p.click("text=All rules as one text file")]); ok("rules file", md.suggestedFilename().endsWith(".md"))
  await p.click('a:has-text("How it works")'); await p.waitForSelector(".steps"); ok("help for the employee", (await text(p, ".steps")).includes("Say what you think") && (await text(p, ".replylist")).includes("trainable on")); await as("CEO"); ok("help for the CEO", (await text(p, ".steps")).includes("Read the short text") && !await p.isVisible(".replylist") && (await text(p, ".guide")).includes("No AI service sees them"))

  // a resume of normal length: two pages. On the laptop and on a phone.
  const long = ["Michelle a/p Subramaniam", "Singapore", "+65 9000 0009", "", "WORK EXPERIENCE", ...Array.from({length: 8}, (_, i) => [`Buyer Jan ${2010 + i} - Dec ${2010 + i}`, ...Array.from({length: 9}, (_, k) => `- Procurement and Excel, task ${k + 1} with suppliers in several countries of the region`)]).flat(), "EDUCATION", "Diploma in Business", "LANGUAGES", "English"].join("\n")
  await as("HR"); await home(); await openJob("Finance", "All people"); await p.setInputFiles("#files", {name: "FINAL v7.txt", mimeType: "text/plain", buffer: Buffer.from(long)}); await p.waitForFunction(() => /added to/.test(document.querySelector("#toast")?.innerText)); await settle(p); ok("the name with a/p is read", (await names()).includes("Michelle a/p Subramaniam"))
  await p.click('.marks button[aria-label="Shortlist: Michelle a/p Subramaniam"]'); await p.waitForTimeout(700); await home()
  const fits = q => q.evaluate(() => { const b = document.querySelector(".hero .btn").getBoundingClientRect(); return b.top > 0 && b.bottom < innerHeight && document.documentElement.scrollWidth <= innerWidth })
  ok("the main button is on the first screen", await fits(p)); await p.setViewportSize({width: 1280, height: 720}); ok("also on a small laptop", await fits(p))
  const g = await desk.visit({width: 390, height: 844}, true), wide = async where => ok(`the phone page is not too wide: ${where}`, await g.evaluate(() => document.documentElement.scrollWidth) === 390), tap = async who => { await g.tap(`.seats-small button:has-text("${who}")`); await settle(g) }
  await g.waitForSelector(".seat"); await wide("profiles"); await g.tap(seat(0)); await g.waitForSelector(".hero"); await settle(g); await wide("home of the employee"); await g.tap(".hero .btn"); await g.waitForSelector(".review"); await settle(g); await wide("the technical check"); ok("the three answers are on the first screen", await g.evaluate(() => { const b = document.querySelector(".verdict-box").getBoundingClientRect(); return b.bottom <= innerHeight + 1 && b.top > innerHeight / 2 }))
  await g.tap('#top >> text=The whole list'); await g.waitForSelector(".people.listed"); await settle(g); await wide("the shortlist"); await tap("CEO"); await wide("the shortlist of the CEO"); await g.tap(".home"); await g.waitForSelector(".jobs"); await wide("home of the CEO"); await g.tap('#top a:has-text("Admin")'); await g.waitForSelector(".admin"); await settle(g); await wide("Admin")
  for (const t of ["Rules", "Words", "What I learned", "AI"]) { await g.tap(`.admin .tabs button:has-text("${t}")`); await settle(g); await settle(g); await wide("Admin, " + t) }
  await tap("HR"); await g.tap(".home"); await g.waitForSelector(".jobs"); await g.tap('button.job:has-text("Finance")'); await g.waitForSelector(".people"); await settle(g); await wide("the table"); await g.tap(".people .name >> nth=0"); await g.waitForSelector(".detail"); await wide("an open row"); await g.tap(".detail >> text=Read the resume"); await g.waitForSelector(".review"); await settle(g); await wide("a long resume")
  await desk.stop()
}

// ---------- the AI helper, against a stand-in for Google ----------
async function secondOpinion() {
  const scan = "Grace Wong\nSingapore | grace@example.com\n\nWORK EXPERIENCE\nBuyer, Example Networks Pte Ltd, Jan 2021 - Dec 2024\n- Purchase orders and quotations in Excel\n\nEDUCATION\nDiploma in Business\n\nLANGUAGES\nEnglish (fluent)"
  let sent = [], tired = false
  const google = createServer((q, r) => { let body = ""; q.on("data", d => body += d); q.on("end", () => {
    const {contents: [{parts}], generationConfig} = JSON.parse(body), part = parts.at(-1), say = t => r.end(JSON.stringify({candidates: [{content: {parts: [{text: t}]}, finishReason: "STOP"}]}))
    sent.push({...part, scan: parts.length > 1})
    if (tired) { r.statusCode = 429; return r.end("{}") }
    if (parts.length > 1) return say(scan)
    if (!generationConfig) return say("Subject: Let us talk\n\nDear [name],\n\nyour work with orders is what we look for. Is [date] good for you?\n\nKind regards")
    const [head, resume] = part.text.split("\nRESUME\n"), need = head.match(/^(\d+)\. .*Mandarin/m), line = resume.split("\n").find(l => l.startsWith("- "))
    say(JSON.stringify({findings: need && line ? [{need: +need[1], quote: line, why: "Look at this line."}] : []}))
  }) })
  await new Promise(ready => google.listen(8052, ready))
  const {desk, p, openJob, admin, home, toast, names} = await office(8051, {HR_AI: "gemini", HR_AI_KEY: "a-key", HR_AI_URL: "http://localhost:8052"})
  await p.click(seat(1)); await p.waitForSelector(".hero"); await admin("AI"); ok("the page Admin says which model is connected", (await text(p, ".admin")).includes("Gemini is connected")); await home(); await openJob("Sales Operations")
  await p.click(".tools >> text=/Ask Gemini about 5 people/"); ok("the box says what leaves the app", /4 resumes goes to Google, without the name[\s\S]*1 scan goes[\s\S]*free key/.test(await text(p, "dialog"))); await p.click("dialog >> text=Cancel"); await shut(p); ok("nothing goes out before a person says so", sent.length === 0)
  tired = true; await p.click(".tools >> text=Ask Gemini"); await p.click("dialog .go"); await p.waitForFunction(() => /limit/.test(document.querySelector("#toast")?.innerText)); ok("the limit of the key gives a message", (await toast()).includes("0 of 5 people are done")); tired = false; sent = []
  await p.click(".tools >> text=Ask Gemini"); await p.click("dialog .go"); await p.waitForSelector(".answer"); await settle(p); ok("the list shows the people with something new", /Gemini found \d lines? for \d (person|people)/.test(await text(p, ".answer")) && (await names()).includes("Grace Wong") && !(await names()).includes("Priya Nair"))
  ok("no name and no email address went out", sent.filter(s => !s.scan).length > 3 && !sent.some(s => /@example|Aisyah|Marcus/.test(s.text || ""))); await p.click(".answer button"); await settle(p)
  await p.click('.people .name:has-text("Aisyah")'); await p.click(".found >> text=This proves nothing"); await p.waitForTimeout(700); ok("a line that proves nothing goes away", !await p.isVisible(".found") && (await text(p, ".detail")).includes("does not state how well the person speaks Mandarin"))
  await p.click('.people .name:has-text("Marcus")'); await p.click('.detail:has(.found) >> text=Read the resume'); await p.waitForSelector(".review .found"); await settle(p); ok("the line is marked on the paper", await p.locator(".sheet mark.c-ask").count() > 0)
  await p.click(".found >> text=Yes, it is met"); await p.waitForTimeout(700); ok("yes: the need is met", (await text(p, ".note .verdict")).includes("Also has Mandarin") && !await p.isVisible(".found"))
  await home(); await p.click('.asks.go >> text=Invite'); await p.waitForSelector(".sheet.short"); await settle(p); await p.click('.choose button:has-text("Invite")'); await p.waitForSelector("#lt"); ok("first the fixed sentences", (await p.inputValue("#lt")).includes("thank you for your application")); await p.click("dialog >> text=Let Gemini write it"); await p.waitForFunction(() => /Written by Gemini/.test(document.querySelector("#by")?.innerText)); ok("then the model writes, without the name", (await p.inputValue("#lt")).startsWith("Dear Tan Wei Ling,") && !sent.at(-1).text.includes("Tan Wei")); await p.click("dialog >> text=This person is invited"); await shut(p); ok("the person is invited", (await toast()).includes("invited"))
  await home(); await p.click('a:has-text("How it works")'); await p.waitForSelector(".steps"); ok("the help page says what leaves the app", (await text(p, ".guide")).includes("goes to Google"))
  await desk.stop(); google.close()
}

// ---------- the accounts, for later ----------
async function accounts() {
  const office = await app(8048, {HR_LOGIN: "on"}), p = await office.visit(), secret = "correct horse 1"
  await p.waitForSelector(".gate"); for (const [f, v] of [["#code", office.log.match(/account: (\w+)/)[1]], ["#name", "Nina Tan"], ["#email", "nina@example.com"], ["#password", secret]]) await type(p, f, v)
  await p.keyboard.press("Enter"); await p.waitForSelector(".hero"); ok("first account with the Enter key", !await p.isVisible(".seats-small"))
  await p.click("text=Add your first job"); await type(p, "#jd", "Buyer, Singapore, must have Excel and procurement"); await p.click("dialog .go"); await p.waitForSelector(".wish"); await settle(p)
  const [chooser] = await Promise.all([p.waitForEvent("filechooser"), p.click("text=Choose files")]); await chooser.setFiles(readdirSync(join(dir, "cv")).map(f => join(dir, "cv", f))); await p.waitForSelector(".people", {timeout: 15000}); await settle(p); ok("9 PDF and Word files arrive", await p.locator(".people .name").count() === 9)
  await p.click('.marks button[aria-label="Shortlist: Tan Wei Ling"]'); await p.waitForTimeout(600); await p.click(".home"); await p.waitForSelector(".jobs"); await settle(p)
  const account = async item => { await p.click("text=Nina Tan"); await p.click(`dialog >> text=${item}`) }
  await account("People who can sign in"); for (const [name, mail, role] of [["Grace Koh", "grace@example.com", "viewer"], ["Omar Lim", "omar@example.com", "employee"]]) { await type(p, "#un", name); await type(p, "#ue", mail); await p.selectOption("#ur", role); await type(p, "#up", "first-password"); await p.click("text=Add person"); await p.waitForSelector(`.who-row:has-text('${name}')`) } ok("add the CEO and an employee", true)
  await p.click(".who-row:has-text('Grace') >> text=New password"); await type(p, "#up", "other-password"); await p.click("dialog .go"); await p.waitForSelector(".who-row:has-text('Grace')"); await p.click("dialog >> text=Cancel"); await shut(p)
  await account("Outlook"); await p.waitForSelector("dialog >> text=IT administrator"); ok("Outlook without a setup explains itself", true); await p.click("dialog >> text=Close"); await shut(p)
  await account("Change password"); await type(p, "#po", secret); await type(p, "#pn", "another horse 2"); await p.click("dialog .go"); await shut(p); ok("change the password", (await text(p, "#toast")).includes("password is changed"))
  await account("Sign out"); await p.waitForSelector(".gate"); await type(p, "#email", "nina@example.com"); await type(p, "#password", "wrong password"); await p.keyboard.press("Enter"); await p.waitForFunction(() => document.querySelector(".gate .err").innerText); ok("a wrong password gives a message", true)
  await type(p, "#password", "another horse 2"); await p.click(".gate .btn"); await p.waitForSelector(".hero"); ok("sign in", true)
  const enter = async (mail, first) => { const q = await office.visit({width: 390, height: 844}); await q.waitForSelector(".gate"); await type(q, "#email", mail); await type(q, "#password", first); await q.keyboard.press("Enter"); await q.waitForSelector("#po"); await type(q, "#po", first); await type(q, "#pn", secret); await q.click("dialog .go"); await q.waitForSelector(".hero"); await settle(q); return q }
  const e = await enter("omar@example.com", "first-password"); ok("the employee signs in and has one person to check", (await text(e, ".hero h1")).includes("1 person to check") && (await text(e, ".job.new")).includes("Ask for a job"))
  await e.click(".hero .btn"); await e.waitForSelector(".review"); await settle(e); await e.click('.choose button:has-text("Technically good")'); await e.waitForSelector(".done")
  const g = await enter("grace@example.com", "other-password"); ok("then the CEO signs in and has one person to meet", (await text(g, ".hero h1")).includes("1 person to meet"))
  await office.stop()
}

await Promise.all([results, onePerson, fromDeskToDesk, secondOpinion, accounts].filter(part => !process.argv[2] || part.name === process.argv[2]).map(part => part().catch(e => { faults.push(`${part.name} stopped: ` + e.message.split("\n").slice(0, 3).join(" ")); console.log("STOPPED", part.name, e.message.slice(0, 400)) })))
await browser.close(); running.forEach(s => s.kill())
console.log(`\n${done} checks passed, ${faults.length} faults`); faults.forEach(f => console.log("-", f))
process.exit(faults.length ? 1 : 0)
