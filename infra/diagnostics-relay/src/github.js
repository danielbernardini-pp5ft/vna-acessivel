// Cliente mínimo do GitHub: JWT do GitHub App, token de instalação e issues.
// A chave privada do App fica somente no segredo do Worker (GITHUB_APP_PRIVATE_KEY).

const API = "https://api.github.com";
const API_VERSION = "2022-11-28";
const tokenCache = new Map();

function base64Url(bytes) {
  let binary = "";
  for (const b of bytes) binary += String.fromCharCode(b);
  return btoa(binary).replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/, "");
}

function pemToDer(pem) {
  const clean = String(pem).replace(/\\n/g, "\n").replace(/-----BEGIN [^-]+-----/g, "").replace(/-----END [^-]+-----/g, "").replace(/\s+/g, "");
  const binary = atob(clean);
  const bytes = new Uint8Array(binary.length);
  for (let i = 0; i < binary.length; i++) bytes[i] = binary.charCodeAt(i);
  return bytes;
}

export async function createAppJwt(appId, privateKeyPem, nowSeconds = Math.floor(Date.now() / 1000)) {
  const encoder = new TextEncoder();
  const header = base64Url(encoder.encode(JSON.stringify({ alg: "RS256", typ: "JWT" })));
  const payload = base64Url(encoder.encode(JSON.stringify({ iat: nowSeconds - 60, exp: nowSeconds + 540, iss: String(appId) })));
  const signingInput = `${header}.${payload}`;
  const key = await crypto.subtle.importKey(
    "pkcs8",
    pemToDer(privateKeyPem),
    { name: "RSASSA-PKCS1-v1_5", hash: "SHA-256" },
    false,
    ["sign"],
  );
  const signature = await crypto.subtle.sign("RSASSA-PKCS1-v1_5", key, encoder.encode(signingInput));
  return `${signingInput}.${base64Url(new Uint8Array(signature))}`;
}

function githubHeaders(token, extra = {}) {
  return {
    Accept: "application/vnd.github+json",
    "X-GitHub-Api-Version": API_VERSION,
    Authorization: `Bearer ${token}`,
    "User-Agent": "vna-acessivel-diagnostics-worker",
    ...extra,
  };
}

export async function getInstallationToken(env, fetchImpl = fetch, nowMs = Date.now()) {
  const cacheKey = `${env.GITHUB_APP_ID}:${env.GITHUB_INSTALLATION_ID}`;
  const cached = tokenCache.get(cacheKey);
  if (cached && cached.expiresAtMs - 5 * 60 * 1000 > nowMs) return cached.token;
  const jwt = await createAppJwt(env.GITHUB_APP_ID, env.GITHUB_APP_PRIVATE_KEY, Math.floor(nowMs / 1000));
  const response = await fetchImpl(`${API}/app/installations/${env.GITHUB_INSTALLATION_ID}/access_tokens`, {
    method: "POST",
    headers: githubHeaders(jwt),
  });
  if (!response.ok) {
    throw new Error(`Falha ao obter token da instalação do GitHub App (HTTP ${response.status}).`);
  }
  const data = await response.json();
  if (!data.token) throw new Error("Resposta do GitHub sem token de instalação.");
  const expiresAtMs = Date.parse(data.expires_at || "") || nowMs + 50 * 60 * 1000;
  tokenCache.set(cacheKey, { token: data.token, expiresAtMs });
  return data.token;
}

export function resetTokenCache() {
  tokenCache.clear();
}

export async function findOpenIssueByFingerprint(env, token, marker, fetchImpl = fetch) {
  const labels = encodeURIComponent(env.ISSUE_LABELS || "diagnostics");
  const url = `${API}/repos/${env.GITHUB_REPO}/issues?state=open&labels=${labels}&per_page=100&sort=created&direction=desc`;
  const response = await fetchImpl(url, { headers: githubHeaders(token) });
  if (!response.ok) throw new Error(`Falha ao listar issues (HTTP ${response.status}).`);
  const issues = await response.json();
  if (!Array.isArray(issues)) return null;
  for (const issue of issues) {
    if (!issue || issue.pull_request) continue;
    if (typeof issue.body === "string" && issue.body.includes(marker)) return issue;
  }
  return null;
}

export async function createIssue(env, token, issue, fetchImpl = fetch) {
  const url = `${API}/repos/${env.GITHUB_REPO}/issues`;
  const post = async (labels) => fetchImpl(url, {
    method: "POST",
    headers: githubHeaders(token, { "Content-Type": "application/json" }),
    body: JSON.stringify({ title: issue.title, body: issue.body, labels }),
  });
  let response = await post(issue.labels);
  if (response.status === 422 && issue.labels.length > 0) {
    // Rótulo inexistente no repositório: tenta novamente sem rótulos.
    response = await post([]);
  }
  if (!response.ok) throw new Error(`Falha ao criar issue (HTTP ${response.status}).`);
  const data = await response.json();
  return { number: data.number, url: data.html_url };
}

export async function addIssueComment(env, token, issueNumber, body, fetchImpl = fetch) {
  const url = `${API}/repos/${env.GITHUB_REPO}/issues/${issueNumber}/comments`;
  const response = await fetchImpl(url, {
    method: "POST",
    headers: githubHeaders(token, { "Content-Type": "application/json" }),
    body: JSON.stringify({ body }),
  });
  if (!response.ok) throw new Error(`Falha ao comentar issue (HTTP ${response.status}).`);
  return response.json();
}
