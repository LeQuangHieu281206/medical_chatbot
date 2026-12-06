// Kiểm thử phần khôi phục hội thoại của frontend (hạng mục #6).
//
// Dùng test runner có sẵn của Node 22 (không cài thêm thư viện): Node tự bỏ
// phần type của file .ts khi import.

import test from "node:test";
import assert from "node:assert/strict";

import { normalizeRestored } from "../../frontend/src/lib/chat-store.ts";

const STORE_KEY = "medbot.chat.v2";

function message(over = {}) {
  return { id: "m1", role: "assistant", content: "", createdAt: 1, ...over };
}

function conversation(over = {}) {
  return {
    id: "c1",
    title: "Đau đầu",
    createdAt: 1,
    messages: [message({ id: "u1", role: "user", content: "đau đầu" })],
    ...over,
  };
}

test("hội thoại không có cờ chờ thì giữ nguyên tham chiếu", () => {
  const state = { conversations: [conversation()], activeId: "c1" };
  assert.equal(normalizeRestored(state), state);
});

test("câu trả lời đang chờ có nội dung chuyển thành interrupted", () => {
  const state = {
    conversations: [
      conversation({
        messages: [
          message({ id: "u1", role: "user", content: "sốt" }),
          message({ id: "a1", content: "Sốt là", pending: true }),
        ],
      }),
    ],
    activeId: "c1",
  };
  const out = normalizeRestored(state);
  const bot = out.conversations[0].messages[1];
  assert.ok(!bot.pending, "không còn cờ chờ");
  assert.equal(bot.interrupted, true);
  assert.equal(bot.content, "Sốt là", "không được xoá chữ đã nhận");
  assert.equal(bot.id, "a1");
});

test("câu trả lời đang chờ rỗng vẫn được giữ và đánh dấu gián đoạn", () => {
  const state = {
    conversations: [
      conversation({
        messages: [
          message({ id: "u1", role: "user", content: "ho" }),
          message({ id: "a1", pending: true }),
        ],
      }),
    ],
    activeId: "c1",
  };
  const bot = normalizeRestored(state).conversations[0].messages[1];
  assert.equal(bot.interrupted, true);
  assert.ok(!bot.pending, "không còn cờ chờ");
  assert.equal(bot.content, "");
});

test("message đã hoàn thành và message người dùng không bị đổi", () => {
  const done = message({ id: "a1", content: "Trả lời đủ", sources: [{ question: "q" }] });
  const user = message({ id: "u1", role: "user", content: "hỏi" });
  const state = {
    conversations: [conversation({ messages: [user, done] })],
    activeId: "c1",
  };
  const out = normalizeRestored(state);
  assert.equal(out, state, "không cần tạo object mới khi không có gì để sửa");
  assert.deepEqual(out.conversations[0].messages, [user, done]);
});

test("nhiều hội thoại cùng lúc: chỉ hội thoại có cờ chờ đổi", () => {
  const clean = conversation({ id: "c1" });
  const pending = conversation({
    id: "c2",
    messages: [
      message({ id: "u2", role: "user", content: "đau bụng" }),
      message({ id: "a2", pending: true }),
    ],
  });
  const out = normalizeRestored({ conversations: [clean, pending], activeId: "c2" });
  assert.equal(out.conversations[0], clean);
  assert.equal(out.conversations[1].messages[1].interrupted, true);
  assert.equal(out.activeId, "c2");
});

test("giữ nguyên các trường khác của message (stats, topic, nguồn)", () => {
  const bot = message({
    id: "a1",
    content: "một phần",
    pending: true,
    stats: { model: "qwen" },
    topic: { allowed: true, distance: 0.2, zone: "ok" },
    sources: [{ question: "q", link: "l" }],
  });
  const out = normalizeRestored({
    conversations: [conversation({ messages: [bot] })],
    activeId: "c1",
  });
  const got = out.conversations[0].messages[0];
  assert.deepEqual(got.stats, { model: "qwen" });
  assert.deepEqual(got.topic, { allowed: true, distance: 0.2, zone: "ok" });
  assert.deepEqual(got.sources, [{ question: "q", link: "l" }]);
});

test("chuẩn hoá hai lần cho kết quả như một lần", () => {
  const state = {
    conversations: [
      conversation({ messages: [message({ id: "a1", pending: true })] }),
    ],
    activeId: "c1",
  };
  const once = normalizeRestored(state);
  const twice = normalizeRestored(once);
  assert.equal(twice, once);
});

test("đọc từ bộ nhớ trình duyệt: pending cũ thành interrupted và được ghi lại", async () => {
  const data = new Map();
  data.set(
    STORE_KEY,
    JSON.stringify({
      activeId: "c1",
      conversations: [
        {
          id: "c1",
          title: "t",
          createdAt: 1,
          messages: [
            { id: "u1", role: "user", content: "hỏi", createdAt: 1 },
            { id: "a1", role: "assistant", content: "dở", createdAt: 2, pending: true },
          ],
        },
      ],
      extra: "giữ nguyên",
    }),
  );
  const writes = [];
  globalThis.localStorage = {
    getItem: (key) => (data.has(key) ? data.get(key) : null),
    setItem: (key, value) => {
      writes.push(key);
      data.set(key, value);
    },
  };

  // Import mới để chạy lại read() từ đầu (module cache giữ state đã nạp).
  const store = await import(
    `../../frontend/src/lib/chat-store.ts?hydrate=${Date.now()}`
  );
  const state = store.getSnapshot();
  const bot = state.conversations[0].messages[1];
  assert.ok(!bot.pending, "không còn cờ chờ");
  assert.equal(bot.interrupted, true);
  assert.equal(bot.content, "dở");
  assert.deepEqual(writes, [STORE_KEY], "phải ghi lại ngay sau khi chuẩn hoá");
  const saved = JSON.parse(data.get(STORE_KEY));
  assert.equal(saved.conversations[0].messages[1].pending, undefined);
  assert.equal(saved.conversations[0].messages[1].interrupted, true);
});

test("stream mới trong phiên hiện tại vẫn hiển thị trạng thái chờ", async () => {
  const data = new Map();
  globalThis.localStorage = {
    getItem: (key) => (data.has(key) ? data.get(key) : null),
    setItem: (key, value) => data.set(key, value),
  };
  const store = await import(
    `../../frontend/src/lib/chat-store.ts?session=${Date.now()}`
  );
  store.getSnapshot();
  store.setChatState((prev) => ({
    ...prev,
    conversations: [
      {
        id: "c9",
        title: "mới",
        createdAt: 1,
        messages: [
          { id: "u9", role: "user", content: "đau đầu", createdAt: 1 },
          { id: "a9", role: "assistant", content: "", createdAt: 2, pending: true },
        ],
      },
    ],
    activeId: "c9",
  }));
  const bot = store.getSnapshot().conversations[0].messages[1];
  assert.equal(bot.pending, true, "không được biến stream đang chạy thành gián đoạn");
  assert.equal(bot.interrupted, undefined);
});
