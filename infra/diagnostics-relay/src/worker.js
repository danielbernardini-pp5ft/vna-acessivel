// Cloudflare Worker do diagnóstico remoto do VNA Acessível.
// Recebe POST /v1/reports, valida e limpa o relatório, e abre (ou comenta em)
// uma issue no GitHub usando um GitHub App. Nenhum token do GitHub fica no app.

import {
  MAX_BODY_BYTES,
  buildDuplicateComment,
  buildIssue,
  fingerprintMarker,
  validateReport,
} from "./validation.js";
import {
  addIssueComment,
  createIssue,
  findOpenIssueByFingerprint,
  getInstallationToken,
} from "./github.js";
import { checkRateLimit, rateLimitKey } from "./rate-limit.js";

function json(data, status = 200, headers = {}) {
  return new Response(JSON.stringify(data), {
    status,
    headers: {
      "Content-Type": "application/json; charset=utf-8",
      "Cache-Control": "no-store",
      "X-Content-Type-Options": "nosniff",
      ...headers,
    },
  });
}

function repoForReport(env, report) {
  if (report.platform === "android") return env.GITHUB_REPO_ANDROID;
  return env.GITHUB_REPO_WINDOWS;
}

function missingConfig(env) {
  const missing = [];
  if (!env.GITHUB_REPO_ANDROID || env.GITHUB_REPO_ANDROID === "PREENCHER") missing.push("GITHUB_REPO_ANDROID");
  if (!env.GITHUB_REPO_WINDOWS || env.GITHUB_REPO_WINDOWS === "PREENCHER") missing.push("GITHUB_REPO_WINDOWS");
  if (!env.GITHUB_APP_ID || env.GITHUB_APP_ID === "PREENCHER") missing.push("GITHUB_APP_ID");
  if (!env.GITHUB_INSTALLATION_ID || env.GITHUB_INSTALLATION_ID === "PREENCHER") missing.push("GITHUB_INSTALLATION_ID");
  if (!env.GITHUB_APP_PRIVATE_KEY) missing.push("GITHUB_APP_PRIVATE_KEY");
  return missing;
}

async function handleReport(request, env) {
  const contentType = (request.headers.get("content-type") || "").toLowerCase();
  if (!contentType.includes("application/json")) {
    return json({ error: "unsupported_media_type", message: "Use Content-Type: application/json." }, 415);
  }
  const raw = await request.arrayBuffer();
  if (raw.byteLength > MAX_BODY_BYTES) {
    return json({ error: "payload_too_large", message: `Relatório acima de ${MAX_BODY_BYTES} bytes.` }, 413);
  }
  let payload;
  try {
    payload = JSON.parse(new TextDecoder().decode(raw));
  } catch {
    return json({ error: "invalid_json", message: "JSON inválido." }, 400);
  }
  const validation = validateReport(payload);
  if (!validation.ok) {
    return json({ error: validation.error, message: validation.details }, 400);
  }
  const report = validation.report;

  const limit = await checkRateLimit(env, rateLimitKey(request, report.installId));
  if (!limit.allowed) {
    return json(
      { error: "rate_limited", message: "Muitos relatórios enviados. Tente novamente mais tarde." },
      429,
      { "Retry-After": String(limit.retryAfterSeconds) },
    );
  }

  const missing = missingConfig(env);
  if (missing.length > 0) {
    return json({ error: "service_not_configured", message: `Configuração ausente: ${missing.join(", ")}.` }, 503);
  }

  const repo = repoForReport(env, report);
  const scopedEnv = { ...env, GITHUB_REPO: repo };
  try {
    const token = await getInstallationToken(env);
    const marker = fingerprintMarker(report.fingerprint);
    const existing = await findOpenIssueByFingerprint(scopedEnv, token, marker);
    if (existing) {
      await addIssueComment(scopedEnv, token, existing.number, buildDuplicateComment(report));
      console.log(JSON.stringify({ event: "duplicate", report_id: report.reportId, category: report.category, platform: report.platform, issue: existing.number }));
      return json({
        status: "duplicate",
        issue_number: existing.number,
        issue_url: existing.html_url || "",
      });
    }
    const issue = buildIssue(report);
    const labels = (env.ISSUE_LABELS || "diagnostics").split(",").map((s) => s.trim()).filter(Boolean);
    issue.labels = labels;
    const created = await createIssue(scopedEnv, token, issue);
    console.log(JSON.stringify({ event: "issue_created", report_id: report.reportId, category: report.category, platform: report.platform, issue: created.number }));
    return json({
      status: "received",
      issue_number: created.number,
      issue_url: created.url || "",
    });
  } catch (error) {
    console.log(JSON.stringify({ event: "github_error", report_id: report.reportId, category: report.category, platform: report.platform, message: String(error && error.message ? error.message : error) }));
    return json(
      { error: "github_error", message: "Não foi possível registrar o relatório no GitHub. O app tentará de novo." },
      502,
    );
  }
}

export default {
  async fetch(request, env) {
    const url = new URL(request.url);
    if (url.pathname === "/health") {
      if (request.method !== "GET") return json({ error: "method_not_allowed" }, 405, { Allow: "GET" });
      return json({
        status: "ok",
        service: "vna-acessivel-diagnostics",
        configured: missingConfig(env || {}).length === 0,
      });
    }
    if (url.pathname === "/v1/reports") {
      if (request.method !== "POST") return json({ error: "method_not_allowed" }, 405, { Allow: "POST" });
      return handleReport(request, env);
    }
    return json({ error: "not_found" }, 404);
  },
};
