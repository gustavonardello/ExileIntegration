"use strict";
// Página local da Etapa 15. Fala com o núcleo só por window.pywebview.api (ver desktop/api.py).
// Todo texto vindo do log ou dos arquivos entra no DOM como texto, nunca como HTML.

const REFRESH_MS = 2000;
const ORIGINS = {
  observed: "Observado", configured: "Configurado", imported: "Importado",
  inferred: "Inferido", unverified: "Não verificado", unavailable: "Indisponível",
};
const UNAVAILABLE = {
  ascendancy: "ascendência", equipment: "equipamentos", inventory: "inventário", equipped_gems: "gemas equipadas",
  passive_tree: "árvore passiva", attributes: "atributos", resistances: "resistências", dps: "DPS",
  completed_quests: "missões concluídas", defeated_bosses: "chefes derrotados", collected_rewards: "recompensas obtidas",
};
const EVENT_NAMES = {
  area: "Área", level: "Nível", death: "Morte", login: "Login", game_opened: "Jogo aberto",
  game_closed: "Jogo fechado", session: "Sessão",
};
const BASE_STATES = { current: "Atual", outdated: "Desatualizada", unverified: "Não verificada" };
const CATALOG_STATES = {
  current: "conferido com o jogo instalado", outdated: "anterior ao jogo instalado",
  unverified: "compatibilidade com o jogo instalado não verificada",
};
const SESSION = { in_game: "No jogo", closed: "Jogo fechado", unknown: "Desconhecida" };

let current = "painel";
let eventType = "all";
let last = null;
let busy = false;

// ---------- utilidades de DOM ----------
function el(tag, attrs, ...children) {
  const node = document.createElement(tag);
  for (const [key, value] of Object.entries(attrs || {})) {
    if (value === null || value === undefined || value === false) continue;
    if (key === "class") node.className = value;
    else node.setAttribute(key, value);
  }
  for (const child of children.flat(Infinity)) {
    if (child === null || child === undefined || child === false) continue;
    node.append(child instanceof Node ? child : document.createTextNode(String(child)));
  }
  return node;
}
const $ = (id) => document.getElementById(id);
function fill(target, ...children) { target.replaceChildren(...children.flat(Infinity).filter((c) => c !== null && c !== undefined && c !== false)); }

function badge(origin) {
  if (!origin) return null;
  return el("span", { class: `badge o-${origin}`, title: ORIGINS[origin] || origin }, ORIGINS[origin] || origin);
}
function when(iso) {
  if (!iso) return "—";
  const d = new Date(iso);
  if (isNaN(d)) return iso;
  return d.toLocaleString("pt-BR", { day: "2-digit", month: "2-digit", hour: "2-digit", minute: "2-digit" });
}
function areaName(area) {
  if (!area) return null;
  const name = area.name || area.id;
  return area.level ? `${name} (nível ${area.level})` : name;
}
function note(text) { return text ? el("span", { class: "note" }, text) : null; }
// Campo no formato do núcleo: {value, origin, note}. show transforma o valor em texto.
function fv(fieldObj, show = (v) => v) {
  if (!fieldObj) return [el("span", { class: "empty" }, "—")];
  const v = fieldObj.value;
  const text = v === null || v === undefined ? el("span", { class: "empty" }, "Indisponível") : show(v);
  return [text, badge(fieldObj.origin), note(fieldObj.note)];
}
function kv(rows) {
  return el("div", { class: "kv" }, rows.filter(Boolean).map(([k, v]) => [el("div", { class: "k" }, k), el("div", { class: "v" }, v)]));
}
function card(title, ...body) { return el("div", { class: "card" }, title ? el("h2", {}, title) : null, ...body); }
function problem(part) {
  if (!part) return "sem resposta";
  if (part.status === "unavailable" || part.status === "error") return part.error || part.status;
  return null;
}
function tags(list, cls = "") { return (list || []).map((t) => el("span", { class: `tag ${cls}` }, t)); }

async function call(name, ...args) {
  try {
    return await window.pywebview.api[name](...args);
  } catch (err) {
    return { status: "error", error: String(err && err.message || err) };
  }
}
function result(target, res, okText) {
  const ok = res && res.status === "ok";
  target.className = "result " + (ok ? "ok" : "err");
  target.textContent = ok ? okText(res) : (res && res.error) || "Falhou.";
}
function confirmBox(text) {
  return new Promise((resolve) => {
    $("confirm-text").textContent = text;
    $("confirm").classList.remove("hidden");
    const done = (answer) => { $("confirm").classList.add("hidden"); $("confirm-yes").onclick = $("confirm-no").onclick = null; resolve(answer); };
    $("confirm-yes").onclick = () => done(true);
    $("confirm-no").onclick = () => done(false);
  });
}

// ---------- Painel ----------
function statusBar(o) {
  const log = o.log || {};
  const hist = o.history || {};
  const data = o.data || {};
  const chars = o.character || {};
  return el("div", { class: "status-bar" },
    el("div", { class: "status " + (log.found ? "good" : "bad"), title: log.path || "" },
      el("b", {}, "Client.txt: "), log.found ? "encontrado" : (log.error || "não encontrado")),
    el("div", { class: "status" }, el("b", {}, "Última linha do log: "), when(chars.log_window && chars.log_window.last_entry_at)),
    el("div", { class: "status " + (hist.enabled ? "good" : "warn") },
      el("b", {}, "Histórico: "), hist.enabled ? `ligado, ${hist.total ?? "?"} eventos` : "desligado"),
    el("div", { class: "status " + (data.state === "current" ? "good" : "warn"), title: "Detalhes em Configurações, Bases de dados." },
      el("b", {}, "Catálogo: "), data.revision ? `${data.revision} (patch ${data.declared_patch}), ${CATALOG_STATES[data.state] || CATALOG_STATES.unverified}` : "indisponível"),
  );
}

function characterCard(c) {
  const err = problem(c);
  if (err && !c.character) return card("Personagem", el("p", { class: "empty" }, err));
  const ch = c.character || {};
  const area = c.current_area && c.current_area.value ? ["Área atual", c.current_area] : ["Última área", c.last_area];
  return card("Personagem",
    el("div", { class: "hero" },
      el("span", { class: "name" }, (ch.name && ch.name.value) || "Personagem não identificado"), badge(ch.name && ch.name.origin),
      ch.level && ch.level.value ? el("span", { class: "level" }, `Nível ${ch.level.value}`) : null, badge(ch.level && ch.level.origin)),
    err ? el("div", { class: "alert" }, err) : null,
    kv([
      ["Classe", fv(ch.class_label)],
      [area[0], fv(area[1], areaName)],
      ["Sessão", fv(c.session, (v) => SESSION[v] || v)],
      ["Mortes na sessão", c.session && c.session.deaths ? fv(c.session.deaths) : "—"],
      ["Mortes no log lido", fv(c.deaths_in_window)],
    ]));
}

function objectiveList(objectives) {
  const list = (objectives && objectives.value) || [];
  if (!list.length) return el("p", { class: "empty" }, (objectives && objectives.note) || "Sem objetivos.");
  return el("ul", { class: "plain" }, list.map((o, i) => el("li", {},
    el("div", {}, i === 0 && o.reason === "route_position" ? el("b", {}, "Agora: ") : el("b", {}, "Depois: "), o.title),
    el("div", { class: "step-area" }, `Ato ${o.act}`, o.area ? ` · ${o.area.name || o.area.id}` : ""),
    (o.notes || []).map((n) => note(n)))));
}

function campaignCard(p) {
  const err = problem(p);
  if (err) return card("Campanha", el("p", { class: "empty" }, err));
  return card("Campanha",
    kv([
      ["Ato", fv(p.act)],
      ["Posição na rota", fv(p.route_position, (v) => v.title)],
    ]),
    el("h3", {}, "Objetivos ", badge(p.objectives && p.objectives.origin)),
    objectiveList(p.objectives),
    note(p.objectives && p.objectives.note));
}

function buildSummaryCard(b) {
  const err = problem(b);
  if (err) return card("Build", el("p", { class: "empty" }, err));
  const cur = b.current_stage, next = b.next_stage;
  return card("Build",
    kv([
      ["Build configurada", fv(b.build, (v) => v.name)],
      ["Plano", fv(b.plan, (v) => v.name)],
      ["Etapa atual", fv(cur, (v) => `${v.position}. ${v.title}`)],
      ["Próxima etapa", fv(next, (v) => `${v.position}. ${v.title}`)],
      ["Path of Building", fv(b.pob, (v) => v.name)],
    ]));
}

function renderPainel(o) {
  fill($("painel"),
    el("h1", {}, "Painel"),
    statusBar(o),
    el("div", { class: "grid" }, characterCard(o.character || {}), campaignCard(o.campaign || {})),
    buildSummaryCard(o.build || {}));
}

// ---------- Personagem ----------
function renderPersonagem(o) {
  const c = o.character || {};
  const err = problem(c);
  const ch = c.character || {};
  const history = (c.area_history && c.area_history.value) || [];
  const missing = (c.unavailable || []).map((k) => UNAVAILABLE[k] || k);
  fill($("personagem-body"),
    el("h1", {}, "Personagem"),
    err ? el("div", { class: "alert" }, err) : null,
    el("div", { class: "grid" },
      card("Identificação", kv([
        ["Nome", fv(ch.name)],
        ["Classe", fv(ch.class_label)],
        ["Nível", fv(ch.level)],
        ["Outros personagens no log", ch.other_characters_in_log ?? "—"],
        ["Build", fv(c.build, (v) => v.name)],
      ])),
      card("Sessão", kv([
        ["Situação", fv(c.session, (v) => SESSION[v] || v)],
        ["Início", c.session && c.session.started_at ? fv(c.session.started_at, when) : "—"],
        ["Fim", c.session && c.session.ended_at ? fv(c.session.ended_at, when) : "—"],
        ["Mortes na sessão", c.session && c.session.deaths ? fv(c.session.deaths) : "—"],
        ["Área atual", fv(c.current_area, areaName)],
        ["Última área", fv(c.last_area, areaName)],
      ]))),
    card("Áreas visitadas",
      history.length ? el("table", {}, el("tr", {}, el("th", {}, "Quando"), el("th", {}, "Área")),
        history.slice(0, 15).map((h) => el("tr", {}, el("td", { class: "when" }, when(h.entered_at)), el("td", {}, areaName(h.area)))))
        : el("p", { class: "empty" }, "Nenhuma área no log lido."),
      badge(c.area_history && c.area_history.origin), note(c.area_history && c.area_history.note)),
    missing.length ? card("O que o log do jogo não informa",
      el("p", { class: "muted" }, missing.join(", ") + ". Esses dados não são lidos do jogo e ficam fora do contexto.")) : null);
}

const SLOTS = {
  "Weapon 1": "Arma 1", "Weapon 2": "Arma 2", "Weapon 1 Swap": "Arma 1 (troca)", "Weapon 2 Swap": "Arma 2 (troca)",
  Helmet: "Elmo", "Body Armour": "Peitoral", Gloves: "Luvas", Boots: "Botas", Amulet: "Amuleto", Belt: "Cinto",
  "Ring 1": "Anel 1", "Ring 2": "Anel 2", "Ring 3": "Anel 3", "Charm 1": "Talismã 1", "Charm 2": "Talismã 2",
  "Charm 3": "Talismã 3", "Flask 1": "Frasco 1", "Flask 2": "Frasco 2", Jewel: "Joia",
};

async function loadItems() {
  const res = await call("items");
  const err = problem(res);
  if (err) { fill($("equip-list"), el("p", { class: "empty" }, err)); fill($("item-list")); return; }
  const eq = res.equipped || {}, pasted = res.pasted_items || {};
  const v = eq.value, who = (v && v.character) || {};
  fill($("equip-list"),
    v ? el("p", {}, `${who.class || "?"}, nível ${who.level || "?"}, importado em ${when(v.imported_at)} `, badge(eq.origin)) : null,
    note(eq.note),
    v ? el("div", {}, v.items.map((i) => el("div", { class: "skill" },
      el("span", { class: "skill-name" }, `${SLOTS[i.slot] || i.slot}: ${i.name || "?"}${i.base ? `, ${i.base}` : ""}`),
      tags([...(i.implicits || []), ...(i.modifiers || [])])))) : null);
  fill($("item-list"),
    (pasted.value || []).map((i) => {
      const button = el("button", {}, "Remover");
      button.addEventListener("click", async () => {
        const done = await call("remove_item", i.id);
        result($("item-result"), done, () => "Item removido.");
        loadItems();
      });
      return el("div", { class: "skill" }, el("div", { class: "card-head" },
        el("span", { class: "skill-name", title: i.text }, `${i.name}${i.base ? `, ${i.base}` : ""}`),
        el("span", { class: "muted" }, when(i.pasted_at)), button));
    }),
    pasted.value ? badge(pasted.origin) : null, note(pasted.note));
}

async function importEquipment() {
  const button = $("equip-import");
  button.disabled = true;
  const res = await call("import_equipment", $("equip-text").value);
  button.disabled = false;
  result($("equip-result"), res, (r) => `${r.count} itens importados: ${r.class || "?"}, nível ${r.level || "?"}.`
    + (r.imported_from_account ? "" : " Atenção: não parece um personagem importado da sua conta."));
  if (res.status === "ok") { $("equip-text").value = ""; loadItems(); }
}

async function addItem() {
  const res = await call("add_item", $("item-text").value);
  result($("item-result"), res, (r) => `${r.name} guardado.`);
  if (res.status === "ok") { $("item-text").value = ""; loadItems(); }
}

function eventText(e) {
  if (e.type === "area") return areaName(e.area);
  if (e.type === "level") return `${e.character} chegou ao nível ${e.level}` + (e.inferred_area ? ` · ${areaName(e.inferred_area)}` : "");
  if (e.type === "death") return `${e.character} morreu` + (e.inferred_area ? ` · ${areaName(e.inferred_area)}` : "");
  return "";
}

async function loadEvents() {
  const res = await call("events", eventType, 40);
  const err = problem(res);
  if (err) { fill($("events"), el("p", { class: "empty" }, err)); return; }
  const list = res.events || [];
  fill($("events"),
    list.length ? el("table", {}, el("tr", {}, el("th", {}, "Quando"), el("th", {}, "Evento"), el("th", {}, "Detalhe")),
      list.map((e) => el("tr", {}, el("td", { class: "when" }, when(e.observed_at)),
        el("td", { class: `ev-${e.type}` }, EVENT_NAMES[e.type] || e.type), el("td", {}, eventText(e)))))
      : el("p", { class: "empty" }, "Nenhum evento desse tipo no log lido."),
    el("p", { class: "muted" }, `${res.total_in_window ?? 0} eventos no log lido. `, badge(res.origin), note(res.note)));
}

// ---------- Build ----------
function skillList(skills) {
  if (!skills || !skills.length) return el("p", { class: "empty" }, "Nenhuma habilidade.");
  return el("div", {}, skills.map((s) => el("div", { class: "skill" }, el("span", { class: "skill-name" }, s.name), tags(s.supports))));
}

function changesView(ch) {
  if (!ch) return null;
  const parts = [];
  if (ch.add_skills && ch.add_skills.length) parts.push(el("h3", {}, "Habilidades novas"), skillList(ch.add_skills));
  if (ch.remove_skills && ch.remove_skills.length) parts.push(el("h3", {}, "Habilidades que saem"), el("div", {}, tags(ch.remove_skills, "remove")));
  if (ch.change_supports && ch.change_supports.length) {
    parts.push(el("h3", {}, "Troca de suportes"),
      el("div", {}, ch.change_supports.map((c) => el("div", { class: "skill" }, el("span", { class: "skill-name" }, c.skill), tags(c.add, "add"), tags(c.remove, "remove")))));
  }
  if (ch.add_notables && ch.add_notables.length) parts.push(el("h3", {}, "Passivas notáveis novas"), el("div", {}, tags(ch.add_notables, "add")));
  if (ch.remove_notables && ch.remove_notables.length) parts.push(el("h3", {}, "Passivas notáveis que saem"), el("div", {}, tags(ch.remove_notables, "remove")));
  if (ch.add_ascendancy && ch.add_ascendancy.length) parts.push(el("h3", {}, "Ascendência"), el("div", {}, tags(ch.add_ascendancy, "add")));
  return parts.length ? parts : el("p", { class: "empty" }, "Nada muda em relação à etapa atual.");
}

function recommendedView(r) {
  if (!r) return null;
  return [el("h3", {}, "Habilidades e suportes ", badge(r.origin)), skillList(r.skills),
    r.notables && r.notables.length ? [el("h3", {}, "Passivas notáveis"), el("div", {}, tags(r.notables))] : null,
    r.ascendancy && r.ascendancy.length ? [el("h3", {}, "Ascendência"), el("div", {}, tags(r.ascendancy))] : null];
}

function pobView(p) {
  if (!p || !p.value) return card("Path of Building", fv(p));
  const v = p.value;
  const set = v.skill_set, tree = v.tree;
  return card("Path of Building",
    kv([
      ["Build", [v.name, badge(p.origin)]],
      ["Classe / ascendência", `${v.class || "?"} / ${v.ascendancy || "sem ascendência"}`],
      ["Importada em", when(v.imported_at)],
      tree ? ["Árvore", `${tree.title || "principal"}: ${tree.points} pontos, ${tree.ascendancy_points} de ascendência`] : null,
    ]),
    note(p.note),
    set ? [el("h3", {}, `Gemas: ${set.title || "conjunto ativo"}`),
      el("div", {}, set.groups.map((g) => el("div", { class: "skill" }, el("span", { class: "skill-name" }, g.skills.join(", ") || g.label || "Grupo"), tags(g.supports))))] : null,
    tree && tree.keystones && tree.keystones.length ? [el("h3", {}, "Keystones"), el("div", {}, tags(tree.keystones))] : null,
    tree && tree.notables && tree.notables.length ? [el("h3", {}, "Notáveis"), el("div", {}, tags(tree.notables))] : null);
}

function renderBuild(o) {
  const b = o.build || {};
  const err = problem(b);
  if (err) { fill($("build-body"), el("h1", {}, "Build"), el("div", { class: "alert" }, err)); return; }
  const cur = b.current_stage || {}, next = b.next_stage || {};
  const plan = b.plan && b.plan.value;
  fill($("build-body"),
    el("h1", {}, "Build"),
    el("div", { class: "grid" },
      card("Build configurada", kv([
        ["Nome", fv(b.build, (v) => v.name)],
        ["Ascendência pretendida", b.build && b.build.value ? b.build.value.target_ascendancy || "—" : "—"],
        ["Habilidades principais", b.build && b.build.value ? (b.build.value.main_skills || []).join(", ") || "—" : "—"],
        ["Referência", b.build && b.build.value ? b.build.value.reference || "—" : "—"],
      ])),
      card("Plano importado", kv([
        ["Plano", fv(b.plan, (v) => v.name)],
        ["Origem", plan && plan.imported_from ? `${plan.imported_from.source || "?"}, ${when(plan.imported_from.at)}` : "—"],
        ["Endereço", plan && plan.imported_from && plan.imported_from.url ? el("code", {}, plan.imported_from.url) : "—"],
        ["Nível no log", fv(b.character && b.character.level)],
        ["Ato mais avançado", fv(b.character && b.character.furthest_act)],
      ]))),
    el("div", { class: "grid" },
      card(cur.value ? `Etapa atual: ${cur.value.position}. ${cur.value.title}` : "Etapa atual",
        badge(cur.origin), note(cur.note), cur.value ? recommendedView(cur.value.recommended) : null),
      card(next.value ? `Próxima etapa: ${next.value.position}. ${next.value.title}` : "Próxima etapa",
        badge(next.origin), note(next.note),
        next.value ? (next.value.recommended_changes ? changesView(next.value.recommended_changes) : recommendedView(next.value.recommended)) : null)),
    pobView(b.pob));
}

// ---------- Configurações ----------
const FIELDS = ["name", "character", "target_ascendancy", "reference", "main_skills"];

async function loadSettings() {
  const s = await call("settings");
  if (problem(s)) { result($("build-result"), s, () => ""); return; }
  $("build-file").textContent = s.build_file;
  const data = (s.build && s.build.value) || {};
  for (const key of FIELDS) {
    const v = data[key];
    $(`f-${key}`).value = Array.isArray(v) ? v.join(", ") : (v || "");
  }
  if (s.build && s.build.status === "invalid") result($("build-result"), { status: "error", error: `Arquivo atual inválido: ${s.build.error}` });
  renderSettingsStatus(s);
}

function renderSettingsStatus(s) {
  const h = s.history || {};
  fill($("history-status"), kv([
    ["Situação", h.enabled ? "Ligado" : (h.available === false ? "Indisponível" : "Desligado")],
    h.enabled ? ["Eventos", `${h.total ?? "?"}` + (h.first ? `, de ${h.first} a ${h.last}` : "")] : null,
    h.enabled ? ["Retenção", `${h.months} meses`] : null,
    h.enabled ? ["Tamanho", `${Math.round((h.bytes || 0) / 1024)} KB`] : null,
    h.path ? ["Arquivo", el("code", {}, h.path)] : null,
    h.note ? ["Observação", h.note] : null,
  ]));
  if (h.enabled && h.months) $("h-months").value = h.months;
  const log = s.log || {};
  fill($("log-status"), kv([
    ["Situação", log.found ? "Encontrado" : (log.error || "Não encontrado")],
    log.path ? ["Caminho", el("code", {}, log.path)] : null,
    log.found ? ["Tamanho", `${Math.round(log.bytes / 1024)} KB`] : null,
  ]));
}

async function saveBuild() {
  const data = {};
  for (const key of FIELDS) data[key] = $(`f-${key}`).value;
  const res = await call("save_build", data);
  result($("build-result"), res, (r) => "Salvo." + (r.backup ? ` Cópia do anterior: ${r.backup}` : ""));
  if (res.status === "ok") refresh();
}

async function historyAction(name, question, okText, ...args) {
  if (question && !(await confirmBox(question))) return;
  const res = await call(name, ...args);
  result($("history-result"), res, () => okText);
  const s = await call("settings");
  if (!problem(s)) renderSettingsStatus(s);
  refresh();
}

async function importPob() {
  const button = $("pob-import");
  button.disabled = true;
  const res = await call("import_pob", $("pob-text").value, $("pob-name").value, $("pob-replace").checked);
  button.disabled = false;
  result($("pob-result"), res, (r) => `${r.name}: ${r.class || "?"} / ${r.ascendancy || "sem ascendência"}, `
    + `${r.skill_sets} conjunto(s) de gemas e ${r.trees} árvore(s).`
    + (r.unknown_nodes ? ` ${r.unknown_nodes} passivas não estão na base local.` : "")
    + (r.backup ? ` Cópia do anterior: ${r.backup}` : ""));
  if (res.status === "ok") { $("pob-text").value = ""; refresh(); }
}

// ---------- Catálogo (POE2-MCP) ----------
async function loadPoe2() {
  const res = await call("poe2_status");
  const bad = problem(res) || (res.check.state === "error" ? res.check.detail : null);
  $("poe2-state").textContent = bad ? `Catálogo indisponível: ${bad}.` : `Catálogo pronto: ${res.check.detail}.`;
  $("poe2-download").hidden = !bad;
}

async function downloadPoe2() {
  const out = $("poe2-result");
  $("poe2-download").disabled = true;
  out.className = "result";
  out.textContent = "Baixando do GitHub e conferindo… pode levar alguns minutos.";
  result(out, await call("poe2_download"), (r) => r.message);
  $("poe2-download").disabled = false;
  loadPoe2();
}

async function buildExtension() {
  result($("extension-result"), await call("extension_build"), (r) => `Pacote gravado em ${r.path}`);
}

// ---------- Bases de dados ----------
async function loadBases() {
  const res = await call("data_sources");
  if (problem(res)) { fill($("bases"), el("p", { class: "empty" }, problem(res))); return; }
  const game = res.installed_game || {};
  fill($("bases"),
    kv([["Jogo instalado", [game.steam_build_id ? `build ${game.steam_build_id}, de ${when(game.updated_at)}` : "Não encontrado",
      badge(game.origin), note(game.update_pending ? "Há uma atualização pendente na Steam." : null)]]]),
    (res.sources || []).map((s) => el("div", { class: "client" },
      el("div", { class: "client-head" }, el("b", {}, s.name),
        el("span", { class: `tag ${s.state === "current" ? "add" : s.state === "outdated" ? "old" : ""}` }, BASE_STATES[s.state] || s.state)),
      note(s.detail),
      note([s.source, s.version, when(s.extracted_at || s.updated_at || s.imported_at)].filter((t) => t && t !== "—").join(" · ")))));
}

// ---------- Clientes de IA ----------
const CLIENT_STATES = {
  not_installed: "Não instalado", not_registered: "Não cadastrado", outdated: "Cadastro a atualizar",
  ready: "Pronto", error: "Erro",
};
let clientBusy = false;

async function loadClients() {
  if (clientBusy) return;
  const res = await call("clients_status");
  if (problem(res)) { result($("clients-result"), res, () => ""); return; }
  fill($("clients"), res.clients.map(clientRow));
  fill($("clients-manual"), kv([
    ["Comando", el("code", {}, res.manual.command)],
    ["Argumentos", el("code", {}, res.manual.args.join(" "))],
  ]));
}

function clientRow(c) {
  const button = (text, cls, action) => {
    const b = el("button", { class: cls }, text);
    b.addEventListener("click", action);
    return b;
  };
  const registered = c.state === "outdated" || c.state === "ready";
  return el("div", { class: "client" },
    el("div", { class: "client-head" },
      el("b", {}, c.name),
      el("span", { class: `tag ${c.state === "ready" ? "add" : ""}` }, CLIENT_STATES[c.state] || c.state)),
    note(c.detail),
    (c.entries || []).map((e) => el("div", {}, el("code", {}, e))),
    el("div", { class: "row" },
      c.state === "not_registered" ? button("Configurar", "primary", () => clientChange(c, "configure")) : null,
      c.state === "outdated" ? button("Atualizar", "primary", () => clientChange(c, "configure")) : null,
      registered ? button("Testar", "", () => clientTest(c)) : null,
      registered ? button("Remover", "danger", () => clientChange(c, "remove")) : null));
}

// Um pedido por vez: os botões ficam travados enquanto o cliente responde.
async function clientWork(message, work) {
  if (clientBusy) return;
  clientBusy = true;
  const out = $("clients-result");
  out.className = "result";
  out.textContent = message;
  document.querySelectorAll("#clients button").forEach((b) => { b.disabled = true; });
  try {
    const res = await work();
    if (res) result(out, res, (r) => r.message + (r.backup ? ` Cópia do anterior: ${r.backup}` : ""));
    else out.textContent = "";
  } finally {
    clientBusy = false;
    await loadClients();
  }
}

function clientChange(c, action) {
  return clientWork("Verificando…", async () => {
    const plan = await call("client_plan", c.client, action);
    if (problem(plan)) return plan;
    if (!plan.changes) return { status: "ok", message: plan.notes.join(" ") };
    const lines = [`${c.name}: ${action === "configure" ? "gravar este cadastro?" : "remover o cadastro?"}`,
      ...plan.removes.map((t) => `Sai: ${t}`), ...plan.adds.map((t) => `Entra: ${t}`), ...plan.notes];
    if (!(await confirmBox(lines.join("\n\n")))) return null;
    $("clients-result").textContent = "Gravando…";
    return call("client_apply", c.client, action);
  });
}

function clientTest(c) {
  return clientWork("Iniciando o Gateway com o comando cadastrado…", () => call("client_test", c.client));
}

// ---------- ciclo ----------
function render() {
  if (!last) return;
  if (current === "painel") renderPainel(last);
  if (current === "personagem") renderPersonagem(last);
  if (current === "build") renderBuild(last);
}

async function refresh() {
  if (busy) return;
  busy = true;
  try {
    last = await call("overview");
    const pulse = $("pulse");
    if (last && last.version) $("version").textContent = `Versão ${last.version}`;
    const ok = last && last.log && last.log.found;
    pulse.className = "pulse " + (ok ? "ok" : "bad");
    pulse.textContent = (ok ? "Lendo o log" : "Log não encontrado") + ` · ${new Date().toLocaleTimeString("pt-BR")}`;
    render();
    if (current === "personagem") await loadEvents();
  } finally {
    busy = false;
  }
}

function show(tab) {
  current = tab;
  document.querySelectorAll(".tab").forEach((b) => b.classList.toggle("active", b.dataset.tab === tab));
  document.querySelectorAll(".view").forEach((v) => v.classList.toggle("active", v.id === tab));
  if (tab === "config") { loadSettings(); loadPoe2(); loadBases(); loadClients(); }
  render();
  if (tab === "personagem") { loadEvents(); loadItems(); }
}

function start() {
  fill($("legend"), Object.keys(ORIGINS).map(badge));
  document.querySelectorAll(".tab").forEach((b) => b.addEventListener("click", () => show(b.dataset.tab)));
  document.querySelectorAll("#filters .chip").forEach((b) => b.addEventListener("click", () => {
    eventType = b.dataset.type;
    document.querySelectorAll("#filters .chip").forEach((x) => x.classList.toggle("active", x === b));
    loadEvents();
  }));
  $("save-build").addEventListener("click", saveBuild);
  $("reload-build").addEventListener("click", () => { $("build-result").textContent = ""; loadSettings(); });
  $("pob-import").addEventListener("click", importPob);
  $("equip-import").addEventListener("click", importEquipment);
  $("item-add").addEventListener("click", addItem);
  $("poe2-download").addEventListener("click", downloadPoe2);
  $("extension-build").addEventListener("click", buildExtension);
  $("h-on").addEventListener("click", () => historyAction("history_on", null, "Histórico ligado.", Number($("h-months").value) || null));
  $("h-erase").addEventListener("click", () => historyAction("history_erase",
    "Apagar todos os eventos guardados? Os que ainda estão no Client.txt não voltam para o histórico.", "Eventos apagados."));
  $("h-off").addEventListener("click", () => historyAction("history_off",
    "Desligar o histórico e remover o arquivo? Os eventos guardados serão perdidos.", "Histórico desligado e arquivo removido."));
  refresh();
  setInterval(refresh, REFRESH_MS);
}

if (window.pywebview && window.pywebview.api) start();
else window.addEventListener("pywebviewready", start, { once: true });
