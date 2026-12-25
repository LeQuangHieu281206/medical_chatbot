// Kiểm thử quy tắc hiển thị liên kết ở frontend (ẩn URL khỏi người dùng).
//
// Node 22 tự bỏ phần type của .ts khi import nên không cần thêm thư viện.

import test from "node:test";
import assert from "node:assert/strict";

import { isUrlText, linkLabel } from "../../frontend/src/lib/hide-links.ts";

test("nhận diện URL http/https/www", () => {
  assert.equal(isUrlText("https://vnexpress.net/a-1"), true);
  assert.equal(isUrlText("  http://a.vn/b  "), true);
  assert.equal(isUrlText("www.moh.gov.vn"), true);
  assert.equal(isUrlText("<https://a.vn/b>"), true);
});

test("văn bản thường không bị coi là URL", () => {
  assert.equal(isUrlText("hướng dẫn của Bộ Y tế"), false);
  assert.equal(isUrlText("Huyết áp 140/90 mmHg"), false);
  assert.equal(isUrlText(""), false);
  assert.equal(isUrlText("xem tại https://a.vn/b"), false);
});

test("nhãn văn bản của link được giữ", () => {
  assert.equal(linkLabel("hướng dẫn của Bộ Y tế"), "hướng dẫn của Bộ Y tế");
});

test("URL trần (autolink) bị ẩn hoàn toàn", () => {
  assert.equal(linkLabel("https://vnexpress.net/a-1"), "");
  assert.equal(linkLabel("<https://a.vn/b>"), "");
});

test("children dạng mảng được gộp đúng", () => {
  assert.equal(linkLabel(["tài liệu ", "Vinmec"]), "tài liệu Vinmec");
  assert.equal(linkLabel(["https://a.vn/b", ""]), "");
});

test("nhãn rỗng hoặc không phải chuỗi thì ẩn", () => {
  assert.equal(linkLabel(""), "");
  assert.equal(linkLabel(undefined), "");
  assert.equal(linkLabel({ type: "em" }), "");
});
