// Tests exercise the actual route logic with NextResponse/fetch mocked; no real API.
// Node 22.13+ (recommended Node 24): node --test tests/shopdonk/models-proxy.test.mjs
import { test } from "node:test";
import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import { stripTypeScriptTypes } from "node:module";

const file = await readFile(new URL("../../frontend/src/app/api/models/route.ts", import.meta.url), "utf8");
const source = stripTypeScriptTypes(file.replace(
  'import { NextResponse } from "next/server";',
  "const NextResponse = Response;",
));
const { GET } = await import("data:text/javascript," + encodeURIComponent(source));

test("forwards backend provider/default at runtime without leaking private fields", async (t) => {
  process.env.MEDBOT_API_URL = "http://backend:8000";
  t.mock.method(globalThis, "fetch", async (url, init) => {
    assert.equal(url, "http://backend:8000/models");
    assert.equal(init.cache, "no-store");
    return Response.json({
      default: "shopdonk",
      providers: ["ollama", "gemini", "shopdonk"].map(id => ({
        id, label: id, model: "mock-model", ready: true, note: "mock",
        api_key: "secret-fixture",
      })),
    });
  });
  const result = await GET();
  assert.equal(result.status, 200);
  assert.equal(result.headers.get("Cache-Control"), "no-store");
  const data = await result.json();
  assert.equal(data.default, "shopdonk");
  assert.equal(data.providers.length, 3);
  assert.equal(data.providers[2].id, "shopdonk");
  assert.equal(data.providers[2].api_key, undefined);
});

test("backend connection failure is not a fake list", async (t) => {
  t.mock.method(globalThis, "fetch", async () => { throw new Error("connection refused"); });
  const result = await GET();
  assert.equal(result.status, 503);
  assert.equal((await result.json()).providers, undefined);
});

test("invalid response is rejected", async (t) => {
  t.mock.method(globalThis, "fetch", async () => Response.json({ hello: true }));
  assert.equal((await GET()).status, 502);
});
