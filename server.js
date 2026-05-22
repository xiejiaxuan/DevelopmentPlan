const http = require("http");
const fs = require("fs");
const path = require("path");
const crypto = require("crypto");
const childProcess = require("child_process");
const mammoth = require("mammoth");
const initSqlJs = require("sql.js");

const rootDir = __dirname;
const appConfig = loadAppConfig();
const activeProvider = process.env.AI_PROVIDER || appConfig.defaultProvider || "deepseek";
const providerConfig = appConfig.providers?.[activeProvider] || {};
const PORT = Number(process.env.PORT || appConfig.port || 3000);
const AI_API_KEY = process.env.DEEPSEEK_API_KEY || process.env.AI_API_KEY || providerConfig.apiKey || "";
const AI_BASE_URL = process.env.DEEPSEEK_BASE_URL || process.env.AI_BASE_URL || providerConfig.baseUrl || "https://api.deepseek.com";
const AI_MODEL = process.env.DEEPSEEK_MODEL || process.env.AI_MODEL || providerConfig.model || "deepseek-v4-pro";
const configuredTemperature = process.env.AI_TEMPERATURE || process.env.DEEPSEEK_TEMPERATURE || providerConfig.temperature;
const AI_TEMPERATURE = Number(configuredTemperature ?? 0.2);
const configuredMaxTokens = process.env.AI_MAX_TOKENS || process.env.DEEPSEEK_MAX_TOKENS || providerConfig.maxTokens;
const AI_MAX_TOKENS = Number(configuredMaxTokens || 0);
const DOCX_PARSE_TIMEOUT_MS = Number(process.env.DOCX_PARSE_TIMEOUT_MS || appConfig.docxParseTimeoutMs || 180_000);
const aiTasks = new Map();
const devTasks = new Map();
const taskStoreDir = path.join(rootDir, "data");
const taskStoreDbPath = path.join(taskStoreDir, "harness-tasks.db");
const taskStorePath = path.join(taskStoreDir, "harness-tasks.json");
let taskDb = null;

const server = http.createServer(async (req, res) => {
  try {
    const url = new URL(req.url, `http://${req.headers.host}`);

    if (req.method === "OPTIONS") {
      sendCors(res, 204);
      return;
    }

    if (req.method === "POST" && url.pathname === "/ai/split-planning-doc") {
      await createSplitPlanningTask(req, res);
      return;
    }

    if (req.method === "POST" && url.pathname === "/ai/generate-dev-plan") {
      await createDevPlanTask(req, res);
      return;
    }

    if (req.method === "POST" && url.pathname === "/ai/detail-analysis") {
      await createDetailAnalysisTask(req, res);
      return;
    }

    if (req.method === "POST" && url.pathname === "/ai/prioritize-features") {
      await prioritizeFeatures(req, res);
      return;
    }

    if (req.method === "POST" && url.pathname === "/merge/runbook-html") {
      await mergeRunbookHtml(req, res);
      return;
    }

    if (req.method === "POST" && url.pathname === "/import/docx") {
      await importDocx(req, res);
      return;
    }

    if (req.method === "POST" && url.pathname === "/dev/tasks") {
      await createDevelopmentTask(req, res);
      return;
    }

    if (req.method === "POST" && url.pathname === "/dev/claude-tasks") {
      await createClaudeDevelopmentTask(req, res);
      return;
    }

    if (req.method === "POST" && url.pathname === "/dev/task-packages") {
      await createTaskPackage(req, res);
      return;
    }

    if (req.method === "GET" && url.pathname === "/dev/tasks") {
      listDevelopmentTasks(res);
      return;
    }

    const devTaskApplyMatch = url.pathname.match(/^\/dev\/tasks\/([^/]+)\/apply$/);
    if (req.method === "POST" && devTaskApplyMatch) {
      await applyDevelopmentTask(devTaskApplyMatch[1], res);
      return;
    }

    const devTaskExecuteMatch = url.pathname.match(/^\/dev\/tasks\/([^/]+)\/execute-package$/);
    if (req.method === "POST" && devTaskExecuteMatch) {
      await executeTaskPackage(devTaskExecuteMatch[1], res);
      return;
    }

    const devTaskCompleteSubtaskMatch = url.pathname.match(/^\/dev\/tasks\/([^/]+)\/complete-current-subtask$/);
    if (req.method === "POST" && devTaskCompleteSubtaskMatch) {
      await completeCurrentSubtask(devTaskCompleteSubtaskMatch[1], req, res);
      return;
    }

    const devTaskCompleteSpecificSubtaskMatch = url.pathname.match(/^\/dev\/tasks\/([^/]+)\/subtasks\/([^/]+)\/complete$/);
    if (req.method === "POST" && devTaskCompleteSpecificSubtaskMatch) {
      await completeSpecificSubtask(devTaskCompleteSpecificSubtaskMatch[1], devTaskCompleteSpecificSubtaskMatch[2], req, res);
      return;
    }

    const devTaskCheckerMatch = url.pathname.match(/^\/dev\/tasks\/([^/]+)\/run-checker$/);
    if (req.method === "POST" && devTaskCheckerMatch) {
      await runCheckerForTask(devTaskCheckerMatch[1], res);
      return;
    }

    const devTaskAcceptMatch = url.pathname.match(/^\/dev\/tasks\/([^/]+)\/accept-delivery$/);
    if (req.method === "POST" && devTaskAcceptMatch) {
      acceptDeliveryTask(devTaskAcceptMatch[1], res);
      return;
    }

    const devTaskRejectMatch = url.pathname.match(/^\/dev\/tasks\/([^/]+)\/reject-delivery$/);
    if (req.method === "POST" && devTaskRejectMatch) {
      await rejectDeliveryTask(devTaskRejectMatch[1], req, res);
      return;
    }

    const devTaskClaudeMatch = url.pathname.match(/^\/dev\/tasks\/([^/]+)\/open-claude$/);
    if (req.method === "POST" && devTaskClaudeMatch) {
      await openClaudeForDevelopmentTask(devTaskClaudeMatch[1], res);
      return;
    }

    const devTaskMatch = url.pathname.match(/^\/dev\/tasks\/([^/]+)$/);
    if (req.method === "GET" && devTaskMatch) {
      getDevelopmentTask(devTaskMatch[1], res);
      return;
    }

    const taskMatch = url.pathname.match(/^\/ai\/tasks\/([^/]+)$/);
    if (req.method === "GET" && taskMatch) {
      getAiTask(taskMatch[1], res);
      return;
    }

    const reportMatch = url.pathname.match(/^\/reports\/([^/]+\.html)$/);
    if (req.method === "GET" && reportMatch) {
      sendFile(res, path.join(taskStoreDir, "reports", reportMatch[1]), "text/html;charset=utf-8");
      return;
    }

    if (req.method === "GET" && (url.pathname === "/" || url.pathname === "/客户端开发文档.html")) {
      sendFile(res, path.join(rootDir, "客户端开发文档.html"), "text/html;charset=utf-8");
      return;
    }

    sendJson(res, 404, { error: "Not found" });
  } catch (error) {
    console.error(error);
    sendJson(res, 500, { error: error.message || "Internal server error" });
  }
});

async function createSplitPlanningTask(req, res) {
  if (!AI_API_KEY) {
    sendJson(res, 500, { error: "缺少 DeepSeek API Key。请在 appkey.config.json 中填写 providers.deepseek.apiKey，或设置 DEEPSEEK_API_KEY 环境变量。" });
    return;
  }

  const body = await readJson(req);
  const planningText = String(body.planningText || "").trim();
  if (!planningText) {
    sendJson(res, 400, { error: "planningText 不能为空。" });
    return;
  }

  const task = {
    id: randomId("task"),
    type: "split_planning_doc",
    status: "queued",
    stage: "queued",
    message: "任务已创建，等待调用 DeepSeek。",
    provider: activeProvider,
    model: AI_MODEL,
    createdAt: new Date().toISOString(),
    startedAt: null,
    finishedAt: null,
    elapsedMs: 0,
    result: null,
    error: null
  };

  aiTasks.set(task.id, task);
  saveTaskStore();
  runSplitPlanningTask(task, body, planningText);
  sendJson(res, 202, publicTask(task));
}

async function createDevPlanTask(req, res) {
  if (!AI_API_KEY) {
    sendJson(res, 500, { error: "缺少 DeepSeek API Key。请在 appkey.config.json 中填写 providers.deepseek.apiKey。" });
    return;
  }

  const body = await readJson(req);
  const feature = body.feature || {};
  if (!feature.id || !feature.title) {
    sendJson(res, 400, { error: "feature.id 和 feature.title 不能为空。" });
    return;
  }
  const projectContext = appConfig.projectContext || {};
  if (!projectContext.projectRoot) {
    sendJson(res, 400, { error: "缺少 projectContext.projectRoot 配置。" });
    return;
  }

  const task = {
    id: randomId("task"),
    type: "generate_dev_plan",
    status: "queued",
    stage: "queued",
    message: "开发计划任务已创建，等待扫描项目上下文。",
    provider: activeProvider,
    model: AI_MODEL,
    createdAt: new Date().toISOString(),
    startedAt: null,
    finishedAt: null,
    elapsedMs: 0,
    result: null,
    error: null
  };

  aiTasks.set(task.id, task);
  saveTaskStore();
  runDevPlanTask(task, body, projectContext);
  sendJson(res, 202, publicTask(task));
}

async function createDetailAnalysisTask(req, res) {
  if (!AI_API_KEY) {
    sendJson(res, 500, { error: "缺少 DeepSeek API Key。请在 appkey.config.json 中填写 providers.deepseek.apiKey。" });
    return;
  }

  const body = await readJson(req);
  const feature = body.feature || {};
  if (!feature.id || !feature.title) {
    sendJson(res, 400, { error: "feature.id 和 feature.title 不能为空。" });
    return;
  }

  const projectContext = appConfig.projectContext || {};
  const task = {
    id: randomId("detailtask"),
    type: "detail_analysis",
    status: "queued",
    stage: "queued",
    message: "细粒度分析任务已创建，等待读取项目上下文。",
    provider: activeProvider,
    model: AI_MODEL,
    featureId: feature.id,
    featureTitle: feature.title,
    createdAt: new Date().toISOString(),
    startedAt: null,
    finishedAt: null,
    elapsedMs: 0,
    result: null,
    error: null
  };

  aiTasks.set(task.id, task);
  saveTaskStore();
  runDetailAnalysisTask(task, feature, projectContext);
  sendJson(res, 202, publicTask(task));
}

async function mergeRunbookHtml(req, res) {
  if (!AI_API_KEY) {
    sendJson(res, 500, { error: "缺少 DeepSeek API Key。请在 appkey.config.json 中填写 providers.deepseek.apiKey。" });
    return;
  }

  const body = await readJson(req);
  const currentDoc = body.currentDoc || {};
  const runbookHtml = String(body.runbookHtml || "");
  if (!Array.isArray(currentDoc.features)) {
    sendJson(res, 400, { error: "currentDoc.features 不能为空。" });
    return;
  }
  if (!runbookHtml.trim()) {
    sendJson(res, 400, { error: "旧 HTML 内容不能为空。" });
    return;
  }

  const runbook = extractRunbookDataFromHtml(runbookHtml);
  const runbookFeatures = runbook.modules.map((module) => compactRunbookModule(module, runbook.protocols, runbook.configs));
  const currentFeatures = currentDoc.features.map(compactCurrentFeature);
  const mergePlan = await callDeepSeekMergePlan(currentFeatures, runbookFeatures);
  const mergedDoc = applySemanticMergePlan(currentDoc, runbookFeatures, mergePlan);

  sendJson(res, 200, {
    mergedDoc,
    report: {
      currentFeatureCount: currentFeatures.length,
      runbookFeatureCount: runbookFeatures.length,
      mergedCount: mergePlan.matches.filter((item) => item.targetFeatureId).length,
      appendedCount: mergePlan.matches.filter((item) => !item.targetFeatureId).length,
      matches: mergePlan.matches
    }
  });
}

async function prioritizeFeatures(req, res) {
  if (!AI_API_KEY) {
    sendJson(res, 500, { error: "缺少 DeepSeek API Key。请在 appkey.config.json 中填写 providers.deepseek.apiKey。" });
    return;
  }

  const body = await readJson(req);
  const features = Array.isArray(body.features) ? body.features : [];
  if (features.length === 0) {
    sendJson(res, 400, { error: "features 不能为空。" });
    return;
  }

  const compact = features.map((feature) => ({
    id: feature.id,
    title: feature.title,
    currentPriority: feature.priority || "P2",
    summary: truncateText([
      feature.clientSummary,
      feature.uiBehavior,
      feature.clientLogic,
      feature.dataRequirements,
      feature.protocolRequirements,
      ...(Array.isArray(feature.edgeCases) ? feature.edgeCases : []),
      ...(Array.isArray(feature.acceptanceCriteria) ? feature.acceptanceCriteria : [])
    ].filter(Boolean).join("\n"), 1400)
  }));

  const response = await fetch(`${AI_BASE_URL.replace(/\/$/, "")}/chat/completions`, {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      Authorization: `Bearer ${AI_API_KEY}`
    },
    body: JSON.stringify({
      model: AI_MODEL,
      temperature: 0.1,
      response_format: { type: "json_object" },
      messages: [
        {
          role: "system",
          content: [
            "你是一名资深游戏客户端主程，负责评估功能开发优先级。",
            "请根据客户端开发依赖、风险、核心链路、阻塞关系、UI/协议/配置依赖判断优先级。",
            "P0=核心基础/强阻塞/必须先做；P1=重要功能/主流程；P2=外围体验/低阻塞；P3=可延后。",
            "必须返回所有 featureId 的结果，不要遗漏。",
            "输出 JSON，不要解释文字。格式：{\"priorities\":[{\"featureId\":\"\",\"priority\":\"P0|P1|P2|P3\",\"reason\":\"\"}]}"
          ].join("\n")
        },
        {
          role: "user",
          content: JSON.stringify({ features: compact })
        }
      ]
    })
  });

  const raw = await response.text();
  if (!response.ok) {
    throw new Error(`DeepSeek API 请求失败：${safeDetail(raw)}`);
  }

  const completion = parseJsonPayload(raw, "DeepSeek API response");
  const parsed = parseModelJson(completion.choices?.[0]?.message?.content || "");
  sendJson(res, 200, {
    provider: activeProvider,
    model: completion.model || AI_MODEL,
    priorities: Array.isArray(parsed.priorities) ? parsed.priorities : []
  });
}

async function importDocx(req, res) {
  const buffer = await readBuffer(req, 20_000_000);
  if (!buffer.length) {
    sendJson(res, 400, { error: "docx 文件内容为空。" });
    return;
  }

  try {
    const result = await withTimeout(
      mammoth.extractRawText({ buffer }),
      DOCX_PARSE_TIMEOUT_MS,
      "docx 解析超时，请尝试拆分文档、另存为新的 .docx，或先导出为 txt/md。"
    );
    const text = String(result.value || "").trim();
    if (!text) {
      sendJson(res, 400, { error: "未能从 docx 中提取到文本内容。" });
      return;
    }

    sendJson(res, 200, {
      text,
      messages: result.messages || []
    });
  } catch (error) {
    console.error(error);
    sendJson(res, 400, { error: "docx 解析失败，请确认文件是标准 Word .docx 格式。" });
  }
}

async function createDevelopmentTask(req, res) {
  if (!AI_API_KEY) {
    sendJson(res, 500, { error: "缺少 DeepSeek API Key。请在 appkey.config.json 中填写 providers.deepseek.apiKey。" });
    return;
  }

  const body = await readJson(req);
  const feature = body.feature || {};
  if (!feature.id || !feature.title || !feature.developmentPlan) {
    sendJson(res, 400, { error: "需要先选择模块并生成 AI开发计划。" });
    return;
  }

  const projectContext = appConfig.projectContext || {};
  if (!projectContext.projectRoot) {
    sendJson(res, 400, { error: "缺少 projectContext.projectRoot 配置。" });
    return;
  }

  const task = {
    id: randomId("devtask"),
    type: "development_task",
    status: "queued",
    stage: "queued",
    message: "开发任务已创建，等待分析开发计划。",
    provider: activeProvider,
    model: AI_MODEL,
    projectRoot: resolveConfiguredPath(projectContext.projectRoot),
    featureId: feature.id,
    featureTitle: feature.title,
    createdAt: new Date().toISOString(),
    startedAt: null,
    finishedAt: null,
    appliedAt: null,
    elapsedMs: 0,
    result: null,
    error: null
  };

  initializeHarnessWorkflow(task, feature, "deepseek-draft");
  devTasks.set(task.id, task);
  saveTaskStore();
  runDevelopmentTask(task, feature, projectContext);
  sendJson(res, 202, publicDevTask(task));
}

async function createClaudeDevelopmentTask(req, res) {
  const body = await readJson(req);
  const feature = body.feature || {};
  if (!feature.id || !feature.title || !feature.developmentPlan) {
    sendJson(res, 400, { error: "需要先选择模块并生成 AI开发计划。" });
    return;
  }

  const projectContext = appConfig.projectContext || {};
  const executor = appConfig.developmentExecutor || {};
  const projectRoot = resolveConfiguredPath(executor.workDir || projectContext.projectRoot || "");
  if (!projectRoot || !fs.existsSync(projectRoot) || !fs.statSync(projectRoot).isDirectory()) {
    sendJson(res, 400, { error: "开发执行目录不存在，请检查 developmentExecutor.workDir 或 projectContext.projectRoot。" });
    return;
  }

  const task = {
    id: randomId("claudetask"),
    type: "claude_development_task",
    status: "queued",
    stage: "queued",
    message: "Claude 开发任务已创建，准备打开命令行窗口。",
    provider: "claude",
    model: "local-claude-config",
    projectRoot,
    featureId: feature.id,
    featureTitle: feature.title,
    createdAt: new Date().toISOString(),
    startedAt: null,
    finishedAt: null,
    appliedAt: null,
    elapsedMs: 0,
    result: {
      summary: "Claude 本地开发任务",
      warnings: ["禁止执行 git commit；如需提交，由用户手动处理。"],
      proposedChanges: [],
      developmentPlan: feature.developmentPlan || ""
    },
    executor: null,
    error: null
  };

  initializeHarnessWorkflow(task, feature, "claude-executor");
  devTasks.set(task.id, task);
  saveTaskStore();
  await launchClaudeTask(task, feature, executor);
  sendJson(res, 202, publicDevTask(task));
}

function listDevelopmentTasks(res) {
  sendJson(res, 200, { tasks: [...devTasks.values()].map(publicDevTask) });
}

function getDevelopmentTask(taskId, res) {
  const task = devTasks.get(taskId);
  if (!task) {
    sendJson(res, 404, { error: "开发任务不存在或服务已重启。" });
    return;
  }
  sendJson(res, 200, publicDevTask(task));
}

async function createTaskPackage(req, res) {
  const body = await readJson(req);
  const feature = body.feature || {};
  const detailAnalysis = body.detailAnalysis || {};
  const candidateSubtasks = Array.isArray(body.candidateSubtasks) ? body.candidateSubtasks : detailAnalysis.candidateSubtasks;
  if (!feature.id || !feature.title) {
    sendJson(res, 400, { error: "feature.id 和 feature.title 不能为空。" });
    return;
  }
  if (!Array.isArray(candidateSubtasks) || candidateSubtasks.length === 0) {
    sendJson(res, 400, { error: "候选 subTask 不能为空。" });
    return;
  }

  const projectContext = appConfig.projectContext || {};
  const executor = appConfig.developmentExecutor || {};
  const projectRoot = resolveConfiguredPath(executor.workDir || projectContext.projectRoot || "");
  if (!projectRoot || !fs.existsSync(projectRoot) || !fs.statSync(projectRoot).isDirectory()) {
    sendJson(res, 400, { error: "开发执行目录不存在，请检查 developmentExecutor.workDir 或 projectContext.projectRoot。" });
    return;
  }

  const task = {
    id: randomId("packagetask"),
    type: "task_execution_package",
    status: "ready_execute",
    stage: "code-develop",
    message: "候选 subTask 已确认并写入 task-manager，等待执行开发包。",
    provider: "claude",
    model: "local-claude-config",
    projectRoot,
    featureId: feature.id,
    featureTitle: feature.title,
    createdAt: new Date().toISOString(),
    startedAt: null,
    finishedAt: null,
    appliedAt: null,
    elapsedMs: 0,
    result: {
      summary: detailAnalysis.summary || "",
      detailAnalysis,
      candidateSubtasks,
      proposedChanges: [],
      developmentPlan: buildPackageExecutionPlan(feature, detailAnalysis, candidateSubtasks)
    },
    executionMode: "package-develop-then-review",
    checker: null,
    executor: null,
    error: null
  };

  const confirmedReport = writeDetailAnalysisReport(task, feature, detailAnalysis);
  task.result.detailAnalysis = { ...detailAnalysis, reportPath: confirmedReport.reportPath, reportUrl: confirmedReport.reportUrl };
  task.harness = task.harness || null;

  initializeHarnessWorkflow(task, feature, "task-executor");
  task.harness.artifacts.push(confirmedReport.reportPath);
  task.harness.subtasks = [
    task.harness.subtasks.find((item) => item.unitType === "requirement-review"),
    {
      id: `${task.id}:requirement-detail`,
      title: "requirement-detail",
      unitType: "requirement-detail",
      status: "done",
      canAutoAdvance: true,
      confirmedAt: detailAnalysis.confirmedAt || new Date().toISOString(),
      artifacts: detailAnalysis.reportPath ? [detailAnalysis.reportPath] : []
    },
    ...candidateSubtasks.map((item, index) => ({
      id: `${task.id}:${item.id || `work-${index + 1}`}`,
      title: item.title || `开发任务 ${index + 1}`,
      unitType: "code-develop",
      status: "pending",
      order: index + 1,
      objective: item.objective || "",
      acceptance: Array.isArray(item.acceptance) ? item.acceptance : [],
      constraints: Array.isArray(item.constraints) ? item.constraints : [],
      artifacts: []
    })),
    {
      id: `${task.id}:checker`,
      title: "独立 checker 整体检视",
      unitType: "code-review",
      status: "pending",
      canAutoAdvance: false,
      artifacts: []
    },
    task.harness.subtasks.find((item) => item.unitType === "delivery-test")
  ].filter(Boolean);
  advanceHarnessToNextWorkItem(task);
  updateHarnessStep(task, "requirement-review", "done", { confirmedAt: detailAnalysis.confirmedAt || new Date().toISOString() });
  updateHarnessStep(task, "requirement-detail", "done", { confirmedAt: detailAnalysis.confirmedAt || new Date().toISOString(), questionCount: detailAnalysis.confirmationQuestions?.length || 0 });
  advanceHarnessToNextWorkItem(task);
  recordTaskEvent(task, "candidate_subtasks_confirmed", "Candidate subTasks confirmed and written to task-manager.", { count: candidateSubtasks.length });
  syncTaskPackageToEmbeddedHarness(task, feature, detailAnalysis, candidateSubtasks);
  devTasks.set(task.id, task);
  saveTaskStore();
  sendJson(res, 201, publicDevTask(task));
}

async function runDevelopmentTask(task, feature, projectContext) {
  try {
    updateDevTask(task, "running", "scanning_project", "正在根据开发计划筛选项目文件。");
    const context = buildProjectContext(feature, projectContext);

    updateDevTask(task, "running", "generating_changes", `已筛选 ${context.candidateFiles.length} 个候选文件，正在生成变更草案。`);
    const result = await callDeepSeekDevelopmentChanges(feature, context);
    result.proposedChanges = normalizeProposedChanges(result.proposedChanges, task.projectRoot);

    task.result = result;
    updateDevTask(task, "waiting_confirm", "waiting_confirm", `已生成 ${result.proposedChanges.length} 个文件变更草案，等待人工确认应用。`);
    task.finishedAt = new Date().toISOString();
    task.elapsedMs = elapsedMs(task);
    saveTaskStore();
  } catch (error) {
    console.error(error);
    task.error = error.message || "开发任务失败。";
    updateDevTask(task, "failed", "failed", task.error);
    task.finishedAt = new Date().toISOString();
    task.elapsedMs = elapsedMs(task);
    saveTaskStore();
  }
}

async function callDeepSeekDevelopmentChanges(feature, context) {
  const response = await fetch(`${AI_BASE_URL.replace(/\/$/, "")}/chat/completions`, {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      Authorization: `Bearer ${AI_API_KEY}`
    },
    body: JSON.stringify({
      model: AI_MODEL,
      temperature: AI_TEMPERATURE,
      response_format: { type: "json_object" },
      messages: [
        {
          role: "system",
          content: buildDevelopmentSystemPrompt()
        },
        {
          role: "user",
          content: JSON.stringify({ feature, context })
        }
      ]
    })
  });

  const raw = await response.text();
  if (!response.ok) {
    throw new Error(`DeepSeek API 请求失败：${safeDetail(raw)}`);
  }

  const completion = parseJsonPayload(raw, "DeepSeek API response");
  const parsed = parseModelJson(completion.choices?.[0]?.message?.content || "");
  const checkerStatus = task.checker ? readClaudeStatus(task.checker.statusPath) : null;
  if (task.type === "task_execution_package" && checkerStatus?.status) {
    if (checkerStatus.status === "done" && task.status !== "delivery-test" && task.status !== "done") {
      task.deliveredAt = checkerStatus.updatedAt || new Date().toISOString();
      updateHarnessStep(task, "code-review", "done", { checkerStatus });
      updateHarnessStep(task, "delivery-test", "in_progress", { deliveredAt: task.deliveredAt });
      updateDevTask(task, "delivery-test", "delivery-test", "检查通过，等待交付验收。");
    } else if (checkerStatus.status === "failed") {
      updateHarnessStep(task, "code-review", "blocked", { checkerStatus });
      updateDevTask(task, "needs_fix", "checker", checkerStatus.message || "Checker failed. Needs follow-up fix.");
    }
  }
  return {
    provider: activeProvider,
    model: completion.model || AI_MODEL,
    summary: stringValue(parsed.summary),
    warnings: stringList(parsed.warnings),
    proposedChanges: Array.isArray(parsed.proposedChanges) ? parsed.proposedChanges : []
  };
}

function buildDevelopmentSystemPrompt() {
  return [
    "你是一名资深 Unity/Lua 游戏客户端工程师，正在根据已审核的开发计划生成可人工审核的文件变更草案。",
    "必须只输出 JSON 对象，不要输出解释文字，不要输出 Markdown code fence。",
    "只能基于提供的候选文件内容和开发计划提出变更，不要假装读过未提供文件。",
    "禁止修改框架基类、自动生成文件、CSV 自动生成数据、ProtoBinary、Main.lua、GameGlobal.lua，除非开发计划明确要求且必须在 warnings 中说明风险。",
    "不要删除文件。允许 action 只有 create 或 update。",
    "update 必须返回目标文件的完整新内容 fullContent，不要返回片段。",
    "如果上下文不足以安全修改某文件，不要生成该文件变更，放入 warnings。",
    "返回格式：{\"summary\":\"\",\"warnings\":[],\"proposedChanges\":[{\"path\":\"相对 projectRoot 的路径\",\"action\":\"create|update\",\"reason\":\"\",\"fullContent\":\"完整文件内容\"}]}"
  ].join("\n");
}

function normalizeProposedChanges(changes, projectRoot) {
  const result = [];
  for (const change of changes) {
    const action = stringValue(change.action);
    const relativePath = normalizeRelativeProjectPath(change.path);
    if (!relativePath || !["create", "update"].includes(action)) continue;

    const fullPath = resolveInsideProject(projectRoot, relativePath);
    const exists = fs.existsSync(fullPath);
    const originalContent = exists && fs.statSync(fullPath).isFile() ? fs.readFileSync(fullPath, "utf8") : "";
    result.push({
      path: relativePath,
      action,
      reason: stringValue(change.reason),
      fullContent: typeof change.fullContent === "string" ? change.fullContent : "",
      originalHash: exists ? sha256(originalContent) : null,
      exists,
      status: "pending"
    });
  }
  return result.slice(0, 12);
}

async function applyDevelopmentTask(taskId, res) {
  const task = devTasks.get(taskId);
  if (!task) {
    sendJson(res, 404, { error: "开发任务不存在或服务已重启。" });
    return;
  }
  if (task.status !== "waiting_confirm") {
    sendJson(res, 400, { error: "开发任务当前状态不可应用。" });
    return;
  }

  const changes = task.result?.proposedChanges || [];
  if (changes.length === 0) {
    sendJson(res, 400, { error: "没有可应用的文件变更。" });
    return;
  }

  try {
    updateDevTask(task, "applying", "applying", "正在应用文件变更。");
    const applied = [];
    for (const change of changes) {
      validateChangeBeforeApply(task.projectRoot, change);
    }
    for (const change of changes) {
      applySingleChange(task.projectRoot, change);
      change.status = "applied";
      applied.push(change.path);
    }
    task.appliedAt = new Date().toISOString();
    task.deliveredAt = new Date().toISOString();
    task.finishedAt = null;
    updateHarnessStep(task, "code-develop", "done", { appliedFiles: applied });
    updateHarnessStep(task, "delivery-test", "in_progress", { deliveredAt: task.deliveredAt });
    updateDevTask(task, "done", "done", `已应用 ${applied.length} 个文件变更。`);
    updateDevTask(task, "delivery-test", "delivery-test", `已应用 ${applied.length} 个文件变更，等待交付验收。`);
    sendJson(res, 200, publicDevTask(task));
  } catch (error) {
    task.error = error.message || "应用变更失败。";
    updateDevTask(task, "conflict", "conflict", task.error);
    sendJson(res, 409, publicDevTask(task));
  }
}

function acceptDeliveryTask(taskId, res) {
  const task = devTasks.get(taskId);
  if (!task) {
    sendJson(res, 404, { error: "Development task not found." });
    return;
  }
  if (task.status !== "delivery-test") {
    sendJson(res, 400, { error: "Only delivery-test tasks can be accepted." });
    return;
  }
  task.acceptedAt = new Date().toISOString();
  updateHarnessStep(task, "delivery-test", "done", { acceptedAt: task.acceptedAt });
  updateDevTask(task, "done", "done", "Delivery test accepted. Task closed.");
  task.finishedAt = task.acceptedAt;
  task.elapsedMs = elapsedMs(task);
  saveTaskStore();
  sendJson(res, 200, publicDevTask(task));
}

async function rejectDeliveryTask(taskId, req, res) {
  const task = devTasks.get(taskId);
  if (!task) {
    sendJson(res, 404, { error: "Development task not found." });
    return;
  }
  if (task.status !== "delivery-test") {
    sendJson(res, 400, { error: "Only delivery-test tasks can be rejected." });
    return;
  }
  const body = await readJson(req).catch(() => ({}));
  const reason = String(body.reason || "").trim();
  task.rejectedAt = new Date().toISOString();
  task.finishedAt = null;
  updateHarnessStep(task, "delivery-test", "blocked", { rejectedAt: task.rejectedAt, reason });
  updateHarnessStep(task, "code-develop", "pending", { reason });
  updateDevTask(task, "needs_fix", "delivery-test", reason || "Delivery test rejected. Create or run a follow-up fix task.");
  saveTaskStore();
  sendJson(res, 200, publicDevTask(task));
}

async function openClaudeForDevelopmentTask(taskId, res) {
  const task = devTasks.get(taskId);
  if (!task) {
    sendJson(res, 404, { error: "开发任务不存在或服务已重启。" });
    return;
  }
  if (!task.featureId) {
    sendJson(res, 400, { error: "开发任务缺少 featureId。" });
    return;
  }

  const executor = appConfig.developmentExecutor || {};
  const feature = {
    id: task.featureId,
    title: task.featureTitle,
    developmentPlan: task.result?.developmentPlan || task.developmentPlan || task.result?.summary || task.message || ""
  };
  await launchClaudeTask(task, feature, executor);
  sendJson(res, 200, publicDevTask(task));
}

async function executeTaskPackage(taskId, res) {
  const task = devTasks.get(taskId);
  if (!task) {
    sendJson(res, 404, { error: "开发任务不存在或服务已重启。" });
    return;
  }
  if (task.status === "package_running" || task.status === "claude_running") {
    task.message = "开发包已经在执行中，请查看已打开的 Claude 交互窗口。";
    saveTaskStore();
    sendJson(res, 200, publicDevTask(task));
    return;
  }
  if (["checker_pending", "checker_running", "delivery-test", "done"].includes(task.status)) {
    task.message = `开发包已执行过，当前状态：${task.status}。`;
    saveTaskStore();
    sendJson(res, 200, publicDevTask(task));
    return;
  }
  if (task.status !== "ready_execute" && task.status !== "needs_fix") {
    sendJson(res, 400, { error: "只有 ready_execute 或 needs_fix 状态的任务包可以执行。" });
    return;
  }
  const executor = appConfig.developmentExecutor || {};
  const feature = {
    id: task.featureId,
    title: task.featureTitle,
    developmentPlan: task.result?.developmentPlan || ""
  };
  await launchClaudeTask(task, feature, executor);
  updateDevTask(task, "package_running", "task-executor", "task-executor 正在按 subTask 顺序开发。");
  sendJson(res, 200, publicDevTask(task));
}

async function completeCurrentSubtask(taskId, req, res) {
  const task = devTasks.get(taskId);
  if (!task) {
    sendJson(res, 404, { error: "开发任务不存在或服务已重启。" });
    return;
  }
  const body = await readJson(req);
  const note = stringValue(body.note);
  const currentBeforeComplete = advanceHarnessToNextWorkItem(task);
  const nativeSubtaskId = currentBeforeComplete?.nativeSubtaskId || currentBeforeComplete?.native?.subtaskId || "";
  const completed = completeCurrentHarnessWorkItem(task, { note });
  if (nativeSubtaskId) {
    syncEmbeddedHarnessSubtaskComplete(task, nativeSubtaskId, { note });
  }
  if (!completed && !advanceHarnessToNextWorkItem(task)) {
    updateDevTask(task, "checker_pending", "checker", "所有 code-develop subTask 已完成，等待独立检查。");
  } else {
    updateDevTask(task, "ready_execute", "code-develop", "当前 subTask 已完成，等待执行下一项。");
  }
  saveTaskStore();
  sendJson(res, 200, publicDevTask(task));
}

async function completeSpecificSubtask(taskId, encodedSubtaskId, req, res) {
  const task = devTasks.get(taskId);
  if (!task) {
    sendJson(res, 404, { error: "开发任务不存在或服务已重启。" });
    return;
  }
  const body = await readJson(req).catch(() => ({}));
  const subtaskId = decodeURIComponent(encodedSubtaskId);
  const note = stringValue(body.note);
  const completed = completeHarnessWorkItemById(task, subtaskId, { note });
  if (!completed) {
    sendJson(res, 404, { error: "子任务不存在，或不是 code-develop 子任务。" });
    return;
  }
  const nativeSubtaskId = completed.nativeSubtaskId || completed.native?.subtaskId || "";
  if (nativeSubtaskId) {
    syncEmbeddedHarnessSubtaskComplete(task, nativeSubtaskId, { note });
  }
  if (!advanceHarnessToNextWorkItem(task)) {
    updateDevTask(task, "checker_pending", "checker", "所有 code-develop subTask 已完成，等待独立检查。");
  } else {
    updateDevTask(task, "ready_execute", "code-develop", `已完成：${completed.title || completed.id}。`);
  }
  saveTaskStore();
  sendJson(res, 200, publicDevTask(task));
}

async function runCheckerForTask(taskId, res) {
  const task = devTasks.get(taskId);
  if (!task) {
    sendJson(res, 404, { error: "开发任务不存在或服务已重启。" });
    return;
  }
  if (task.status !== "checker_pending") {
    sendJson(res, 400, { error: "只有 checker_pending 状态的任务可以启动独立检查。" });
    return;
  }
  const executor = appConfig.developmentExecutor || {};
  const runDir = resolveConfiguredPath(executor.runDir || "dev-runs");
  fs.mkdirSync(runDir, { recursive: true });
  const checkerId = `${task.id}_checker`;
  const promptPath = path.join(runDir, `${checkerId}.prompt.md`);
  const logPath = path.join(runDir, `${checkerId}.log.txt`);
  const statusPath = path.join(runDir, `${checkerId}.status.json`);
  const progressPath = path.join(runDir, `${checkerId}.progress.md`);
  const batPath = path.join(runDir, `${checkerId}.bat`);
  const workDir = resolveConfiguredPath(executor.workDir || task.projectRoot);
  const claudeCommand = executor.claudeCommand || "claude";
  fs.writeFileSync(promptPath, buildCheckerPrompt(task, workDir, progressPath), "utf8");
  fs.writeFileSync(logPath, `[${new Date().toISOString()}] Checker task ${checkerId} created.\n`, "utf8");
  writeClaudeStatus(statusPath, { status: "starting", message: "Checker window created.", updatedAt: new Date().toISOString() });
  fs.writeFileSync(batPath, buildClaudeBat({ workDir, promptPath, logPath, statusPath, claudeCommand, promptMode: executor.promptMode || "print" }), "utf8");
  task.checker = { command: claudeCommand, workDir, promptPath, logPath, statusPath, progressPath, batPath, launchedAt: new Date().toISOString() };
  updateHarnessStep(task, "code-review", "in_progress", { artifacts: [promptPath, logPath, statusPath, progressPath, batPath] });
  updateDevTask(task, "checker_running", "checker", "独立 checker 正在整体检视。");
  if (executor.openWindow === false) {
    childProcess.spawn("cmd.exe", ["/c", batPath], { cwd: workDir, detached: true, stdio: "ignore" }).unref();
  } else {
    startVisibleCommandWindow(batPath, workDir);
  }
  sendJson(res, 200, publicDevTask(task));
}

function buildPackageExecutionPlan(feature, detailAnalysis, candidateSubtasks) {
  const lines = [
    `# task-executor 开发包：${feature.title}`,
    "",
    "## 执行模式",
    "package-develop-then-review",
    "",
    "## 功能块责任边界",
    feature.responsibility || feature.clientSummary || "",
    "",
    "## 来源追踪",
    ...(Array.isArray(feature.sourceRefs) ? feature.sourceRefs.map((item) => `- ${item}`) : []),
    "",
    "## 细粒度目标实现",
    detailAnalysis.targetImplementation || detailAnalysis.implementationPlan || detailAnalysis.summary || "",
    "",
    "## 当前进度与差距",
    ...(Array.isArray(detailAnalysis.currentProgress) ? detailAnalysis.currentProgress.map((item) => `- ${item}`) : []),
    ...(Array.isArray(detailAnalysis.gapCheck) ? detailAnalysis.gapCheck.map((item) => `- ${item}`) : []),
    "",
    "## 已确认口径",
    ...(detailAnalysis.confirmationQuestions || []).map((item, index) => `${index + 1}. ${item.question}\n   推荐/确认：${item.confirmedAnswer || item.recommended || "按现有项目约定处理"}`),
    "",
    "## 顺序开发 subTask",
    ...candidateSubtasks.map((item, index) => [
      `### ${index + 1}. ${item.title}`,
      item.objective || "",
      "验收：",
      ...(Array.isArray(item.acceptance) ? item.acceptance.map((entry) => `- ${entry}`) : []),
      "约束：",
      ...(Array.isArray(item.constraints) ? item.constraints.map((entry) => `- ${entry}`) : [])
    ].join("\n")),
    "",
    "## 执行要求",
    "- 只实现本开发包中已确认的候选 subTask，不重新扩大或改写需求范围。",
    "- 按 subTask 顺序逐项开发；每完成一项，在进度文件中记录 subTask 标题、修改文件、验证方式和结果。",
    "- 优先沿用项目现有架构、命名、事件、协议和配置读取方式；不引入无关重构。",
    "- 遇到协议、配置、资源或业务口径仍不明确时，停止相关项并记录 NEEDS_CONTEXT，不要猜测实现。",
    "- 输出最终状态：DONE、DONE_WITH_CONCERNS、NEEDS_CONTEXT 或 BLOCKED。",
    "- 全部开发完成后停在开发结果，不自行判定验收通过；后续会启动独立 checker 和 delivery-test。"
  ];
  return lines.join("\n");
}

function buildCheckerPrompt(task, workDir, progressPath) {
  return [
    `# 独立 checker 整体检视：${task.featureTitle}`,
    "",
    `项目目录：${workDir}`,
    `任务 ID：${task.id}`,
    `开发进度文件：${progressPath}`,
    "",
    "## 检视边界",
    "- 只做整体检视，不直接修改业务代码。",
    "- 对照粗拆功能块、细粒度分析、已确认口径、候选 subTask、实际代码改动和可运行检查。",
    "- 检查每个 subTask 是否有对应实现、是否超范围改动、是否遗漏协议/配置/资源/状态流转/异常态。",
    "- 如果发现缺口，输出明确 gaps、影响、建议修复项和应退回的 subTask。",
    "- 如果通过，说明通过理由、覆盖的 subTask、已运行验证和建议的 delivery-test 验收点。",
    "",
    "## 开发包",
    task.result?.developmentPlan || "",
    "",
    "## 输出要求",
    "- 结论必须是 REVIEW_PASSED、GAPS_FOUND 或 BLOCKED 三选一。",
    "- 列出检查过的文件、关键代码路径和验证命令。",
    "- 列出每个 subTask 的检查结果。",
    "- 列出未覆盖风险和 delivery-test 建议验收点。"
  ].join("\n");
}

async function launchClaudeTask(task, feature, executor) {
  const runDir = resolveConfiguredPath(executor.runDir || "dev-runs");
  fs.mkdirSync(runDir, { recursive: true });
  const currentWorkItem = advanceHarnessToNextWorkItem(task);

  const promptPath = path.join(runDir, `${task.id}.prompt.md`);
  const logPath = path.join(runDir, `${task.id}.log.txt`);
  const statusPath = path.join(runDir, `${task.id}.status.json`);
  const progressPath = path.join(runDir, `${task.id}.progress.md`);
  const batPath = path.join(runDir, `${task.id}.bat`);
  const workDir = resolveConfiguredPath(executor.workDir || task.projectRoot);
  const claudeCommand = executor.claudeCommand || "claude";
  const prompt = buildClaudeDevelopmentPrompt(feature, task, workDir, progressPath, currentWorkItem);

  fs.writeFileSync(promptPath, prompt, "utf8");
  fs.writeFileSync(logPath, `[${new Date().toISOString()}] Claude task ${task.id} created.\n`, "utf8");
  writeClaudeStatus(statusPath, { status: "starting", message: "Claude window created.", updatedAt: new Date().toISOString() });
  fs.writeFileSync(batPath, buildClaudeBat({ workDir, promptPath, logPath, statusPath, claudeCommand, promptMode: executor.promptMode || "print" }), "utf8");

  task.executor = {
    command: claudeCommand,
    workDir,
    promptPath,
    logPath,
    statusPath,
    progressPath,
    batPath,
    openWindow: executor.openWindow !== false,
    launchedAt: new Date().toISOString()
  };
  if (currentWorkItem) {
    currentWorkItem.status = "in_progress";
    currentWorkItem.updatedAt = new Date().toISOString();
    currentWorkItem.artifacts = [...(currentWorkItem.artifacts || []), promptPath, logPath, statusPath, progressPath, batPath];
    task.harness.currentSubtaskId = currentWorkItem.id;
    task.harness.currentSubtaskIndex = currentWorkItem.order || 0;
    task.harness.phase = "code-develop";
    recordTaskEvent(task, "subtask_started", `Started ${currentWorkItem.title}`, { subtaskId: currentWorkItem.id });
  }
  updateDevTask(task, "claude_running", "claude_interactive", "已打开 Claude 交互窗口，可在窗口内持续对话并掌控进度。");

  if (executor.openWindow === false) {
    childProcess.spawn("cmd.exe", ["/c", batPath], { cwd: workDir, detached: true, stdio: "ignore" }).unref();
  } else {
    startVisibleCommandWindow(batPath, workDir);
  }
}

function startVisibleCommandWindow(batPath, workDir) {
  childProcess.spawn("cmd.exe", ["/c", "start", "", "/D", workDir, batPath], {
    cwd: workDir,
    detached: true,
    stdio: "ignore",
    windowsHide: false
  }).unref();
}

function buildClaudeDevelopmentPrompt(feature, task, workDir, progressPath, currentWorkItem) {
  const allWorkItems = getHarnessCodeDevelopItems(task);
  const completedWorkItems = allWorkItems.filter((item) => item.status === "done");
  const pendingWorkItems = allWorkItems.filter((item) => !["done", "blocked"].includes(item.status));
  return [
    `# Claude 开发任务：${feature.title}`,
    "",
    `项目目录：${workDir}`,
    `任务 ID：${task.id}`,
    `进度文件：${progressPath}`,
    `当前 subTask：${currentWorkItem ? `${currentWorkItem.order || ""} ${currentWorkItem.title}` : "无待执行 subTask"}`,
    "",
    "## 强约束",
    "- 可以读取和修改项目目录内与本任务相关的文件。",
    "- 禁止执行 git commit、git push、git reset --hard、git checkout --、删除分支等 Git 破坏性/提交操作。",
    "- 如果需要 git diff/status 可以读取，但不能提交。",
    "- 修改前先理解现有 Lua/C# 项目规则，优先遵循项目既有模式。",
    "- 如遇不确定协议、配置字段或资源命名，先记录 TODO/需要确认，不要编造。",
    "- 本次只执行“当前 subTask”，不要顺手实现后续 pending subTask。",
    "- 当前 subTask 完成后停止，输出修改文件、实现摘要、未完成事项、建议验证步骤，并等待用户回到网页标记完成后再继续下一项。",
    "- 必须把实施进度持续写入“进度文件”。",
    "- 开始工作前先读取进度文件；如果已有内容，必须从上次记录的位置继续，不要从头重复执行。",
    "- 每完成一个小步骤，都追加记录：时间、已完成内容、当前文件、下一步计划、阻塞问题。",
    "- 如果窗口异常关闭，下一次重新打开同一任务时，应根据进度文件恢复上下文。",
    "- task-manager 状态以本 prompt 中的当前 subTask 为准；不要自行从第一个 subTask 重来。",
    "",
    "## 进度文件格式",
    "```md",
    "# 开发进度",
    "- 当前阶段：",
    "- 已完成：",
    "- 正在处理：",
    "- 下一步：",
    "- 阻塞/待确认：",
    "- 已修改文件：",
    "```",
    "",
    "## 功能模块",
    `- featureId: ${feature.id}`,
    `- title: ${feature.title}`,
    "",
    "## AI开发计划",
    feature.developmentPlan || "当前模块没有开发计划内容。",
    "",
    "## task-manager 状态",
    `- 已完成 subTask：${completedWorkItems.length}`,
    ...completedWorkItems.map((item) => `  - [done] ${item.order || ""}. ${item.title}`),
    `- 待执行 subTask：${pendingWorkItems.length}`,
    ...pendingWorkItems.map((item) => `  - [${item.status || "pending"}] ${item.order || ""}. ${item.title}`),
    "",
    "## 当前 subTask",
    currentWorkItem ? [
      `- id: ${currentWorkItem.id}`,
      `- order: ${currentWorkItem.order || ""}`,
      `- title: ${currentWorkItem.title}`,
      `- objective: ${currentWorkItem.objective || ""}`,
      `- constraints: ${(currentWorkItem.constraints || []).join("；") || "无"}`,
      `- acceptance: ${(currentWorkItem.acceptance || []).join("；") || "无"}`
    ].join("\n") : "没有 pending 或 needs_fix 的 code-develop subTask。请不要修改代码，回到网页检查任务状态。",
    "",
    "## 执行要求",
    "请只按当前 subTask 进行实现。优先小步修改，保持可 review。"
  ].join("\n");
}

function buildClaudeBat({ workDir, promptPath, logPath, statusPath, claudeCommand, promptMode }) {
  const escapedCommand = escapePowerShell(claudeCommand);
  const escapedWorkDir = escapePowerShell(workDir);
  const escapedPromptPath = escapePowerShell(promptPath);
  const escapedLogPath = escapePowerShell(logPath);
  const escapedStatusPath = escapePowerShell(statusPath);
  const statusRunning = `Set-Content -LiteralPath '${escapedStatusPath}' -Encoding UTF8 -Value (@{status='interactive';message='Claude interactive window is open';updatedAt=(Get-Date).ToString('o');workDir='${escapedWorkDir}'} | ConvertTo-Json -Compress)`;
  const statusFinished = `Set-Content -LiteralPath '${escapedStatusPath}' -Encoding UTF8 -Value (@{status=$state;message=('Claude exited with code ' + $code);exitCode=$code;updatedAt=(Get-Date).ToString('o');workDir='${escapedWorkDir}'} | ConvertTo-Json -Compress)`;
  const initialPrompt = `Please read and execute this local development task prompt file: ${escapedPromptPath}. Only work on the current subTask specified in that prompt. When the current subTask is complete, stop and wait for me to mark it complete in the web page.`;
  const psCommand = [
    `$ErrorActionPreference = 'Continue'`,
    `[Console]::OutputEncoding = [System.Text.Encoding]::UTF8`,
    `$OutputEncoding = [System.Text.Encoding]::UTF8`,
    `Set-Location -LiteralPath '${escapedWorkDir}'`,
    statusRunning,
    `$commonArgs = @('--permission-mode','bypassPermissions','--disallowedTools','Bash(git commit*)','Bash(git push*)','Bash(git reset*)','Bash(git checkout*)')`,
    `Set-Clipboard -Value '${escapePowerShell(initialPrompt)}'`,
    `$targetPid = $PID`,
    "`$autoSubmit = \"Start-Sleep -Seconds 5; `$wshell = New-Object -ComObject WScript.Shell; for (`$i = 0; `$i -lt 10; `$i++) { if (`$wshell.AppActivate($targetPid)) { break }; Start-Sleep -Milliseconds 500 }; Start-Sleep -Milliseconds 500; `$wshell.SendKeys('^v'); Start-Sleep -Milliseconds 300; `$wshell.SendKeys('{ENTER}')\"",
    `Start-Process -WindowStyle Hidden powershell -ArgumentList @('-NoProfile','-ExecutionPolicy','Bypass','-Command',$autoSubmit) | Out-Null`,
    `Start-Transcript -LiteralPath '${escapedLogPath}' -Append | Out-Null`,
    `Write-Host 'Claude interactive mode is starting.'`,
    `Write-Host 'Initial task message has been copied to clipboard.'`,
    `Write-Host 'The task message will be submitted automatically. If it is not, press Ctrl+V then Enter in this window.'`,
    `Write-Host 'Prompt file: ${escapedPromptPath}'`,
    `Write-Host ''`,
    `& '${escapedCommand}' @commonArgs`,
    `$code = if ($LASTEXITCODE -ne $null) { $LASTEXITCODE } else { 0 }`,
    `Stop-Transcript | Out-Null`,
    `$state = if ($code -eq 0) { 'done' } else { 'failed' }`,
    statusFinished,
    `Write-Host ''`,
    `Write-Host ('Claude interactive session ended with code ' + $code)`,
    `Write-Host 'Press any key to close this window.'`,
    `$null = $Host.UI.RawUI.ReadKey('NoEcho,IncludeKeyDown')`
  ].join("; ");
  return [
    "@echo off",
    "chcp 65001 >nul",
    `title Claude Dev Task`,
    `echo Claude development task started.`,
    `echo WorkDir: ${workDir}`,
    `echo Prompt: ${promptPath}`,
    `echo Log: ${logPath}`,
    `echo Status: ${statusPath}`,
    "echo.",
    `cd /d "${workDir}"`,
    `powershell -NoProfile -ExecutionPolicy Bypass -Command "${psCommand.replace(/"/g, '\\"')}"`,
    ""
  ].join("\r\n");
}

function escapePowerShell(value) {
  return String(value).replace(/'/g, "''");
}

function resolveConfiguredPath(value, baseDir = rootDir) {
  if (!value) return "";
  return path.isAbsolute(value) ? path.resolve(value) : path.resolve(baseDir, value);
}

function getEmbeddedHarnessConfig() {
  const harnessConfig = appConfig.harness || {};
  if (harnessConfig.enabled === false) return null;
  const harnessRoot = resolveConfiguredPath(harnessConfig.root || "harness");
  const cliPath = path.join(harnessRoot, "skills", "task-manager", "src", "cli.py");
  const dataDir = resolveConfiguredPath(harnessConfig.dataDir || path.join("data", "ny-harness"));
  return {
    root: harnessRoot,
    cliPath,
    pythonCommand: harnessConfig.pythonCommand || "python",
    dataDir,
    dbPath: resolveConfiguredPath(harnessConfig.dbPath || path.join(dataDir, "tasks.db")),
    tempDir: resolveConfiguredPath(harnessConfig.tempDir || path.join(dataDir, "tmp")),
    outputDir: resolveConfiguredPath(harnessConfig.outputDir || path.join("data", "ny-harness-output"))
  };
}

function runEmbeddedHarnessCli(args) {
  const config = getEmbeddedHarnessConfig();
  if (!config) {
    return { skipped: true, reason: "Embedded harness is disabled." };
  }
  if (!fs.existsSync(config.cliPath)) {
    throw new Error(`Embedded harness task-manager CLI not found: ${config.cliPath}`);
  }
  fs.mkdirSync(path.dirname(config.dbPath), { recursive: true });
  fs.mkdirSync(config.tempDir, { recursive: true });

  const result = childProcess.spawnSync(
    config.pythonCommand,
    [config.cliPath, "--db-path", config.dbPath, ...args],
    {
      cwd: rootDir,
      encoding: "utf8",
      windowsHide: true,
      maxBuffer: 1024 * 1024 * 10,
      env: { ...process.env, PYTHONIOENCODING: "utf-8" }
    }
  );
  if (result.error) throw result.error;
  if (result.status !== 0) {
    const stderr = String(result.stderr || "").trim();
    const stdout = String(result.stdout || "").trim();
    throw new Error(`Embedded harness CLI failed (${result.status}): ${stderr || stdout || "no output"}`);
  }
  const stdout = String(result.stdout || "").trim();
  let json = null;
  if (stdout) {
    try {
      json = JSON.parse(stdout);
    } catch {
      json = null;
    }
  }
  return { stdout, stderr: String(result.stderr || ""), json, config };
}

function writeEmbeddedHarnessTempFile(prefix, content) {
  const config = getEmbeddedHarnessConfig();
  if (!config) throw new Error("Embedded harness is disabled.");
  fs.mkdirSync(config.tempDir, { recursive: true });
  const fileName = `${prefix}_${Date.now()}_${crypto.randomBytes(4).toString("hex")}.md`;
  const filePath = path.join(config.tempDir, fileName);
  fs.writeFileSync(filePath, String(content || ""), "utf8");
  return filePath;
}

function syncTaskPackageToEmbeddedHarness(task, feature, detailAnalysis, candidateSubtasks) {
  const config = getEmbeddedHarnessConfig();
  if (!config) return;

  try {
    const objectivePath = writeEmbeddedHarnessTempFile("task_objective", buildEmbeddedHarnessTaskObjective(task, feature, detailAnalysis));
    const metadata = {
      source: "DevelopmentPlan",
      localTaskId: task.id,
      featureId: feature.id,
      featureTitle: feature.title
    };
    const created = runEmbeddedHarnessCli([
      "create",
      "--objective-file", objectivePath,
      "--project", "Client",
      "--title", feature.title,
      "--project-path", task.projectRoot || "",
      "--metadata", JSON.stringify(metadata)
    ]);
    const nativeTaskId = created.json?.task_id;
    if (!nativeTaskId) {
      throw new Error(`Embedded harness create did not return task_id. Output: ${created.stdout || "empty"}`);
    }

    const nativeSubtasks = [];
    candidateSubtasks.forEach((item, index) => {
      const subtaskObjectivePath = writeEmbeddedHarnessTempFile(`subtask_${index + 1}`, buildEmbeddedHarnessSubtaskObjective(item, index));
      const added = runEmbeddedHarnessCli([
        "add-subtask",
        nativeTaskId,
        "--objective-file", subtaskObjectivePath,
        "--title", item.title || `开发子任务 ${index + 1}`,
        "--unit-type", "code-develop",
        "--acceptance", normalizeAcceptanceText(item.acceptance),
        "--order", String(index + 1),
        "--metadata", JSON.stringify({ source: "DevelopmentPlan", localTaskId: task.id, localSubtaskId: item.id || `work-${index + 1}` })
      ]);
      const nativeSubtaskId = added.json?.subtask_id || "";
      nativeSubtasks.push({ localId: item.id || `work-${index + 1}`, nativeSubtaskId });
      const localStep = task.harness.subtasks.find((step) => step.unitType === "code-develop" && Number(step.order) === index + 1);
      if (localStep && nativeSubtaskId) {
        localStep.nativeSubtaskId = nativeSubtaskId;
        localStep.native = { taskId: nativeTaskId, subtaskId: nativeSubtaskId };
      }
    });

    if (created.json.current_subtask_id) {
      syncEmbeddedHarnessSubtaskComplete(task, created.json.current_subtask_id, { autoCompleted: true, reason: "Requirement detail was confirmed in web UI." });
    }

    task.harness.native = {
      taskId: nativeTaskId,
      dbPath: config.dbPath,
      root: config.root,
      cliPath: config.cliPath,
      syncedAt: new Date().toISOString(),
      subtasks: nativeSubtasks
    };
    recordTaskEvent(task, "native_harness_synced", "Task package synced to embedded ny-harness task-manager.", { nativeTaskId, subtaskCount: nativeSubtasks.length });
  } catch (error) {
    task.harness.nativeSyncError = error.message || String(error);
    recordTaskEvent(task, "native_harness_sync_failed", task.harness.nativeSyncError, {});
  }
}

function syncEmbeddedHarnessSubtaskComplete(task, nativeSubtaskId, payload = {}) {
  try {
    const artifacts = JSON.stringify({
      source: "DevelopmentPlan",
      localTaskId: task.id,
      note: payload.note || "",
      autoCompleted: Boolean(payload.autoCompleted),
      completedAt: new Date().toISOString()
    });
    const completed = runEmbeddedHarnessCli(["complete", nativeSubtaskId, "--artifacts", artifacts]);
    recordTaskEvent(task, "native_harness_subtask_completed", "Native harness subTask completed.", { nativeSubtaskId, output: completed.json || completed.stdout });
  } catch (error) {
    recordTaskEvent(task, "native_harness_complete_failed", error.message || String(error), { nativeSubtaskId });
  }
}

function buildEmbeddedHarnessTaskObjective(task, feature, detailAnalysis) {
  return [
    `# ${feature.title || task.featureTitle}`,
    "",
    "## 本地任务",
    `- localTaskId: ${task.id}`,
    `- featureId: ${feature.id || ""}`,
    `- projectRoot: ${task.projectRoot || ""}`,
    "",
    "## 模块职责",
    feature.responsibility || feature.clientSummary || "",
    "",
    "## 开发计划",
    feature.developmentPlan || task.result?.developmentPlan || "",
    "",
    "## 细粒度分析摘要",
    detailAnalysis.summary || detailAnalysis.targetImplementation || detailAnalysis.implementationPlan || "",
    "",
    "## 已确认口径",
    ...(detailAnalysis.confirmationQuestions || []).map((item, index) => `${index + 1}. ${item.question || ""}\n   ${item.confirmedAnswer || item.recommended || ""}`)
  ].join("\n");
}

function buildEmbeddedHarnessSubtaskObjective(item, index) {
  return [
    `# ${item.title || `开发子任务 ${index + 1}`}`,
    "",
    item.objective || "",
    "",
    "## 验收标准",
    normalizeAcceptanceText(item.acceptance),
    "",
    "## 约束",
    ...(Array.isArray(item.constraints) ? item.constraints.map((entry) => `- ${entry}`) : [])
  ].join("\n");
}

function normalizeAcceptanceText(value) {
  if (Array.isArray(value)) return value.filter(Boolean).map((item) => `- ${item}`).join("\n");
  return stringValue(value);
}

function validateChangeBeforeApply(projectRoot, change) {
  if (!["create", "update"].includes(change.action)) {
    throw new Error(`不支持的变更类型：${change.action}`);
  }
  if (!change.fullContent) {
    throw new Error(`文件内容为空：${change.path}`);
  }
  const fullPath = resolveInsideProject(projectRoot, change.path);
  const exists = fs.existsSync(fullPath);
  if (change.action === "create" && exists) {
    throw new Error(`创建文件失败，文件已存在：${change.path}`);
  }
  if (change.action === "update") {
    if (!exists) throw new Error(`更新文件失败，文件不存在：${change.path}`);
    const current = fs.readFileSync(fullPath, "utf8");
    if (sha256(current) !== change.originalHash) {
      throw new Error(`文件已被外部修改，拒绝覆盖：${change.path}`);
    }
  }
}

function applySingleChange(projectRoot, change) {
  const fullPath = resolveInsideProject(projectRoot, change.path);
  fs.mkdirSync(path.dirname(fullPath), { recursive: true });
  fs.writeFileSync(fullPath, change.fullContent, "utf8");
}

function readLogTail(filePath, maxChars) {
  try {
    if (!filePath || !fs.existsSync(filePath)) return "";
    const content = fs.readFileSync(filePath, "utf8");
    return content.length > maxChars ? content.slice(content.length - maxChars) : content;
  } catch {
    return "";
  }
}

function writeClaudeStatus(filePath, status) {
  fs.writeFileSync(filePath, JSON.stringify(status, null, 2), "utf8");
}

function readClaudeStatus(filePath) {
  try {
    if (!filePath || !fs.existsSync(filePath)) return null;
    return JSON.parse(fs.readFileSync(filePath, "utf8"));
  } catch {
    return null;
  }
}

function publicDevTask(task) {
  const claudeStatus = task.executor ? readClaudeStatus(task.executor.statusPath) : null;
  if ((task.type === "claude_development_task" || task.type === "task_execution_package") && claudeStatus?.status) {
    if (claudeStatus.status === "done") {
      if (task.type === "task_execution_package" && !task.checker && task.status !== "checker_pending" && task.status !== "done") {
        const nextWorkItem = advanceHarnessToNextWorkItem(task);
        if (nextWorkItem) {
          task.status = "ready_execute";
          task.stage = "code-develop";
          task.message = "Claude 窗口已结束，请确认当前 subTask 是否完成；完成后点击“完成当前子任务”，或重新执行当前开发包。";
        } else {
          updateDevTask(task, "checker_pending", "checker", "所有 code-develop subTask 已完成，等待独立检查。");
        }
      } else if (false) {
        updateHarnessCodeDevelopItems(task, "done", { executorStatus: claudeStatus });
        updateDevTask(task, "checker_pending", "checker", "开发包已完成，等待独立检查。");
      } else if (task.status !== "delivery-test" && task.status !== "done" && task.status !== "checker_pending" && task.status !== "checker_running") {
        task.deliveredAt = claudeStatus.updatedAt || new Date().toISOString();
        updateHarnessStep(task, "code-develop", "done", { executorStatus: claudeStatus });
        updateHarnessStep(task, "delivery-test", "in_progress", { deliveredAt: task.deliveredAt });
        updateDevTask(task, "delivery-test", "delivery-test", claudeStatus.message || "Claude 开发任务已完成，等待交付验收。");
      }
    } else if (claudeStatus.status === "failed") {
      task.status = "failed";
      task.stage = "failed";
      task.message = claudeStatus.message || "Claude 开发任务失败。";
      task.finishedAt = task.finishedAt || claudeStatus.updatedAt || new Date().toISOString();
    } else if (claudeStatus.status === "running" || claudeStatus.status === "interactive") {
      if (task.type === "task_execution_package") {
        task.status = "package_running";
        task.stage = "task-executor";
        task.message = "task-executor 的 Claude 交互窗口已打开，可在窗口内继续对话。";
      } else {
        task.status = "claude_running";
        task.stage = "claude_interactive";
        task.message = "Claude 交互窗口已打开，可在窗口内继续对话。";
      }
    }
  }
  return {
    id: task.id,
    type: task.type,
    status: task.status,
    stage: task.stage,
    message: task.message,
    provider: task.provider,
    model: task.model,
    projectRoot: task.projectRoot,
    featureId: task.featureId,
    featureTitle: task.featureTitle,
    createdAt: task.createdAt,
    startedAt: task.startedAt,
    finishedAt: task.finishedAt,
    appliedAt: task.appliedAt,
    deliveredAt: task.deliveredAt,
    acceptedAt: task.acceptedAt,
    rejectedAt: task.rejectedAt,
    elapsedMs: task.finishedAt ? task.elapsedMs : elapsedMs(task),
    result: task.result,
    harness: task.harness,
    executor: task.executor ? {
      command: task.executor.command,
      workDir: task.executor.workDir,
      promptPath: task.executor.promptPath,
      logPath: task.executor.logPath,
      statusPath: task.executor.statusPath,
      progressPath: task.executor.progressPath,
      batPath: task.executor.batPath,
      launchedAt: task.executor.launchedAt,
      status: readClaudeStatus(task.executor.statusPath),
      progressTail: readLogTail(task.executor.progressPath, 4000),
      logTail: readLogTail(task.executor.logPath, 4000)
    } : null,
    checker: task.checker ? {
      command: task.checker.command,
      workDir: task.checker.workDir,
      promptPath: task.checker.promptPath,
      logPath: task.checker.logPath,
      statusPath: task.checker.statusPath,
      progressPath: task.checker.progressPath,
      batPath: task.checker.batPath,
      launchedAt: task.checker.launchedAt,
      status: readClaudeStatus(task.checker.statusPath),
      progressTail: readLogTail(task.checker.progressPath, 4000),
      logTail: readLogTail(task.checker.logPath, 4000)
    } : null,
    error: task.error
  };
}

function updateDevTask(task, status, stage, message) {
  ensureHarnessWorkflow(task);
  const previousStatus = task.status;
  const previousStage = task.stage;
  task.status = status;
  task.stage = stage;
  task.message = message;
  task.startedAt = task.startedAt || new Date().toISOString();
  task.elapsedMs = elapsedMs(task);
  if (previousStatus !== status || previousStage !== stage) {
    recordTaskEvent(task, "status_changed", message, { fromStatus: previousStatus, toStatus: status, fromStage: previousStage, toStage: stage });
  }
  saveTaskStore();
}

function initializeHarnessWorkflow(task, feature, executorKind) {
  task.harness = {
    taskId: task.id,
    title: feature.title || task.featureTitle || task.id,
    projectRoot: task.projectRoot || "",
    phase: "requirement-review",
    executorKind,
    createdAt: task.createdAt || new Date().toISOString(),
    artifacts: [],
    subtasks: [
      {
        id: `${task.id}:requirement-review`,
        title: "requirement-review",
        unitType: "requirement-review",
        status: "done",
        canAutoAdvance: false,
        artifacts: []
      },
      {
        id: `${task.id}:code-develop`,
        title: feature.title || task.featureTitle || "code-develop",
        unitType: executorKind === "claude-executor" ? "external-code-develop" : "code-develop",
        status: "pending",
        canAutoAdvance: true,
        artifacts: []
      },
      {
        id: `${task.id}:delivery-test`,
        title: "delivery-test",
        unitType: "delivery-test",
        status: "pending",
        canAutoAdvance: false,
        artifacts: []
      }
    ],
    events: []
  };
  recordTaskEvent(task, "task_created", "Harness workflow created.", { executorKind });
}

function ensureHarnessWorkflow(task) {
  if (task.harness && Array.isArray(task.harness.subtasks) && Array.isArray(task.harness.events)) return;
  task.harness = task.harness || {};
  task.harness.taskId = task.harness.taskId || task.id;
  task.harness.title = task.harness.title || task.featureTitle || task.id;
  task.harness.phase = task.harness.phase || task.stage || "unknown";
  task.harness.artifacts = Array.isArray(task.harness.artifacts) ? task.harness.artifacts : [];
  task.harness.subtasks = Array.isArray(task.harness.subtasks) ? task.harness.subtasks : [];
  task.harness.events = Array.isArray(task.harness.events) ? task.harness.events : [];
  for (const unitType of ["requirement-review", "requirement-detail", "code-develop", "code-review", "delivery-test"]) {
    if (!task.harness.subtasks.some((item) => item.unitType === unitType)) {
      task.harness.subtasks.push({
        id: `${task.id}:${unitType}`,
        title: unitType,
        unitType,
        status: ["requirement-review", "requirement-detail"].includes(unitType) ? "done" : "pending",
        canAutoAdvance: unitType !== "delivery-test",
        artifacts: []
      });
    }
  }
}

function updateHarnessStep(task, unitType, status, payload = {}) {
  ensureHarnessWorkflow(task);
  const step = task.harness.subtasks.find((item) => item.unitType === unitType);
  if (!step) return;
  step.status = status;
  step.updatedAt = new Date().toISOString();
  step.payload = { ...(step.payload || {}), ...payload };
  if (Array.isArray(payload.artifacts)) {
    step.artifacts = [...(step.artifacts || []), ...payload.artifacts];
  }
  task.harness.phase = unitType;
  recordTaskEvent(task, "subtask_updated", `${unitType} -> ${status}`, { unitType, status, ...payload });
}

function getHarnessCodeDevelopItems(task) {
  ensureHarnessWorkflow(task);
  return task.harness.subtasks
    .filter((item) => item.unitType === "code-develop")
    .sort((a, b) => Number(a.order || 0) - Number(b.order || 0));
}

function advanceHarnessToNextWorkItem(task) {
  const workItems = getHarnessCodeDevelopItems(task);
  const current = workItems.find((item) => item.id === task.harness.currentSubtaskId && !["done", "blocked"].includes(item.status));
  const next = current || workItems.find((item) => ["needs_fix", "in_progress", "pending"].includes(item.status || "pending"));
  if (next) {
    task.harness.currentSubtaskId = next.id;
    task.harness.currentSubtaskIndex = next.order || workItems.indexOf(next) + 1;
    task.harness.phase = "code-develop";
  } else {
    task.harness.currentSubtaskId = "";
    task.harness.currentSubtaskIndex = null;
  }
  return next || null;
}

function completeCurrentHarnessWorkItem(task, payload = {}) {
  const current = advanceHarnessToNextWorkItem(task);
  if (!current) return null;
  current.status = "done";
  current.updatedAt = new Date().toISOString();
  current.payload = { ...(current.payload || {}), ...payload };
  if (Array.isArray(payload.artifacts)) {
    current.artifacts = [...(current.artifacts || []), ...payload.artifacts];
  }
  recordTaskEvent(task, "subtask_completed", `Completed ${current.title}`, { subtaskId: current.id, ...payload });
  return advanceHarnessToNextWorkItem(task);
}

function completeHarnessWorkItemById(task, subtaskId, payload = {}) {
  const workItems = getHarnessCodeDevelopItems(task);
  const target = workItems.find((item) => item.id === subtaskId || item.nativeSubtaskId === subtaskId || item.native?.subtaskId === subtaskId);
  if (!target) return null;
  target.status = "done";
  target.updatedAt = new Date().toISOString();
  target.payload = { ...(target.payload || {}), ...payload };
  if (Array.isArray(payload.artifacts)) {
    target.artifacts = [...(target.artifacts || []), ...payload.artifacts];
  }
  recordTaskEvent(task, "subtask_completed", `Completed ${target.title}`, { subtaskId: target.id, ...payload });
  advanceHarnessToNextWorkItem(task);
  return target;
}

function updateHarnessCodeDevelopItems(task, status, payload = {}) {
  ensureHarnessWorkflow(task);
  for (const step of task.harness.subtasks.filter((item) => item.unitType === "code-develop")) {
    step.status = status;
    step.updatedAt = new Date().toISOString();
    step.payload = { ...(step.payload || {}), ...payload };
  }
  recordTaskEvent(task, "work_items_updated", `code-develop work items -> ${status}`, { status, ...payload });
}

function recordTaskEvent(task, type, message, payload = {}) {
  ensureHarnessWorkflow(task);
  task.harness.events.push({
    id: randomId("event"),
    type,
    message,
    payload,
    createdAt: new Date().toISOString()
  });
  if (task.harness.events.length > 200) {
    task.harness.events = task.harness.events.slice(-200);
  }
}

function withTimeout(promise, ms, message) {
  let timer = null;
  const timeout = new Promise((_, reject) => {
    timer = setTimeout(() => reject(new Error(message)), ms);
  });

  return Promise.race([promise, timeout]).finally(() => {
    if (timer) clearTimeout(timer);
  });
}

function getAiTask(taskId, res) {
  const task = aiTasks.get(taskId);
  if (!task) {
    sendJson(res, 404, { error: "任务不存在或服务已重启。" });
    return;
  }

  sendJson(res, 200, publicTask(task));
}

async function runSplitPlanningTask(task, body, planningText) {
  try {
    updateTask(task, "running", "calling_ai", "正在调用 DeepSeek 拆分策划文档。");
    const result = await callDeepSeekSplit(body, planningText);
    updateTask(task, "running", "parsing_result", "DeepSeek 已返回，正在解析结构化模块。");

    task.result = result;
    updateTask(task, "done", "done", `拆分完成，共生成 ${result.features.length} 个模块。`);
    task.finishedAt = new Date().toISOString();
    task.elapsedMs = elapsedMs(task);
    saveTaskStore();
  } catch (error) {
    console.error(error);
    task.error = error.message || "AI 拆分失败。";
    updateTask(task, "failed", "failed", task.error);
    task.finishedAt = new Date().toISOString();
    task.elapsedMs = elapsedMs(task);
    saveTaskStore();
  }
}

async function runDevPlanTask(task, body, projectContext) {
  try {
    updateTask(task, "running", "scanning_project", "正在读取项目规则并扫描候选代码文件。");
    const context = buildProjectContext(body.feature, projectContext);

    updateTask(task, "running", "calling_ai", `已筛选 ${context.candidateFiles.length} 个候选文件，正在调用 DeepSeek 生成开发计划。`);
    const result = await callDeepSeekDevPlan(body.feature, context);

    task.result = result;
    updateTask(task, "done", "done", "开发计划生成完成。");
    task.finishedAt = new Date().toISOString();
    task.elapsedMs = elapsedMs(task);
    saveTaskStore();
  } catch (error) {
    console.error(error);
    task.error = error.message || "开发计划生成失败。";
    updateTask(task, "failed", "failed", task.error);
    task.finishedAt = new Date().toISOString();
    task.elapsedMs = elapsedMs(task);
    saveTaskStore();
  }
}

async function runDetailAnalysisTask(task, feature, projectContext) {
  try {
    updateTask(task, "running", "scanning_project", "正在读取项目上下文并准备细粒度分析。");
    const context = projectContext.projectRoot ? buildProjectContext(feature, projectContext) : { candidateFiles: [] };
    updateTask(task, "running", "calling_ai", `已筛选 ${context.candidateFiles.length} 个候选文件，正在生成细粒度报告。`);
    const result = await callDeepSeekDetailAnalysis(feature, context);
    const report = writeDetailAnalysisReport(task, feature, result);
    task.result = { ...result, reportPath: report.reportPath, reportUrl: report.reportUrl };
    updateTask(task, "done", "done", "细粒度分析完成，等待确认点和候选 subTask 审查。");
    task.finishedAt = new Date().toISOString();
    task.elapsedMs = elapsedMs(task);
    saveTaskStore();
  } catch (error) {
    console.error(error);
    task.error = error.message || "细粒度分析失败。";
    updateTask(task, "failed", "failed", task.error);
    task.finishedAt = new Date().toISOString();
    task.elapsedMs = elapsedMs(task);
    saveTaskStore();
  }
}

async function callDeepSeekDetailAnalysis(feature, context) {
  const response = await fetch(`${AI_BASE_URL.replace(/\/$/, "")}/chat/completions`, {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      Authorization: `Bearer ${AI_API_KEY}`
    },
    body: JSON.stringify({
      model: AI_MODEL,
      temperature: AI_TEMPERATURE,
      response_format: { type: "json_object" },
      messages: [
        { role: "system", content: buildDetailAnalysisSystemPrompt() },
        { role: "user", content: JSON.stringify({ feature, context }) }
      ]
    })
  });

  const raw = await response.text();
  if (!response.ok) {
    throw new Error(`DeepSeek API 请求失败：${safeDetail(raw)}`);
  }
  const completion = parseJsonPayload(raw, "DeepSeek API response");
  const parsed = parseModelJson(completion.choices?.[0]?.message?.content || "");
  return normalizeDetailAnalysis(parsed, completion.model || AI_MODEL);
}

async function callDeepSeekDevPlan(feature, context) {
  const response = await fetch(`${AI_BASE_URL.replace(/\/$/, "")}/chat/completions`, {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      Authorization: `Bearer ${AI_API_KEY}`
    },
    body: JSON.stringify({
      model: AI_MODEL,
      temperature: AI_TEMPERATURE,
      messages: [
        {
          role: "system",
          content: buildDevPlanSystemPrompt()
        },
        {
          role: "user",
          content: JSON.stringify({
            feature,
            context
          })
        }
      ]
    })
  });

  const raw = await response.text();
  if (!response.ok) {
    throw new Error(`DeepSeek API 请求失败：${safeDetail(raw)}`);
  }

  const completion = parseJsonPayload(raw, "DeepSeek API response");
  const content = completion.choices?.[0]?.message?.content || "";
  return {
    provider: activeProvider,
    model: completion.model || AI_MODEL,
    developmentPlan: stripMarkdownFence(content),
    candidateFiles: context.candidateFiles.map((file) => ({
      path: file.path,
      score: file.score,
      reasons: file.reasons
    })),
    contextSummary: context.summary
  };
}

async function callDeepSeekSplit(body, planningText) {
  const requestPayload = {
    model: AI_MODEL,
    temperature: AI_TEMPERATURE,
    response_format: { type: "json_object" },
    messages: [
      {
        role: "system",
        content: buildSystemPrompt()
      },
      {
        role: "user",
        content: JSON.stringify({
          projectName: body.projectName || "",
          existingFeatureIds: Array.isArray(body.existingFeatureIds) ? body.existingFeatureIds : [],
          planningText
        })
      }
    ]
  };
  if (AI_MAX_TOKENS > 0) {
    requestPayload.max_tokens = AI_MAX_TOKENS;
  }

  const response = await fetch(`${AI_BASE_URL.replace(/\/$/, "")}/chat/completions`, {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      Authorization: `Bearer ${AI_API_KEY}`
    },
    body: JSON.stringify(requestPayload)
  });

  const raw = await response.text();
  if (!response.ok) {
    throw new Error(`DeepSeek API 请求失败：${safeDetail(raw)}`);
  }

  const completion = parseJsonPayload(raw, "DeepSeek API response");
  const choice = completion.choices?.[0] || {};
  const content = choice.message?.content || "";
  if (choice.finish_reason === "length") {
    throw new Error("AI split failed: DeepSeek output was truncated by the token limit. Increase AI_MAX_TOKENS / provider maxTokens, or split the planning document into smaller parts.");
  }
  const parsed = parseModelJson(content, "DeepSeek split result");
  const features = normalizeFeatures(parsed.features);

  return {
    provider: activeProvider,
    model: completion.model || AI_MODEL,
    features,
    needConfirm: Array.isArray(parsed.needConfirm) ? parsed.needConfirm : []
  };
}

function loadAppConfig() {
  const configPath = path.join(rootDir, "appkey.config.json");
  const examplePath = path.join(rootDir, "appkey.config.example.json");
  const targetPath = fs.existsSync(configPath) ? configPath : examplePath;

  if (!fs.existsSync(targetPath)) {
    return {};
  }

  try {
    return JSON.parse(fs.readFileSync(targetPath, "utf8"));
  } catch (error) {
    console.warn(`配置文件解析失败：${targetPath}`);
    console.warn(error.message);
    return {};
  }
}

function buildSystemPrompt() {
  return [
    "你是一名资深 Unity/Lua 游戏客户端主程，同时扮演 requirement-map 需求拆分分析器。",
    "必须只输出 JSON 对象，不要输出解释文字，不要返回 Markdown code fence。",
    "拆分原则：不按篇章长度机械切块；按业务责任、状态流转、UI/交互、协议、配置、数据、资源或关联代码边界拆分。",
    "功能块名称必须是用户可读的能力名，不要只用 block-001 这类内部编号展示。",
    "每个功能块必须有稳定 id，格式建议为 feature_xxx_001，避免使用 existingFeatureIds 中已有 ID。blockId 仅用于内部追踪。",
    "必须保留来源追踪：sourceRefs 写章节/段落/标题线索，sourceDesignText 写策划原文摘要，不要编造原文未确认的细节。",
    "不确定的协议、配置、资源、数值、业务口径或验收标准必须放入 needConfirm。",
    "每个功能块要输出责任边界、粗粒度设计、影响范围、风险/开放问题，供后续细粒度分析和 HTML 审阅使用。",
    "字段含义：sourceDesignText=策划原文摘要；clientSummary=客户端开发理解；uiBehavior=UI表现与交互；clientLogic=客户端状态与逻辑；dataRequirements=本地数据/配置/缓存；protocolRequirements=网络协议/接口；edgeCases=异常情况数组；acceptanceCriteria=验收标准数组。",
    "返回格式：{\"features\":[{\"id\":\"\",\"blockId\":\"block-001\",\"title\":\"\",\"category\":\"flow|ui|protocol|config|data|resource|mixed\",\"responsibility\":\"\",\"sourceRefs\":[],\"sourceSummary\":[],\"coarseDesign\":{\"mainFlow\":[],\"keyStates\":[],\"dataDependencies\":[],\"implementationNotes\":[]},\"impactFiles\":{\"likely\":[],\"possible\":[],\"unknownRoles\":[]},\"riskNotes\":[],\"openQuestions\":[],\"sourceDesignText\":\"\",\"clientSummary\":\"\",\"uiBehavior\":\"\",\"clientLogic\":\"\",\"dataRequirements\":\"\",\"protocolRequirements\":\"\",\"edgeCases\":[],\"acceptanceCriteria\":[],\"status\":\"in_design\",\"progress\":0,\"owner\":\"客户端\",\"priority\":\"P1\"}],\"needConfirm\":[{\"featureId\":\"\",\"question\":\"\",\"reason\":\"\",\"suggestedDefault\":\"\"}]}"
  ].join("\n");
}

async function callDeepSeekMergePlan(currentFeatures, runbookFeatures) {
  const response = await fetch(`${AI_BASE_URL.replace(/\/$/, "")}/chat/completions`, {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      Authorization: `Bearer ${AI_API_KEY}`
    },
    body: JSON.stringify({
      model: AI_MODEL,
      temperature: 0.1,
      response_format: { type: "json_object" },
      messages: [
        {
          role: "system",
          content: [
            "你负责把两份客户端开发文档的功能模块做语义对齐。",
            "currentFeatures 是当前工作台已有模块，runbookFeatures 是旧 HTML 拆解模块。",
            "请判断每个 runbookFeature 是否与某个 currentFeature 是同一个功能点。",
            "同一个功能点包括：标题不同但描述的是同一 UI、同一系统、同一协议/配置/副本逻辑。",
            "不要因为都属于虚无空间就合并，必须是具体功能相同或高度重叠。",
            "如果没有明确对应，targetFeatureId 返回空字符串，表示新增。",
            "输出必须是 JSON，不要解释文字。",
            "返回格式：{\"matches\":[{\"runbookId\":\"\",\"targetFeatureId\":\"\",\"confidence\":0.0,\"reason\":\"\"}]}"
          ].join("\n")
        },
        {
          role: "user",
          content: JSON.stringify({ currentFeatures, runbookFeatures })
        }
      ]
    })
  });

  const raw = await response.text();
  if (!response.ok) {
    throw new Error(`DeepSeek API 请求失败：${safeDetail(raw)}`);
  }

  const completion = parseJsonPayload(raw, "DeepSeek API response");
  const parsed = parseModelJson(completion.choices?.[0]?.message?.content || "");
  return {
    matches: Array.isArray(parsed.matches) ? parsed.matches : []
  };
}

function extractRunbookDataFromHtml(html) {
  const scriptMatch = html.match(/<script>([\s\S]*?)<\/script>/);
  if (!scriptMatch) throw new Error("旧 HTML 中没有找到可解析的数据脚本。");

  const script = scriptMatch[1];
  const dataScript = [
    extractRunbookVar(script, "MODULES"),
    extractRunbookVar(script, "PROTOCOLS"),
    extractRunbookVar(script, "CONFIGS")
  ].join("\n");

  const sandbox = {};
  vmRun(dataScript, sandbox);
  return {
    modules: sandbox.MODULES || [],
    protocols: sandbox.PROTOCOLS || [],
    configs: sandbox.CONFIGS || []
  };
}

function extractRunbookVar(script, name) {
  const start = script.indexOf(`var ${name} =`);
  if (start < 0) throw new Error(`旧 HTML 缺少 ${name} 数据。`);
  const nextVar = script.indexOf("\nvar ", start + 1);
  const endMarker = script.indexOf("\n// ====================", start + 1);
  const candidates = [nextVar, endMarker].filter((index) => index > start);
  const end = candidates.length ? Math.min(...candidates) : script.length;
  return script.slice(start, end).trim();
}

function vmRun(code, sandbox) {
  const vm = require("vm");
  vm.createContext(sandbox);
  vm.runInContext(code, sandbox, { filename: "runbook-data.js" });
}

function compactCurrentFeature(feature) {
  return {
    id: feature.id,
    title: feature.title,
    summary: truncateText([
      feature.clientSummary,
      feature.uiBehavior,
      feature.clientLogic,
      feature.dataRequirements,
      feature.protocolRequirements
    ].filter(Boolean).join("\n"), 1600)
  };
}

function compactRunbookModule(module, protocols, configs) {
  return {
    id: `runbook_${String(module.id || "").toLowerCase()}`,
    sourceId: module.id,
    title: module.ttl || "",
    category: module.cat || "",
    priority: module.pri || "P2",
    desc: module.desc || "",
    subs: Array.isArray(module.subs) ? module.subs : [],
    deps: Array.isArray(module.deps) ? module.deps : [],
    risks: Array.isArray(module.risks) ? module.risks : [],
    protocols: selectRunbookRelated(protocols, module, "protocol"),
    configs: selectRunbookRelated(configs, module, "config")
  };
}

function selectRunbookRelated(items, module, kind) {
  const text = `${module.ttl || ""} ${module.desc || ""} ${(module.subs || []).join(" ")}`;
  const keywords = text.match(/[A-Za-z_][A-Za-z0-9_]{2,}|[\u4e00-\u9fa5]{2,8}/g) || [];
  const scored = [];
  for (const item of items || []) {
    const itemText = kind === "protocol"
      ? `${item.id} ${item.name} ${item.cat} ${item.desc} ${item.req || ""} ${item.res || ""}`
      : `${item.id} ${item.name} ${item.cat} ${item.desc || ""}`;
    const score = keywords.reduce((sum, keyword) => itemText.includes(keyword) ? sum + 1 : sum, 0);
    if (score > 0) scored.push({ item, score });
  }
  return scored.sort((a, b) => b.score - a.score).slice(0, 5).map(({ item }) => item);
}

function applySemanticMergePlan(currentDoc, runbookFeatures, mergePlan) {
  const doc = JSON.parse(JSON.stringify(currentDoc));
  doc.meta = {
    projectName: "诺亚客户端",
    docType: "客户端开发文档",
    version: "1.0.0",
    updatedAt: new Date().toISOString().slice(0, 10),
    planningSourceText: "",
    ...(doc.meta || {})
  };
  doc.features = Array.isArray(doc.features) ? doc.features : [];
  doc.comments = Array.isArray(doc.comments) ? doc.comments : [];
  doc.tasks = Array.isArray(doc.tasks) ? doc.tasks : [];
  doc.testCases = Array.isArray(doc.testCases) ? doc.testCases : [];
  doc.aiLogs = Array.isArray(doc.aiLogs) ? doc.aiLogs : [];
  doc.versions = Array.isArray(doc.versions) ? doc.versions : [];

  const featureById = new Map(doc.features.map((feature) => [feature.id, feature]));
  const matchByRunbookId = new Map((mergePlan.matches || []).map((item) => [item.runbookId, item]));

  for (const runbookFeature of runbookFeatures) {
    const match = matchByRunbookId.get(runbookFeature.id);
    const target = match?.targetFeatureId ? featureById.get(match.targetFeatureId) : null;
    const incoming = runbookFeatureToDocFeature(runbookFeature);
    if (target && Number(match.confidence || 0) >= 0.55) {
      mergeServerFeature(target, incoming, match);
    } else {
      doc.features.push(incoming);
      featureById.set(incoming.id, incoming);
    }
  }

  doc.aiLogs.push({
    id: `ailog_semantic_merge_${Date.now()}`,
    action: "semantic_merge_runbook_html",
    createdAt: new Date().toISOString(),
    matches: mergePlan.matches || []
  });
  return doc;
}

function runbookFeatureToDocFeature(item) {
  const protocolText = formatRunbookProtocols(item.protocols || []);
  const configText = formatRunbookConfigs(item.configs || []);
  return {
    id: `feature_void_space_${String(item.sourceId || item.id).toLowerCase()}`,
    title: `${item.sourceId} ${item.title}`.trim(),
    sourceDesignText: `来源：20260518 旧拆解 HTML\n分类：${item.category}\n优先级：${item.priority}\n\n${item.desc}`,
    clientSummary: item.desc || "",
    uiBehavior: /UI|界面|弹窗|显示|按钮|图标|任务栏|小地图|入口/.test(`${item.category} ${item.title} ${item.desc}`) ? item.subs.join("\n") : "",
    clientLogic: [`功能拆解：`, ...item.subs.map((sub) => `- ${sub}`), "", "依赖：", ...item.deps.map((dep) => `- ${dep}`)].join("\n").trim(),
    dataRequirements: configText || "配置表需求待结合具体实现确认。",
    protocolRequirements: protocolText || "协议需求待结合后端接口确认。",
    edgeCases: item.risks?.length ? item.risks : [],
    acceptanceCriteria: item.subs.map((sub) => `完成：${sub}`),
    developmentPlan: [`# ${item.sourceId} ${item.title}`, "", item.desc, "", "## 开发拆解", ...item.subs.map((sub) => `- ${sub}`), "", "## 风险", ...(item.risks || []).map((risk) => `- ${risk}`)].join("\n"),
    status: "ready_for_dev",
    progress: 0,
    owner: "客户端",
    priority: item.priority || "P2",
    relatedTasks: [],
    relatedTestCases: [],
    developmentTask: null
  };
}

function mergeServerFeature(target, incoming, match) {
  for (const key of ["sourceDesignText", "clientSummary", "uiBehavior", "clientLogic", "dataRequirements", "protocolRequirements", "developmentPlan"]) {
    target[key] = mergeServerText(target[key], incoming[key], `融合自旧文档 ${incoming.title}，置信度 ${match.confidence}`);
  }
  target.edgeCases = mergeServerList(target.edgeCases, incoming.edgeCases);
  target.acceptanceCriteria = mergeServerList(target.acceptanceCriteria, incoming.acceptanceCriteria);
  target.priority = target.priority || incoming.priority;
  target.owner = target.owner || incoming.owner;
}

function mergeServerText(current, incoming, label) {
  const a = String(current || "").trim();
  const b = String(incoming || "").trim();
  if (!a) return b;
  if (!b || a.includes(b)) return a;
  return `${a}\n\n---\n${label}：\n${b}`;
}

function mergeServerList(current, incoming) {
  const result = [];
  for (const item of [...(Array.isArray(current) ? current : []), ...(Array.isArray(incoming) ? incoming : [])]) {
    const value = String(item || "").trim();
    if (value && !result.includes(value)) result.push(value);
  }
  return result;
}

function formatRunbookProtocols(protocols) {
  return protocols.map((item) => `- ${item.id} [${item.pri}/${item.cat}] ${item.name} ${item.dir}\n  ${item.desc}\n  Req: ${item.req || "无"}\n  Res: ${item.res || "无"}`).join("\n");
}

function formatRunbookConfigs(configs) {
  return configs.map((item) => `- ${item.id} [${item.type}/${item.cat}] ${item.name}\n  ${item.desc || ""}`).join("\n");
}

function truncateText(text, maxLength) {
  const value = String(text || "");
  return value.length > maxLength ? `${value.slice(0, maxLength)}...` : value;
}

function buildDevPlanSystemPrompt() {
  return [
    "你是一名资深 Unity/Lua 游戏客户端主程，正在根据已确认的功能模块和现有项目上下文生成开发计划。",
    "输出必须是 Markdown，不要输出 JSON，不要生成具体代码实现。",
    "必须基于提供的项目规则、模块地图和候选文件内容，不要假装读过未提供的文件。",
    "如果上下文不足，明确写在“需要确认”中。",
    "开发计划必须包含：功能目标、现有系统判断、涉及文件、新增/修改建议、配置表需求、协议需求、实现步骤、风险点、测试建议、需要确认。",
    "对禁止修改或高风险文件要明确标记，并给出替代方案。",
    "如果候选文件看起来不相关，要说明需要继续搜索的关键词或目录。"
  ].join("\n");
}

function buildDetailAnalysisSystemPrompt() {
  return [
    "你是资深 Unity/Lua 游戏客户端主程，负责基于已审核的 AI开发计划，把单个功能块做细粒度实施分析。",
    "只输出 JSON 对象，不要输出 Markdown code fence。",
    "分析主线必须以 feature.developmentPlan 为准：先提取开发计划中的目标、涉及文件、实现步骤、协议/配置/测试建议，再对照策划原文和项目代码上下文做细化。",
    "不得用细粒度分析覆盖或重写 AI开发计划；implementationPlan 只写从开发计划派生出的更细实施口径。",
    "如果开发计划与策划原文、客户端理解或代码上下文冲突，必须写入 gapCheck、risks 或 confirmationQuestions，不要擅自选择新口径。",
    "分析顺序：先重述开发计划目标实现，再对照已提供的项目代码上下文，然后做差距检查和实现切片。",
    "不要跨越当前 feature 边界。如果发现需求应拆到其他功能块，写入 risks 或 confirmationQuestions。",
    "不确定的协议、配置、资源、数据结构、UI口径或业务规则必须放入 confirmationQuestions，并给出推荐口径和影响。",
    "在待确认点未确认前，candidateSubtasks 只能作为候选列表，不要表述为已经开发或已经写入 task-manager。",
    "candidateSubtasks 必须是用户确认后可写入 task-manager 的稳定需求能力，标题不要写成“修复/补齐/完善当前实现”。",
    "输出必须能支撑 HTML 审阅：来源追踪、目标实现、当前进度、差距检查、实现切片、待确认点、候选 subTask、风险和测试关注。",
    "返回格式：",
    "{\"summary\":\"\",\"sourceTrace\":[{\"source\":\"\",\"evidence\":\"\"}],\"targetImplementation\":\"\",\"currentProgress\":[],\"gapCheck\":[],\"implementationPlan\":\"\",\"implementationSlices\":[{\"name\":\"\",\"goal\":\"\",\"files\":[],\"dependencies\":[],\"doneWhen\":[]}],\"impactScope\":[{\"file\":\"\",\"reason\":\"\"}],\"risks\":[],\"confirmationQuestions\":[{\"id\":\"q1\",\"question\":\"\",\"type\":\"requirement|protocol|config|resource|scope|data|ui\",\"impact\":\"\",\"recommended\":\"\",\"confirmedAnswer\":\"\"}],\"candidateSubtasks\":[{\"id\":\"subtask-1\",\"title\":\"\",\"objective\":\"\",\"constraints\":[],\"acceptance\":[],\"files\":[]}],\"testFocus\":[]}"
  ].join("\n");
}

function buildProjectContext(feature, projectContext) {
  const root = path.resolve(projectContext.projectRoot);
  if (!fs.existsSync(root) || !fs.statSync(root).isDirectory()) {
    throw new Error(`项目目录不存在：${root}`);
  }

  const keywords = extractKeywords(feature);
  const luaSkill = readLuaCodingContext(projectContext.luaCodingSkill, keywords);
  const candidateFiles = findCandidateFiles(root, keywords, projectContext);
  const fileContexts = readCandidateFileContexts(candidateFiles, projectContext);

  return {
    root,
    keywords,
    summary: {
      projectRoot: root,
      luaCodingSkill: projectContext.luaCodingSkill || "",
      memoryDbSkill: projectContext.memoryDbSkill || "",
      scannedCandidateCount: candidateFiles.length,
      note: "当前版本使用 lua-coding 规则与本地候选文件扫描；MemoryDB 路径已配置，但未调用远程检索服务。"
    },
    luaSkill,
    candidateFiles: fileContexts
  };
}

function readLuaCodingContext(luaCodingSkill, keywords) {
  if (!luaCodingSkill || !fs.existsSync(luaCodingSkill)) {
    return { quickContext: "", moduleMapExcerpt: "" };
  }

  const quickPath = path.join(luaCodingSkill, "00_Lua_AI_Quick_Context.md");
  const moduleMapPath = path.join(luaCodingSkill, "02_Lua_Module_Map.md");
  const quickContext = readTextIfExists(quickPath, 12000);
  const moduleMap = readTextIfExists(moduleMapPath, 80000);
  return {
    quickContext,
    moduleMapExcerpt: selectRelevantLines(moduleMap, keywords, 18000)
  };
}

function findCandidateFiles(root, keywords, projectContext) {
  const maxCandidateFiles = Number(projectContext.maxCandidateFiles || 18);
  const allFiles = [];
  walkProject(root, allFiles, {
    maxFiles: Number(projectContext.maxScannedFiles || 12000)
  });

  const scored = [];
  for (const filePath of allFiles) {
    const relativePath = normalizePath(path.relative(root, filePath));
    const ext = path.extname(filePath).toLowerCase();
    const score = scoreFilePath(relativePath, keywords);
    let contentScore = 0;
    const reasons = [];
    if (score > 0) reasons.push("路径命中关键词");

    if (isReadableCodeExt(ext)) {
      const text = readTextIfExists(filePath, 20000);
      contentScore = scoreText(text, keywords);
      if (contentScore > 0) reasons.push("文件内容命中关键词");
    }

    const total = score + contentScore;
    if (total > 0) {
      scored.push({ fullPath: filePath, path: relativePath, score: total, reasons });
    }
  }

  return scored
    .sort((a, b) => b.score - a.score || a.path.localeCompare(b.path))
    .slice(0, maxCandidateFiles);
}

function readCandidateFileContexts(files, projectContext) {
  const maxCharsPerFile = Number(projectContext.maxCharsPerFile || 9000);
  const maxTotalFileChars = Number(projectContext.maxTotalFileChars || 70000);
  let total = 0;
  const result = [];

  for (const file of files) {
    if (total >= maxTotalFileChars) break;
    const remaining = maxTotalFileChars - total;
    const limit = Math.min(maxCharsPerFile, remaining);
    const content = readTextIfExists(file.fullPath, limit);
    total += content.length;
    result.push({
      path: file.path,
      score: file.score,
      reasons: file.reasons,
      content,
      truncated: content.length >= limit
    });
  }

  return result;
}

function walkProject(dir, output, options) {
  if (output.length >= options.maxFiles) return;
  let entries = [];
  try {
    entries = fs.readdirSync(dir, { withFileTypes: true });
  } catch {
    return;
  }

  for (const entry of entries) {
    if (output.length >= options.maxFiles) return;
    const fullPath = path.join(dir, entry.name);
    if (entry.isDirectory()) {
      if (shouldSkipDir(entry.name, fullPath)) continue;
      walkProject(fullPath, output, options);
    } else if (entry.isFile() && isCandidateExt(path.extname(entry.name).toLowerCase())) {
      output.push(fullPath);
    }
  }
}

function shouldSkipDir(name, fullPath) {
  const lower = name.toLowerCase();
  if ([".git", ".vs", ".idea", "library", "temp", "logs", "obj", "bin", "build", "builds", "node_modules", "usersettings"].includes(lower)) {
    return true;
  }
  return normalizePath(fullPath).toLowerCase().includes("/library/packagecache/");
}

function isCandidateExt(ext) {
  return [".lua", ".cs", ".json", ".xml", ".asset", ".prefab", ".unity", ".uxml", ".uss", ".asmdef", ".proto", ".txt", ".md"].includes(ext);
}

function isReadableCodeExt(ext) {
  return [".lua", ".cs", ".json", ".xml", ".uxml", ".uss", ".asmdef", ".proto", ".txt", ".md"].includes(ext);
}

function extractKeywords(feature) {
  const text = [
    feature.title,
    feature.clientSummary,
    feature.uiBehavior,
    feature.clientLogic,
    feature.dataRequirements,
    feature.protocolRequirements,
    ...(Array.isArray(feature.edgeCases) ? feature.edgeCases : []),
    ...(Array.isArray(feature.acceptanceCriteria) ? feature.acceptanceCriteria : [])
  ].join("\n");

  const keywords = new Set();
  const normalized = text.replace(/[，。；：、（）【】《》]/g, " ");
  const matches = normalized.match(/[A-Za-z_][A-Za-z0-9_]{2,}|[\u4e00-\u9fa5]{2,8}/g) || [];
  for (const match of matches) {
    if (isStopKeyword(match)) continue;
    keywords.add(match);
    if (keywords.size >= 36) break;
  }
  return [...keywords];
}

function isStopKeyword(value) {
  const lower = value.toLowerCase();
  return ["客户端", "功能", "模块", "系统", "需要", "进行", "玩家", "显示", "点击", "状态", "配置", "协议", "数据", "界面", "按钮", "正常", "异常"].includes(lower);
}

function scoreFilePath(relativePath, keywords) {
  const lower = relativePath.toLowerCase();
  return keywords.reduce((sum, keyword) => lower.includes(keyword.toLowerCase()) ? sum + 8 : sum, 0);
}

function scoreText(text, keywords) {
  const lower = text.toLowerCase();
  let score = 0;
  for (const keyword of keywords) {
    const needle = keyword.toLowerCase();
    const first = lower.indexOf(needle);
    if (first >= 0) score += 3;
    if (first >= 0 && lower.indexOf(needle, first + needle.length) >= 0) score += 2;
  }
  return score;
}

function selectRelevantLines(text, keywords, maxChars) {
  if (!text) return "";
  const lines = text.split(/\r?\n/);
  const selected = [];
  let chars = 0;

  for (let i = 0; i < lines.length; i += 1) {
    const line = lines[i];
    const hit = keywords.some((keyword) => line.toLowerCase().includes(keyword.toLowerCase()));
    if (!hit && selected.length > 0 && selected[selected.length - 1] !== "") continue;
    if (hit) {
      const block = lines.slice(Math.max(0, i - 2), Math.min(lines.length, i + 5));
      for (const item of block) {
        if (chars + item.length + 1 > maxChars) return selected.join("\n");
        selected.push(item);
        chars += item.length + 1;
      }
      selected.push("");
    }
  }

  if (selected.length === 0) {
    return text.slice(0, maxChars);
  }
  return selected.join("\n");
}

function readTextIfExists(filePath, maxChars) {
  try {
    if (!fs.existsSync(filePath)) return "";
    const stat = fs.statSync(filePath);
    if (!stat.isFile() || stat.size > 2_000_000) return "";
    return fs.readFileSync(filePath, "utf8").slice(0, maxChars);
  } catch {
    return "";
  }
}

function normalizePath(value) {
  return String(value).replace(/\\/g, "/");
}

function normalizeRelativeProjectPath(value) {
  const normalized = normalizePath(String(value || "").trim()).replace(/^\/+/, "");
  if (!normalized || normalized.includes("..") || path.isAbsolute(normalized)) {
    return "";
  }
  return normalized;
}

function resolveInsideProject(projectRoot, relativePath) {
  const root = path.resolve(projectRoot);
  const fullPath = path.resolve(root, relativePath);
  const relative = path.relative(root, fullPath);
  if (relative.startsWith("..") || path.isAbsolute(relative)) {
    throw new Error(`非法项目路径：${relativePath}`);
  }
  return fullPath;
}

function sha256(value) {
  return crypto.createHash("sha256").update(value, "utf8").digest("hex");
}

function normalizeFeatures(features) {
  if (!Array.isArray(features)) return [];
  return features.map((feature, index) => ({
    id: stringValue(feature.id) || `feature_ai_${String(index + 1).padStart(3, "0")}`,
    blockId: stringValue(feature.blockId) || `block-${String(index + 1).padStart(3, "0")}`,
    title: stringValue(feature.title) || `AI拆分模块 ${index + 1}`,
    category: stringValue(feature.category) || "mixed",
    responsibility: stringValue(feature.responsibility),
    sourceRefs: stringList(feature.sourceRefs),
    sourceSummary: stringList(feature.sourceSummary),
    coarseDesign: {
      mainFlow: stringList(feature.coarseDesign?.mainFlow),
      keyStates: stringList(feature.coarseDesign?.keyStates),
      dataDependencies: stringList(feature.coarseDesign?.dataDependencies),
      implementationNotes: stringList(feature.coarseDesign?.implementationNotes)
    },
    impactFiles: {
      likely: stringList(feature.impactFiles?.likely),
      possible: stringList(feature.impactFiles?.possible),
      unknownRoles: stringList(feature.impactFiles?.unknownRoles)
    },
    riskNotes: stringList(feature.riskNotes),
    openQuestions: stringList(feature.openQuestions),
    sourceDesignText: stringValue(feature.sourceDesignText),
    clientSummary: stringValue(feature.clientSummary),
    uiBehavior: stringValue(feature.uiBehavior),
    clientLogic: stringValue(feature.clientLogic),
    dataRequirements: stringValue(feature.dataRequirements),
    protocolRequirements: stringValue(feature.protocolRequirements),
    edgeCases: stringList(feature.edgeCases),
    acceptanceCriteria: stringList(feature.acceptanceCriteria),
    status: stringValue(feature.status) || "in_design",
    progress: Number.isFinite(Number(feature.progress)) ? Number(feature.progress) : 0,
    owner: stringValue(feature.owner) || "客户端",
    priority: stringValue(feature.priority) || "P2"
  }));
}

function updateTask(task, status, stage, message) {
  task.status = status;
  task.stage = stage;
  task.message = message;
  task.startedAt = task.startedAt || new Date().toISOString();
  task.elapsedMs = elapsedMs(task);
  saveTaskStore();
}

function publicTask(task) {
  return {
    id: task.id,
    type: task.type || "split_planning_doc",
    status: task.status,
    stage: task.stage,
    message: task.message,
    provider: task.provider,
    model: task.model,
    createdAt: task.createdAt,
    startedAt: task.startedAt,
    finishedAt: task.finishedAt,
    elapsedMs: task.finishedAt ? task.elapsedMs : elapsedMs(task),
    result: task.result,
    error: task.error
  };
}

async function initTaskDatabase() {
  fs.mkdirSync(taskStoreDir, { recursive: true });
  const SQL = await initSqlJs({
    locateFile: (file) => path.join(rootDir, "node_modules", "sql.js", "dist", file)
  });
  const existing = fs.existsSync(taskStoreDbPath) ? fs.readFileSync(taskStoreDbPath) : null;
  taskDb = existing ? new SQL.Database(existing) : new SQL.Database();
  taskDb.run(`
    CREATE TABLE IF NOT EXISTS tasks (
      kind TEXT NOT NULL,
      id TEXT NOT NULL,
      data TEXT NOT NULL,
      created_at TEXT,
      updated_at TEXT NOT NULL,
      PRIMARY KEY (kind, id)
    );
    CREATE TABLE IF NOT EXISTS metadata (
      key TEXT PRIMARY KEY,
      value TEXT NOT NULL
    );
  `);
  loadPersistedTasks();
  importLegacyTaskStoreIfNeeded();
  flushTaskDatabase();
}

function loadPersistedTasks() {
  try {
    if (!taskDb) return;
    const stmt = taskDb.prepare("SELECT kind, data FROM tasks ORDER BY created_at ASC");
    while (stmt.step()) {
      const row = stmt.getAsObject();
      const task = JSON.parse(row.data);
      if (!task?.id) continue;
      if (row.kind === "ai") {
        aiTasks.set(task.id, task);
      } else if (row.kind === "dev") {
        ensureHarnessWorkflow(task);
        devTasks.set(task.id, task);
      }
    }
    stmt.free();
  } catch (error) {
    console.error("Failed to load persisted harness tasks from SQLite:", error.message || error);
  }
}

function saveTaskStore() {
  try {
    if (!taskDb) return;
    const now = new Date().toISOString();
    taskDb.run("BEGIN TRANSACTION");
    taskDb.run("DELETE FROM tasks");
    const stmt = taskDb.prepare("INSERT INTO tasks (kind, id, data, created_at, updated_at) VALUES (?, ?, ?, ?, ?)");
    for (const task of aiTasks.values()) {
      stmt.run(["ai", task.id, JSON.stringify(task), task.createdAt || now, now]);
    }
    for (const task of devTasks.values()) {
      stmt.run(["dev", task.id, JSON.stringify(task), task.createdAt || now, now]);
    }
    stmt.free();
    const meta = taskDb.prepare("INSERT OR REPLACE INTO metadata (key, value) VALUES (?, ?)");
    meta.run(["version", "2"]);
    meta.run(["savedAt", now]);
    meta.free();
    taskDb.run("COMMIT");
    flushTaskDatabase();
  } catch (error) {
    try {
      if (taskDb) taskDb.run("ROLLBACK");
    } catch {}
    console.error("Failed to save harness tasks:", error.message || error);
  }
}

function importLegacyTaskStoreIfNeeded() {
  if (!taskDb || !fs.existsSync(taskStorePath)) return;
  const alreadyImported = getMetadataValue("legacyJsonImported") === "true";
  if (alreadyImported || aiTasks.size > 0 || devTasks.size > 0) return;

  try {
    const payload = JSON.parse(fs.readFileSync(taskStorePath, "utf8"));
    for (const task of Array.isArray(payload.aiTasks) ? payload.aiTasks : []) {
      if (task?.id) aiTasks.set(task.id, task);
    }
    for (const task of Array.isArray(payload.devTasks) ? payload.devTasks : []) {
      if (task?.id) {
        ensureHarnessWorkflow(task);
        devTasks.set(task.id, task);
      }
    }
    setMetadataValue("legacyJsonImported", "true");
    saveTaskStore();
    console.log(`Imported legacy task store from ${taskStorePath}`);
  } catch (error) {
    console.error("Failed to import legacy JSON task store:", error.message || error);
  }
}

function getMetadataValue(key) {
  try {
    const stmt = taskDb.prepare("SELECT value FROM metadata WHERE key = ?");
    stmt.bind([key]);
    const value = stmt.step() ? String(stmt.getAsObject().value || "") : "";
    stmt.free();
    return value;
  } catch {
    return "";
  }
}

function setMetadataValue(key, value) {
  const stmt = taskDb.prepare("INSERT OR REPLACE INTO metadata (key, value) VALUES (?, ?)");
  stmt.run([key, String(value)]);
  stmt.free();
}

function flushTaskDatabase() {
  if (!taskDb) return;
  const tmpPath = `${taskStoreDbPath}.tmp`;
  fs.writeFileSync(tmpPath, Buffer.from(taskDb.export()));
  fs.renameSync(tmpPath, taskStoreDbPath);
}

function elapsedMs(task) {
  const start = Date.parse(task.startedAt || task.createdAt);
  const end = task.finishedAt ? Date.parse(task.finishedAt) : Date.now();
  return Number.isFinite(start) && Number.isFinite(end) ? Math.max(0, end - start) : 0;
}

function randomId(prefix) {
  return `${prefix}_${Date.now()}_${Math.random().toString(16).slice(2, 10)}`;
}

function parseJsonPayload(raw, label) {
  const text = String(raw || "").trim();
  if (!text) {
    throw new Error(`${label} is empty. The AI provider returned no JSON body.`);
  }

  try {
    return JSON.parse(text);
  } catch (error) {
    throw new Error(`${label} is not valid JSON: ${error.message}. Preview: ${safeDetail(text)}`);
  }
}

function parseModelJson(content, label = "AI JSON content") {
  const cleaned = String(content || "")
    .trim()
    .replace(/^```(?:json)?/i, "")
    .replace(/```$/i, "")
    .trim();
  if (!cleaned) {
    throw new Error(`${label} is empty. The model did not return JSON content.`);
  }

  try {
    return JSON.parse(cleaned);
  } catch (error) {
    throw new Error(`${label} is not valid JSON: ${error.message}. Preview: ${safeDetail(cleaned)}`);
  }
}

function stripMarkdownFence(content) {
  return String(content || "")
    .trim()
    .replace(/^```(?:markdown|md)?/i, "")
    .replace(/```$/i, "")
    .trim();
}

function stringValue(value) {
  return typeof value === "string" ? value.trim() : "";
}

function stringList(value) {
  if (Array.isArray(value)) {
    return value.map((item) => String(item).trim()).filter(Boolean);
  }
  if (typeof value === "string") {
    return value.split(/\r?\n/).map((item) => item.trim()).filter(Boolean);
  }
  return [];
}

function normalizeDetailAnalysis(parsed, model) {
  const questions = Array.isArray(parsed.confirmationQuestions) ? parsed.confirmationQuestions : [];
  const candidateSubtasks = Array.isArray(parsed.candidateSubtasks) ? parsed.candidateSubtasks : [];
  const implementationSlices = Array.isArray(parsed.implementationSlices) ? parsed.implementationSlices : [];
  const sourceTrace = Array.isArray(parsed.sourceTrace) ? parsed.sourceTrace : [];
  return {
    provider: activeProvider,
    model,
    summary: stringValue(parsed.summary),
    sourceTrace: sourceTrace.map((item, index) => ({
      source: stringValue(item.source) || `source-${index + 1}`,
      evidence: stringValue(item.evidence)
    })),
    targetImplementation: stringValue(parsed.targetImplementation),
    currentProgress: stringList(parsed.currentProgress),
    gapCheck: stringList(parsed.gapCheck),
    implementationPlan: stringValue(parsed.implementationPlan),
    implementationSlices: implementationSlices.map((item, index) => ({
      name: stringValue(item.name) || `实现切片 ${index + 1}`,
      goal: stringValue(item.goal),
      files: stringList(item.files),
      dependencies: stringList(item.dependencies),
      doneWhen: stringList(item.doneWhen)
    })),
    impactScope: Array.isArray(parsed.impactScope) ? parsed.impactScope.map((item, index) => ({
      file: stringValue(item.file) || stringValue(item.path) || `scope-${index + 1}`,
      reason: stringValue(item.reason)
    })) : [],
    risks: stringList(parsed.risks),
    confirmationQuestions: questions.map((item, index) => ({
      id: stringValue(item.id) || `q${index + 1}`,
      question: stringValue(item.question),
      type: stringValue(item.type) || "requirement",
      impact: stringValue(item.impact),
      recommended: stringValue(item.recommended),
      confirmedAnswer: stringValue(item.confirmedAnswer)
    })).filter((item) => item.question),
    candidateSubtasks: candidateSubtasks.map((item, index) => ({
      id: stringValue(item.id) || `subtask-${index + 1}`,
      title: stringValue(item.title) || `候选开发任务 ${index + 1}`,
      objective: stringValue(item.objective),
      constraints: stringList(item.constraints),
      acceptance: stringList(item.acceptance),
      files: stringList(item.files)
    })),
    testFocus: stringList(parsed.testFocus)
  };
}

function writeDetailAnalysisReport(task, feature, detail) {
  const reportsDir = path.join(taskStoreDir, "reports");
  fs.mkdirSync(reportsDir, { recursive: true });
  const fileName = `${task.id}.html`;
  const reportPath = path.join(reportsDir, fileName);
  fs.writeFileSync(reportPath, renderDetailAnalysisHtml(feature, detail), "utf8");
  return { reportPath, reportUrl: `/reports/${fileName}` };
}

function renderDetailAnalysisHtml(feature, detail) {
  const list = (items) => items?.length ? `<ul>${items.map((item) => `<li>${escapeHtml(String(item))}</li>`).join("")}</ul>` : "<p class=\"muted\">暂无。</p>";
  const sourceTrace = detail.sourceTrace?.length ? detail.sourceTrace.map((item) => `<li><strong>${escapeHtml(item.source)}</strong> ${escapeHtml(item.evidence || "")}</li>`).join("") : "<li>暂无明确来源追踪。</li>";
  const slices = detail.implementationSlices?.length ? detail.implementationSlices.map((item, index) => `
    <article class="card">
      <h3>${index + 1}. ${escapeHtml(item.name)}</h3>
      <p>${escapeHtml(item.goal || "")}</p>
      <h4>涉及文件</h4>${list(item.files)}
      <h4>依赖</h4>${list(item.dependencies)}
      <h4>完成标准</h4>${list(item.doneWhen)}
    </article>`).join("") : "<p class=\"muted\">暂无实现切片。</p>";
  const questions = detail.confirmationQuestions?.length ? detail.confirmationQuestions.map((item, index) => `
    <article class="card">
      <h3>${index + 1}. ${escapeHtml(item.question)}</h3>
      <p><strong>类型：</strong>${escapeHtml(item.type)}</p>
      ${item.impact ? `<p><strong>影响：</strong>${escapeHtml(item.impact)}</p>` : ""}
      <p><strong>推荐方案：</strong>${escapeHtml(item.recommended || "按现有项目约定处理")}</p>
      ${item.confirmedAnswer ? `<p><strong>确认结论：</strong>${escapeHtml(item.confirmedAnswer)}</p>` : ""}
    </article>`).join("") : "<p class=\"muted\">暂无待确认点。</p>";
  const subtasks = detail.candidateSubtasks?.length ? detail.candidateSubtasks.map((item, index) => `
    <article class="card">
      <h3>${index + 1}. ${escapeHtml(item.title)}</h3>
      <p>${escapeHtml(item.objective || "")}</p>
      <h4>涉及文件</h4>${list(item.files)}
      <h4>验收关注</h4>${list(item.acceptance)}
      <h4>约束</h4>${list(item.constraints)}
    </article>`).join("") : "<p class=\"muted\">暂无候选 subTask。</p>";
  const impact = detail.impactScope?.length ? detail.impactScope.map((item) => `<li><strong>${escapeHtml(item.file)}</strong> ${escapeHtml(item.reason || "")}</li>`).join("") : "<li>暂无明确影响范围。</li>";
  return `<!doctype html>
<html lang="zh-CN"><head><meta charset="utf-8"><title>${escapeHtml(feature.title)} - 细粒度分析</title>
<style>body{font-family:Arial,"Microsoft YaHei",sans-serif;margin:0;background:#f6f7f9;color:#1f2933}header{background:#17202a;color:#fff;padding:28px 36px}main{max-width:1100px;margin:0 auto;padding:28px 24px}section{margin-bottom:24px}.card{background:#fff;border:1px solid #d8dee6;border-radius:8px;padding:16px;margin:12px 0}.muted{color:#6b7280}h1,h2,h3{margin-top:0}li{margin:6px 0}pre{white-space:pre-wrap}</style>
</head><body><header><h1>${escapeHtml(feature.title)}</h1><p>细粒度需求分析与候选 subTask 报告</p></header><main>
<section><h2>来源追踪</h2><div class="card"><ul>${sourceTrace}</ul></div></section>
<section><h2>目标实现</h2><div class="card"><p>${escapeHtml(detail.summary || "")}</p><pre>${escapeHtml(detail.targetImplementation || detail.implementationPlan || "")}</pre></div></section>
<section><h2>当前进度与差距</h2><div class="card"><h4>当前进度</h4>${list(detail.currentProgress)}<h4>差距检查</h4>${list(detail.gapCheck)}</div></section>
<section><h2>实现切片</h2>${slices}</section>
<section><h2>影响范围</h2><div class="card"><ul>${impact}</ul></div></section>
<section><h2>待确认点</h2>${questions}</section>
<section><h2>候选 subTask</h2>${subtasks}</section>
<section><h2>风险</h2><div class="card">${list(detail.risks)}</div></section>
<section><h2>测试关注</h2><div class="card">${list(detail.testFocus)}</div></section>
</main></body></html>`;
}

function escapeHtml(value) {
  return String(value ?? "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;")
    .replace(/'/g, "&#39;");
}

function readJson(req) {
  return new Promise((resolve, reject) => {
    let body = "";
    req.on("data", (chunk) => {
      body += chunk;
      if (body.length > 10_000_000) {
        req.destroy();
        reject(new Error("请求体过大。"));
      }
    });
    req.on("end", () => {
      try {
        resolve(JSON.parse(body || "{}"));
      } catch (error) {
        reject(new Error("JSON 请求体解析失败。"));
      }
    });
    req.on("error", reject);
  });
}

function readBuffer(req, maxBytes) {
  return new Promise((resolve, reject) => {
    const chunks = [];
    let total = 0;
    req.on("data", (chunk) => {
      total += chunk.length;
      if (total > maxBytes) {
        req.destroy();
        reject(new Error("请求体过大。"));
        return;
      }
      chunks.push(chunk);
    });
    req.on("end", () => resolve(Buffer.concat(chunks)));
    req.on("error", reject);
  });
}

function sendFile(res, filePath, type) {
  fs.readFile(filePath, (error, data) => {
    if (error) {
      sendJson(res, 404, { error: "File not found" });
      return;
    }
    res.writeHead(200, { "Content-Type": type });
    res.end(data);
  });
}

function sendJson(res, status, payload) {
  sendCors(res, status, { "Content-Type": "application/json;charset=utf-8" });
  res.end(JSON.stringify(payload));
}

function sendCors(res, status, headers = {}) {
  res.writeHead(status, {
    "Access-Control-Allow-Origin": "*",
    "Access-Control-Allow-Methods": "GET,POST,OPTIONS",
    "Access-Control-Allow-Headers": "Content-Type,Authorization",
    ...headers
  });
}

function safeDetail(raw) {
  return String(raw || "").slice(0, 1000);
}

server.on("error", (error) => {
  if (error.code === "EADDRINUSE") {
    console.error(`Port ${PORT} is already in use. The workbench may already be running at http://localhost:${PORT}/`);
    console.error("Close the existing node process or change the port in appkey.config.json.");
    process.exit(1);
  }

  console.error(error);
  process.exit(1);
});

initTaskDatabase()
  .then(() => {
    server.listen(PORT, () => {
      console.log(`Client dev doc server running at http://localhost:${PORT}/`);
      console.log(`AI provider: ${activeProvider}`);
      console.log(`AI model: ${AI_MODEL}`);
      if (AI_MAX_TOKENS > 0) {
        console.log(`AI max tokens: ${AI_MAX_TOKENS}`);
      }
      console.log(`Task database: ${taskStoreDbPath}`);
      console.log(`DOCX parse timeout: ${DOCX_PARSE_TIMEOUT_MS} ms`);
    });
  })
  .catch((error) => {
    console.error("Failed to initialize task database:", error.message || error);
    process.exit(1);
  });
