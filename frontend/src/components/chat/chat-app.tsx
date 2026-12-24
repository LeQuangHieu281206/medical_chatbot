"use client";

import { useEffect, useRef, useState } from "react";
import { useChat } from "@/hooks/use-chat";
import type { ModelOption } from "@/lib/types";
import { ChatHeader } from "./chat-header";
import { ChatSidebar } from "./chat-sidebar";
import { Composer } from "./composer";
import { EmptyState } from "./empty-state";
import { MessageBubble } from "./message-bubble";

export function ChatApp() {
  const chat = useChat();
  const { setProvider } = chat;
  const [menuOpen, setMenuOpen] = useState(false);
  const [models, setModels] = useState<ModelOption[]>([]);
  const [modelError, setModelError] = useState("");
  const [reloadModels, setReloadModels] = useState(0);
  const selectedModel = models.find((m) => m.id === chat.provider);
  const canSend = Boolean(selectedModel?.ready);
  const scrollRef = useRef<HTMLElement>(null);
  const messages = chat.active?.messages;

  // Không dùng provider giả khi proxy/backend lỗi; báo lỗi và cho tải lại.
  useEffect(() => {
    let alive = true;
    fetch("/api/models", { cache: "no-store" })
      .then(async (res) => {
        if (!res.ok) throw new Error("Không tải được danh sách AI.");
        return res.json();
      })
      .then((data: { providers?: ModelOption[]; default?: string }) => {
        if (!alive) return;
        if (!Array.isArray(data.providers) || data.providers.length === 0) {
          throw new Error("Backend không trả về model.");
        }
        const options = data.providers;
        setModels(options);
        setModelError("");
        setProvider((prev) => {
          if (prev && options.some((m) => m.id === prev)) return prev;
          return options.find((m) => m.id === data.default)?.id ?? options.find((m) => m.ready)?.id ?? options[0]?.id ?? null;
        });
      })
      .catch(() => {
        if (!alive) return;
        setModels([]);
        setModelError("Không tải được danh sách AI. Kiểm tra backend Docker.");
      });
    return () => { alive = false; };
  }, [reloadModels, setProvider]);

  useEffect(() => {
    const el = scrollRef.current;
    if (!el || !messages || messages.length === 0) return;
    el.scrollTop = el.scrollHeight;
  }, [messages]);

  useEffect(() => {
    if (!menuOpen) return;
    const onKey = (event: KeyboardEvent) => {
      if (event.key === "Escape") setMenuOpen(false);
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [menuOpen]);

  return (
    <div className="flex h-dvh overflow-hidden bg-canvas">
      <ChatSidebar
        conversations={chat.conversations}
        activeId={chat.activeId}
        open={menuOpen}
        onClose={() => setMenuOpen(false)}
        onNew={() => {
          chat.newChat();
          setMenuOpen(false);
        }}
        onSelect={chat.selectChat}
        onDelete={chat.deleteChat}
      />

      <div className="flex min-w-0 flex-1 flex-col">
        <ChatHeader
          title={chat.active?.title ?? "Tư vấn sức khoẻ"}
          onOpenMenu={() => setMenuOpen(true)}
          onNew={chat.newChat}
        />

        <main ref={scrollRef} className="scroll-soft min-h-0 flex-1 overflow-y-auto">
          {!messages || messages.length === 0 ? (
            <EmptyState onPick={(question) => { if (canSend) void chat.ask(question); }} />
          ) : (
            <div
              role="log"
              aria-live="polite"
              aria-relevant="additions text"
              aria-label="Nội dung cuộc trò chuyện"
              className="mx-auto w-full max-w-[820px] space-y-7 px-4 py-7 sm:px-8 sm:py-9"
            >
              {messages.map((message, index) => (
                <MessageBubble
                  key={message.id}
                  message={message}
                  streaming={chat.isStreaming && index === messages.length - 1}
                  showAvatar={index === messages.length - 1}
                />
              ))}
            </div>
          )}
        </main>

        {modelError ? (
          <div role="alert" className="mx-auto mb-2 flex w-full max-w-[820px] flex-wrap items-center gap-2 px-4 text-sm text-muted">
            <span>{modelError}</span>
            <button type="button" className="underline" onClick={() => {
              setModelError("");
              setReloadModels((n) => n + 1);
            }}>Thử lại</button>
          </div>
        ) : !selectedModel?.ready ? (
          <p role="status" className="mx-auto mb-2 w-full max-w-[820px] px-4 text-sm text-muted">
            {selectedModel ? (selectedModel.note || "Model chưa sẵn sàng. Chọn model khác.") : "Đang tải danh sách AI…"}
          </p>
        ) : null}
        <Composer
          onSend={(question) => { if (canSend) void chat.ask(question); }}
          canSend={canSend}
          onStop={chat.stop}
          isStreaming={chat.isStreaming}
          models={models}
          provider={chat.provider}
          onProviderChange={chat.setProvider}
        />
      </div>
    </div>
  );
}
