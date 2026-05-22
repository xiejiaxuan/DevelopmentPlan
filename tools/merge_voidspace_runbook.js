const fs = require("fs");
const path = require("path");
const vm = require("vm");

const repoRoot = path.resolve(__dirname, "..");
const runbookPath = process.argv[2] || "C:\\NuoYaIdle\\Client\\AI\\runbooks\\dev-task-breakdown-x-void-space-20260518.html";
const currentJsonPath = process.argv[3] || "";
const outputPath = process.argv[4] || path.join(repoRoot, "Client_Dev_Doc_merged_voidspace.json");

const runbook = extractRunbookData(runbookPath);
const current = currentJsonPath && fs.existsSync(currentJsonPath)
  ? JSON.parse(fs.readFileSync(currentJsonPath, "utf8"))
  : createEmptyDoc();

const merged = mergeDoc(current, runbook);
fs.writeFileSync(outputPath, JSON.stringify(merged, null, 2), "utf8");

console.log(`Merged ${runbook.modules.length} modules, ${runbook.protocols.length} protocols, ${runbook.configs.length} configs.`);
console.log(`Output: ${outputPath}`);

function extractRunbookData(filePath) {
  const html = fs.readFileSync(filePath, "utf8");
  const scriptMatch = html.match(/<script>([\s\S]*?)<\/script>/);
  if (!scriptMatch) throw new Error("No script block found in runbook.");

  const script = scriptMatch[1];
  const dataScript = [
    extractVar(script, "MODULES"),
    extractVar(script, "PROTOCOLS"),
    extractVar(script, "CONFIGS")
  ].join("\n");

  const sandbox = {};
  vm.createContext(sandbox);
  vm.runInContext(dataScript, sandbox, { filename: "runbook-data.js" });
  return {
    modules: sandbox.MODULES || [],
    protocols: sandbox.PROTOCOLS || [],
    configs: sandbox.CONFIGS || []
  };
}

function extractVar(script, name) {
  const start = script.indexOf(`var ${name} =`);
  if (start < 0) throw new Error(`Missing ${name}.`);
  const nextVar = script.indexOf("\nvar ", start + 1);
  const endMarker = script.indexOf("\n// ====================", start + 1);
  const candidates = [nextVar, endMarker].filter((index) => index > start);
  const end = candidates.length ? Math.min(...candidates) : script.length;
  return script.slice(start, end).trim();
}

function createEmptyDoc() {
  return {
    meta: {
      projectName: "诺亚客户端",
      docType: "客户端开发文档",
      version: "1.0.0",
      updatedAt: new Date().toISOString().slice(0, 10),
      planningSourceText: ""
    },
    features: [],
    comments: [],
    tasks: [],
    testCases: [],
    aiLogs: [],
    versions: []
  };
}

function mergeDoc(current, runbook) {
  const doc = normalizeDoc(current);
  doc.meta.projectName = doc.meta.projectName && doc.meta.projectName !== "XXX游戏" ? doc.meta.projectName : "诺亚客户端";
  doc.meta.docType = "客户端开发文档";
  doc.meta.updatedAt = new Date().toISOString().slice(0, 10);

  const protocolsText = formatProtocols(runbook.protocols);
  const configsText = formatConfigs(runbook.configs);
  const oldFeatureById = new Map(doc.features.map((feature) => [feature.id, feature]));
  const oldFeatureByTitle = new Map(doc.features.map((feature) => [normalizeTitle(feature.title), feature]));

  for (const module of runbook.modules) {
    const incoming = moduleToFeature(module, protocolsText, configsText);
    const existing = oldFeatureById.get(incoming.id) || oldFeatureByTitle.get(normalizeTitle(incoming.title));
    if (existing) {
      mergeFeature(existing, incoming);
    } else {
      doc.features.push(incoming);
    }
  }

  doc.aiLogs.push({
    id: `ailog_merge_${Date.now()}`,
    action: "merge_voidspace_runbook_20260518",
    createdAt: new Date().toISOString(),
    featureIds: runbook.modules.map((module) => featureId(module.id))
  });

  return doc;
}

function normalizeDoc(input) {
  const base = createEmptyDoc();
  return {
    meta: { ...base.meta, ...(input.meta || {}) },
    features: Array.isArray(input.features) ? input.features : [],
    comments: Array.isArray(input.comments) ? input.comments : [],
    tasks: Array.isArray(input.tasks) ? input.tasks : [],
    testCases: Array.isArray(input.testCases) ? input.testCases : [],
    aiLogs: Array.isArray(input.aiLogs) ? input.aiLogs : [],
    versions: Array.isArray(input.versions) ? input.versions : []
  };
}

function moduleToFeature(module, protocolsText, configsText) {
  const risks = Array.isArray(module.risks) ? module.risks : [];
  const deps = Array.isArray(module.deps) ? module.deps : [];
  const subs = Array.isArray(module.subs) ? module.subs : [];

  return {
    id: featureId(module.id),
    title: `${module.id} ${module.ttl}`,
    sourceDesignText: `来源：dev-task-breakdown-x-void-space-20260518.html\n分类：${module.cat}\n优先级：${module.pri}\n\n${module.desc}`,
    clientSummary: module.desc || "",
    uiBehavior: inferUiBehavior(module),
    clientLogic: [
      module.desc || "",
      "",
      "功能拆解：",
      ...subs.map((item) => `- ${item}`),
      "",
      "依赖：",
      ...(deps.length ? deps.map((item) => `- ${item}`) : ["- 待确认"])
    ].join("\n").trim(),
    dataRequirements: selectRelevantConfigText(module, configsText),
    protocolRequirements: selectRelevantProtocolText(module, protocolsText),
    edgeCases: risks.length ? risks : ["待结合实现细节补充异常情况"],
    acceptanceCriteria: subs.map((item) => `完成：${item}`),
    developmentPlan: [
      `# ${module.id} ${module.ttl}`,
      "",
      `优先级：${module.pri}`,
      `分类：${module.cat}`,
      "",
      "## 功能说明",
      module.desc || "",
      "",
      "## 开发拆解",
      ...subs.map((item) => `- ${item}`),
      "",
      "## 依赖",
      ...(deps.length ? deps.map((item) => `- ${item}`) : ["- 待确认"]),
      "",
      "## 风险",
      ...(risks.length ? risks.map((item) => `- ${item}`) : ["- 暂无"])
    ].join("\n"),
    status: "ready_for_dev",
    progress: 0,
    owner: "客户端",
    priority: module.pri || "P2",
    relatedTasks: [],
    relatedTestCases: [],
    developmentTask: null
  };
}

function mergeFeature(existing, incoming) {
  for (const key of ["sourceDesignText", "clientSummary", "uiBehavior", "clientLogic", "dataRequirements", "protocolRequirements", "developmentPlan"]) {
    existing[key] = mergeText(existing[key], incoming[key]);
  }
  existing.edgeCases = mergeList(existing.edgeCases, incoming.edgeCases);
  existing.acceptanceCriteria = mergeList(existing.acceptanceCriteria, incoming.acceptanceCriteria);
  existing.priority = existing.priority || incoming.priority;
  existing.owner = existing.owner || incoming.owner;
  existing.status = existing.status === "not_started" ? incoming.status : existing.status;
  existing.relatedTasks = Array.isArray(existing.relatedTasks) ? existing.relatedTasks : [];
  existing.relatedTestCases = Array.isArray(existing.relatedTestCases) ? existing.relatedTestCases : [];
  existing.developmentTask = existing.developmentTask || null;
}

function mergeText(current, incoming) {
  const a = String(current || "").trim();
  const b = String(incoming || "").trim();
  if (!a) return b;
  if (!b || a.includes(b)) return a;
  return `${a}\n\n---\n融合自 20260518 旧拆解：\n${b}`;
}

function mergeList(current, incoming) {
  const result = [];
  for (const item of [...(Array.isArray(current) ? current : []), ...(Array.isArray(incoming) ? incoming : [])]) {
    const text = String(item || "").trim();
    if (text && !result.includes(text)) result.push(text);
  }
  return result;
}

function formatProtocols(protocols) {
  return protocols.map((item) => {
    return `- ${item.id} [${item.pri}/${item.cat}] ${item.name} ${item.dir}\n  ${item.desc}\n  Req: ${item.req || "无"}\n  Res: ${item.res || "无"}`;
  }).join("\n");
}

function formatConfigs(configs) {
  return configs.map((item) => {
    const fields = Array.isArray(item.flds)
      ? item.flds.map((field) => `  - ${field[0]} (${field[1]}): ${field[2]}`).join("\n")
      : "";
    return `- ${item.id} [${item.type}/${item.cat}] ${item.name}\n  ${item.desc || ""}${fields ? `\n${fields}` : ""}`;
  }).join("\n");
}

function selectRelevantProtocolText(module, protocolsText) {
  const title = `${module.ttl} ${module.desc} ${(module.subs || []).join(" ")}`;
  if (/(协议|请求|推送|线路|进入|离开|体力|奖励|排行榜|跨服|裂隙|怪物|归属|复活)/.test(title)) {
    return protocolsText;
  }
  return "协议需求待结合后端接口确认。\n\n虚无空间全量协议清单已融合到相关模块，可按 P01-P24 检索。";
}

function selectRelevantConfigText(module, configsText) {
  const title = `${module.ttl} ${module.desc} ${(module.subs || []).join(" ")}`;
  if (/(配置|表|等级|时间|奖励|体力|线路|裂隙|怪物|Buff|功能开启|跨服)/.test(title)) {
    return configsText;
  }
  return "配置表需求待结合具体实现确认。\n\n虚无空间全量配置表清单已融合到相关模块，可按 T01-T19 检索。";
}

function inferUiBehavior(module) {
  const text = `${module.cat} ${module.ttl} ${module.desc} ${(module.subs || []).join("\n")}`;
  if (/UI|界面|弹窗|按钮|显示|图标|任务栏|小地图|入口/.test(text)) {
    return [
      module.desc || "",
      "",
      ...(module.subs || []).map((item) => `- ${item}`)
    ].join("\n").trim();
  }
  return "该模块以客户端逻辑为主，UI表现需结合相关入口、任务栏、提示或弹窗需求确认。";
}

function featureId(id) {
  return `feature_void_space_${String(id || "").toLowerCase()}`;
}

function normalizeTitle(value) {
  return String(value || "").replace(/^M\d+\s*/, "").trim().toLowerCase();
}
