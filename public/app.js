const SERIES = { shout: "Shout", whisper: "Whisper", "normal speech": "Normal speech (control)" };
const COLOR = { shout: "var(--shout)", whisper: "var(--whisper)", "normal speech": "var(--normal)" };
const $ = (id) => document.getElementById(id);
const el = (tag, props = {}, ...children) => {
  const node = Object.assign(document.createElement(tag), props);
  node.append(...children);
  return node;
};
const svg = (tag, attrs, text) => {
  const node = document.createElementNS("http://www.w3.org/2000/svg", tag);
  for (const [key, value] of Object.entries(attrs)) node.setAttribute(key, value);
  if (text !== undefined) node.textContent = text;
  return node;
};
const nice = (name) => name.split("_")[0].replace(/^./, (c) => c.toUpperCase());

let data;
const playing = new Set();
const SAYS = {
  ready: ["calm", "सुनाओ।", "“Let me hear you.”"],
  shoutKept: ["pleased", "वाह!", "“Bravo! That is a real shout.”"],
  shoutLost: ["cross", "ज़ोर कहाँ गया?", "“Where did the force go?”"],
  whisperKept: ["pleased", "वाह!", "“Lovely. Soft, like a secret.”"],
  whisperLost: ["cross", "अरे! आवाज़ खुल गई।", "“Arre! That is no whisper. That is your everyday voice.”"],
  pause: ["calm", "…", "A breath."],
};

function say(key) {
  const [mood, hindi, english] = SAYS[key];
  const guru = document.querySelector(".guru");
  if (guru.dataset.said === key) return;
  Object.assign(guru.dataset, { said: key, mood });
  $("guru-hi").textContent = hindi;
  $("guru-en").textContent = english;
}

function player(clip) {
  const audio = new Audio(clip.src || `data/${clip.file}`);
  audio.preload = "metadata";
  playing.add(audio);
  // A lapse before the breaking point did not end the style, so it is drawn as a dip, not a failure.
  const held = clip.lasted_words >= clip.words;
  const broke = held ? clip.timeline.length : Math.round((clip.lasted_words / clip.words) * clip.timeline.length);
  const cells = clip.timeline.map((kept, i) => el("i", { className: kept === null ? "pause" : kept ? "on" : i < broke ? "dip" : "" }));
  const strip = el("div", { className: "strip" }, ...cells);
  strip.setAttribute("aria-hidden", "true");
  const button = el("button", { type: "button", textContent: "Play" });
  const state = el("span", { className: "state", textContent: "Full bead = in style. Half = brief dip or breath. Empty = lost it." });
  const verdict = held ? `held for all ${clip.words} words` : `broke around word ${clip.lasted_words} of ${clip.words}`;
  const stamp = el("em", { className: "stamp", lang: "hi", textContent: held ? "शाबाश" : "फिर से", title: held ? "Well done" : "Again" });

  button.onclick = () => {
    if (!audio.paused) return audio.pause();
    playing.forEach((other) => other !== audio && other.pause());
    audio.play().catch(() => (state.textContent = "This clip could not be played."));
  };
  strip.onclick = (event) => {
    const box = strip.getBoundingClientRect();
    if (audio.duration) audio.currentTime = ((event.clientX - box.left) / box.width) * audio.duration;
  };
  audio.onplay = () => (button.textContent = "Pause");
  audio.onpause = () => (button.textContent = "Play");
  audio.ontimeupdate = () => {
    const index = Math.min(cells.length - 1, Math.floor(audio.currentTime / 0.6));
    cells.forEach((cell, i) => cell.classList.toggle("now", i === index));
    const kept = clip.timeline[index];
    const dip = kept === false && index < broke;
    state.textContent = kept === null || dip ? "…" : kept ? `In a ${clip.style}` : `Not a ${clip.style} right now`;
    // Ustaad does not scold a brief dip: he keeps his last verdict.
    if (!audio.paused && !dip) say(kept === null ? "pause" : clip.style + (kept ? "Kept" : "Lost"));
  };

  const title = el("h3", {}, el("b", {}, el("b", { className: "dot" }), `Asked to ${clip.style}`), el("span", {}, stamp, verdict));
  const box = el("div", { className: "player" }, title, strip, el("div", { className: "row" }, button, state));
  box.style.setProperty("--c", COLOR[clip.style]);
  return box;
}

function showClips() {
  playing.forEach((audio) => audio.pause());
  playing.clear();
  say("ready");
  const chosen = data.clips.filter(
    (c) => c.passage === $("passage").value && c.voice === $("voice").value && c.take === Number($("take").value)
  );
  chosen.sort((a) => (a.style === "shout" ? -1 : 1));
  $("players").replaceChildren(...chosen.map(player));
  $("text").textContent = data.passages[$("passage").value];
}

function drawChart() {
  const W = 800, H = 300, left = 40, right = 12, top = 10, bottom = 34;
  const names = Object.keys(SERIES).filter((name) => data.curves[name]);
  const parts = data.curves[names[0]].length;
  const x = (i) => left + (i / (parts - 1)) * (W - left - right);
  const y = (v) => top + (1 - v) * (H - top - bottom);
  const chart = svg("svg", { viewBox: `0 0 ${W} ${H}`, role: "img", "aria-label": "Line chart of share of speech in style across the passage. The table below has the same numbers." });
  for (const v of [0, 0.25, 0.5, 0.75, 1]) {
    chart.append(svg("line", { x1: left, x2: W - right, y1: y(v), y2: y(v), stroke: "var(--line)" }));
    chart.append(svg("text", { x: left - 6, y: y(v) + 4, "text-anchor": "end" }, `${v * 100}%`));
  }
  chart.append(svg("text", { x: left, y: H - 8 }, "Start of passage"));
  chart.append(svg("text", { x: W - right, y: H - 8, "text-anchor": "end" }, "End (55 to 62 words)"));
  for (const name of names) {
    const points = data.curves[name].map((v, i) => `${x(i)},${y(v)}`).join(" ");
    chart.append(svg("polyline", { points, fill: "none", stroke: COLOR[name], "stroke-width": 2, "stroke-dasharray": name === "normal speech" ? "5 5" : "none" }));
    data.curves[name].forEach((v, i) => chart.append(svg("circle", { cx: x(i), cy: y(v), r: 4, fill: COLOR[name], stroke: "var(--surface)", "stroke-width": 2 })));
  }
  const cursor = svg("line", { y1: top, y2: H - bottom, stroke: "var(--muted)", visibility: "hidden" });
  chart.append(cursor);
  const tip = $("tip");
  chart.onpointermove = (event) => {
    const box = chart.getBoundingClientRect();
    const at = ((event.clientX - box.left) / box.width) * W;
    const i = Math.max(0, Math.min(parts - 1, Math.round(((at - left) / (W - left - right)) * (parts - 1))));
    cursor.setAttribute("x1", x(i));
    cursor.setAttribute("x2", x(i));
    cursor.setAttribute("visibility", "visible");
    tip.replaceChildren(...names.map((n) => el("div", { textContent: `${SERIES[n]}: ${Math.round(data.curves[n][i] * 100)}%` })));
    tip.hidden = false;
    tip.style.left = `${Math.min((x(i) / W) * box.width + 8, box.width - tip.offsetWidth)}px`;
  };
  chart.onpointerleave = () => {
    tip.hidden = true;
    cursor.setAttribute("visibility", "hidden");
  };
  $("chart").append(chart);

  document.querySelector(".legend").replaceChildren(
    ...names.map((n) => {
      const item = el("li", {}, el("b", { className: "dot" }), SERIES[n]);
      item.style.setProperty("--c", COLOR[n]);
      return item;
    })
  );
  const head = el("tr", {}, el("th", { textContent: "Part of passage" }), ...names.map((n) => el("th", { textContent: SERIES[n] })));
  const rows = [...Array(parts).keys()].map((i) =>
    el("tr", {}, el("td", { textContent: `${i + 1} of ${parts}` }), ...names.map((n) => el("td", { textContent: `${Math.round(data.curves[n][i] * 100)}%` })))
  );
  $("table").replaceChildren(el("table", {}, head, ...rows));
}

function normalPlayer(src) {
  const audio = el("audio", { controls: true, src });
  playing.add(audio);
  return el("div", { className: "player" }, el("h3", { textContent: "The same line in a normal voice" }), audio);
}

async function post(path, body) {
  const response = await fetch(path, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
  const reply = await response.json().catch(() => ({}));
  if (!response.ok) {
    const detail = Array.isArray(reply.detail) ? reply.detail[0].msg.replace("Value error, ", "") : reply.detail;
    throw new Error(detail || "Something went wrong. Please try again.");
  }
  return reply;
}

function heardNote({ words_heard: allHeard, heard, style }) {
  if (allHeard === null) return "Saaras could not check the words this time.";
  if (allHeard) return "Saaras heard every word.";
  const care = style === "whisper" ? " It can mishear a whisper, so this is not counted against the voice." : "";
  return el("span", {}, "Saaras heard something different: ", el("span", { lang: "hi", textContent: `“${heard}”` }), care);
}

function setUpTry() {
  const line = $("line");
  line.value = data.passages.secret;
  const count = () => ($("count").textContent = `${line.value.trim().split(/\s+/).filter(Boolean).length} words`);
  line.oninput = count;
  count();
  const run = async (message, work) => {
    const buttons = $("try").querySelectorAll("button");
    buttons.forEach((button) => (button.disabled = true));
    $("try-status").textContent = message;
    try {
      $("try-status").textContent = await work();
    } catch (error) {
      $("try-status").textContent = error.message;
    } finally {
      buttons.forEach((button) => (button.disabled = false));
    }
  };
  $("write").onclick = () =>
    run("Sarvam 105B is writing a line…", async () => {
      line.value = (await post("api/line", { style: $("style").value })).text;
      count();
      return "Here is a new line. Change it if you like, then press Test it.";
    });
  $("try").onsubmit = (event) => {
    event.preventDefault();
    $("try-result").replaceChildren();
    run("Ustaad is listening… this can take up to half a minute.", async () => {
      const body = await post("api/live", { text: line.value, style: $("style").value });
      const styled = player({ ...body, src: `data:audio/wav;base64,${body.styled}` });
      $("try-result").replaceChildren(styled, el("p", {}, heardNote(body)), normalPlayer(`data:audio/wav;base64,${body.plain}`));
      return "Done. Press Play.";
    });
  };
}

async function start() {
  try {
    const response = await fetch("data/endurance.json");
    if (!response.ok) throw new Error(response.status);
    data = await response.json();
  } catch {
    $("players").textContent = "The recordings could not be loaded. Please refresh the page.";
    return;
  }
  const options = (id, values, label) => {
    $(id).replaceChildren(...values.map((value) => el("option", { value, textContent: label(value) })));
    $(id).onchange = showClips;
  };
  const unique = (key) => [...new Set(data.clips.map((c) => c[key]))];
  options("passage", unique("passage").sort((a) => (a === "secret" ? -1 : 1)), nice);
  options("voice", unique("voice").sort((a) => (a.startsWith("roopa") ? -1 : 1)), nice);
  options("take", unique("take"), (t) => `Take ${t}`);
  showClips();
  drawChart();
  setUpTry();
}

start();
