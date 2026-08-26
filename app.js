const palette = [
  "#5b8ff9", "#61d9a3", "#f6bd55", "#e86e8c",
  "#9270ca", "#6dc8ec", "#ff8f5b", "#78c46b",
  "#d66ad2", "#4dd0c8", "#d9a441", "#748ffc",
  "#ef767a", "#73a580", "#a78bfa", "#e09f7d",
];

const state = {
  payload: null,
  screenPoints: null,
  loading: true,
};

const social = {
  bootstrap: null,
  posts: [],
  paused: false,
  generating: false,
  timer: null,
  runId: 0,
  replyTo: null,
  pendingUserPost: null,
  groupTurns: new Map(),
  switchAfter: new Map(),
  pausedByView: false,
  visibilityTimer: null,
  resumeAfterVisibility: false,
};

const slider = document.getElementById("cluster-slider");
const clusterValue = document.getElementById("cluster-value");
const applyButton = document.getElementById("apply-button");
const canvas = document.getElementById("persona-canvas");
const canvasWrap = document.getElementById("canvas-wrap");
const loadingLayer = document.getElementById("loading-layer");
const loadingMessage = document.getElementById("loading-message");
const progressFill = document.getElementById("progress-fill");
const statusPill = document.getElementById("status-pill");
const statusLabel = document.getElementById("status-label");
const speakerList = document.getElementById("speaker-list");
const selectedPerson = document.getElementById("selected-person");
const trendList = document.getElementById("trend-list");
const trendSource = document.getElementById("trend-source");
const groupLiveList = document.getElementById("group-live-list");
const feedStream = document.getElementById("feed-stream");
const feedEmpty = document.getElementById("feed-empty");
const pauseFeedButton = document.getElementById("pause-feed");
const modelChip = document.getElementById("model-chip");
const composer = document.getElementById("composer");
const composerText = document.getElementById("composer-text");
const composerTopic = document.getElementById("composer-topic");
const composerOpinion = document.getElementById("composer-opinion");
const composerCount = document.getElementById("composer-count");
const replyContext = document.getElementById("reply-context");

slider.addEventListener("input", () => {
  clusterValue.textContent = slider.value;
  applyButton.disabled = state.loading || Number(slider.value) === state.payload?.k;
});

applyButton.addEventListener("click", () => loadMap(Number(slider.value)));

document.querySelectorAll(".view-tab").forEach((button) => {
  button.addEventListener("click", async () => {
    document.querySelectorAll(".view-tab").forEach((item) => item.classList.remove("active"));
    document.querySelectorAll(".app-view").forEach((view) => view.classList.add("hidden"));
    button.classList.add("active");
    document.getElementById(button.dataset.view).classList.remove("hidden");
    if (button.dataset.view === "map-view") {
      if (!social.paused) {
        social.pausedByView = true;
        setFeedPaused(true, true);
      }
      if (!state.payload) await loadMap(Number(slider.value));
      window.setTimeout(resizeAndDraw, 40);
    } else if (social.pausedByView) {
      social.pausedByView = false;
      setFeedPaused(false);
    }
  });
});

function formatNumber(value) {
  return new Intl.NumberFormat("de-DE").format(value);
}

function randomItem(items) {
  return items[Math.floor(Math.random() * items.length)];
}

function clamp(value, min, max) {
  return Math.max(min, Math.min(max, value));
}

function setLoading(active, message = "") {
  state.loading = active;
  loadingLayer.classList.toggle("hidden", !active);
  applyButton.disabled = active || Number(slider.value) === state.payload?.k;
  if (message) loadingMessage.textContent = message;
}

function setStatus(label, error = false) {
  statusLabel.textContent = label;
  statusPill.classList.toggle("error", error);
}

async function pollStatus() {
  try {
    const response = await fetch("/api/status", { cache: "no-store" });
    const status = await response.json();
    if (status.error) {
      setStatus("Fehler", true);
      setLoading(true, status.error);
      feedEmpty.querySelector("p").textContent = status.error;
      return;
    }
    setStatus(status.ready ? "Bereit" : "Population wird vorbereitet");
    loadingMessage.textContent = status.message;
    feedEmpty.querySelector("p").textContent = status.message;
    progressFill.style.width = `${Math.round(status.progress * 100)}%`;
    if (status.ready && !social.bootstrap) {
      setLoading(false);
      await loadSocial(status.default_k || 4);
      return;
    }
    if (!status.ready) window.setTimeout(pollStatus, 1200);
  } catch (error) {
    setStatus("Verbindung wird aufgebaut");
    loadingMessage.textContent = "Lokaler Server startet";
    feedEmpty.querySelector("p").textContent = "Der lokale Server startet.";
    window.setTimeout(pollStatus, 1200);
  }
}

async function loadMap(k) {
  setLoading(true, `${k} Gruppen werden für 50.000 Personen berechnet`);
  setStatus("Cluster werden berechnet");
  progressFill.style.width = "82%";
  try {
    const response = await fetch(`/api/map?k=${k}`, { cache: "no-store" });
    const payload = await response.json();
    if (!response.ok) throw new Error(payload.error || payload.message || "Unbekannter Fehler");
    state.payload = payload;
    slider.value = String(payload.k);
    clusterValue.textContent = String(payload.k);
    document.getElementById("people-value").textContent = formatNumber(payload.people);
    document.getElementById("features-value").textContent = formatNumber(payload.feature_count);
    document.getElementById("score-value").textContent = payload.score.toFixed(3);
    renderSpeakers(payload);
    renderSourceWarning(payload);
    resizeAndDraw();
    progressFill.style.width = "100%";
    setStatus("Bereit");
    setLoading(false);
    await loadSocial(payload.k);
  } catch (error) {
    setStatus("Fehler", true);
    setLoading(true, error.message);
    feedEmpty.querySelector("p").textContent = error.message;
  }
}

function renderSpeakers(payload) {
  speakerList.replaceChildren();
  payload.speakers.forEach((speaker) => {
    const card = document.createElement("article");
    card.className = "speaker-card";
    card.style.setProperty("--cluster-color", palette[speaker.cluster % palette.length]);

    const title = document.createElement("div");
    title.className = "speaker-title";
    const titleName = document.createElement("strong");
    titleName.textContent = `Gruppe ${speaker.cluster + 1}`;
    const titleSize = document.createElement("span");
    titleSize.textContent = `${formatNumber(payload.sizes[speaker.cluster])} Personen`;
    title.append(titleName, titleSize);

    const person = document.createElement("p");
    person.className = "speaker-person";
    const personName = document.createElement("b");
    personName.textContent = `Sprecher · Person ${formatNumber(speaker.sample_index)}`;
    const meta = document.createElement("span");
    meta.className = "speaker-meta";
    meta.textContent = `${speaker.source} · ${formatNumber(speaker.known_attributes)} bekannte Merkmale`;
    person.append(personName, meta);

    const profile = document.createElement("ul");
    profile.className = "profile-list";
    speaker.profile.slice(0, 4).forEach((item) => {
      const row = document.createElement("li");
      const label = document.createElement("span");
      const value = document.createElement("span");
      label.textContent = item.label;
      value.textContent = item.value;
      row.append(label, value);
      profile.append(row);
    });
    card.append(title, person);
    if (profile.childElementCount) {
      card.append(profile);
    } else {
      const note = document.createElement("p");
      note.className = "profile-empty";
      note.textContent = "Keine belastbaren Gruppenmerkmale für diese Karte.";
      card.append(note);
    }
    card.addEventListener("click", () => selectPerson(speaker.sample_index));
    speakerList.append(card);
  });
}

function renderSourceWarning(payload) {
  const dominant = Object.values(payload.source_dominance).filter((item) => item.share >= 0.9);
  document.getElementById("source-warning").textContent = dominant.length
    ? `${dominant.length} Gruppe(n) sind zu ≥90 % von einer Datenquelle geprägt`
    : "Keine Gruppe wird zu ≥90 % von einer einzigen Datenquelle dominiert";
}

function resizeAndDraw() {
  if (!state.payload || document.getElementById("map-view").classList.contains("hidden")) return;
  const rect = canvasWrap.getBoundingClientRect();
  const dpr = Math.min(window.devicePixelRatio || 1, 1.25);
  canvas.width = Math.max(1, Math.floor(rect.width * dpr));
  canvas.height = Math.max(1, Math.floor(rect.height * dpr));
  canvas.style.width = `${rect.width}px`;
  canvas.style.height = `${rect.height}px`;
  drawMap(dpr);
}

function drawMap(dpr) {
  const ctx = canvas.getContext("2d");
  const width = canvas.width / dpr;
  const height = canvas.height / dpr;
  ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
  ctx.clearRect(0, 0, width, height);

  const points = state.payload.points;
  let minX = Infinity, maxX = -Infinity, minY = Infinity, maxY = -Infinity;
  for (const [x, y] of points) {
    if (x < minX) minX = x;
    if (x > maxX) maxX = x;
    if (y < minY) minY = y;
    if (y > maxY) maxY = y;
  }
  const padding = 26;
  const scaleX = (width - padding * 2) / Math.max(0.001, maxX - minX);
  const scaleY = (height - padding * 2) / Math.max(0.001, maxY - minY);
  const screenPoints = new Float32Array(points.length * 2);

  ctx.globalAlpha = 0.52;
  for (let cluster = 0; cluster < state.payload.k; cluster += 1) {
    ctx.fillStyle = palette[cluster % palette.length];
    ctx.beginPath();
    for (let index = 0; index < points.length; index += 1) {
      const [x, y, label] = points[index];
      const sx = padding + (x - minX) * scaleX;
      const sy = height - padding - (y - minY) * scaleY;
      screenPoints[index * 2] = sx;
      screenPoints[index * 2 + 1] = sy;
      if (label !== cluster) continue;
      ctx.moveTo(sx + 1.25, sy);
      ctx.arc(sx, sy, 1.25, 0, Math.PI * 2);
    }
    ctx.fill();
  }
  ctx.globalAlpha = 1;
  state.screenPoints = screenPoints;

  for (const speaker of state.payload.speakers) {
    const index = speaker.sample_index;
    drawStar(
      ctx,
      screenPoints[index * 2],
      screenPoints[index * 2 + 1],
      8,
      palette[speaker.cluster % palette.length],
    );
  }
}

function drawStar(ctx, x, y, radius, color) {
  ctx.save();
  ctx.translate(x, y);
  ctx.beginPath();
  for (let i = 0; i < 10; i += 1) {
    const angle = -Math.PI / 2 + (i * Math.PI) / 5;
    const length = i % 2 === 0 ? radius : radius * 0.42;
    const px = Math.cos(angle) * length;
    const py = Math.sin(angle) * length;
    if (i === 0) ctx.moveTo(px, py); else ctx.lineTo(px, py);
  }
  ctx.closePath();
  ctx.fillStyle = color;
  ctx.strokeStyle = "rgba(0,0,0,.78)";
  ctx.lineWidth = 1.5;
  ctx.fill();
  ctx.stroke();
  ctx.restore();
}

function selectPerson(index) {
  if (!state.payload || !state.screenPoints) return;
  const point = state.payload.points[index];
  const speaker = state.payload.speakers.find((item) => item.sample_index === index);
  selectedPerson.textContent = `Person ${formatNumber(index)} · Gruppe ${point[2] + 1}${speaker ? " · Sprecher" : ""}`;
}

canvas.addEventListener("click", (event) => {
  if (!state.screenPoints) return;
  const rect = canvas.getBoundingClientRect();
  const mouseX = event.clientX - rect.left;
  const mouseY = event.clientY - rect.top;
  let nearest = -1;
  let nearestDistance = 11 * 11;
  for (let index = 0; index < state.payload.points.length; index += 1) {
    const dx = state.screenPoints[index * 2] - mouseX;
    const dy = state.screenPoints[index * 2 + 1] - mouseY;
    const distance = dx * dx + dy * dy;
    if (distance < nearestDistance) {
      nearest = index;
      nearestDistance = distance;
    }
  }
  if (nearest >= 0) selectPerson(nearest);
});

/* Ephemeral social simulation */
async function loadSocial(k) {
  const runId = social.runId + 1;
  social.runId = runId;
  window.clearTimeout(social.timer);
  social.posts = [];
  social.bootstrap = null;
  social.replyTo = null;
  social.pendingUserPost = null;
  social.groupTurns.clear();
  social.switchAfter.clear();
  feedStream.replaceChildren(feedEmpty);
  feedEmpty.classList.remove("hidden");
  feedEmpty.querySelector("b").textContent = "Die Gruppen finden ihre Themen.";
  feedEmpty.querySelector("p").textContent = "Aktuelle Trends und aktive Personas werden zugeteilt.";
  try {
    const response = await fetch(`/api/social/bootstrap?k=${k}`, { cache: "no-store" });
    const payload = await response.json();
    if (!response.ok) throw new Error(payload.error || "Feed konnte nicht gestartet werden");
    if (social.runId !== runId) return;
    social.bootstrap = payload;
    payload.groups.forEach((group) => {
      social.groupTurns.set(group.cluster, 0);
      social.switchAfter.set(group.cluster, 3 + Math.floor(Math.random() * 4));
    });
    renderTopics();
    renderLiveGroups();
    populateComposerTopics();
    updateModelStatus();
    scheduleNextPost(1500);
  } catch (error) {
    feedEmpty.querySelector("b").textContent = "Feed noch nicht bereit";
    feedEmpty.querySelector("p").textContent = error.message;
  }
}

function topicForGroup(group) {
  return social.bootstrap.topics[group.topic_index];
}

function actorsForGroup(cluster) {
  return social.bootstrap.actors.filter((actor) => actor.cluster === cluster);
}

function groupMeanOpinion(cluster) {
  const actors = actorsForGroup(cluster);
  return actors.reduce((sum, actor) => sum + actor.opinion, 0) / Math.max(1, actors.length);
}

function opinionLabel(value) {
  if (value > 0.35) return "eher dafür";
  if (value < -0.35) return "eher dagegen";
  return "abwägend";
}

function renderTopics() {
  trendList.replaceChildren();
  trendSource.textContent = social.bootstrap.topics_live ? "Google Trends · live" : "Simulationsthemen";
  trendSource.classList.toggle("live", social.bootstrap.topics_live);
  social.bootstrap.topics.forEach((topic, index) => {
    const button = document.createElement("button");
    button.type = "button";
    button.className = "trend-item";
    button.dataset.topicId = topic.id;
    const rank = document.createElement("span");
    rank.className = "trend-rank";
    rank.textContent = String(index + 1).padStart(2, "0");
    const copy = document.createElement("span");
    copy.className = "trend-copy";
    const title = document.createElement("span");
    title.className = "trend-title";
    title.textContent = topic.title;
    const meta = document.createElement("span");
    meta.className = "trend-meta";
    meta.textContent = topic.traffic || "aktuell";
    const dots = document.createElement("span");
    dots.className = "trend-groups";
    social.bootstrap.groups
      .filter((group) => group.topic_index === index)
      .forEach((group) => {
        const dot = document.createElement("span");
        dot.className = "trend-group-dot";
        dot.title = `Gruppe ${group.cluster + 1}`;
        dot.style.setProperty("--cluster-color", palette[group.cluster % palette.length]);
        dots.append(dot);
      });
    copy.append(title, meta, dots);
    button.append(rank, copy);
    button.addEventListener("click", () => {
      composerTopic.value = topic.id;
      composerText.focus();
      document.querySelectorAll(".trend-item").forEach((item) => item.classList.remove("active"));
      button.classList.add("active");
    });
    trendList.append(button);
  });
}

function renderLiveGroups() {
  groupLiveList.replaceChildren();
  if (!social.bootstrap) return;
  social.bootstrap.groups.forEach((group) => {
    const color = palette[group.cluster % palette.length];
    const mean = groupMeanOpinion(group.cluster);
    const card = document.createElement("article");
    card.className = "live-group";
    card.style.setProperty("--cluster-color", color);
    const head = document.createElement("div");
    head.className = "live-group-head";
    const name = document.createElement("strong");
    name.textContent = `Gruppe ${group.cluster + 1}`;
    const size = document.createElement("span");
    size.textContent = `${formatNumber(group.size)} Personen`;
    head.append(name, size);
    const topic = document.createElement("p");
    topic.className = "live-topic";
    topic.textContent = topicForGroup(group).title;
    const opinion = document.createElement("div");
    opinion.className = "opinion-row";
    opinion.title = "Durchschnitt der veränderlichen Meinungswerte der fünf aktiven Personen";
    const opinionTitle = document.createElement("span");
    opinionTitle.textContent = "Meinung";
    const track = document.createElement("span");
    track.className = "opinion-track";
    const dot = document.createElement("span");
    dot.className = "opinion-dot";
    dot.style.setProperty("--opinion", `${clamp((mean + 1) * 50, 0, 100)}%`);
    track.append(dot);
    const value = document.createElement("span");
    value.textContent = opinionLabel(mean);
    opinion.append(opinionTitle, track, value);
    const stack = document.createElement("div");
    stack.className = "actor-stack";
    actorsForGroup(group.cluster).forEach((actor) => {
      const avatar = document.createElement("span");
      avatar.className = `mini-avatar${actor.speaker ? " speaker" : ""}`;
      avatar.textContent = actor.display_name.slice(0, 2).toUpperCase();
      avatar.title = `${actor.display_name}${actor.speaker ? " · Sprecher" : ""}`;
      stack.append(avatar);
    });
    card.append(head, topic, opinion, stack);
    groupLiveList.append(card);
  });
}

function populateComposerTopics() {
  document.getElementById("active-account-count").textContent =
    `${formatNumber(social.bootstrap.actors.length)} aktive Accounts`;
  composerTopic.replaceChildren();
  social.bootstrap.topics.forEach((topic) => {
    const option = document.createElement("option");
    option.value = topic.id;
    option.textContent = topic.title;
    composerTopic.append(option);
  });
}

async function updateModelStatus() {
  try {
    const response = await fetch("/api/social/model", { cache: "no-store" });
    const status = await response.json();
    modelChip.className = "model-chip";
    modelChip.title = `${status.message}\nCache: ${status.cache}`;
    if (status.state === "ready") {
      modelChip.classList.add("ready");
      modelChip.textContent = "Qwen lokal · bereit";
    } else if (status.state === "loading") {
      modelChip.classList.add("loading");
      modelChip.textContent = "Qwen wird lokal geladen";
    } else if (status.state === "fallback") {
      modelChip.textContent = "Textvorlagen aktiv";
    } else {
      modelChip.textContent = "Qwen lokal · Start beim ersten Post";
    }
  } catch (error) {
    modelChip.textContent = "Modellstatus offen";
  }
}

function maybeMoveGroup(group) {
  const turns = (social.groupTurns.get(group.cluster) || 0) + 1;
  social.groupTurns.set(group.cluster, turns);
  if (turns < social.switchAfter.get(group.cluster)) return;
  const choices = social.bootstrap.topics
    .map((_, index) => index)
    .filter((index) => index !== group.topic_index);
  group.topic_index = randomItem(choices);
  social.groupTurns.set(group.cluster, 0);
  social.switchAfter.set(group.cluster, 3 + Math.floor(Math.random() * 5));
  renderTopics();
  renderLiveGroups();
}

function chooseInteraction() {
  if (social.pendingUserPost) {
    const target = social.pendingUserPost;
    social.pendingUserPost = null;
    const differentGroups = social.bootstrap.groups.filter(
      (group) => group.cluster !== target.actor?.cluster,
    );
    const group = randomItem(differentGroups.length ? differentGroups : social.bootstrap.groups);
    const groupActors = actorsForGroup(group.cluster);
    const speaker = groupActors.find((item) => item.speaker);
    const actor = speaker && Math.random() < 0.7 ? speaker : randomItem(groupActors);
    group.topic_index = social.bootstrap.topics.findIndex((topic) => topic.id === target.topic.id);
    renderTopics();
    renderLiveGroups();
    return { actor, topic: target.topic, target };
  }

  const recentTargets = social.posts.slice(-18);
  if (recentTargets.length && Math.random() < 0.82) {
    const targetPool = recentTargets.slice(-6);
    const target = randomItem(targetPool);
    const differentGroups = social.bootstrap.groups.filter(
      (group) => group.cluster !== target.actor?.cluster,
    );
    const group = randomItem(differentGroups.length ? differentGroups : social.bootstrap.groups);
    group.topic_index = social.bootstrap.topics.findIndex((topic) => topic.id === target.topic.id);
    const groupActors = actorsForGroup(group.cluster).filter(
      (actor) => actor.id !== target.actor?.id,
    );
    const speaker = groupActors.find((actor) => actor.speaker);
    const actor = speaker && Math.random() < 0.55 ? speaker : randomItem(groupActors);
    renderTopics();
    renderLiveGroups();
    return { actor, topic: target.topic, target };
  }

  const group = randomItem(social.bootstrap.groups);
  maybeMoveGroup(group);
  const groupActors = actorsForGroup(group.cluster);
  const speaker = groupActors.find((actor) => actor.speaker);
  const actor = Math.random() < 0.42 && speaker ? speaker : randomItem(groupActors);
  const topic = topicForGroup(group);
  return { actor, topic, target: null };
}

function recentContext(topic, target) {
  if (!target) return [];
  const chain = [];
  let cursor = target;
  while (cursor && chain.length < 3) {
    chain.unshift(cursor);
    cursor = cursor.replyTo
      ? social.posts.find((post) => post.id === cursor.replyTo)
      : null;
  }
  return chain.map((post) => ({
    author: post.actor?.handle || "@du",
    text: post.text,
    opinion: post.opinion,
  }));
}

async function generateNextPost() {
  if (!social.bootstrap || social.paused || social.generating) return;
  const runId = social.runId;
  social.generating = true;
  modelChip.classList.add("loading");
  const interaction = chooseInteraction();
  const statusTimer = window.setInterval(updateModelStatus, 900);
  try {
    const response = await fetch("/api/social/generate", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        actor: interaction.actor,
        topic: interaction.topic,
        context: recentContext(interaction.topic, interaction.target),
      }),
    });
    const result = await response.json();
    if (!response.ok) throw new Error(result.error || "Post konnte nicht erzeugt werden");
    if (social.runId !== runId) return;
    interaction.actor.opinion = result.opinion_after;
    addPost({
      actor: interaction.actor,
      topic: interaction.topic,
      text: result.text,
      opinion: result.opinion_after,
      replyTo: interaction.target?.id || null,
      model: result.model,
      createdAt: new Date(),
    });
    renderLiveGroups();
  } catch (error) {
    modelChip.textContent = "Nächster Versuch folgt";
    modelChip.title = error.message;
  } finally {
    window.clearInterval(statusTimer);
    social.generating = false;
    updateModelStatus();
    if (social.paused) requestModelUnload();
    else scheduleNextPost();
  }
}

function scheduleNextPost(delay = null) {
  window.clearTimeout(social.timer);
  if (social.paused || !social.bootstrap) return;
  const wait = delay ?? 12000 + Math.floor(Math.random() * 10000);
  social.timer = window.setTimeout(generateNextPost, wait);
}

function addPost(post) {
  post.id = post.id || `post-${Date.now()}-${Math.random().toString(16).slice(2)}`;
  social.posts.push(post);
  if (social.posts.length > 60) social.posts.shift();
  feedEmpty.classList.add("hidden");
  feedStream.append(renderPost(post));
  updateReplyCounts();
  while (feedStream.querySelectorAll(".post").length > 60) {
    feedStream.querySelector(".post")?.remove();
  }
  feedStream.scrollTo({ top: feedStream.scrollHeight, behavior: "smooth" });
}

function renderPost(post) {
  const isUser = !post.actor;
  const cluster = post.actor?.cluster ?? 0;
  const color = isUser ? "#596273" : palette[cluster % palette.length];
  const article = document.createElement("article");
  article.className = `post${isUser ? " user-post" : ""}${post.replyTo ? " is-reply" : ""}`;
  article.dataset.postId = post.id;
  article.style.setProperty("--cluster-color", color);
  const avatar = document.createElement("div");
  avatar.className = "avatar";
  avatar.textContent = isUser ? "DU" : post.actor.display_name.slice(0, 2).toUpperCase();
  const main = document.createElement("div");
  main.className = "post-main";
  const head = document.createElement("div");
  head.className = "post-head";
  const name = document.createElement("span");
  name.className = "post-name";
  name.textContent = isUser ? "Du" : post.actor.display_name;
  const handle = document.createElement("span");
  handle.className = "post-handle";
  handle.textContent = isUser ? "@du" : post.actor.handle;
  const time = document.createElement("span");
  time.className = "post-time";
  time.textContent = "· gerade eben";
  head.append(name, handle, time);
  if (post.actor?.speaker) {
    const badge = document.createElement("span");
    badge.className = "speaker-badge";
    badge.textContent = "Sprecher";
    head.append(badge);
  }
  const parent = post.replyTo
    ? social.posts.find((candidate) => candidate.id === post.replyTo)
    : null;
  const replyPreview = document.createElement("div");
  if (parent) {
    replyPreview.className = "reply-preview";
    const parentAuthor = parent.actor?.handle || "@du";
    const excerpt = parent.text.length > 105 ? `${parent.text.slice(0, 102)}…` : parent.text;
    replyPreview.textContent = `Antwort auf ${parentAuthor}: ${excerpt}`;
  }
  const text = document.createElement("p");
  text.className = "post-text";
  text.textContent = post.text;
  const meta = document.createElement("div");
  meta.className = "post-meta";
  const topic = document.createElement("button");
  topic.type = "button";
  topic.className = "topic-pill";
  topic.textContent = `# ${post.topic.title}`;
  topic.addEventListener("click", () => {
    composerTopic.value = post.topic.id;
    composerText.focus();
  });
  meta.append(topic);
  if (!isUser) {
    const group = document.createElement("span");
    group.className = "group-tag";
    group.textContent = `Gruppe ${cluster + 1}`;
    const reply = document.createElement("button");
    reply.type = "button";
    reply.className = "reply-button";
    reply.dataset.replyCountFor = post.id;
    reply.textContent = "Antworten";
    reply.addEventListener("click", () => setReplyTarget(post));
    meta.append(group, reply);
  }
  const like = document.createElement("button");
  like.type = "button";
  like.className = "like-button";
  like.textContent = "♡";
  like.addEventListener("click", () => {
    const liked = like.classList.toggle("liked");
    like.textContent = liked ? "♥ 1" : "♡";
  });
  meta.append(like);
  if (post.model) {
    const model = document.createElement("span");
    model.className = "model-note";
    model.textContent = post.model;
    meta.append(model);
  }
  main.append(head);
  if (parent) main.append(replyPreview);
  main.append(text, meta);
  article.append(avatar, main);
  return article;
}

function updateReplyCounts() {
  document.querySelectorAll(".reply-button[data-reply-count-for]").forEach((button) => {
    const count = social.posts.filter((post) => post.replyTo === button.dataset.replyCountFor).length;
    button.textContent = count ? `Antworten · ${count}` : "Antworten";
  });
}

function setReplyTarget(post) {
  social.replyTo = post;
  composerTopic.value = post.topic.id;
  replyContext.classList.remove("hidden");
  replyContext.textContent = `Antwort an ${post.actor?.handle || "@du"} · klicken zum Abbrechen`;
  composerText.placeholder = `Antworte ${post.actor?.handle || "dem Beitrag"} …`;
  composerText.focus();
}

function clearReplyTarget() {
  social.replyTo = null;
  replyContext.classList.add("hidden");
  replyContext.textContent = "";
  composerText.placeholder = "Schreib etwas in die Simulation …";
}

replyContext.addEventListener("click", clearReplyTarget);
composerText.addEventListener("input", () => {
  composerCount.textContent = `${composerText.value.length} / 360`;
});

composer.addEventListener("submit", (event) => {
  event.preventDefault();
  if (!social.bootstrap) return;
  const text = composerText.value.trim();
  if (!text) return;
  const topic = social.bootstrap.topics.find((item) => item.id === composerTopic.value)
    || social.bootstrap.topics[0];
  const post = {
    actor: null,
    topic,
    text,
    opinion: Number(composerOpinion.value),
    replyTo: social.replyTo?.id || null,
    model: null,
    createdAt: new Date(),
  };
  addPost(post);
  social.pendingUserPost = post;
  composerText.value = "";
  composerCount.textContent = "0 / 360";
  clearReplyTarget();
  if (!social.paused && !social.generating) scheduleNextPost(350);
});

function requestModelUnload() {
  fetch("/api/social/unload", { method: "POST" })
    .then(() => updateModelStatus())
    .catch(() => {});
}

function setFeedPaused(paused, unloadModel = false) {
  social.paused = paused;
  pauseFeedButton.textContent = social.paused ? "Fortsetzen" : "Pausieren";
  if (social.paused) {
    window.clearTimeout(social.timer);
    modelChip.textContent = social.generating ? modelChip.textContent : "Feed pausiert";
    if (unloadModel && !social.generating) requestModelUnload();
  } else {
    updateModelStatus();
    scheduleNextPost(1200);
  }
}

pauseFeedButton.addEventListener("click", () => {
  social.pausedByView = false;
  setFeedPaused(!social.paused, !social.paused);
});

document.addEventListener("visibilitychange", () => {
  window.clearTimeout(social.visibilityTimer);
  if (document.hidden) {
    social.resumeAfterVisibility = !social.paused;
    social.visibilityTimer = window.setTimeout(() => {
      setFeedPaused(true, true);
    }, 20000);
  } else if (social.resumeAfterVisibility) {
    social.resumeAfterVisibility = false;
    setFeedPaused(false);
  }
});

new ResizeObserver(resizeAndDraw).observe(canvasWrap);
pollStatus();
