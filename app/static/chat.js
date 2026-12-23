// The site's chatbot: a panel that sends questions to the server and shows each answer as it is written.
// It lives in a shadow root, so no template's styles can reach it, and takes its colours from the page.
(() => {
  const { endpoint, name, title, questions } = document.currentScript.dataset;
  const starters = JSON.parse(questions || "[]");
  const history = [];
  let answering = null; // the AbortController of the answer being written
  let cameFrom = null; // where focus returns when the panel closes

  const host = document.createElement("div");
  const root = host.attachShadow({ mode: "open" });
  root.innerHTML = `
    <style>
      :host { all: initial; font-family: inherit; font-size: 16px; line-height: 1.5; color: var(--ink); }
      *, *::before, *::after { box-sizing: border-box; margin: 0; min-width: 0; }
      [hidden] { display: none !important; }
      button, textarea { font: inherit; color: inherit; border: 0; background: none; }
      button { cursor: pointer; }
      :focus-visible { outline: 3px solid currentColor; outline-offset: 2px; }
      .launch { position: fixed; right: 20px; bottom: 20px; z-index: 2147483000; display: flex; align-items: center; gap: 10px;
        min-height: 52px; padding: 0 22px 0 18px; border-radius: 26px; background: var(--accent); color: var(--on-accent);
        font-weight: 700; box-shadow: 0 0 0 3px var(--bg), 0 10px 30px rgb(0 0 0 / .28); }
      .launch svg { width: 22px; height: 22px; }
      .panel { position: fixed; right: 20px; bottom: 20px; z-index: 2147483000; width: min(410px, calc(100vw - 40px));
        height: min(640px, calc(100vh - 40px)); height: min(640px, calc(100dvh - 40px)); display: flex; flex-direction: column;
        background: var(--bg); border-radius: 18px; overflow: hidden; box-shadow: 0 0 0 2px var(--ink), 0 24px 70px rgb(0 0 0 / .35); }
      header { display: flex; justify-content: space-between; gap: 12px; padding: 16px 10px 14px 20px; background: var(--accent); color: var(--on-accent); }
      h2 { font-size: 19px; line-height: 1.25; font-weight: 700; }
      header p { font-size: 14px; line-height: 1.4; margin-top: 3px; }
      .close { flex: none; width: 44px; height: 44px; display: grid; place-items: center; border-radius: 50%; }
      .close svg { width: 20px; height: 20px; }
      .log { flex: 1; overflow-y: auto; overscroll-behavior: contain; padding: 20px; display: flex; flex-direction: column; gap: 14px; overflow-wrap: break-word; }
      .asked { align-self: flex-end; max-width: 88%; padding: 9px 15px; border-radius: 16px 16px 4px 16px; background: var(--soft); color: var(--on-soft, var(--ink)); font-weight: 600; }
      .reply p + p, .reply ul + p, .reply p + ul { margin-top: 10px; }
      .reply ul { padding-left: 20px; } .reply li + li { margin-top: 4px; }
      a { color: inherit; text-underline-offset: 3px; }
      .starters { display: grid; gap: 8px; justify-items: start; }
      .starters button, .again { min-height: 44px; padding: 9px 16px; border-radius: 22px; text-align: left; box-shadow: inset 0 0 0 1.5px var(--ink); }
      .starters button:hover, .again:hover { background: var(--ink); color: var(--bg); }
      .waiting { display: flex; gap: 5px; padding: 8px 0; }
      .waiting i { width: 8px; height: 8px; border-radius: 50%; background: currentColor; animation: wait 1.2s infinite; }
      .waiting i:nth-child(2) { animation-delay: .15s; } .waiting i:nth-child(3) { animation-delay: .3s; }
      @keyframes wait { 0%, 70%, 100% { opacity: .25; } 35% { opacity: 1; } }
      details { font-size: 14.5px; } summary { cursor: pointer; padding: 6px 0; text-decoration: underline; text-underline-offset: 3px; width: fit-content; }
      details li { list-style: none; padding: 10px 0 0; } details ul { padding: 0; }
      details strong { display: block; } details span { display: -webkit-box; -webkit-line-clamp: 4; -webkit-box-orient: vertical; overflow: hidden; white-space: pre-line; }
      form { display: flex; align-items: flex-end; gap: 8px; padding: 12px; border-top: 2px solid var(--ink); }
      textarea { flex: 1; resize: none; max-height: 130px; padding: 10px 8px; line-height: 24px; field-sizing: content; }
      textarea:focus { outline: none; } form:focus-within { box-shadow: inset 0 0 0 2px var(--ink); border-radius: 0 0 16px 16px; }
      textarea::placeholder { color: inherit; opacity: .7; }
      .send { min-width: 72px; min-height: 44px; padding: 0 18px; border-radius: 22px; background: var(--accent); color: var(--on-accent); font-weight: 700; }
      .hidden { position: absolute; width: 1px; height: 1px; overflow: hidden; clip-path: inset(50%); white-space: nowrap; }
      @media (max-width: 560px) { .panel { inset: 0; width: auto; height: auto; border-radius: 0; box-shadow: none; } .launch { right: 14px; bottom: 14px; } form:focus-within { border-radius: 0; } }
      @media (prefers-reduced-motion: reduce) { .waiting i { animation: none; } }
      @media print { :host { display: none; } }
    </style>
    <button class="launch" type="button"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linejoin="round" aria-hidden="true"><path d="M4 4h16v12h-9l-5 4v-4H4z"/></svg>Ask a question</button>
    <section class="panel" role="dialog" aria-labelledby="title" hidden>
      <header>
        <div><h2 id="title"></h2><p>An AI assistant. It answers from the documents behind this site and can make mistakes.</p></div>
        <button class="close" type="button" aria-label="Close"><svg viewBox="0 0 20 20" stroke="currentColor" stroke-width="2.4" stroke-linecap="round" aria-hidden="true"><path d="M3 3l14 14M17 3L3 17"/></svg></button>
      </header>
      <div class="log" tabindex="-1"></div>
      <p class="hidden" aria-live="polite"></p>
      <form><textarea rows="1" maxlength="400" aria-label="Your question" placeholder="Type a question"></textarea><button class="send">Ask</button></form>
    </section>`;

  const find = (selector) => root.querySelector(selector);
  const [launch, panel, log, form, input, send, announce] =
    [".launch", ".panel", ".log", "form", "textarea", ".send", "[aria-live]"].map(find);
  find("#title").textContent = title;

  const add = (parent, tag, className = "", text = "") => {
    const node = parent.appendChild(document.createElement(tag));
    if (className) node.className = className;
    if (text) node.textContent = text;
    return node;
  };

  // Answers use a little Markdown. Everything is added as text, never as HTML.
  function write(node, text) {
    node.replaceChildren();
    let list = null;
    for (const line of text.split(/\n+/)) {
      const item = line.match(/^\s*[-*•]\s+(.*)/);
      if (!line.trim()) continue;
      if (item) list ??= add(node, "ul");
      else list = null;
      inline(add(item ? list : node, item ? "li" : "p"), item ? item[1] : line);
    }
  }

  function inline(node, text) {
    const special = /\*\*(.+?)\*\*|(https?:\/\/[^\s<>]*[^\s<>.,;:!?)])|([\w.+-]+@[\w-]+(?:\.[\w-]+)+)/g;
    let last = 0;
    for (const match of text.matchAll(special)) {
      node.append(text.slice(last, match.index));
      last = match.index + match[0].length;
      if (match[1]) add(node, "strong", "", match[1]);
      else {
        const link = add(node, "a", "", match[0]);
        link.href = match[3] ? `mailto:${match[3]}` : match[2];
        if (match[2]) Object.assign(link, { target: "_blank", rel: "noopener" });
      }
    }
    node.append(text.slice(last));
  }

  function showSources(sources) {
    if (!sources.length) return;
    const details = add(log, "details");
    add(details, "summary", "", sources.length === 1 ? "1 source" : `${sources.length} sources`);
    const list = add(details, "ul");
    for (const source of sources) {
      const item = add(list, "li");
      add(item, "strong", "", source.label);
      add(item, "span", "", source.text);
    }
  }

  function open(from) {
    if (!panel.hidden) return;
    cameFrom = from || launch;
    launch.hidden = true;
    panel.hidden = false;
    if (!log.children.length) {
      add(log, "p", "reply", `What would you like to know about ${name}?`);
      const list = add(log, "div", "starters");
      for (const question of starters) {
        const button = add(list, "button", "", question);
        button.type = "button";
        button.onclick = () => ask(question);
      }
    }
    if (matchMedia("(hover: hover)").matches) input.focus();
    else log.focus(); // On a phone, focusing the input would cover the panel with a keyboard.
  }

  function close() {
    panel.hidden = true;
    launch.hidden = false;
    (cameFrom?.isConnected || cameFrom === launch ? cameFrom : launch).focus();
  }

  async function ask(question, from) {
    question = question.trim();
    open(from);
    if (!question || answering) return;
    find(".starters")?.remove();
    const asked = add(log, "p", "asked", question);
    const reply = add(log, "div", "reply");
    const waiting = add(reply, "div", "waiting");
    waiting.append(...[1, 2, 3].map(() => document.createElement("i")));
    asked.scrollIntoView({ block: "nearest" });
    log.scrollTop = log.scrollHeight;
    answering = new AbortController();
    send.textContent = "Stop";
    announce.textContent = "Looking for the answer";

    let text = "";
    let sources = [];
    let problem = "";
    try {
      const response = await fetch(endpoint, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ question, history: history.slice(-6) }),
        signal: answering.signal,
      });
      if (!response.ok) {
        const { detail } = await response.json().catch(() => ({}));
        throw new Error(typeof detail === "string" ? detail : "Something went wrong. Try asking again.");
      }
      for await (const event of events(response.body)) {
        if (event.type === "sources") sources = event.sources;
        if (event.type === "error") throw new Error(event.text);
        if (event.type !== "text") continue;
        const following = log.scrollHeight - log.scrollTop - log.clientHeight < 60;
        text += event.text;
        write(reply, text);
        if (following) log.scrollTop = log.scrollHeight;
      }
    } catch (error) {
      if (error.name === "AbortError") problem = text ? "" : "Stopped.";
      else problem = error instanceof TypeError ? "The connection was lost. Try asking again." : error.message;
    }

    answering = null;
    send.textContent = "Ask";
    if (problem) {
      write(reply, [text, problem].filter(Boolean).join("\n"));
      const again = add(log, "button", "again", "Ask again");
      again.type = "button";
      again.style.alignSelf = "flex-start";
      again.onclick = () => { [asked, reply, again].forEach((node) => node.remove()); ask(question); };
    } else {
      history.push({ role: "user", content: question }, { role: "assistant", content: text.slice(0, 4000) });
      showSources(sources);
    }
    announce.textContent = problem || text;
    log.scrollTop = log.scrollHeight;
  }

  async function* events(stream) {
    const reader = stream.pipeThrough(new TextDecoderStream()).getReader();
    let buffer = "";
    for (;;) {
      const { done, value } = await reader.read();
      const lines = (buffer += value || "").split("\n");
      buffer = lines.pop();
      for (const line of lines) if (line) yield JSON.parse(line);
      if (done) return;
    }
  }

  launch.onclick = () => open();
  find(".close").onclick = close;
  panel.onkeydown = (event) => { if (event.key === "Escape") close(); };
  input.onkeydown = (event) => {
    if (event.key === "Enter" && !event.shiftKey && !event.isComposing) { event.preventDefault(); form.requestSubmit(); }
  };
  form.onsubmit = (event) => {
    event.preventDefault();
    if (answering) return answering.abort();
    const question = input.value;
    input.value = "";
    if (question.trim()) ask(question);
  };

  for (const pageForm of document.querySelectorAll("form[data-ask-form]")) {
    pageForm.addEventListener("submit", (event) => {
      event.preventDefault();
      ask(pageForm.elements.question.value, pageForm.elements.question);
      pageForm.reset();
    });
  }
  for (const button of document.querySelectorAll("[data-ask]")) {
    button.addEventListener("click", () => ask(button.dataset.ask, button));
  }
  document.body.append(host);
})();
