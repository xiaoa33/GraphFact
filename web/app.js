"use strict";

const byId = (id) => document.getElementById(id);
const form = byId("claim-form");
const claimInput = byId("claim");
const submit = byId("submit");
const copy = byId("copy");
const exportJson = byId("export");
const examples = [
  ["伐尼克兰 · 戒烟", "Varenicline increased the odds of quitting compared with placebo."],
  ["效应方向", "Varenicline decreased the odds of quitting compared with placebo."],
  ["物种条件", "Varenicline increased the odds of quitting in zebrafish compared with placebo."],
  ["PTH · 骨髓脂肪", "Intermittent PTH administration reduced BMAT in control mice."],
  ["LPS · 蛋白修饰", "LPS increases protein succinylation."],
];
const graphfactExamples = [
  ["ApoE4 · 基因编辑", "Converting apoE4 to apoE3 by gene editing prevents the pathology associated with apoE4 in human iPSCderived neurons."],
  ["IL-6 · 动脉粥样硬化", "IL-6 signaling plays a major role in atherosclerotic cardiovascular disease."],
  ["ALDH1 · 乳腺癌预后", "ALDH1 expression is associated with poorer prognosis in breast cancer."],
];
const labels = {
  SUPPORT: "支持",
  CONTRADICT: "反驳",
  NOINFO: "证据不足",
};
const methods = {
  rules: "规则核验",
  semantic: "本地语义判定",
  llm: "模型复核",
};
const relationNames = {
  increase: "增加",
  decrease: "降低",
  no_effect: "无影响",
  associate: "相关",
  associate_positive: "正相关",
  associate_negative: "负相关",
  cause: "导致",
  not_increase: "未增加",
  not_decrease: "未降低",
  not_associate: "无相关",
  not_no_effect: "存在变化",
  negated_other: "明确否定",
  unclear: "极性不明",
  other: "其他关系",
};
const formatNumber = new Intl.NumberFormat("zh-CN");
let currentResult;
let pendingRequest;
let graphSources = [];

function element(tag, value, className) {
  const node = document.createElement(tag);
  if (value != null) node.textContent = value;
  if (className) node.className = className;
  return node;
}

function updateCount() {
  const length = [...claimInput.value].length;
  byId("count").textContent = formatNumber.format(length) + " / 1,500";
  claimInput.setCustomValidity([...claimInput.value.trim()].length > 1500 ? "命题最多允许 1,500 个字符。" : "");
}

function setStatus(message, isError = false) {
  const status = byId("request-status");
  status.textContent = message;
  status.classList.toggle("error", isError);
}

function clearResult(title, description) {
  currentResult = undefined;
  copy.disabled = true;
  exportJson.disabled = true;
  byId("action-status").textContent = "";
  byId("method").hidden = true;
  byId("verdict-data").hidden = true;
  byId("results").hidden = true;
  byId("initial").hidden = false;
  byId("initial-title").textContent = title;
  byId("initial-description").textContent = description;
}

function setBusy(busy) {
  submit.disabled = busy;
  byId("verdict").setAttribute("aria-busy", String(busy));
}

function handleInput() {
  updateCount();
  const hadVerification = Boolean(pendingRequest || currentResult);
  pendingRequest?.abort();
  pendingRequest = undefined;
  setBusy(false);
  clearResult(hadVerification ? "等待重新核验" : "等待核验", "开始核验后将显示这条命题的结论与证据。");
  setStatus("");
}

function populateExamples(items) {
  const container = byId("examples");
  container.replaceChildren();
  for (const [name, claim] of items) {
    const button = element("button", name, "example");
    button.type = "button";
    button.title = claim;
    button.addEventListener("click", () => {
      claimInput.value = claim;
      handleInput();
      form.requestSubmit();
    });
    container.append(button);
  }
}

async function loadInfo() {
  const service = byId("service");
  try {
    const response = await fetch("/api/info");
    if (!response.ok) throw new Error();
    const info = await response.json();
    for (const key of ["documents", "sentences", "findings"]) {
      if (info[key] != null) byId(key).textContent = formatNumber.format(info[key]);
    }
    if (info.sample_graph) {
      byId("findings").previousElementSibling.textContent = "样例图谱发现";
    } else if (info.graphfact) {
      byId("findings").previousElementSibling.textContent = "GraphFact 发现";
      populateExamples([...graphfactExamples, ...examples.slice(0, 3)]);
    }
    const modes = [];
    if (info.graphfact) modes.push("GraphFact 图谱");
    if (info.semantic === true) modes.push(methods.semantic);
    if (info.model) modes.push(methods.llm);
    service.replaceChildren(element("span"), "本地服务 · " + (modes.join(" / ") || "离线核验"));
    service.classList.add("online");
  } catch {
    service.replaceChildren(element("span"), "本地服务暂不可用");
    service.classList.add("offline");
  }
}

function reference(item) {
  return "文献 " + item.doc_id + " · 句子编号 " + item.sent_id;
}

function evidenceQuote(text, source) {
  const quote = element("blockquote");
  quote.lang = "en";
  const phrases = (source?.findings || []).flatMap(f =>
    [f.subject, f.object, ...(f.conditions || []), ...(f.numbers || []),
      ...(f.subject_aliases || []), ...(f.object_aliases || [])]
  ).filter(value => typeof value === "string" && value.length >= 3).sort((a, b) => b.length - a.length);
  const lower = text.toLowerCase();
  let cursor = 0;
  while (cursor < text.length) {
    let start = text.length;
    let size = 0;
    for (const phrase of phrases) {
      const index = lower.indexOf(phrase.toLowerCase(), cursor);
      if (index >= 0 && index < start) {
        start = index;
        size = phrase.length;
      }
    }
    quote.append(text.slice(cursor, start));
    if (size) quote.append(element("mark", text.slice(start, start + size)));
    cursor = start + size;
  }
  return quote;
}

function citationTitle(item) {
  const title = element("h3", item.title, "paper-title");
  title.lang = "en";
  return title;
}

function candidateLink(index, text) {
  const link = element("a", text, "source-link");
  link.href = "#candidate-" + index;
  link.addEventListener("click", () => {
    const candidate = byId("candidate-" + index);
    candidate.open = true;
    candidate.querySelector("summary").focus({ preventScroll: true });
  });
  return link;
}

function renderEvidence(result) {
  const entries = result.evidence;
  byId("evidence-count").textContent = entries.length + " 条";
  const list = byId("evidence");
  list.replaceChildren();
  if (!entries.length) {
    list.append(element("p", "本次核验没有确定性引文。可在检索详情查看候选原句与核验说明。", "empty"));
    return;
  }
  for (const [index, item] of entries.entries()) {
    const sourceIndex = result.candidates.findIndex(candidate => candidate.doc_id === item.doc_id && candidate.sent_id === item.sent_id);
    const source = result.candidates[sourceIndex];
    const article = element("article", null, "evidence-entry");
    const meta = element("div", null, "evidence-meta");
    meta.append(element("span", String(index + 1).padStart(2, "0"), "citation-number"), element("span", reference(item)));
    if (item.kind === "finding" && item.finding_id) {
      meta.append(element("span", "发现引用 " + item.finding_id, "kind-badge finding"));
    } else if (item.kind === "sentence") {
      meta.append(element("span", "独立原句引用", "kind-badge sentence"));
    }
    const quote = evidenceQuote(item.text, source);
    article.append(meta);
    if (source) article.append(citationTitle(source));
    article.append(quote);
    if (item.reason_zh) article.append(element("p", item.reason_zh, "section-note"));
    if (source) article.append(candidateLink(sourceIndex, "查看候选详情 ↘"));
    list.append(article);
  }
}

function graphNode(role, value) {
  const node = element("div", null, "entity");
  const name = element("strong", value || "未识别");
  if (value) name.lang = "en";
  node.append(element("span", role), name);
  return node;
}

function graphAttributes(label, values) {
  const row = element("div", null, "attribute-row");
  row.append(element("dt", label));
  const detail = element("dd", null, "chips");
  if (!values?.length) detail.append(element("span", "未记录", "section-note"));
  for (const value of values || []) {
    const chip = element("span", value, "chip");
    chip.lang = "en";
    detail.append(chip);
  }
  row.append(detail);
  return row;
}

function graphDetails(title, data) {
  const panel = element("div", null, "graph-panel");
  const diagram = element("div", null, "diagram");
  const relation = Object.hasOwn(relationNames, data.relation) ? relationNames[data.relation] : data.relation;
  const edge = element("div", null, "edge");
  edge.append(element("span", relation || "未识别"), element("i"));
  diagram.append(graphNode("主体", data.subject), edge, graphNode("客体", data.object));
  const attributes = element("dl", null, "attributes");
  attributes.append(graphAttributes("适用条件", data.conditions), graphAttributes("数值信息", data.numbers));
  if (data.relation_category || data.origin || data.subject_combination || data.transitions?.length) {
    const gfTags = [];
    if (data.relation_category) gfTags.push("类别:" + data.relation_category);
    if (data.polarity && data.direction) gfTags.push(data.polarity + "+" + data.direction);
    if (data.origin) gfTags.push("来源:" + data.origin);
    if (data.subject_combination && data.subject_combination !== "SINGLE") gfTags.push("主体组合:" + data.subject_combination);
    if (data.object_combination && data.object_combination !== "SINGLE") gfTags.push("客体组合:" + data.object_combination);
    for (const tr of data.transitions || []) {
      gfTags.push(tr.role + ":" + tr.source_name);
    }
    attributes.append(graphAttributes("图谱属性", gfTags));
  }
  panel.append(element("h3", title, "graph-panel-title"), diagram, attributes);
  if (data.check?.notes?.length) {
    for (const note of data.check.notes) {
      panel.append(element("p", note, "gf-warn"));
    }
  }
  return panel;
}

function drawGraph() {
  const select = byId("graph-source");
  const source = graphSources[Number(select.value)];
  if (!source) return;
  const graph = byId("graph");
  graph.replaceChildren(graphDetails("命题解析", graphSources[0].data));
  if (!source.candidate) return;
  const panel = graphDetails("研究发现", source.data);
  panel.append(element("p", reference(source.candidate) + " · " + source.data.id, "graph-source-meta"));
  panel.append(evidenceQuote(source.candidate.text, { findings: [source.data] }));
  panel.append(candidateLink(source.index, "查看候选详情 ↘"));
  graph.append(panel);
}

function renderGraph(result) {
  const select = byId("graph-source");
  graphSources = [{ label: "仅查看命题解析", data: result.parsed || {} }];
  for (const [index, candidate] of result.candidates.entries()) {
    for (const data of candidate.findings || []) {
      const source = result.citations.includes(index) ? "引用" : "候选";
      graphSources.push({ label: source + " · " + reference(candidate) + " · " + data.id, data, candidate, index });
    }
  }
  select.replaceChildren(...graphSources.map((source, index) => {
    const option = element("option", source.label);
    option.value = index;
    return option;
  }));
  const citedSource = graphSources.findIndex((source) => result.citations.includes(source.index));
  select.value = String(citedSource > 0 ? citedSource : Number(graphSources.length > 1));
  select.disabled = graphSources.length === 1;
  byId("graph-selection").hidden = select.disabled;
  byId("graph-count").textContent = (graphSources.length - 1) + " 条检索发现";
  drawGraph();
}

function displayScore(score) {
  return typeof score === "number" && Number.isFinite(score) ? score.toFixed(3) : "—";
}

function scoreList(title, entries) {
  const group = element("div", null, "score-group");
  const list = element("ul", null, "scores");
  for (const [name, value] of entries) list.append(element("li", name + " " + displayScore(value)));
  group.append(element("h3", title), list);
  return group;
}

function candidateContext(entries) {
  const context = element("details", null, "candidate-context");
  context.append(element("summary", "摘要上下文 · " + entries.length + " 句（供阅读）"));
  for (const item of entries) {
    const passage = element("div", null, "context-passage");
    passage.append(element("p", reference(item), "section-note"), evidenceQuote(item.text));
    context.append(passage);
  }
  return context;
}

function renderCandidates(result) {
  const list = byId("candidates");
  list.replaceChildren();
  byId("candidate-count").textContent = result.candidates.length + " 条候选";
  const summary = byId("rules-summary");
  summary.hidden = !result.rules || !["llm", "semantic"].includes(result.method);
  if (!summary.hidden) {
    summary.textContent = "规则判定 · " + (labels[result.rules.label] || result.rules.label) + "。 " + result.rules.reason;
  }
  if (!result.candidates.length) {
    list.append(element("p", "未检索到候选原句。", "empty"));
    return;
  }
  for (const [index, item] of result.candidates.entries()) {
    const cited = result.citations.includes(index);
    const details = element("details", null, "candidate");
    details.id = "candidate-" + index;
    details.open = cited || (!result.citations.length && index === 0);
    const heading = element("summary");
    heading.append(element("span", String(index + 1).padStart(2, "0"), "candidate-rank"));
    const meta = element("span", null, "candidate-meta");
    const title = element("span", item.title, "candidate-title");
    title.lang = "en";
    const preview = element("span", item.text, "candidate-preview");
    preview.lang = "en";
    meta.append(title, element("span", reference(item), "section-note"), preview);
    heading.append(meta, element("span", cited ? "已引用" : "候选", cited ? "badge cited" : "badge"));
    const content = element("div", null, "candidate-content");
    const retrieval = [["综合", item.score], ["文本", item.scores?.text], ["图谱", item.scores?.graph]];
    if (item.scores?.dense != null) retrieval.push(["向量", item.scores.dense]);
    content.append(evidenceQuote(item.text, item), scoreList("检索分数", retrieval));
    const semanticScores = result.semantic?.scores?.[index];
    if (semanticScores) {
      const entries = Object.entries(labels).map(([label, name]) => [name, semanticScores[label]]);
      content.append(scoreList("语义判定分数", entries));
    } else if (semanticScores === null) {
      content.append(element("p", "该候选无语义判定分数。", "check"));
    }
    const check = result.rules?.checks?.[index] ?? result.checks?.[index];
    if (check) content.append(element("p", "规则核验 · " + check, "check"));
    for (const [graphIndex, source] of graphSources.entries()) {
      if (source.index !== index) continue;
      const link = element("a", "查看发现 " + source.data.id + " ↗", "source-link");
      link.href = "#graph-title";
      link.addEventListener("click", () => {
        const select = byId("graph-source");
        select.value = graphIndex;
        drawGraph();
        select.focus({ preventScroll: true });
      });
      content.append(link);
    }
    if (item.context?.length) content.append(candidateContext(item.context));
    details.append(heading, content);
    list.append(details);
  }
}

function renderResult(result) {
  byId("method").textContent = Object.hasOwn(methods, result.method) ? methods[result.method] : "核验结果";
  byId("method").hidden = false;
  const label = byId("label");
  const knownLabel = Object.hasOwn(labels, result.label);
  label.className = "verdict-label " + (knownLabel ? result.label.toLowerCase() : "noinfo");
  label.replaceChildren(element("strong", knownLabel ? labels[result.label] : "未知结论"), element("span", result.label));
  byId("result-claim").textContent = result.claim;
  byId("reason").textContent = result.reason;
  const valNode = byId("citation-validation");
  if (result.citation_validation?.status === "PASSED") {
    const cv = result.citation_validation;
    valNode.textContent = "GraphFact 引用结构校验通过 · 发现引用 " + cv.finding_citations + " 条 · 独立原句 " + cv.independent_sentence_citations + " 条";
    valNode.hidden = false;
  } else {
    valNode.hidden = true;
  }
  const limNode = byId("limitations");
  limNode.replaceChildren();
  if (Array.isArray(result.limitations_zh) && result.limitations_zh.length) {
    for (const text of result.limitations_zh) limNode.append(element("li", text));
    limNode.hidden = false;
  } else {
    limNode.hidden = true;
  }
  byId("warning").textContent = result.warning || "";
  byId("warning").hidden = !result.warning;
  renderEvidence(result);
  renderGraph(result);
  renderCandidates(result);
  byId("initial").hidden = true;
  byId("verdict-data").hidden = false;
  byId("results").hidden = false;
  copy.disabled = false;
  exportJson.disabled = false;
}

async function verify(event) {
  event.preventDefault();
  if (pendingRequest) return;
  const claim = claimInput.value.trim();
  if (!claim) {
    setStatus("请输入英文科研命题。", true);
    claimInput.focus();
    return;
  }
  const request = new AbortController();
  pendingRequest = request;
  clearResult("正在核验", "正在检索相关摘要，并比对其中的研究发现。");
  setBusy(true);
  setStatus("正在检索摘要并比对研究发现…");
  try {
    const response = await fetch("/api/verify", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ claim }),
      signal: request.signal,
    });
    if (!response.ok) {
      const error = await response.json().catch(() => ({}));
      throw new Error(error.error || "核验请求失败（HTTP " + response.status + "）。");
    }
    const result = await response.json();
    if (pendingRequest !== request) return;
    if (result.claim !== claim || !Array.isArray(result.candidates) ||
        !Array.isArray(result.evidence) || !Array.isArray(result.citations)) {
      throw new Error("本地服务返回的核验结果无效，请重试。");
    }
    renderResult(result);
    currentResult = result;
    setStatus("核验完成 · " + byId("label").firstChild.textContent);
  } catch (error) {
    if (pendingRequest !== request) return;
    clearResult("核验失败", "请检查提示后重新提交命题。");
    const message = error instanceof TypeError || error instanceof SyntaxError
      ? "无法读取核验结果，请检查本地服务后重试。" : error.message;
    setStatus(message, true);
  } finally {
    if (pendingRequest === request) {
      pendingRequest = undefined;
      setBusy(false);
    }
  }
}

async function copyResult() {
  const result = currentResult;
  if (!result) return;
  const lines = [result.claim, (labels[result.label] || result.label) + "（" + result.label + "）", result.reason];
  if (result.warning) lines.push(result.warning);
  for (const item of result.evidence) lines.push(reference(item), item.text);
  copy.disabled = true;
  const status = byId("action-status");
  status.textContent = "正在复制…";
  try {
    await navigator.clipboard.writeText(lines.join("\n"));
    if (currentResult === result) status.textContent = "已复制结论与引文。";
  } catch {
    if (currentResult === result) status.textContent = "无法访问剪贴板。可用 JSON 导出保存结果。";
  } finally {
    if (currentResult === result) copy.disabled = false;
  }
}

function exportResult() {
  if (!currentResult) return;
  const blob = new Blob([JSON.stringify(currentResult, null, 2) + "\n"], { type: "application/json" });
  const url = URL.createObjectURL(blob);
  const link = element("a");
  link.href = url;
  link.download = "scifact-verification.json";
  document.body.append(link);
  link.click();
  link.remove();
  window.setTimeout(() => URL.revokeObjectURL(url), 1000);
  byId("action-status").textContent = "已发起 JSON 下载。";
}

populateExamples(examples);

claimInput.addEventListener("input", handleInput);
form.addEventListener("submit", verify);
byId("graph-source").addEventListener("change", drawGraph);
copy.addEventListener("click", copyResult);
exportJson.addEventListener("click", exportResult);
updateCount();
loadInfo();
