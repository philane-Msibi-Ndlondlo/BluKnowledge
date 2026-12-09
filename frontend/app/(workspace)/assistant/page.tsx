"use client";

import Link from "next/link";
import { Bot, Download, MessageSquarePlus, Pencil, Quote, Search, Send, Square, Trash2 } from "lucide-react";
import { useMemo, useRef, useState } from "react";
import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";
import { PageHeader } from "@/components/page-header";
import { EmptyState, ErrorState, LoadingState } from "@/components/states";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Input, Select, Textarea } from "@/components/ui/input";
import { useAuthenticatedApi, useConversation, useConversationMutations, useConversations } from "@/hooks/use-api";
import type { ConversationCitation, ConversationMessage, FeedbackCategory } from "@/lib/api/types";

const suggestions = ["What are the termination terms?", "Summarise the indexed policies.", "Which documents mention payment dates?"];
const feedbackOptions: { value: FeedbackCategory; label: string }[] = [
  { value: "helpful", label: "Helpful" }, { value: "unhelpful", label: "Unhelpful" },
  { value: "incorrect_answer", label: "Incorrect answer" }, { value: "missing_information", label: "Missing information" },
  { value: "incorrect_citation", label: "Incorrect citation" },
];
const emptyMessages: ConversationMessage[] = [];

function SafeMarkdown({ children }: { children: string }) {
  return <ReactMarkdown remarkPlugins={[remarkGfm]} skipHtml components={{
    a: ({ href, children: label }) => href && /^https?:\/\//i.test(href)
      ? <a href={href} target="_blank" rel="noreferrer noopener">{label}</a> : <span>{label}</span>,
  }}>{children}</ReactMarkdown>;
}

function CitationCard({ citation }: { citation: ConversationCitation }) {
  const api = useAuthenticatedApi();
  const [downloading, setDownloading] = useState(false);
  const download = async () => {
    if (!citation.document_id) return;
    setDownloading(true);
    try {
      const file = await api.downloadDocument(citation.document_id);
      const url = URL.createObjectURL(file.blob);
      const anchor = document.createElement("a");
      anchor.href = url; anchor.download = file.filename; anchor.click(); URL.revokeObjectURL(url);
    } finally { setDownloading(false); }
  };
  return <article className="source-card">
    <div className="citation-heading"><Badge>Chunk {citation.chunk_index}</Badge><strong>{citation.document_title}</strong></div>
    <blockquote>“{citation.quote}”</blockquote>
    <div className="citation-actions">
      {citation.document_id ? <Button asChild size="sm" variant="ghost"><Link href={`/documents/${citation.document_id}`}>Open document</Link></Button> : null}
      {citation.document_id ? <Button type="button" size="sm" variant="ghost" disabled={downloading} onClick={download}><Download aria-hidden="true" size={14} />{downloading ? "Preparing…" : "Download"}</Button> : null}
    </div>
  </article>;
}

function Feedback({ message, onSelect }: { message: ConversationMessage; onSelect: (category: FeedbackCategory) => void }) {
  if (message.role !== "assistant" || message.redacted || message.status === "failed") return null;
  return <div className="feedback-row" aria-label="Answer feedback"><span>Was this answer useful?</span>{feedbackOptions.map((option) => <Button
    key={option.value} type="button" size="sm" variant={message.feedback?.category === option.value ? "primary" : "ghost"}
    onClick={() => onSelect(option.value)} aria-pressed={message.feedback?.category === option.value}
  >{option.label}</Button>)}</div>;
}

export default function AssistantPage() {
  const [search, setSearch] = useState("");
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [question, setQuestion] = useState("");
  const [k, setK] = useState(5);
  const controller = useRef<AbortController | null>(null);
  const conversations = useConversations(search);
  const activeId = selectedId ?? conversations.data?.items[0]?.id ?? null;
  const conversation = useConversation(activeId);
  const mutations = useConversationMutations();
  const messages = conversation.data?.messages ?? emptyMessages;
  const citations = useMemo(() => messages.flatMap((message) => message.citations), [messages]);

  const create = () => mutations.create.mutate(undefined, { onSuccess: (item) => setSelectedId(item.id) });
  const rename = () => {
    if (!activeId || !conversation.data) return;
    const title = window.prompt("Conversation title", conversation.data.title)?.trim();
    if (title) mutations.rename.mutate({ id: activeId, title });
  };
  const remove = () => {
    if (!activeId || !window.confirm("Delete this conversation and all of its messages?")) return;
    mutations.remove.mutate(activeId, { onSuccess: () => setSelectedId(null) });
  };
  const submit = () => {
    const clean = question.trim();
    if (!activeId || !clean || mutations.send.isPending) return;
    controller.current = new AbortController();
    mutations.send.mutate({ id: activeId, question: clean, k, idempotencyKey: crypto.randomUUID(), signal: controller.current.signal }, { onSuccess: () => setQuestion("") });
  };
  const stopWaiting = () => { controller.current?.abort(); mutations.send.reset(); };

  return <div className="stack">
    <PageHeader title="AI assistant" description="Continue grounded conversations. Every saved answer is rechecked against your current document access." action={<Button type="button" variant="primary" onClick={create} disabled={mutations.create.isPending}><MessageSquarePlus aria-hidden="true" size={16} />New conversation</Button>} />
    <div className="conversation-workspace">
      <aside className="conversation-sidebar" aria-label="Conversations">
        <div className="conversation-search"><Search aria-hidden="true" size={16} /><Input aria-label="Search conversations" placeholder="Search conversations" value={search} onChange={(event) => setSearch(event.target.value)} /></div>
        {conversations.isPending ? <LoadingState label="Loading conversations…" /> : conversations.isError ? <ErrorState message={conversations.error.message} retry={() => conversations.refetch()} /> : conversations.data?.items.length ? <div className="conversation-list">{conversations.data.items.map((item) => <button type="button" className={item.id === activeId ? "conversation-item conversation-item--active" : "conversation-item"} key={item.id} onClick={() => setSelectedId(item.id)}><strong>{item.title}</strong><span>{item.message_count} messages</span></button>)}</div> : <EmptyState title="No conversations" description="Start a private conversation in this organisation." action={<Button type="button" onClick={create}>Create conversation</Button>} />}
      </aside>
      <section className="chat-panel" aria-label="Conversation">
        {activeId ? <div className="conversation-toolbar"><div><strong>{conversation.data?.title ?? "Conversation"}</strong><span>Only you can open this history.</span></div><div><Button type="button" size="sm" variant="ghost" onClick={rename}><Pencil aria-hidden="true" size={14} />Rename</Button><Button type="button" size="sm" variant="danger" onClick={remove}><Trash2 aria-hidden="true" size={14} />Delete</Button></div></div> : null}
        {!activeId ? <div className="chat-empty"><Bot aria-hidden="true" size={38} /><div><h2>Start a grounded conversation</h2><p>Create a conversation to ask about documents you can currently access.</p></div></div> : conversation.isPending ? <LoadingState label="Restoring conversation…" /> : conversation.isError ? <ErrorState message={conversation.error.message} retry={() => conversation.refetch()} /> : messages.length || mutations.send.isPending ? <div className="chat-thread">
          {messages.map((message) => <article className={`message message--${message.role}`} key={message.id}><span className="message__label">{message.role === "user" ? "You" : "BluKnowledge"}</span>{message.role === "assistant" ? <div className="markdown"><SafeMarkdown>{message.content}</SafeMarkdown></div> : <p>{message.content}</p>}{message.role === "assistant" ? <div className="result-card__meta"><Badge tone={message.status === "completed" ? "success" : message.status === "insufficient" || message.status === "citation_failed" ? "warning" : "neutral"}>{message.status.replace("_", " ")}</Badge>{message.rewrite_performed ? <Badge>Follow-up resolved</Badge> : null}{message.duration_ms !== null ? <span>{(message.duration_ms / 1000).toFixed(2)}s</span> : null}{message.redacted ? <Badge tone="warning">Source access changed</Badge> : null}</div> : null}{activeId ? <Feedback message={message} onSelect={(category) => mutations.feedback.mutate({ conversationId: activeId, messageId: message.id, category })} /> : null}</article>)}
          {mutations.send.isPending ? <div className="message message--assistant" role="status" aria-busy="true"><span className="message__label">BluKnowledge</span><p>{mutations.send.variables?.question}</p><div className="stage-list"><span>Checking conversation context</span><span>Retrieving authorised evidence</span><span>Validating citations before display</span></div></div> : null}
          {mutations.send.isError ? <ErrorState message={mutations.send.error.name === "AbortError" ? "Stopped waiting. Reopen this conversation to restore any saved answer." : mutations.send.error.message} retry={submit} /> : null}
        </div> : <div className="chat-empty"><Bot aria-hidden="true" size={38} /><div><h2>Ask the indexed workspace</h2><p>Follow-up questions use a bounded, permission-checked history.</p></div><div className="suggestions">{suggestions.map((suggestion) => <Button key={suggestion} type="button" variant="secondary" size="sm" onClick={() => setQuestion(suggestion)}>{suggestion}</Button>)}</div></div>}
        {activeId ? <form className="composer" onSubmit={(event) => { event.preventDefault(); submit(); }}><div className="field"><label className="visually-hidden" htmlFor="question">Question</label><Textarea id="question" value={question} maxLength={4000} onChange={(event) => setQuestion(event.target.value)} placeholder="Ask a question or follow up…" /><span className="field-help">{question.length}/4000 characters</span></div><div className="field"><label htmlFor="assistant-k">Sources</label><Select id="assistant-k" value={k} onChange={(event) => setK(Number(event.target.value))}><option value={3}>Top 3</option><option value={5}>Top 5</option><option value={8}>Top 8</option><option value={10}>Top 10</option></Select></div>{mutations.send.isPending ? <Button type="button" variant="danger" onClick={stopWaiting}><Square aria-hidden="true" size={14} />Stop waiting</Button> : <Button type="submit" variant="primary" disabled={!question.trim()}>Ask<Send aria-hidden="true" size={16} /></Button>}</form> : null}
      </section>
      <aside className="conversation-evidence" aria-label="Current conversation evidence"><div className="panel"><div className="panel__header"><div><h2>Citations</h2><p>Real quotations from documents you can still access.</p></div><Quote aria-hidden="true" size={22} /></div>{citations.length ? <div className="sources">{citations.map((citation) => <CitationCard key={citation.id} citation={citation} />)}</div> : <p className="section-copy">Verified citations appear here after a grounded answer.</p>}</div></aside>
    </div>
  </div>;
}
