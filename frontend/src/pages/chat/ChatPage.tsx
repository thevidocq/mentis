import { useCallback, useEffect, useRef, useState, type CSSProperties } from "react";
import { useLocation, useNavigate, useParams } from "react-router-dom";
import { errorText } from "../../api/client";
import type { ChatFull, ChatMessage, ChatSummary, IntegrationOption, ScopeOption } from "../../api/types";
import { MobileBar } from "../../layouts/AdminShell";
import { Icon } from "../../components/Icon";
import { chatApi } from "./chatApi";
import { ChatSidebar } from "./ChatSidebar";
import { Composer } from "./Composer";
import { AssistantMessage, SENDING, Thinking, UserMessage } from "./MessageView";
import { ShareDialog } from "./ShareDialog";
import { SourcesPanel } from "./Sources";
import "./chat.css";

// Polling of a pending answer check: 90 x 1.5 s outlasts the 120 s after which the server reports it unavailable.
const MAX_TRIES = 90;
// Polling of an answer being written: every 1.5 s for up to 16 min (the server ends an answer still
// pending after 15 min as interrupted).
const ANSWER_TRIES = 640;

export function ChatPage() {
  const { chatId } = useParams();
  const navigate = useNavigate();
  const location = useLocation();
  const [chats, setChats] = useState<ChatSummary[]>([]);
  const [query, setQuery] = useState("");
  const [scopes, setScopes] = useState<ScopeOption[]>([]);
  const [scopesLoaded, setScopesLoaded] = useState(false);
  const [draftScope, setDraftScope] = useState<ScopeOption | null>(null);
  const [draftGeneral, setDraftGeneral] = useState(true); // on by default; turned off only explicitly
  const [draftIntegrations, setDraftIntegrations] = useState<string[]>([]);
  const [fill, setFill] = useState<{ text: string; at: number } | undefined>(); // Edit on a question
  // Integrations (#) of the customer of the chat (or of the draft): reloaded when the customer changes.
  const [integrations, setIntegrations] = useState<{ tenant: string; items: IntegrationOption[] } | null>(null);
  const [chat, setChat] = useState<ChatFull | null>(null);
  // Sources panel on the right: the answer whose sources are shown, and the section in focus.
  const [sources, setSources] = useState<{ messageId: string; focus: number | null; at: number } | null>(null);  // at: each click, so [n] opens again
  const [pending, setPending] = useState<{ text: string; chat: string | undefined } | null>(null); // question waiting for its answer
  const [error, setError] = useState<string | null>(null);
  const end = useRef<HTMLDivElement>(null);
  // Scrolled up from the latest message: show the round "go to the bottom" button.
  const scroller = useRef<HTMLDivElement>(null);
  const [away, setAway] = useState(false);
  const onScroll = useCallback(() => {
    const el = scroller.current;
    if (el) setAway(el.scrollHeight - el.scrollTop - el.clientHeight > 200);
  }, []);
  const [drawer, setDrawer] = useState(false);
  // The history sidebar folded away (computer only; on a phone it is a drawer). Remembered on this device.
  const [folded, setFolded] = useState(() => { try { return localStorage.getItem("mentis.chat.sidebar") === "folded"; } catch { return false; } });
  function fold(v: boolean) {
    setFolded(v);
    try { localStorage.setItem("mentis.chat.sidebar", v ? "folded" : "open"); } catch { /* private mode: not remembered */ }
  }
  const [sharing, setSharing] = useState(false);
  // The conversation's scrollbar takes width only on its side: the box below reserves the same width,
  // measured (offsetWidth - clientWidth), so questions, answers and the box stay one column (0.8.7).
  const [gutter, setGutter] = useState(0);
  useEffect(() => {
    const el = scroller.current;
    if (!el || typeof ResizeObserver === "undefined") return;
    const measure = () => setGutter(el.offsetWidth - el.clientWidth);
    const ro = new ResizeObserver(measure);
    ro.observe(el);
    measure();
    return () => ro.disconnect();
  }, []);
  useEffect(() => { setSources(null); setSharing(false); }, [chatId]); // another chat: close the sources panel and the share dialog
  useEffect(() => setDrawer(false), [location.key]); // close the menu after navigating (also to the chat already shown)

  // Searching while typing: an older, slower list must not replace a newer one.
  const listSeq = useRef(0);
  const queryRef = useRef(query);
  queryRef.current = query;
  const refreshList = useCallback((q: string) => {
    const mine = ++listSeq.current;
    return chatApi.list(q).then((cs) => { if (mine === listSeq.current) setChats(cs); }).catch(() => undefined);
  }, []);

  useEffect(() => {
    chatApi.scopes().then((s) => { setScopes(s); setScopesLoaded(true); setDraftScope((d) => d ?? s[0] ?? null); }).catch((e) => setError(errorText(e)));
  }, []);

  useEffect(() => {
    const t = setTimeout(() => refreshList(query), 200);
    return () => clearTimeout(t);
  }, [query, refreshList]);

  // The chat on screen. An answer or a chat load that arrives after the user moved to another chat
  // must not land in (or replace) the one now shown: the next question would go to the wrong chat.
  const shown = useRef<string | undefined>(chatId);
  shown.current = chatId;

  useEffect(() => {
    setError(null);
    if (!chatId) { setChat(null); return; }
    if (chat?.id === chatId) return;
    setChat(null);
    chatApi.get(chatId)
      .then((c) => { if (shown.current === chatId) setChat(c); })
      .catch(() => { if (shown.current === chatId) navigate("/chat", { replace: true }); });
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [chatId]);

  useEffect(() => { end.current?.scrollIntoView({ block: "end" }); onScroll(); }, [chat?.messages.length, pending, onScroll]);

  // An answer whose check (level 2) is still running: ask again until it is done (about 1-3 s).
  const checking = !!chat?.messages.some((m) => m.check?.level2 === "pending");
  useEffect(() => {
    if (!checking || !chat) return;
    const id = chat.id;
    let tries = 0;
    let stop = false;
    let timer: ReturnType<typeof setTimeout>;
    const tick = () => {
      timer = setTimeout(() => {
        chatApi.get(id).then((fresh) => {
          if (stop || shown.current !== id) return;
          const now = new Map(fresh.messages.map((m) => [m.id, m]));
          // The check, and the text and Sources when it corrected a source (0.10.1).
          setChat((c) => (c && c.id === id ? { ...c, messages: c.messages.map((m) => {
            const f = now.get(m.id);
            if (!f) return m;
            return f.check?.recited?.length ? { ...m, check: f.check, content: f.content, citations: f.citations } : { ...m, check: f.check };
          }) } : c));
          if (fresh.messages.some((m) => m.check?.level2 === "pending") && ++tries < MAX_TRIES) tick();
        }).catch(() => { if (!stop && ++tries < MAX_TRIES) tick(); });
      }, 1500);
    };
    tick();
    return () => { stop = true; clearTimeout(timer); };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [checking, chat?.id]);

  // An answer being written in the background: ask for it until it is done, showing each step.
  const writing = chat?.messages.find((m) => m.status === "pending")?.id;
  useEffect(() => {
    if (!writing || !chat) return;
    const id = chat.id;
    let tries = 0;
    let stop = false;
    let timer: ReturnType<typeof setTimeout>;
    const tick = () => {
      timer = setTimeout(() => {
        chatApi.message(id, writing).then((m) => {
          if (stop || shown.current !== id) return;
          setChat((c) => (c && c.id === id ? { ...c, messages: c.messages.map((x) => (x.id === m.id ? m : x)) } : c));
          if (m.status === "pending") { if (++tries < ANSWER_TRIES) tick(); } else refreshList(queryRef.current);
        }).catch(() => { if (!stop && ++tries < ANSWER_TRIES) tick(); });
      }, 1500);
    };
    tick();
    return () => { stop = true; clearTimeout(timer); };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [writing, chat?.id]);

  const integrationTenant = chat ? chat.scope_tenant_id : draftScope?.is_general ? null : draftScope?.id ?? null;
  useEffect(() => {
    if (!integrationTenant) { setIntegrations(null); return; }
    let stop = false;
    chatApi.integrations(integrationTenant)
      .then((items) => { if (!stop) setIntegrations({ tenant: integrationTenant, items }); })
      .catch(() => { if (!stop) setIntegrations({ tenant: integrationTenant, items: [] }); });
    return () => { stop = true; };
  }, [integrationTenant]);
  useEffect(() => setDraftIntegrations([]), [draftScope?.id]); // another customer: its own integrations

  const loadingChat = !!chatId && chat?.id !== chatId;
  const pendingHere = pending && pending.chat === chatId ? pending.text : null;
  const locked = !!chat;
  const scope: ScopeOption | null = chat ? { id: chat.scope_tenant_id, name: chat.scope_name } : draftScope;
  const unavailable = chat && !chat.scope_available ? "This customer is no longer available. Start a new chat." : undefined;

  // The General Knowledge Base switch: before the first question it is part of the new chat; after,
  // it applies to the next questions of this chat.
  async function setUseGeneral(v: boolean) {
    if (!chat) return setDraftGeneral(v);
    try {
      const s = await chatApi.setGeneral(chat.id, v);
      setChat((c) => (c && c.id === s.id ? { ...c, use_general: s.use_general } : c));
    } catch (e) {
      setError(errorText(e));
    }
  }

  // # integrations: before the first question part of the new chat, then of this chat's next questions.
  async function setChosenIntegrations(ids: string[]) {
    if (!chat) return setDraftIntegrations(ids);
    try {
      const s = await chatApi.setIntegrations(chat.id, ids);
      setChat((c) => (c && c.id === s.id ? { ...c, integration_ids: s.integration_ids } : c));
    } catch (e) {
      setError(errorText(e));
    }
  }

  async function send(text: string) {
    if (pending || loadingChat || writing) return;
    const from = chatId;
    setPending({ text, chat: from });
    setError(null);
    try {
      if (!chat) {
        const chosen = draftScope?.id && integrations?.tenant === draftScope.id ? draftIntegrations : [];
        const ex = await chatApi.create(draftScope?.id ?? null, text, draftGeneral, chosen);
        if (shown.current === from) {
          setChat({ ...ex.chat, scope_available: true, messages: [ex.question, ex.answer] });
          navigate(`/chat/${ex.chat.id}`);
        }
      } else {
        const ex = await chatApi.ask(chat.id, text);
        setChat((c) => (c && c.id === ex.chat.id ? { ...c, ...ex.chat, messages: [...c.messages, ex.question, ex.answer] } : c));
      }
      refreshList(queryRef.current);
    } catch (e) {
      if (shown.current === from) setError(errorText(e));
    } finally {
      setPending(null);
    }
  }

  async function feedback(m: ChatMessage, value: 1 | -1 | null) {
    if (!chat) return;
    const prev = m.feedback;
    const patch = (v: 1 | -1 | null) => setChat((c) => c && { ...c, messages: c.messages.map((x) => (x.id === m.id ? { ...x, feedback: v } : x)) });
    patch(value);
    try { await chatApi.feedback(chat.id, m.id, value); } catch (e) { patch(prev); setError(errorText(e)); }
  }

  function newChat() {
    setChat(null);
    setError(null);
    setDraftScope(scopes[0] ?? null); // every new chat starts on the first option (all your customers, when you have several)
    setDraftGeneral(true);
    setDraftIntegrations([]);

    navigate("/chat");
  }

  const messages = chat?.messages ?? [];
  const scopeLabel = scope?.id ? scope.name : "all customers";

  const sourcesMessage = sources ? messages.find((m) => m.id === sources.messageId && m.role === "assistant") : undefined;

  return (
    <div className={`shell chat-shell${drawer ? " drawer-open" : ""}${sourcesMessage ? " sources-open" : ""}${folded ? " sidebar-folded" : ""}`}>
      <MobileBar title={chat?.title ?? "New chat"} onMenu={() => setDrawer(true)}
        right={<>
          {chat && <button className="icon-btn" style={{ border: 0 }} aria-label="Share chat" onClick={() => setSharing(true)}><Icon name="share" size={19} /></button>}
          <button className="icon-btn" style={{ border: 0 }} aria-label="New chat" onClick={newChat}><Icon name="plus" size={20} /></button>
        </>} />
      <div className="drawer-backdrop" onClick={() => setDrawer(false)} aria-hidden="true" />
      <ChatSidebar chats={chats} query={query} onQuery={setQuery} onNew={() => { newChat(); setDrawer(false); }} onClose={() => setDrawer(false)}
        onRename={async (id, title) => {
          const s = await chatApi.rename(id, title);
          setChats((cs) => cs.map((c) => (c.id === id ? s : c)));
          setChat((c) => (c && c.id === id ? { ...c, title: s.title } : c));
        }}
        onDelete={async (id) => {
          await chatApi.remove(id);
          setChats((cs) => cs.filter((c) => c.id !== id));
          if (chat?.id === id) newChat();
        }} />
      <button type="button" className="sidebar-fold" onClick={() => fold(!folded)}
        aria-label={folded ? "Show the chat list" : "Hide the chat list"} title={folded ? "Show the chat list" : "Hide the chat list"}
        aria-expanded={!folded}>
        <Icon name={folded ? "chevronRight" : "chevronLeft"} size={14} />
      </button>
      <main className="main chat-main">
        <header className="chat-head">
          <h1 className="chat-title">{chat?.title ?? "New chat"}</h1>
          {scope && (
            <span className="chat-scope" title={locked ? "Customer locked for this chat" : "Customer for this chat"}>
              {locked && <Icon name="lock" size={13} />}{scope.name}
            </span>
          )}
          {chat && (
            <button className="btn btn-sm chat-share-btn" onClick={() => setSharing(true)} title="Share a read-only link with colleagues">
              <Icon name="share" size={15} />{chat.shared ? "Shared" : "Share"}
            </button>
          )}
        </header>
        <div className={`chat-scroll-wrap${away ? " away" : ""}`}>
        <div className="chat-scroll" ref={scroller} onScroll={onScroll}>
          <div className="chat-thread">
            {messages.length === 0 && !pendingHere && !loadingChat && (
              <div className="chat-empty">
                <span style={{ color: "var(--accent-text)" }}><Icon name="chat" size={36} /></span>
                <h2>Ask about a customer's procedures</h2>
                {!scopesLoaded ? null : scopes.length === 0 ? (
                  <p className="muted">No customer is assigned to you yet. Ask your Tenant Admin to give you access to a customer.</p>
                ) : (
                  <p className="muted">
                    {scopes.length > 1 ? <>Choose the customer with <strong>@</strong> (or keep <strong>{scopes[0].name}</strong>), then ask. </> : <>Ask about <strong>{scopes[0].name}</strong>. </>}
                    Answers come only from the documentation in use, with the source of every statement. The customer stays fixed for the whole chat.
                  </p>
                )}
                <p className="muted small">You see only the customers assigned to you.</p>
              </div>
            )}
            {messages.map((m, i) =>
              m.role === "user" ? <UserMessage key={m.id} m={m} busy={!!(pending || writing)} onEdit={(text) => setFill({ text, at: Date.now() })} /> :
              m.status === "pending" ? <Thinking key={m.id} scope={scopeLabel} progress={m.progress} since={messages[i - 1]?.created_at ?? m.created_at} /> : (
                <AssistantMessage key={m.id} m={m} busy={!!pending || !!writing || !!unavailable} onFollowup={send}
                  onFeedback={(v) => feedback(m, v)}
                  sourcesOpen={sources?.messageId === m.id}
                  onSources={(n) => setSources({ messageId: m.id, focus: n, at: Date.now() })}
                  onRetry={i === messages.length - 1 && messages[i - 1] ? () => send(messages[i - 1].content) : undefined} />
              ))}
            {pendingHere && <><UserMessage m={{ content: pendingHere }} onEdit={() => undefined} busy /><Thinking scope={scopeLabel} progress={SENDING} /></>}
            {error && <div className="answer-error" role="alert"><Icon name="alert" /><div style={{ flex: 1 }}>{error}</div></div>}
            <div ref={end} />
          </div>
        </div>
          <div className="to-bottom-fade" aria-hidden="true" />
          <button type="button" className="to-bottom" aria-label="Go to the latest message" title="Go to the latest message" tabIndex={away ? 0 : -1}
            onClick={() => end.current?.scrollIntoView({ behavior: "smooth", block: "end" })}>
            <Icon name="chevronDown" size={20} />
          </button>
        </div>
        <div className="chat-bottom" style={{ "--gutter": `${gutter}px` } as CSSProperties}>
          <Composer scopes={scopes} scope={scope} locked={locked} disabled={!!pending || !!writing || loadingChat || !!unavailable} disabledReason={unavailable}
            onScope={setDraftScope} onSend={send}
            useGeneral={chat ? chat.use_general !== false : draftGeneral} onUseGeneral={setUseGeneral}
            integrations={integrations && integrations.tenant === integrationTenant ? integrations.items : []}
            selected={chat ? chat.integration_ids ?? [] : draftIntegrations} onIntegrations={setChosenIntegrations} fill={fill} />
          <div className="muted small chat-disclaimer">Mentis answers only from the documents in use and the integrations chosen with #. Check the sources before acting.</div>
        </div>
      </main>
      {sharing && chat && (
        <ShareDialog chatId={chat.id} onClose={() => setSharing(false)}
          onChange={(shared) => setChat((c) => (c && c.id === chat.id ? { ...c, shared } : c))} />
      )}
      {sourcesMessage && (
        <SourcesPanel key={sourcesMessage.id} citations={sourcesMessage.citations} focus={sources?.focus ?? null} at={sources?.at ?? 0} onClose={() => setSources(null)} />
      )}
    </div>
  );
}
