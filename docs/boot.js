// Runs the Python app inside this page. No server gets a resume.
{
  const PYTHON = "https://cdn.jsdelivr.net/pyodide/v314.0.8/full/"
  const step = text => { const s = document.getElementById("bootstep"); if (s) s.textContent = text }
  const file = async name => { const r = await realFetch(name); if (!r.ok) throw new Error(name + " did not load"); return r }
  const realFetch = window.fetch.bind(window)
  const ready = (async () => {
    step("Loading the reader. The first time takes up to half a minute.")
    const {loadPyodide} = await import(PYTHON + "pyodide.mjs")
    const [py, files, samples] = await Promise.all([loadPyodide({indexURL: PYTHON}), file("python.json").then(r => r.json()), file("samples.json").then(r => r.text())])
    await py.loadPackage(["numpy", "lxml", "typing-extensions"], {messageCallback() {}})
    step("Reading the example resumes.")
    for (const {path, text} of files) {
      const full = "/desk/" + path
      py.FS.mkdirTree(full.slice(0, full.lastIndexOf("/")))
      py.FS.writeFile(full, text)
    }
    py.runPython("import sys; sys.path.insert(0, '/desk')")
    const bridge = py.pyimport("bridge")
    bridge.seed(samples)
    document.getElementById("boot").remove()
    return bridge
  })()
  ready.catch(e => { console.error(e); step("The app could not start. Check your internet connection, then load the page again.") })

  const call = async (path, method = "GET", body) => {
    const bridge = await ready, files = []
    let json = "", text = "", positions = 1, title = ""
    if (body instanceof FormData) {
      for (const [k, v] of body) v instanceof File ? files.push([v.name, new Uint8Array(await v.arrayBuffer())]) : k === "positions" ? positions = +v : k === "title" ? title = v : text = v
    } else if (body) json = body
    const out = bridge.handle(method, path, json, text, files, positions, title), [status, type, bytes] = out.toJs()
    out.destroy()
    return new Response(new Blob([bytes], {type}), {status})
  }
  window.fetch = (url, opt = {}) => String(url).startsWith("/api/") ? call(url, opt.method, opt.body) : realFetch(url, opt)

  window.saveFile = async (path, name) => {
    const blob = await (await call(path)).blob()
    const downloads = await window.claude?.use?.("downloads")  // on a Claude page only
    if (downloads) return downloads.save({filename: name, data: blob})
    const a = Object.assign(document.createElement("a"), {href: URL.createObjectURL(blob), download: name})
    a.click()
    setTimeout(() => URL.revokeObjectURL(a.href), 60000)
  }
  addEventListener("click", e => {  // "Open the original file"
    const a = e.target.closest?.('a[href^="/api/"]')
    if (a) { e.preventDefault(); saveFile(a.getAttribute("href"), a.dataset.name || "resume") }
  })
}
