// The studio: start a site, watch it being made, then pick a template and adjust it.

const view = document.querySelector("#view");
const WORDS = {
  portfolio: {
    title: "Turn a résumé into a portfolio", drop: "Drop your résumé here, or choose a file", sample: "Try it with a sample résumé",
    name: "Your name", links: "LinkedIn, GitHub, anything else", notes: "What the résumé leaves out, or what to put first",
    make: "Make my portfolio", pictures: [["photo", "Add a photo of you", false]],
    uses: { photo: "Your photo", "": "Not shown" }, noun: "portfolio",
  },
  company: {
    title: "Turn a brochure into a website", drop: "Drop your brochure here, or choose files", sample: "Try it with a sample brochure",
    name: "Company name", links: "Current website, social pages", notes: "Services, hours, address, or anything the brochure leaves out",
    make: "Make the website", pictures: [["logo", "Add a logo", false], ["photo", "Add a main picture", false], ["gallery", "Add more pictures", true]],
    uses: { photo: "Main picture", logo: "Logo", gallery: "Gallery", "": "Not shown" }, noun: "website",
  },
};
let limits = { accepts: [], max_files: 8, max_mb: 20 };
let leave = () => {}; // tidies up the view being replaced

// Helpers ------------------------------------------------------------------

function h(tag, props = {}, ...children) {
  const node = document.createElement(tag);
  for (const [key, value] of Object.entries(props)) {
    if (key.startsWith("on")) node.addEventListener(key.slice(2), value);
    else if (value === true || value === false || value == null) node.toggleAttribute(key, Boolean(value));
    else node.setAttribute(key, value);
  }
  node.append(...children.flat().filter((child) => child != null && child !== false));
  return node;
}

function show(template) {
  leave();
  leave = () => {};
  view.replaceChildren(document.querySelector(template).content.cloneNode(true));
  scrollTo(0, 0);
  return (selector) => view.querySelector(selector);
}

async function api(path, { json, ...options } = {}) {
  if (json) Object.assign(options, { body: JSON.stringify(json), headers: { "Content-Type": "application/json" } });
  let response;
  try {
    response = await fetch(`/api/${path}`, options);
  } catch {
    throw new Error("The studio has stopped. Start it again with: python -m app");
  }
  if (response.status === 204) return null;
  const body = await response.json().catch(() => ({}));
  if (!response.ok) throw new Error(typeof body.detail === "string" ? body.detail : "Something went wrong. Try again.");
  return body;
}

let toastTimer;
function toast(message) {
  const node = document.querySelector("#toast");
  node.textContent = message;
  node.hidden = false;
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => (node.hidden = true), 5000);
}

function confirmFirst(title, text, action) {
  const dialog = document.querySelector("#confirm");
  dialog.querySelector("h2").textContent = title;
  dialog.querySelector("p").textContent = text;
  dialog.querySelector(".danger").textContent = action;
  dialog.returnValue = "";
  dialog.showModal();
  return new Promise((done) => dialog.addEventListener("close", () => done(dialog.returnValue === "yes"), { once: true }));
}

// Runs a request with its button disabled, and reports a failure instead of throwing it.
async function busy(button, label, work) {
  const before = button.textContent;
  button.disabled = true;
  if (label) button.textContent = label;
  try {
    return await work();
  } catch (error) {
    toast(error.message);
  } finally {
    button.disabled = false;
    button.textContent = before;
  }
}

// Template thumbnails are the real pages, drawn at desktop size and scaled down. The sandbox stops
// their scripts. It keeps their origin because some browsers refuse to load frames without one.
const scaler = new ResizeObserver((entries) => {
  for (const { target, contentRect } of entries) target.style.setProperty("--scale", contentRect.width / 1280);
});
function shot(address) {
  const box = h("div", { class: "shot" }, h("iframe", { src: address, sandbox: "allow-same-origin", scrolling: "no", loading: "lazy", tabindex: "-1", "aria-hidden": "true" }));
  scaler.observe(box);
  return box;
}

// Start --------------------------------------------------------------------

async function start() {
  const $ = show("#start-view");
  document.title = "Site Studio";
  const form = $(".maker");
  const drop = $(".drop");
  const problem = $(".maker .problem");
  let files = [];
  let pictures = {};
  let kind = sessionStorage.kind || "portfolio";

  const drawFiles = () => $(".chosen").replaceChildren(...files.map((file, index) =>
    h("li", {}, file.name, h("button", { class: "link", type: "button", "aria-label": `Remove ${file.name}`, onclick: () => { files.splice(index, 1); drawFiles(); } }, "Remove"))));

  const addFiles = (list) => {
    problem.hidden = true;
    for (const file of list) {
      if (!limits.accepts.some((end) => file.name.toLowerCase().endsWith(end))) complain(`${file.name} isn't a supported type. Use PDF, Word, PowerPoint or text files.`);
      else if (file.size > limits.max_mb * 1048576) complain(`${file.name} is larger than ${limits.max_mb} MB.`);
      else if (files.length >= limits.max_files) complain(`Add at most ${limits.max_files} files.`);
      else if (!files.some((other) => other.name === file.name && other.size === file.size)) files.push(file);
    }
    drawFiles();
  };
  const complain = (message) => { problem.textContent = message; problem.hidden = false; };

  function drawPictures() {
    $(".pictures").replaceChildren(...WORDS[kind].pictures.map(([use, label, many]) => {
      const input = h("input", { class: "hidden", type: "file", accept: "image/*", multiple: many, onchange: () => { pictures[use] = [...input.files]; drawPictures(); } });
      const chosen = pictures[use] || [];
      const button = h("button", { class: "link", type: "button", onclick: () => input.click() }, chosen.length ? "Change" : label);
      const clear = chosen.length > 0 && h("button", { class: "link", type: "button", onclick: () => { delete pictures[use]; drawPictures(); } }, "Remove");
      return h("div", {}, input, chosen.map((file) => h("img", { src: URL.createObjectURL(file), alt: file.name })), button, clear);
    }));
  }

  function setKind(next) {
    kind = sessionStorage.kind = next;
    const words = WORDS[kind];
    form.elements.kind.value = kind;
    $("h1").textContent = words.title;
    $(".drop strong").textContent = words.drop;
    $(".drop span").textContent = `PDF, Word, PowerPoint or text, up to ${limits.max_mb} MB`;
    $(".sample").textContent = words.sample;
    $(".name-label").textContent = words.name;
    $(".make").textContent = words.make;
    form.elements.links.placeholder = words.links;
    form.elements.notes.placeholder = words.notes;
    pictures = {};
    drawPictures();
    api(`templates?kind=${kind}`).then((templates) => {
      if (kind !== next) return;
      $(".thumbs")?.replaceChildren(...templates.map((t) => h("article", { class: "thumb" },
        shot(`/api/templates/${t.id}/sample`),
        h("h3", {}, h("a", { href: `/api/templates/${t.id}/sample`, target: "_blank" }, t.name)), h("p", {}, t.best_for))));
    }).catch((error) => toast(error.message));
  }

  form.addEventListener("change", (event) => { if (event.target.name === "kind") setKind(event.target.value); });
  $("#files").accept = limits.accepts.join(",");
  $("#files").onchange = (event) => { addFiles(event.target.files); event.target.value = ""; };
  for (const [type, over] of [["dragenter", true], ["dragover", true], ["dragleave", false], ["drop", false]]) {
    drop.addEventListener(type, (event) => {
      event.preventDefault();
      drop.classList.toggle("over", over);
      if (type === "drop") addFiles(event.dataTransfer.files);
    });
  }
  $(".sample").onclick = (event) => busy(event.target, "", async () => {
    const response = await fetch(`/api/samples/${kind}`);
    addFiles([new File([await response.blob()], kind === "portfolio" ? "sample-resume.pdf" : "sample-brochure.pdf")]);
  });
  form.onsubmit = async (event) => {
    event.preventDefault();
    problem.hidden = true;
    if (!files.length && !form.elements.notes.value.trim()) return complain(kind === "portfolio" ? "Add your résumé, or type something about yourself." : "Add a brochure, or type something about the company.");
    const body = new FormData();
    for (const key of ["name", "links", "notes"]) body.append(key, form.elements[key].value);
    body.append("kind", kind);
    files.forEach((file) => body.append("files", file));
    for (const [use, list] of Object.entries(pictures)) list.forEach((file) => body.append(use, file));
    const button = $(".make");
    button.disabled = true;
    try {
      const project = await api("projects", { method: "POST", body });
      location.hash = `#/${project.id}`;
    } catch (error) {
      complain(error.message);
      button.disabled = false;
    }
  };
  setKind(kind);
  drawSites();

  async function drawSites() {
    const sites = await api("projects").catch(() => []);
    const list = $(".sites ul");
    if (!list) return;
    $(".sites").hidden = !sites.length;
    list.replaceChildren(...sites.map((site) => h("li", {},
      h("a", { href: `#/${site.id}` }, site.name),
      h("span", {}, `${site.kind === "portfolio" ? "Portfolio" : "Company website"}, ${{ working: "being made", failed: "not finished", ready: new Date(site.created).toLocaleDateString(undefined, { dateStyle: "medium" }) }[site.status]}`),
      h("button", { class: "link", "aria-label": `Delete ${site.name}`, onclick: async (event) => {
        if (!(await confirmFirst(`Delete ${site.name}?`, "This removes the site, its files and its chatbot. It can't be undone.", "Delete"))) return;
        await busy(event.target, "", () => api(`projects/${site.id}`, { method: "DELETE" }));
        drawSites();
      } }, "Delete"))));
  }
}

// Being made ---------------------------------------------------------------

function building(project) {
  const $ = show("#building-view");
  let timer;
  let gone = false;
  leave = () => { gone = true; clearTimeout(timer); };
  $(".retry").onclick = (event) => busy(event.target, "", async () => building(await api(`projects/${project.id}/build`, { method: "POST" })));

  const draw = () => {
    const failed = project.status === "failed";
    document.title = `Making ${project.name}`;
    $("h1").textContent = failed ? `The ${WORDS[project.kind].noun} isn't finished` : `Making the ${WORDS[project.kind].noun}`;
    $(".wait").textContent = failed ? "" : "This takes a minute or two with a model on this computer. You can leave this page and come back.";
    $(".steps").replaceChildren(...project.steps.map((step) =>
      h("li", { class: failed && step.state === "working" ? "stopped" : step.state }, h("i"), h("strong", {}, step.label), step.detail && h("span", {}, step.detail))));
    $(".failed").hidden = !failed;
    $(".failed .problem").textContent = project.error;
  };
  const poll = async () => {
    try {
      project = await api(`projects/${project.id}`);
    } catch (error) {
      toast(error.message);
    }
    if (gone) return;
    if (project.status === "ready") return workspace(project);
    draw();
    if (project.status === "working") timer = setTimeout(poll, 900);
  };
  draw();
  if (project.status === "working") poll();
}

// Workspace ----------------------------------------------------------------

async function workspace(project) {
  const $ = show("#workspace-view");
  const templates = await api(`templates?kind=${project.kind}`);
  const path = `projects/${project.id}`;
  const words = WORDS[project.kind];
  const frame = $(".frame");
  const preview = $(".frame iframe");
  let dirty = false;
  let size = "desktop";

  // Preview
  const refresh = () => {
    const at = preview.contentWindow?.scrollY || 0;
    preview.onload = () => { preview.contentWindow.scrollTo({ top: at, behavior: "instant" }); fit(); };
    preview.src = `/s/${project.id}?${Date.now()}`;
  };
  const fit = () => {
    const { clientWidth: width, clientHeight: height } = frame;
    if (!width) return;
    const phone = size === "phone";
    const scale = Math.min(1, phone ? height / 844 : width / 1280);
    const wide = phone ? 390 : width / scale;
    Object.assign(preview.style, { width: `${wide}px`, height: `${phone ? 844 : height / scale}px`, transform: `translateX(${phone ? (width - wide * scale) / 2 : 0}px) scale(${scale})` });
    frame.classList.toggle("phone", phone);
    // A phone draws its scrollbar over the page, so it mustn't take up width here.
    preview.contentDocument?.documentElement?.style.setProperty("scrollbar-width", phone ? "none" : "thin");
  };
  const resized = new ResizeObserver(fit);
  resized.observe(frame);
  const warn = (event) => { if (dirty) event.preventDefault(); };
  addEventListener("beforeunload", warn);
  leave = () => { resized.disconnect(); removeEventListener("beforeunload", warn); };

  for (const button of view.querySelectorAll("[data-size]")) button.onclick = () => {
    size = button.dataset.size;
    press("[data-size]", button);
    fit();
  };
  for (const button of view.querySelectorAll(".pane-switch button")) button.onclick = () => {
    $(".workspace").dataset.pane = button.dataset.pane;
    press(".pane-switch button", button);
  };
  function press(selector, chosen) {
    for (const button of view.querySelectorAll(selector)) button.setAttribute("aria-pressed", button === chosen);
  }
  $(".open").href = `/s/${project.id}`;
  $(".download .page").href = `/api/${path}/download`;
  $(".download .full").href = `/api/${path}/download?chatbot=1`;
  const closeMenu = (event) => { if (!event.target.closest(".download") || event.target.closest(".download a")) $(".download")?.removeAttribute("open"); };
  view.addEventListener("click", closeMenu);

  // Tabs
  const tabs = [...view.querySelectorAll("[role=tab]")];
  const openTab = (tab, focus) => {
    for (const other of tabs) {
      other.setAttribute("aria-selected", other === tab);
      other.tabIndex = other === tab ? 0 : -1;
      $(`#${other.getAttribute("aria-controls")}`).hidden = other !== tab;
    }
    if (focus) tab.focus();
  };
  tabs.forEach((tab, index) => {
    tab.onclick = () => openTab(tab);
    tab.onkeydown = ({ key }) => {
      const step = { ArrowRight: 1, ArrowLeft: -1 }[key];
      if (step) openTab(tabs[(index + step + tabs.length) % tabs.length], true);
    };
  });
  openTab(tabs[0]);

  const change = async (settings) => {
    try {
      project = await api(path, { method: "PATCH", json: settings });
    } catch (error) {
      toast(error.message);
    }
    draw();
    refresh();
  };

  // Design
  const cards = new Map();
  const card = (template, reason) => {
    const palettes = h("div", { class: "palettes", role: "group", "aria-label": "Colours" }, template.palettes.map((palette) =>
      h("button", { "data-palette": palette.name, onclick: () => change({ palette: palette.name }) }, h("i", {}, palette.colors.map((color) => { const chip = h("b"); chip.style.background = color; return chip; })), palette.name)));
    const node = h("article", { class: "thumb" }, shot(`/api/${path}/preview?template=${template.id}`),
      h("div", {}, h("button", { class: "pick", onclick: () => { if (project.template !== template.id) change({ template: template.id }); } }, template.name), h("p", {}, reason)), palettes);
    cards.set(template.id, node);
    return node;
  };
  const picked = project.picks.map((pick) => pick.template);
  const recommended = project.picks.map((pick) => [templates.find((t) => t.id === pick.template), pick.reason]).filter(([t]) => t);
  $("#panel-design").append(
    h("h2", {}, "Suggested for you"), h("div", { class: "thumbs" }, recommended.map(([t, reason]) => card(t, reason))),
    h("h2", {}, "More templates"), h("div", { class: "thumbs" }, templates.filter((t) => !picked.includes(t.id)).map((t) => card(t, t.best_for))));

  // Text
  const content = $(".content");
  const drawForm = () => {
    const open = new Set([...content.querySelectorAll(".part[open]")].map((part) => part.dataset.key));
    $(".fields").replaceChildren(...parts(project.form).map(([label, fields]) => {
      const part = h("details", { class: "part", "data-key": label, open: open.has(label) }, h("summary", {}, label));
      part.append(...fields.map((field) => control(field, project.content[field.key], field.key, field.label === label)));
      return part;
    }));
    dirty = false;
  };
  content.addEventListener("input", () => (dirty = true));
  content.onsubmit = (event) => { event.preventDefault(); saveText(); };
  const saveButton = $(".save .primary");
  saveButton.onclick = () => saveText();
  const saveText = () => busy(saveButton, "Saving", async () => {
    project = await api(`${path}/content`, { method: "PUT", json: readFields($(".fields"), project.form) });
    draw(true);
    refresh();
    toast("Saved. The chatbot knows about it too.");
    return true;
  });
  $(".undo").onclick = (event) => busy(event.target, "", async () => {
    project = await api(`${path}/undo`, { method: "POST" });
    draw(true);
    refresh();
    toast("Went back to the version before.");
  });
  const revise = $(".revise");
  revise.elements.request.placeholder = project.kind === "portfolio" ? "For example: make the introduction shorter" : "For example: add that we deliver on Sundays";
  revise.onsubmit = (event) => {
    event.preventDefault();
    const request = revise.elements.request.value.trim();
    if (request.length < 3) return;
    busy(revise.querySelector("button"), "Changing it", async () => {
      if (dirty && !(await saveText())) return;
      project = await api(`${path}/revise`, { method: "POST", json: { request } });
      revise.reset();
      draw(true);
      refresh();
      toast(project.message);
    });
  };
  const goTo = (key) => {
    const field = [...content.querySelectorAll("[data-path]")].find((node) => node.dataset.path === key);
    field?.closest(".part").setAttribute("open", "");
    field?.focus();
  };

  // Pictures and chatbot
  const drawPictures = () => {
    const choices = (selected, onchange, label) => h("label", {}, h("span", { class: "hidden" }, label),
      h("select", { onchange }, Object.entries(words.uses).map(([value, text]) => h("option", { value, selected: value === selected }, text))));
    const input = h("input", { class: "hidden", type: "file", accept: "image/*", multiple: true });
    const add = h("button", { class: "secondary", onclick: () => input.click() }, "Add a picture");
    input.onchange = () => busy(add, "Adding", async () => {
      const body = new FormData();
      [...input.files].forEach((file) => body.append("files", file));
      body.append("use", project.kind === "portfolio" ? "photo" : "gallery");
      project = await api(`${path}/images`, { method: "POST", body });
      draw();
      refresh();
    });
    $("#panel-pictures").replaceChildren(
      h("p", {}, project.images.length ? "Choose where each picture goes." : "There are no pictures yet."),
      h("div", { class: "shelf" }, project.images.map((image) => h("div", {},
        h("img", { src: `/s/${project.id}/images/${image.name}`, alt: image.source ? `Picture from ${image.source}` : "Picture you added", loading: "lazy" }),
        choices(image.use, (event) => change({ images: { [image.name]: event.target.value } }), "Where this picture goes")))),
      input, add);
  };
  const drawChatbot = () => $("#panel-chatbot").replaceChildren(
    h("label", { class: "toggle" }, h("input", { type: "checkbox", role: "switch", checked: project.chatbot, onchange: (event) => change({ chatbot: event.target.checked }) }), "Chatbot on the site"),
    h("p", {}, "Visitors ask questions and it answers from the site's text and your files. Try it in the preview."),
    h("dl", { class: "facts" },
      h("dt", {}, "What it knows"), h("dd", {}, `${project.passages} passages from the site${project.files.length ? ` and ${project.files.join(", ")}` : ""}`),
      h("dt", {}, "What it won't share"), h("dd", {}, "Email addresses and phone numbers you remove from the site, even if they are in your files. It can repeat anything else in them."),
      h("dt", {}, "Where it runs"), h("dd", {}, "On this computer while the studio is open. To put it online, download the site with the chatbot.")));

  function draw(text = false) {
    document.title = `${project.name} – Site Studio`;
    $(".tools h1").textContent = project.name;
    for (const [id, node] of cards) {
      node.classList.toggle("current", id === project.template);
      node.querySelector(".pick").setAttribute("aria-pressed", id === project.template);
      node.querySelector(".palettes").hidden = id !== project.template;
      for (const button of node.querySelectorAll("[data-palette]")) button.setAttribute("aria-pressed", button.dataset.palette === project.palette);
    }
    $(".doubts").hidden = !project.doubts.length;
    $(".doubts ul").replaceChildren(...project.doubts.map((doubt) => h("li", {}, h("p", {}, h("q", {}, doubt.text)), h("p", {}, doubt.reason),
      h("button", { class: "link", type: "button", onclick: () => goTo(doubt.path) }, "Edit it"),
      h("button", { class: "link", type: "button", onclick: () => change({ settled: doubt.path }) }, "It's right"))));
    $("#tab-text").textContent = project.doubts.length ? `Text (${project.doubts.length} to check)` : "Text";
    $(".undo").hidden = !project.can_undo;
    drawPictures();
    drawChatbot();
    if (text) drawForm();
  }
  draw(true);
  refresh();
}

// Editing form, drawn from the description the server sends ------------------

// Short fields share a part called "Basics"; each list gets a part of its own.
function parts(form) {
  const single = form.filter((field) => field.type !== "items" || field.key === "links");
  return [["Basics", single], ...form.filter((field) => !single.includes(field)).map((field) => [field.label, [field]])];
}

function control(field, value, path, bare = false) {
  if (field.type === "items") return itemList(field, value || [], path, bare);
  const lines = field.type === "lines";
  const input = h(field.type === "text" ? "input" : "textarea", { "data-key": field.key, "data-path": path, rows: field.type === "text" ? null : 2 });
  input.value = lines ? (value || []).join("\n") : value || "";
  return h("label", { class: "field" }, h("span", {}, field.label, lines && h("span", { class: "hint" }, " (one per line)")), input);
}

function itemList(field, items, path, bare) {
  const list = h("div", { class: "items", "data-items": field.key });
  const changed = () => list.dispatchEvent(new Event("input", { bubbles: true }));
  const add = (value) => {
    const item = h("div", { class: "item" }, field.fields.map((inner) => control(inner, value[inner.key], `${path}.${list.children.length}.${inner.key}`)));
    item.append(h("div", { class: "item-tools" },
      h("button", { class: "link", type: "button", onclick: () => { if (item.previousElementSibling) { item.previousElementSibling.before(item); changed(); } } }, "Move up"),
      h("button", { class: "link", type: "button", onclick: () => { item.remove(); changed(); } }, "Remove")));
    list.append(item);
    return item;
  };
  items.forEach(add);
  const button = h("button", { class: "secondary", type: "button", onclick: () => { add({}).querySelector("input, textarea").focus(); changed(); } }, "Add another");
  return h("div", { class: bare ? "" : "field" }, !bare && h("span", {}, field.label), list, button);
}

function readFields(container, form) {
  const own = (selector) => [...container.querySelectorAll(selector)].filter((node) => node.parentElement.closest(".item, .fields") === container);
  return Object.fromEntries(form.map((field) => {
    if (field.type === "items") {
      const list = own(`[data-items="${field.key}"]`)[0];
      return [field.key, [...list.children].map((item) => readFields(item, field.fields))];
    }
    const { value } = own(`[data-key="${field.key}"]`)[0];
    return [field.key, field.type === "lines" ? value.split("\n").map((line) => line.trim()).filter(Boolean) : value];
  }));
}

// Moving between views -----------------------------------------------------

async function route() {
  const id = location.hash.slice(2);
  try {
    if (!id) return await start();
    const project = await api(`projects/${id}`);
    await (project.status === "ready" ? workspace(project) : building(project));
  } catch (error) {
    toast(error.message);
    location.hash = "#/";
  }
}

async function checkModel() {
  const engine = document.querySelector("#engine");
  try {
    const status = await api("status");
    limits = status;
    engine.className = status.ready ? "" : "trouble";
    engine.textContent = status.ready ? `Writing with ${status.model}${status.local ? " on this computer" : ""}` : status.problem;
    if (!status.ready) setTimeout(checkModel, 5000);
  } catch (error) {
    engine.className = "trouble";
    engine.textContent = error.message;
  }
}

addEventListener("hashchange", route);
await checkModel();
route();
