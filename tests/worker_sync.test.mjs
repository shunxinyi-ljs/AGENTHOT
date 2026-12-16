import assert from "node:assert/strict";
import test from "node:test";

import worker from "../deploy/cron-worker/src/index.js";

const ENV = {
  GITHUB_TOKEN: "gh-test-token",
  GITHUB_REPO: "shunxinyi-ljs/AGENTHOT",
  SYNC_KEY: "super-secret-key",
};

function postSync(body, { key = ENV.SYNC_KEY, origin = "https://shunxinyi-ljs.github.io", env = ENV } = {}) {
  const headers = { "Content-Type": "application/json" };
  if (origin) headers.Origin = origin;
  if (key !== null && key !== undefined) headers["X-Sync-Key"] = key;
  return worker.fetch(
    new Request("https://worker.example/sync", {
      method: "POST",
      headers,
      body: typeof body === "string" ? body : JSON.stringify(body),
    }),
    env,
  );
}

function mockGithub({ status = 204, text = "" } = {}) {
  const calls = [];
  const originalFetch = globalThis.fetch;
  const originalError = console.error;
  globalThis.fetch = async (url, init) => {
    calls.push({ url, init });
    return new Response(status === 204 ? null : text, { status });
  };
  console.error = () => {};
  return {
    calls,
    restore() {
      globalThis.fetch = originalFetch;
      console.error = originalError;
    },
  };
}

test("scheduled dispatch still triggers crawl-deploy", async () => {
  const mock = mockGithub();
  try {
    await worker.scheduled({ cron: "5 0 * * *" }, ENV);
    assert.equal(mock.calls.length, 1);
    assert.match(mock.calls[0].url, /workflows\/crawl-deploy\.yml\/dispatches$/);
    assert.deepEqual(JSON.parse(mock.calls[0].init.body), { ref: "main" });
    assert.equal(mock.calls[0].init.headers.Authorization, "Bearer gh-test-token");
  } finally {
    mock.restore();
  }
});

test("paths other than /sync return 404", async () => {
  const response = await worker.fetch(new Request("https://worker.example/other"), ENV);
  assert.equal(response.status, 404);
});

test("CORS preflight allows production and local development origins", async () => {
  for (const origin of [
    "https://shunxinyi-ljs.github.io",
    "http://localhost:5173",
    "http://127.0.0.1:4173",
  ]) {
    const response = await worker.fetch(
      new Request("https://worker.example/sync", { method: "OPTIONS", headers: { Origin: origin } }),
      ENV,
    );
    assert.equal(response.status, 204);
    assert.equal(response.headers.get("Access-Control-Allow-Origin"), origin);
    assert.match(response.headers.get("Access-Control-Allow-Headers"), /X-Sync-Key/);
    assert.match(response.headers.get("Access-Control-Allow-Methods"), /POST/);
  }
  const blocked = await worker.fetch(
    new Request("https://worker.example/sync", {
      method: "OPTIONS",
      headers: { Origin: "https://evil.example" },
    }),
    ENV,
  );
  assert.equal(blocked.status, 403);
});

test("missing SYNC_KEY configuration returns 503", async () => {
  const response = await postSync(
    { action: "favorite_add", ids: ["0123456789abcdef"] },
    { env: { GITHUB_TOKEN: "x" } },
  );
  assert.equal(response.status, 503);
});

test("missing or wrong X-Sync-Key returns 401 without echoing key", async () => {
  const missing = await postSync(
    { action: "favorite_add", ids: ["0123456789abcdef"] },
    { key: null },
  );
  assert.equal(missing.status, 401);
  assert.ok(!(await missing.text()).includes(ENV.SYNC_KEY));

  const wrong = await postSync(
    { action: "favorite_add", ids: ["0123456789abcdef"] },
    { key: "wrong-key-value" },
  );
  assert.equal(wrong.status, 401);
  const text = await wrong.text();
  assert.ok(!text.includes("wrong-key-value"));
  assert.ok(!text.includes(ENV.SYNC_KEY));
});

test("validates JSON, action whitelist, ids, dedupe and caps", async () => {
  const mock = mockGithub();
  try {
    const cases = [
      ["not json", 400],
      [{ action: "favorite_add", ids: ["0123456789abcdef"], extra: true }, 202],
      [{ action: "nope", ids: ["0123456789abcdef"] }, 400],
      [{ action: "favorite_add", ids: [] }, 400],
      [{ action: "favorite_add", ids: ["0123456789abcde"] }, 400],
      [{ action: "favorite_add", ids: ["zzzzzzzzzzzzzzzz"] }, 400],
      [{ action: "favorite_add", ids: "0123456789abcdef" }, 400],
      [{ action: "favorite_add", ids: [123] }, 400],
    ];
    for (const [body, expected] of cases) {
      const response = await postSync(body);
      assert.equal(response.status, expected, JSON.stringify(body));
    }

    const deduped = await postSync({
      action: "favorite_add",
      ids: ["0123456789ABCDEF", "0123456789abcdef", "abcdef0123456789"],
    });
    assert.equal(deduped.status, 202);
    const body = JSON.parse(mock.calls.at(-1).init.body);
    assert.equal(body.inputs.action, "favorite_add");
    assert.equal(body.inputs.ids, "0123456789abcdef,abcdef0123456789");

    const tooManyFavorites = Array.from({ length: 501 }, (_, index) =>
      index.toString(16).padStart(16, "0"),
    );
    const capFav = await postSync({ action: "favorite_add", ids: tooManyFavorites });
    assert.equal(capFav.status, 400);

    const tooManyDeletes = Array.from({ length: 201 }, (_, index) =>
      (index + 1000).toString(16).padStart(16, "0"),
    );
    const capDelete = await postSync({ action: "delete", ids: tooManyDeletes });
    assert.equal(capDelete.status, 400);

    const exactly200 = await postSync({ action: "delete", ids: tooManyDeletes.slice(0, 200) });
    assert.equal(exactly200.status, 202);
  } finally {
    mock.restore();
  }
});

test("successful sync dispatches quick-sync workflow and returns 202", async () => {
  const mock = mockGithub();
  try {
    const response = await postSync({
      action: "delete",
      ids: ["0123456789abcdef", "0123456789abcdef"],
    });
    assert.equal(response.status, 202);
    assert.equal(response.headers.get("Access-Control-Allow-Origin"), "https://shunxinyi-ljs.github.io");
    const json = await response.json();
    assert.equal(json.ok, true);
    assert.equal(json.action, "delete");
    assert.equal(json.count, 1);
    assert.equal(mock.calls.length, 1);
    const call = mock.calls[0];
    assert.match(call.url, /\/repos\/shunxinyi-ljs\/AGENTHOT\/actions\/workflows\/quick-sync\.yml\/dispatches$/);
    assert.deepEqual(JSON.parse(call.init.body), {
      ref: "main",
      inputs: { action: "delete", ids: "0123456789abcdef" },
    });
  } finally {
    mock.restore();
  }
});

test("dispatch failures return generic 502 without GitHub details", async () => {
  const mock = mockGithub({ status: 500, text: "internal-detail-secret" });
  try {
    const response = await postSync({ action: "favorite_remove", ids: ["0123456789abcdef"] });
    assert.equal(response.status, 502);
    const text = await response.text();
    assert.ok(!text.includes("internal-detail-secret"));
    assert.ok(!text.includes("gh-test-token"));
  } finally {
    mock.restore();
  }
});
