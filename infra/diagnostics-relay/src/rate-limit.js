// Limite de taxa por instalação (ou IP). Usa KV quando o binding RATE_LIMIT_KV
// estiver configurado; sem KV, usa memória do isolate (limite aproximado).

const memory = new Map();

export function rateLimitKey(request, installId) {
  if (installId) return `inst:${installId}`;
  const ip = request.headers.get("CF-Connecting-IP") || request.headers.get("X-Forwarded-For") || "desconhecido";
  return `ip:${String(ip).split(",")[0].trim().slice(0, 64)}`;
}

export async function checkRateLimit(env, key, nowMs = Date.now()) {
  const max = Math.max(1, Number.parseInt(env.RATE_LIMIT_MAX || "20", 10) || 20);
  const windowSeconds = 3600;
  const windowStart = Math.floor(nowMs / 1000 / windowSeconds) * windowSeconds;
  const resetAtMs = (windowStart + windowSeconds) * 1000;
  const kvKey = `rl:${key}:${windowStart}`;
  const kv = env.RATE_LIMIT_KV;
  if (kv && typeof kv.get === "function" && typeof kv.put === "function") {
    const current = Number.parseInt((await kv.get(kvKey)) || "0", 10) || 0;
    if (current >= max) return { allowed: false, retryAfterSeconds: Math.max(1, Math.ceil((resetAtMs - nowMs) / 1000)) };
    await kv.put(kvKey, String(current + 1), { expirationTtl: windowSeconds + 60 });
    return { allowed: true };
  }
  const memKey = `${key}:${windowStart}`;
  const current = memory.get(memKey) || 0;
  if (current >= max) return { allowed: false, retryAfterSeconds: Math.max(1, Math.ceil((resetAtMs - nowMs) / 1000)) };
  memory.set(memKey, current + 1);
  if (memory.size > 5000) {
    for (const k of memory.keys()) {
      if (!k.endsWith(`:${windowStart}`)) memory.delete(k);
    }
  }
  return { allowed: true };
}

export function resetMemoryRateLimit() {
  memory.clear();
}
