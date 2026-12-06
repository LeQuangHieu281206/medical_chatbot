import type { Conversation } from "./types";

export type ChatState = {
  conversations: Conversation[];
  activeId: string | null;
};

const STORE_KEY = "medbot.chat.v2";
const EMPTY: ChatState = { conversations: [], activeId: null };

let cache: ChatState = EMPTY;
let loaded = false;
const listeners = new Set<() => void>();

/**
 * Chuẩn hoá state đọc lại từ bộ nhớ trình duyệt.
 *
 * Stream không sống qua lần tải lại trang, nên cờ "đang chờ" còn trong kho là
 * trạng thái giả: giữ nguyên thì giao diện quay vòng "đang tìm tài liệu…" mãi.
 * Ở đây đổi chúng sang `interrupted` để biết câu trả lời bị cắt, và không đụng
 * tới message đã hoàn thành. Message rỗng vẫn được giữ: nó là dấu vết duy nhất
 * cho biết câu hỏi đã không có câu trả lời, và giao diện hiển thị ghi chú
 * "bị gián đoạn" thay cho spinner.
 */
export function normalizeRestored(state: ChatState): ChatState {
  let changed = false;
  const conversations = state.conversations.map((conv) => {
    if (!conv.messages.some((m) => m.pending)) return conv;
    changed = true;
    return {
      ...conv,
      messages: conv.messages.map((m) =>
        m.pending ? { ...m, pending: undefined, interrupted: true } : m,
      ),
    };
  });
  return changed ? { ...state, conversations } : state;
}

function read(): ChatState {
  if (loaded) return cache;
  loaded = true;
  try {
    const raw = localStorage.getItem(STORE_KEY);
    if (raw) {
      const parsed = JSON.parse(raw) as Partial<ChatState>;
      if (Array.isArray(parsed.conversations)) {
        const restored: ChatState = {
          conversations: parsed.conversations,
          activeId:
            typeof parsed.activeId === "string" ? parsed.activeId : null,
        };
        cache = normalizeRestored(restored);
        // Ghi lại ngay để lần tải sau không phải sửa lại, và để kho không còn
        // giữ cờ chờ của stream đã chết.
        if (cache !== restored) persistNow(cache);
      }
    }
  } catch {
    // A corrupt or unavailable store must not block the chat.
  }
  return cache;
}

let persistTimer: ReturnType<typeof setTimeout> | null = null;

function persistNow(state: ChatState) {
  try {
    localStorage.setItem(STORE_KEY, JSON.stringify(state));
  } catch {
    // Quota or private mode: the session still works in memory.
  }
}

// Streamed tokens arrive fast; batch the disk write instead of one per token.
function persist(state: ChatState) {
  if (persistTimer) clearTimeout(persistTimer);
  persistTimer = setTimeout(() => persistNow(state), 250);
}

if (typeof window !== "undefined") {
  window.addEventListener("pagehide", () => persistNow(cache));
}

export function subscribe(listener: () => void) {
  listeners.add(listener);
  return () => listeners.delete(listener);
}

export function getSnapshot() {
  return read();
}

export function getServerSnapshot() {
  return EMPTY;
}

export function setChatState(update: (state: ChatState) => ChatState) {
  cache = update(read());
  persist(cache);
  listeners.forEach((listener) => listener());
}
