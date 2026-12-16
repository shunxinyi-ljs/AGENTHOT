const GITHUB_API = "https://api.github.com";
const PROD_ORIGIN = "https://shunxinyi-ljs.github.io";
const LOCAL_ORIGIN_RE = /^https?:\/\/(localhost|127\.0\.0\.1)(:\d+)?$/;
const SYNC_ACTIONS = {
  favorite_add: { maxIds: 500 },
  favorite_remove: { maxIds: 500 },
  delete: { maxIds: 200 },
};
const ID_RE = /^[0-9a-fA-F]{16}$/;
const MAX_IDS_LENGTH = 60000;
const JSON_HEADERS = { "Content-Type": "application/json; charset=utf-8" };

function isAllowedOrigin(origin) {
  if (!origin) return false;
  return origin === PROD_ORIGIN || LOCAL_ORIGIN_RE.test(origin);
}

function corsHeaders(request) {
  const origin = request.headers.get("Origin");
  if (!isAllowedOrigin(origin)) return {};
  return {
    "Access-Control-Allow-Origin": origin,
    "Access-Control-Allow-Methods": "POST, OPTIONS",
    "Access-Control-Allow-Headers": "Content-Type, X-Sync-Key",
    "Access-Control-Max-Age": "600",
    Vary: "Origin",
  };
}

function jsonResponse(body, status, request) {
  return new Response(JSON.stringify(body), {
    status,
    headers: { ...JSON_HEADERS, ...corsHeaders(request) },
  });
}

function safeEqual(left, right) {
  const a = new TextEncoder().encode(String(left));
  const b = new TextEncoder().encode(String(right));
  let diff = a.length ^ b.length;
  const length = Math.max(a.length, b.length);
  for (let index = 0; index < length; index += 1) {
    diff |= (a[index] ?? 0) ^ (b[index] ?? 0);
  }
  return diff === 0;
}

function validateSyncPayload(payload) {
  if (!payload || typeof payload !== "object" || Array.isArray(payload)) {
    return { error: "请求体必须是 JSON 对象" };
  }
  const action = payload.action;
  if (typeof action !== "string" || !Object.prototype.hasOwnProperty.call(SYNC_ACTIONS, action)) {
    return { error: "不支持的 action" };
  }
  if (!Array.isArray(payload.ids) || payload.ids.length === 0) {
    return { error: "ids 必须是非空数组" };
  }
  const ids = [];
  const seen = new Set();
  for (const raw of payload.ids) {
    if (typeof raw !== "string" || !ID_RE.test(raw)) {
      return { error: "ids 只能包含 16 位十六进制 id" };
    }
    const id = raw.toLowerCase();
    if (!seen.has(id)) {
      seen.add(id);
      ids.push(id);
    }
  }
  const { maxIds } = SYNC_ACTIONS[action];
  if (ids.length > maxIds) {
    return { error: `ids 数量超过上限 ${maxIds}` };
  }
  if (ids.join(",").length > MAX_IDS_LENGTH) {
    return { error: "ids 过长，请分批提交" };
  }
  return { action, ids };
}

async function dispatchWorkflow(env, { workflow, ref, inputs = null, label }) {
  const token = env.GITHUB_TOKEN;
  if (!token) {
    throw new Error("GITHUB_TOKEN secret is not configured");
  }

  const repo = env.GITHUB_REPO || "shunxinyi-ljs/AGENTHOT";
  const url = `${GITHUB_API}/repos/${repo}/actions/workflows/${workflow}/dispatches`;
  const payload = inputs ? { ref, inputs } : { ref };

  const response = await fetch(url, {
    method: "POST",
    headers: {
      Accept: "application/vnd.github+json",
      Authorization: `Bearer ${token}`,
      "Content-Type": "application/json",
      "User-Agent": "agenthot-cron-worker",
      "X-GitHub-Api-Version": "2022-11-28",
    },
    body: JSON.stringify(payload),
  });

  if (!response.ok) {
    const detail = (await response.text()).slice(0, 300);
    throw new Error(`workflow dispatch failed: HTTP ${response.status} ${detail}`);
  }

  console.log(`dispatched ${repo}/${workflow}@${ref} from ${label || "scheduled trigger"}`);
}

export default {
  async scheduled(controller, env) {
    await dispatchWorkflow(env, {
      workflow: env.GITHUB_WORKFLOW || "crawl-deploy.yml",
      ref: env.GITHUB_REF || "main",
      inputs: null,
      label: controller.cron,
    });
  },

  async fetch(request, env) {
    const url = new URL(request.url);
    if (url.pathname !== "/sync") {
      return new Response("Not Found", {
        status: 404,
        headers: { "Content-Type": "text/plain; charset=utf-8" },
      });
    }

    if (request.method === "OPTIONS") {
      if (!isAllowedOrigin(request.headers.get("Origin"))) {
        return new Response(null, { status: 403 });
      }
      return new Response(null, { status: 204, headers: corsHeaders(request) });
    }

    if (request.method !== "POST") {
      const headers = { ...JSON_HEADERS, Allow: "POST, OPTIONS", ...corsHeaders(request) };
      return new Response(JSON.stringify({ error: "method not allowed" }), { status: 405, headers });
    }

    if (!env.SYNC_KEY) {
      return jsonResponse({ error: "同步接口未配置口令" }, 503, request);
    }

    const providedKey = request.headers.get("X-Sync-Key");
    if (!providedKey || !safeEqual(providedKey, env.SYNC_KEY)) {
      return jsonResponse({ error: "未授权" }, 401, request);
    }

    let payload;
    try {
      payload = await request.json();
    } catch {
      return jsonResponse({ error: "请求体不是合法 JSON" }, 400, request);
    }

    const validated = validateSyncPayload(payload);
    if (validated.error) {
      return jsonResponse({ error: validated.error }, 400, request);
    }

    try {
      await dispatchWorkflow(env, {
        workflow: env.GITHUB_QUICK_SYNC_WORKFLOW || "quick-sync.yml",
        ref: env.GITHUB_REF || "main",
        inputs: {
          action: validated.action,
          ids: validated.ids.join(","),
        },
        label: `sync ${validated.action}`,
      });
    } catch (error) {
      console.error(`quick sync dispatch failed: ${error instanceof Error ? error.message : "unknown"}`);
      return jsonResponse({ error: "同步任务提交失败，请稍后重试" }, 502, request);
    }

    return jsonResponse(
      {
        ok: true,
        accepted: true,
        action: validated.action,
        count: validated.ids.length,
      },
      202,
      request,
    );
  },
};
