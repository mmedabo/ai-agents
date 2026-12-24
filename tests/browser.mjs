// Uses the app like a person: only real key presses and mouse clicks, in every field and on every button.
// Needs Node and Playwright.   node tests/browser.mjs
import {createRequire} from "node:module"
import {spawn, execFileSync} from "node:child_process"
import {mkdtempSync, readdirSync} from "node:fs"
import {tmpdir} from "node:os"
import {join} from "node:path"
const {chromium} = createRequire(import.meta.url)("playwright")
const dir = mkdtempSync(join(tmpdir(), "desk-")), port = 8047, url = `http://localhost:${port}`, python = process.env.PYTHON || "python"
execFileSync(python, ["samples.py", join(dir, "cv")])
const server = spawn(python, ["-u", "-m", "app.server"], {env: {...process.env, PORT: port, HR_DATA: join(dir, "data"), HR_COMPANY: "/none", HR_MODEL: "/none"}})
let log = "", done = 0
server.stdout.on("data", d => log += d); server.stderr.on("data", d => log += d)
while (!/account: \w+/.test(log)) await new Promise(r => setTimeout(r, 100))
const browser = await chromium.launch(), faults = []
const ok = (what, good) => { good ? done++ : faults.push(what); console.log(good ? "ok   " : "FAULT", what) }
const visitor = async (size = {width: 1440, height: 900}) => {
  const p = await (await browser.newContext({viewport: size, permissions: ["clipboard-read", "clipboard-write"]})).newPage()
  p.setDefaultTimeout(5000)
  p.on("pageerror", e => faults.push("page error: " + e.message))
  p.on("console", m => m.type() === "error" && !/status of (40\d|500)|ERR_FAILED/.test(m.text()) && faults.push("console: " + m.text().slice(0, 200)))
  await p.goto(url); await p.waitForSelector(".gate")
  return p
}
// click into the field, clear it, type key by key, and read back what the field holds
const type = async (p, field, text) => {
  await p.click(field); await p.keyboard.press("ControlOrMeta+A"); await p.keyboard.press("Backspace"); await p.keyboard.type(text)
  ok(`type into ${field}`, await p.inputValue(field) === text)
}
const settle = p => p.waitForTimeout(550), shut = async p => { await p.waitForSelector("dialog[open]", {state: "detached"}).catch(() => {}); await settle(p) }
const has = (p, text) => p.locator("#desk").getByText(text, {exact: false}).first().isVisible().catch(() => false)

try {
  const p = await visitor(), secret = "correct horse 1"
  for (const [f, v] of [["#code", log.match(/account: (\w+)/)[1]], ["#name", "Nina Tan"], ["#email", "nina@example.com"], ["#password", secret]]) await type(p, f, v)
  await p.keyboard.press("Enter"); await p.waitForSelector(".hero"); ok("first account with the Enter key", true)

  // new job
  await p.click("text=Add your first job"); await type(p, "#jt", "Buyer, Cables"); await type(p, "#jd", "x, must have Excel and procurement, nice to have Mandarin"); await type(p, "#jn", "3")
  await p.click("dialog .go"); await p.waitForSelector(".wish"); await settle(p)
  ok("job title that was typed", await p.innerText("#top h1") === "Buyer, Cables")

  // requirements: with the button, with Enter, with Escape
  await p.click(".plus >> nth=0"); await type(p, "#ct", "SAP"); await p.click("dialog .go"); await shut(p); ok("add a must-have with the button", (await p.innerText(".zone >> nth=0")).includes("SAP"))
  await p.click(".plus >> nth=1"); await type(p, "#ct", "Telecom, 3 years in sales"); await p.keyboard.press("Enter"); await shut(p); ok("add two nice-to-haves with Enter", /Telecom[\s\S]*3\+ years in Sales/.test(await p.innerText(".zone >> nth=1")))
  await p.click(".plus >> nth=0"); await p.keyboard.type("Nothing"); await p.keyboard.press("Escape"); await shut(p); ok("Escape closes without a change", !(await p.innerText(".wish")).includes("Nothing"))
  await p.click(".plus >> nth=0"); await p.click("dialog .go"); ok("an empty requirement gives a message", (await p.innerText("#err")).includes("write a requirement")); await p.click("dialog >> text=Cancel"); await shut(p)
  await p.click(".chip:has-text('SAP')"); await type(p, "#cw", "ERP suite"); await p.click("text=Add word"); await p.waitForSelector(".words .mine"); ok("teach a word", (await p.innerText(".words .mine")).startsWith("ERP suite"))
  await p.click(".words .mine button"); await p.waitForSelector(".words .mine", {state: "detached"}); ok("forget a word", true)
  await type(p, "#ct", "Oracle"); await p.selectOption("#cg", "nice"); await p.click("dialog .go"); await shut(p); ok("change a requirement", (await p.innerText(".zone >> nth=1")).includes("Oracle"))
  await p.click(".chip:has-text('Oracle')"); await p.click("dialog >> text=Remove"); await shut(p); ok("remove a requirement", !(await p.innerText(".wish")).includes("Oracle"))
  await p.dragAndDrop(".chip:has-text('Telecom')", ".zone >> nth=0"); await settle(p); ok("drag to must-have", (await p.innerText(".zone >> nth=0")).includes("Telecom"))
  await p.dragAndDrop(".chip:has-text('Telecom')", ".zone >> nth=1"); await settle(p)

  // a refused save keeps the box and the text. Enter inside a Chinese word adds nothing.
  await p.route("**/api/jobs/*", r => r.request().method() === "PUT" ? r.fulfill({status: 500, body: "{}"}) : r.continue()); await p.click(".plus >> nth=0"); await type(p, "#ct", "Python"); await p.click("dialog .go"); await settle(p); ok("a refused save keeps the text", await p.inputValue("#ct") === "Python" && (await p.innerText("#err")).length > 5); await p.unroute("**/api/jobs/*")
  await p.evaluate(() => document.querySelector("#ct").dispatchEvent(new KeyboardEvent("keydown", {key: "Enter", keyCode: 229, isComposing: true, bubbles: true}))); await settle(p); ok("Enter in a Chinese word does not add", await p.isVisible("#ct")); await p.click("dialog >> text=Cancel"); await shut(p)

  // rules and settings
  await p.uncheck(".rules label:has-text('Location') input"); await settle(p); ok("switch a rule off", !await p.isChecked(".rules label:has-text('Location') input")); await p.check(".rules label:has-text('Location') input"); await settle(p)
  await p.click("text=Change these rules"); await p.check(".pick label:has-text('China') input"); await p.selectOption("#edu", "3"); await p.click("dialog .go"); await shut(p)
  await p.click("text=Change these rules"); ok("company rules are saved", await p.isChecked(".pick label:has-text('China') input") && await p.inputValue("#edu") === "3"); await p.selectOption("#edu", "2"); await p.click("dialog .go"); await shut(p)
  await p.click("text=Positions and settings"); await type(p, "#jt", "Senior Buyer"); await type(p, "#jp", "4"); await type(p, "#jh", "1"); await p.click("dialog .go"); await shut(p); ok("rename a job", await p.innerText("#top h1") === "Senior Buyer")

  // the job description: see it, change it, read it again
  ok("the job description is on the page", (await p.innerText(".jobbox span")).includes("must have Excel and procurement"))
  await p.click(".jobbox"); await type(p, "#jx", "Buyer needs Excel, procurement and Payroll"); await p.click("dialog .go"); await shut(p); ok("change the job description", (await p.innerText(".jobbox span")).includes("Payroll") && !(await p.innerText(".zone >> nth=0")).includes("Payroll"))
  await p.click(".jobbox"); await p.click("#jx"); await p.keyboard.press("ControlOrMeta+A"); for (const line of ["Buyer", "Requirements", "Excel", "Procurement", "Nice to have", "Mandarin"]) { await p.keyboard.type(line); await p.keyboard.press("Enter") }
  await p.click("dialog >> text=Save and read the requirements again"); await shut(p); ok("read the requirements again", /Excel[\s\S]*Procurement/.test(await p.innerText(".zone >> nth=0")) && (await p.innerText(".zone >> nth=1")).includes("Mandarin"))
  await p.click(".jobbox"); await p.click("#jx"); await p.keyboard.press("ControlOrMeta+End"); await p.keyboard.press("Enter"); await p.keyboard.type("Requirements"); await p.keyboard.press("Enter"); await p.keyboard.type("Class 3 driving licence"); await p.click("dialog >> text=Save and read the requirements again"); await shut(p); ok("a line that was not used is shown", (await p.innerText(".unused")).includes("driving licence")); await p.click(".unused >> text=It helps"); await settle(p); ok("and can be added", (await p.innerText(".zone >> nth=1")).includes("driving licence") && !await p.isVisible(".unused")); await p.click(".chip:has-text('driving')"); await p.click("dialog >> text=Remove"); await shut(p)

  // resumes: choose, read, decide
  const [chooser] = await Promise.all([p.waitForEvent("filechooser"), p.click("text=Choose files")]); await chooser.setFiles(readdirSync(join(dir, "cv")).map(f => join(dir, "cv", f)))
  await p.waitForSelector(".review", {timeout: 15000}); await settle(p); ok("9 resumes arrive", await p.locator(".strip button").count() === 9)
  const first = await p.innerText("#name")
  await p.click(".need >> nth=0 >> button"); ok("open a reason", await p.isVisible(".need .more"))
  await p.click("text=Read the job description"); ok("job description beside a resume", (await p.inputValue("#jx")).startsWith("Buyer")); await p.click("dialog >> text=Cancel"); await shut(p)
  await p.click(".about summary"); ok("open the details", await has(p, "The points only set the order"))
  await p.keyboard.press("ArrowRight"); await settle(p); ok("arrow key: next person", await p.innerText("#name") !== first); await p.keyboard.press("ArrowLeft"); await settle(p)
  await p.keyboard.press("s"); await p.waitForFunction(f => document.querySelector("#name")?.innerText !== f, first); await settle(p); ok("key S: shortlist", (await p.innerText("#toast")).includes("shortlist"))
  await p.click("#toast button"); await settle(p); ok("Undo", await p.innerText("#name") === first)
  for (const [button, text] of [["Shortlist", "on the shortlist"], ["Ask first", "ask first"], ["Not now", "not now"]]) { await p.click(`.choose button:has-text("${button}")`); await p.waitForTimeout(700); ok(`button ${button}`, (await p.innerText("#toast")).includes(text)) }
  await p.click(".strip button >> nth=1"); await settle(p); if (await p.isVisible(".sticky .link")) { await p.click(".sticky .link"); ok("copy the questions", (await p.evaluate(() => navigator.clipboard.readText())).includes("?")) }
  await p.click(".strip button >> nth=0"); await p.waitForTimeout(900)
  const line = await p.locator(".sheet div:not(.nm):not(.hd)").last().boundingBox(); await p.mouse.dblclick(line.x + 30, line.y + line.height / 2); await p.waitForSelector("#pen button"); await p.click("#pen button >> nth=0"); await p.waitForTimeout(700); ok("mark a word to teach it", (await p.innerText("#toast")).includes("I learned it")); await p.click("#toast button"); await settle(p)
  await p.click(".about summary"); await p.click("text=Delete this resume"); await p.click("dialog >> text=Cancel"); await shut(p); await p.click("text=Delete this resume"); await p.click("dialog .go"); await shut(p); ok("delete a resume", await p.locator(".strip button").count() === 8)

  // a wrong result can be corrected, green and red, and the open part stays open
  await p.click(".strip button >> nth=0"); await settle(p); const green = p.locator(".need.c-yes >> nth=0"), what = await green.locator("button span >> nth=1").innerText(); await green.locator("button").click(); await p.click(".need.open >> text=It is not met"); await p.waitForTimeout(700)
  const fixed = p.locator(`.need:has-text("${what}") >> nth=0`); ok("correct a green line", /c-no/.test(await fixed.getAttribute("class"))); if (!await p.isVisible(".need.open")) await fixed.locator("button").first().click(); await p.click(".need.open >> text=Undo my answer"); await p.waitForTimeout(700)
  await p.click(".about summary"); await p.click(".about .need >> nth=0 >> button"); await settle(p); ok("a company rule opens inside the details", await p.isVisible(".about .need .more"))
  // a word that somebody types by mistake decides nothing
  const chosen = () => p.locator(".strip [class^=d-]").count(), before = await chosen(); await p.evaluate(() => document.activeElement.blur()); await p.keyboard.type("nassan", {delay: 90}); await p.waitForTimeout(900); ok("a typed word is no choice", await chosen() === before)
  // a choice that is not saved: the paper comes back, with a message
  await p.route("**/decide", r => r.abort()); await p.click('.choose button:has-text("Not now")'); await p.waitForTimeout(900); ok("a failed choice brings the paper back", await p.evaluate(() => { const s = document.querySelector(".sheet"); return s && getComputedStyle(s).opacity === "1" && s.getBoundingClientRect().left > 0 }) && (await p.innerText("#toast")).includes("does not answer")); await p.unroute("**/decide")

  // everyone: ask, compare, open a card
  await p.click("text=Everyone and settings"); await p.waitForSelector(".columns"); await settle(p)
  for (const [text, reply] of [["who has SAP", "mention SAP"], ["why 1", ":"], ["add Python", "Added as must-have"], ["remove Python", "Removed"]]) { await type(p, "#say", text); await p.keyboard.press("Enter"); await p.waitForFunction(r => document.querySelector(".answer")?.innerText.includes(r), reply); ok(`ask: ${text}`, true) }
  await p.click("text=Compare 1 and 2"); await p.waitForSelector(".versus"); ok("compare", true); await p.click(".answer button"); await p.waitForSelector(".versus", {state: "detached"})
  await p.click("text=Top 3"); await settle(p); ok("top 3", (await p.innerText(".answer")).includes("Best matches")); await p.click(".answer button"); await settle(p)
  const [file] = await Promise.all([p.waitForEvent("download"), p.click("a:has-text('Excel file')")]); ok("Excel file", file.suggestedFilename().endsWith(".xlsx"))
  await p.click(".card >> nth=0"); await p.waitForSelector(".review"); ok("open a card", true); await p.click(".choose button:has-text(\"Shortlist\")"); await p.waitForTimeout(700)

  // home, copy, archive
  await p.click(".home"); await p.waitForSelector(".jobs"); await p.goBack(); await p.waitForSelector(".review"); ok("Back button of the browser", true)
  await p.click("text=Everyone and settings"); await p.click("text=Positions and settings"); await p.click("text=Copy job"); await shut(p); ok("copy a job", (await p.innerText("#top h1")).endsWith("(copy)"))
  await p.click("text=Positions and settings"); await type(p, "#jh", "4"); await p.click("dialog .go"); await p.click("dialog >> text=Move to archive"); await p.waitForSelector(".archive"); await settle(p); await p.click(".archive summary"); await p.click(".archive .job"); await p.waitForSelector("text=Open again"); await p.click("text=Open again"); await settle(p); ok("archive and open again", await p.isVisible("text=Positions and settings"))

  // people and passwords
  const account = async item => { await p.click("text=Nina Tan"); await p.click(`dialog >> text=${item}`) }
  await account("People who can sign in"); await type(p, "#un", "Grace Koh"); await type(p, "#ue", "grace@example.com"); await p.selectOption("#ur", "viewer"); await type(p, "#up", "first-password"); await p.click("text=Add person"); await p.waitForSelector(".who-row:has-text('Grace')"); ok("add a person", true)
  await p.click(".who-row:has-text('Grace') >> text=New password"); await type(p, "#up", "other-password"); await p.click("dialog .go"); await p.waitForSelector(".who-row:has-text('Grace')"); await p.click("dialog >> text=Cancel"); await shut(p)
  await account("Outlook"); await p.waitForSelector("dialog >> text=IT administrator"); ok("Outlook without a setup explains itself", true); await p.click("dialog >> text=Close"); await shut(p)
  await account("Change password"); await type(p, "#po", secret); await type(p, "#pn", "another horse 2"); await p.click("dialog .go"); await shut(p); ok("change the password", (await p.innerText("#toast")).includes("password is changed"))
  await account("Sign out"); await p.waitForSelector(".gate"); await type(p, "#email", "nina@example.com"); await type(p, "#password", "wrong password"); await p.keyboard.press("Enter"); await p.waitForFunction(() => document.querySelector(".gate .err").innerText); ok("a wrong password gives a message", true)
  await type(p, "#password", "another horse 2"); await p.click(".gate .btn"); await p.waitForSelector(".hero"); ok("sign in", true)

  // management, on a phone
  const g = await visitor({width: 390, height: 844}); await type(g, "#email", "grace@example.com"); await type(g, "#password", "other-password"); await g.keyboard.press("Enter"); await g.waitForSelector("#po"); await type(g, "#po", "other-password"); await type(g, "#pn", secret); await g.click("dialog .go"); await g.waitForSelector(".hero"); await settle(g)
  ok("management starts with the people to meet", (await g.innerText(".hero h1")).includes("1 person to meet"))
  await g.click(".hero .btn"); await g.waitForSelector(".review"); ok("management opens the shortlist", !await g.isVisible("text=Not now")); await g.click("text=Read the job description"); ok("management reads the job description", (await g.innerText(".jobtext")).includes("Procurement") && !await g.isVisible("#jx")); await g.click("dialog >> text=Close"); ok("the phone page is not too wide", await g.evaluate(() => document.documentElement.scrollWidth) === 390)

  // a resume of normal length: two pages
  const long = ["Michelle a/p Subramaniam", "Singapore", "+65 9000 0009", "", "WORK EXPERIENCE", ...Array.from({length: 8}, (_, i) => [`Buyer Jan ${2010 + i} - Dec ${2010 + i}`, ...Array.from({length: 9}, (_, k) => `- Procurement and Excel, task ${k + 1} with suppliers in several countries of the region`)]).flat(), "EDUCATION", "Diploma in Business", "LANGUAGES", "English"].join("\n")
  await p.bringToFront(); await p.click(".home"); await p.waitForSelector(".jobs"); await p.click("button.job >> nth=0"); await settle(p); await p.setInputFiles("#files", {name: "FINAL v7.txt", mimeType: "text/plain", buffer: Buffer.from(long)})
  await p.waitForFunction(() => /added to/.test(document.querySelector("#toast")?.innerText)); await settle(p); ok("the name with a/p is read", await p.innerText("#name") === "Michelle a/p Subramaniam")
  await p.click('.choose button:has-text("Shortlist")'); await p.waitForTimeout(700); await p.click(".home"); await p.waitForSelector(".hero"); await settle(p)
  const seen = async q => q.evaluate(() => { const b = document.querySelector(".hero .btn").getBoundingClientRect(); return b.top > 0 && b.bottom < innerHeight && document.documentElement.scrollWidth <= innerWidth })
  ok("the main button is on the first screen", await seen(p)); await p.setViewportSize({width: 1280, height: 720}); ok("also on a small laptop", await seen(p))
  await g.goto(url); await g.waitForSelector(".hero"); await settle(g); await g.click(".hero .btn"); await g.waitForSelector(".review"); await settle(g)
  ok("a long resume fits the phone", await g.evaluate(() => document.documentElement.scrollWidth) === 390); await g.evaluate(() => scrollTo(0, 400)); if (await g.isVisible("text=Next person")) { await g.click("text=Next person"); await settle(g); ok("the next person starts at the top", await g.evaluate(() => scrollY) === 0) }
  // the administrator looks at the page of management
  await p.locator("button.job", {hasText: "on the shortlist"}).first().click(); await settle(p); if (await p.isVisible("text=Everyone and settings")) await p.click("text=Everyone and settings"); await settle(p); await p.click("text=What management sees"); await p.waitForSelector(".review"); await settle(p); ok("what management sees", /sent by Nina Tan/.test(await p.innerText(".said")) && !await p.isVisible("text=Not now")); await p.click("text=Back to my page"); await p.waitForSelector(".columns"); ok("and back", true)
} catch (e) { faults.push("stopped: " + e.message.split("\n").slice(0, 3).join(" ")); console.log("STOPPED", e.message.slice(0, 400)) }
await browser.close(); server.kill()
if (/Traceback/.test(log)) faults.push("server error: " + log.slice(log.indexOf("Traceback"), 1500))
console.log(`\n${done} checks passed, ${faults.length} faults`); faults.forEach(f => console.log("-", f))
process.exit(faults.length ? 1 : 0)
