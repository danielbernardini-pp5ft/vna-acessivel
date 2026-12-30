#!/usr/bin/env node
// Baixa automaticamente os relatórios de diagnóstico do VNA Acessível.
// Cada relatório é uma issue do GitHub com o rótulo "diagnostics".
// Somente leitura no GitHub; os arquivos são gravados em uma pasta local.

import { execFileSync } from "node:child_process";
import { existsSync, mkdirSync, readFileSync, writeFileSync } from "node:fs";
import { join, resolve } from "node:path";
import { parseArgs } from "node:util";

const API = "https://api.github.com";
const USAGE = `Uso:
  node tools/diagnostics/fetch-reports.mjs [opções]

Opções:
  --out <pasta>       Pasta de destino (padrão: relatorios-diagnostico)
  --repo <owner/name> Repositório (padrão: danielbernardini-pp5ft/vna-acessivel)
  --label <rótulo>    Rótulo das issues (padrão: diagnostics)
  --state <estado>    all | open | closed (padrão: all)
  --watch             Fica rodando e baixa periodicamente
  --interval <seg>    Intervalo do --watch em segundos (padrão: 300)
  -h, --help          Mostra esta ajuda

Token do GitHub: variável GITHUB_TOKEN ou GH_TOKEN; se não houver,
usa o token do GitHub CLI (gh auth token).

Exemplos:
  node tools/diagnostics/fetch-reports.mjs
  node tools/diagnostics/fetch-reports.mjs --watch --interval 300
`;

function fail(message) {
  console.error("Erro: " + message);
  process.exit(1);
}

function loadToken() {
  const env = process.env.GITHUB_TOKEN || process.env.GH_TOKEN;
  if (env && env.trim()) return env.trim();
  try {
    const token = execFileSync("gh", ["auth", "token"], {
      encoding: "utf8",
      stdio: ["ignore", "pipe", "ignore"],
    }).trim();
    if (token) return token;
  } catch {
    // gh indisponível ou sem login
  }
  fail(
    "token do GitHub não encontrado. Defina GITHUB_TOKEN/GH_TOKEN ou rode 'gh auth login'.",
  );
}

async function github(token, path) {
  const response = await fetch(`${API}${path}`, {
    headers: {
      Authorization: `Bearer ${token}`,
      Accept: "application/vnd.github+json",
      "X-GitHub-Api-Version": "2022-11-28",
      "User-Agent": "vna-acessivel-diagnostics-downloader",
    },
  });
  if (!response.ok) {
    const body = (await response.text()).replace(/\s+/g, " ").slice(0, 240);
    throw new Error(`GitHub respondeu HTTP ${response.status} em ${path}: ${body}`);
  }
  return response.json();
}

async function listIssues(token, repo, label, state) {
  const issues = [];
  for (let page = 1; ; page++) {
    const path =
      `/repos/${repo}/issues?labels=${encodeURIComponent(label)}` +
      `&state=${encodeURIComponent(state)}&per_page=100&page=${page}`;
    const items = await github(token, path);
    if (!Array.isArray(items) || items.length === 0) break;
    issues.push(...items.filter((item) => !item.pull_request));
    if (items.length < 100) break;
  }
  return issues;
}

async function listComments(token, repo, number) {
  const comments = [];
  for (let page = 1; ; page++) {
    const items = await github(
      token,
      `/repos/${repo}/issues/${number}/comments?per_page=100&page=${page}`,
    );
    if (!Array.isArray(items) || items.length === 0) break;
    comments.push(...items);
    if (items.length < 100) break;
  }
  return comments;
}

function issueFiles(number) {
  const name = "issue-" + String(number).padStart(4, "0");
  return { json: name + ".json", md: name + ".md" };
}

function buildMarkdown(issue) {
  const lines = [];
  lines.push(`# ${issue.title || "Issue #" + issue.number}`);
  lines.push("");
  lines.push(`- Issue: #${issue.number} (${issue.state})`);
  if (issue.html_url) lines.push(`- URL: ${issue.html_url}`);
  lines.push(`- Criada em: ${issue.created_at || ""}`);
  lines.push(`- Atualizada em: ${issue.updated_at || ""}`);
  if (issue.closed_at) lines.push(`- Fechada em: ${issue.closed_at}`);
  const labels = (issue.labels || []).map((l) => (typeof l === "string" ? l : l.name));
  if (labels.length > 0) lines.push(`- Rótulos: ${labels.join(", ")}`);
  lines.push("");
  lines.push("## Relatório");
  lines.push("");
  lines.push(issue.body || "(sem conteúdo)");
  lines.push("");
  if (issue.comments && issue.comments.length > 0) {
    lines.push("## Comentários");
    lines.push("");
    for (const comment of issue.comments) {
      const author = comment.user && comment.user.login ? comment.user.login : "desconhecido";
      lines.push(`### ${author} — ${comment.created_at || ""}`);
      lines.push("");
      lines.push(comment.body || "");
      lines.push("");
    }
  }
  return lines.join("\n").replace(/\s+$/, "") + "\n";
}

function readIndex(path) {
  try {
    const data = JSON.parse(readFileSync(path, "utf8"));
    if (data && typeof data === "object" && data.issues && typeof data.issues === "object") {
      return data;
    }
  } catch {
    // arquivo novo ou corrompido: recomeça o índice
  }
  return { issues: {} };
}

async function runOnce(options, token) {
  const outDir = resolve(options.out);
  mkdirSync(outDir, { recursive: true });
  const indexPath = join(outDir, "index.json");
  const index = readIndex(indexPath);
  index.repo = options.repo;
  index.label = options.label;
  index.state = options.state;

  const issues = await listIssues(token, options.repo, options.label, options.state);
  let downloaded = 0;
  let unchanged = 0;

  for (const issue of issues) {
    const number = issue.number;
    const files = issueFiles(number);
    const previous = index.issues[String(number)];
    const jsonPath = join(outDir, files.json);
    const mdPath = join(outDir, files.md);
    if (
      previous &&
      previous.updated_at === issue.updated_at &&
      existsSync(jsonPath) &&
      existsSync(mdPath)
    ) {
      unchanged++;
      continue;
    }
    const comments = await listComments(token, options.repo, number);
    const record = {
      number,
      title: issue.title || "",
      state: issue.state || "",
      state_reason: issue.state_reason || null,
      labels: (issue.labels || []).map((l) => (typeof l === "string" ? l : l.name)),
      created_at: issue.created_at || "",
      updated_at: issue.updated_at || "",
      closed_at: issue.closed_at || null,
      html_url: issue.html_url || "",
      author: issue.user && issue.user.login ? issue.user.login : "",
      body: issue.body || "",
      comments: comments.map((comment) => ({
        id: comment.id,
        author: comment.user && comment.user.login ? comment.user.login : "",
        created_at: comment.created_at || "",
        body: comment.body || "",
        html_url: comment.html_url || "",
      })),
    };
    writeFileSync(jsonPath, JSON.stringify(record, null, 2) + "\n", "utf8");
    writeFileSync(mdPath, buildMarkdown({ ...issue, comments }), "utf8");
    index.issues[String(number)] = {
      title: record.title,
      state: record.state,
      updated_at: record.updated_at,
      json: files.json,
      md: files.md,
    };
    downloaded++;
    console.log(`  #${number} ${record.state}: ${record.title}`);
  }

  index.generated_at = new Date().toISOString();
  writeFileSync(indexPath, JSON.stringify(index, null, 2) + "\n", "utf8");
  console.log(
    `Relatórios: ${downloaded} baixado(s)/atualizado(s), ${unchanged} sem mudança(s), ` +
      `${issues.length} issue(s) com o rótulo "${options.label}". Pasta: ${outDir}`,
  );
}

async function main() {
  let parsed;
  try {
    parsed = parseArgs({
      options: {
        out: { type: "string", default: "relatorios-diagnostico" },
        repo: { type: "string", default: "danielbernardini-pp5ft/vna-acessivel" },
        label: { type: "string", default: "diagnostics" },
        state: { type: "string", default: "all" },
        watch: { type: "boolean", default: false },
        interval: { type: "string", default: "300" },
        help: { type: "boolean", short: "h", default: false },
      },
      allowPositionals: false,
    });
  } catch (error) {
    fail(String(error && error.message ? error.message : error) + "\n\n" + USAGE);
  }
  const values = parsed.values;
  if (values.help) {
    console.log(USAGE);
    return;
  }
  if (!/^[^/\s]+\/[^/\s]+$/.test(values.repo)) fail("--repo deve ser owner/nome.");
  if (!["all", "open", "closed"].includes(values.state)) fail("--state deve ser all, open ou closed.");
  const intervalSeconds = Number(values.interval);
  if (values.watch && (!Number.isFinite(intervalSeconds) || intervalSeconds < 5)) {
    fail("--interval deve ser um número de segundos maior ou igual a 5.");
  }
  const options = {
    out: values.out,
    repo: values.repo,
    label: values.label || "diagnostics",
    state: values.state,
  };
  const token = loadToken();

  if (!values.watch) {
    await runOnce(options, token);
    return;
  }
  console.log(
    `Modo automático: baixando a cada ${intervalSeconds}s (Ctrl+C para parar). ` +
      `Repositório: ${options.repo}; rótulo: ${options.label}; pasta: ${resolve(options.out)}`,
  );
  for (;;) {
    try {
      await runOnce(options, token);
    } catch (error) {
      console.error(
        `Erro na execução: ${error && error.message ? error.message : error}. ` +
          `Tentando de novo em ${intervalSeconds}s.`,
      );
    }
    await new Promise((resolveSleep) => setTimeout(resolveSleep, intervalSeconds * 1000));
  }
}

main().catch((error) => {
  console.error("Erro: " + (error && error.message ? error.message : String(error)));
  process.exit(1);
});
