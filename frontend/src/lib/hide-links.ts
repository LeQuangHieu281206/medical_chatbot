// Quy tắc hiển thị liên kết cho câu trả lời: KHÔNG cho người dùng thấy URL.
//
// Backend đã lọc URL khỏi câu trả lời mới; lớp này là lưới an toàn cho hội thoại
// cũ còn trong localStorage và cho trường hợp model vẫn trả về liên kết Markdown.
// Chỉ thay đổi cách hiển thị — `sources` (kèm `link`) vẫn được giữ nguyên trong
// state và trong localStorage.

/** Chuỗi có phải một đường dẫn (http/https/www) không. */
export function isUrlText(text: string): boolean {
  const value = (text ?? "").trim();
  if (!value) return false;
  return /^(?:https?:\/\/|www\.)\S+$/i.test(value) || /^<https?:\/\/[^>]*>$/i.test(value);
}

/** Gộp children của React thành chuỗi để quyết định hiển thị. */
export function linkText(children: unknown): string {
  if (typeof children === "string" || typeof children === "number") {
    return String(children);
  }
  if (Array.isArray(children)) {
    return children.map(linkText).join("");
  }
  return "";
}

/**
 * Nhãn nên hiển thị cho một thẻ <a>: giữ nhãn văn bản ("hướng dẫn của Bộ Y tế"),
 * bỏ hẳn nếu nhãn rỗng hoặc chính là đường dẫn (autolink của URL trần).
 */
export function linkLabel(children: unknown): string {
  const label = linkText(children).trim();
  return isUrlText(label) ? "" : label;
}
