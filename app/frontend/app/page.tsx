"use client";

// Pantalla principal de Nodo: menú de perfiles, historial, chat en streaming y ajustes.
// Flujo de un mensaje: sendMessage() -> POST /api/chat/stream -> lee los eventos SSE
// (start, thinking, token, tool_start, tool_result, memory_proposal, done, error)
// y va pintando la respuesta. Los perfiles y sus tarjetas de inicio están en ./profiles.ts.

import React, { type FormEvent, useCallback, useEffect, useRef, useState } from "react";
import Link from "next/link";
import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";
import AgentCatalog, { type ManagedAgent } from "./components/AgentCatalog";
import SettingsDialog from "./components/SettingsDialog";
import { PROFILES, profileInfo, type ProfileId } from "./profiles";

type ToolUse = { name: string; label?: string; ok?: boolean };
// Recuerdo que Nodo propone: solo se guarda si el usuario pulsa «Guardar».
type MemoryProposal = { content: string; state: "pending" | "saving" | "saved" | "dismissed" | "error"; error?: string };

type Message = {
  id?: string;
  role: "user" | "assistant";
  content: string;
  attachments?: string[];
  tools?: ToolUse[];
  status?: string;
  memoryProposals?: MemoryProposal[];
};

const TOOL_LABELS: Record<string, string> = {
  calcular: "Calculadora",
  calcular_subred: "Subredes",
  convertir_ipv6: "IPv6",
  buscar_conocimiento: "Tus documentos",
  guardar_memoria: "Memoria",
  fecha_hora: "Fecha y hora",
  validar_config: "Validador IOS",
  buscar_web: "Búsqueda web",
  leer_web: "Página web",
};

// Marcas NODO_* (y ADRIA_* en conversaciones guardadas antes del cambio de nombre).
const TOOLS_MARKER = /^<!-- (?:NODO|ADRIA)_TOOLS (.*?) -->\n?/;

function assistantContent(content: string) {
  return content.replace(TOOLS_MARKER, "");
}

function messageTools(message: Message): ToolUse[] {
  if (message.tools) return message.tools;
  const match = message.content.match(TOOLS_MARKER);
  if (!match) return [];
  try {
    const parsed: unknown = JSON.parse(match[1]);
    return Array.isArray(parsed)
      ? parsed.filter((item): item is ToolUse => typeof item?.name === "string")
      : [];
  } catch {
    return [];
  }
}

function CodeBlock({ children }: { children?: React.ReactNode }) {
  const [copied, setCopied] = useState(false);
  const preRef = useRef<HTMLPreElement>(null);
  return (
    <div className="code-block">
      <button
        type="button"
        className="code-copy"
        onClick={() => {
          const text = preRef.current?.innerText ?? "";
          void navigator.clipboard.writeText(text).then(() => {
            setCopied(true);
            window.setTimeout(() => setCopied(false), 1500);
          });
        }}
      >{copied ? "Copiado" : "Copiar"}</button>
      <pre ref={preRef}>{children}</pre>
    </div>
  );
}

const MARKDOWN_COMPONENTS = { pre: CodeBlock };

type SpeechResultEvent = Event & {
  resultIndex: number;
  results: ArrayLike<{
    isFinal: boolean;
    0: { transcript: string };
  }>;
};

type SpeechErrorEvent = Event & { error: string };

type SpeechRecognitionLike = {
  lang: string;
  continuous: boolean;
  interimResults: boolean;
  onresult: ((event: SpeechResultEvent) => void) | null;
  onerror: ((event: SpeechErrorEvent) => void) | null;
  onend: (() => void) | null;
  start: () => void;
  stop: () => void;
};

type VoiceWindow = Window & {
  SpeechRecognition?: new () => SpeechRecognitionLike;
  webkitSpeechRecognition?: new () => SpeechRecognitionLike;
};

type Conversation = {
  id: string;
  title: string;
  profile: ProfileId;
  updated_at: string;
  message_count: number;
};

type Model = {
  name: string;
  size?: number;
  details?: { parameter_size?: string; family?: string };
};

type Settings = {
  model: string;
  temperature: number;
  num_ctx: number;
};

type OpenJarvisStatus = {
  installed: boolean;
  api_ready: boolean;
  frontend_ready: boolean;
  speech_input: ServiceCapability;
  speech_output: ServiceCapability;
  managed_agents_count: number | null;
  managed_agents_error: string | null;
  startup_error: string | null;
};

type ServiceCapability = {
  available: boolean | null;
  reason: string | null;
  backend?: string | null;
};

type ServiceStatus = {
  nodo: { online: boolean };
  llm: { provider: string; online: boolean; model_count: number };
  dax: {
    installed: boolean;
    api_online: boolean;
    web_online: boolean;
    api_error: string | null;
    web_error: string | null;
    speech_input: ServiceCapability;
    speech_output: ServiceCapability;
  };
};

type ServiceLogs = Record<string, string>;

const API_URL = process.env.NEXT_PUBLIC_API_URL ?? "http://127.0.0.1:8000";
const OPENJARVIS_INSTALL_COMMAND =
  "$env:OPENJARVIS_SKIP_SERVICE = '1'; irm https://open-jarvis.github.io/OpenJarvis/install.ps1 | iex";
const DEFAULT_MODEL = process.env.NEXT_PUBLIC_DEFAULT_MODEL ?? "qwen3.5-9b";
const DEFAULT_SETTINGS: Settings = {
  model: DEFAULT_MODEL,
  temperature: 0.7,
  num_ctx: 8192,
};
const MAX_FILE_COUNT = 5;
const MAX_FILE_SIZE = 10 * 1024 * 1024;
const MAX_TOTAL_FILE_SIZE = 20 * 1024 * 1024;

function visibleMessageContent(content: string) {
  return content.replace(
    /\n\n<!-- (?:NODO|ADRIA)_ATTACHMENTS [\s\S]*?<!-- \/(?:NODO|ADRIA)_FILE_CONTEXT -->\s*$/,
    "",
  );
}

function messageAttachments(message: Message) {
  if (message.attachments) return message.attachments;
  const metadata = message.content.match(/<!-- (?:NODO|ADRIA)_ATTACHMENTS (.*?) -->/);
  if (!metadata) return [];
  try {
    const parsed: unknown = JSON.parse(metadata[1]);
    return Array.isArray(parsed) && parsed.every((name) => typeof name === "string")
      ? parsed as string[]
      : [];
  } catch {
    return [];
  }
}

async function api<T>(path: string, init?: RequestInit): Promise<T> {
  let response: Response;
  try {
    response = await fetch(`${API_URL}${path}`, {
      ...init,
      headers: {
        ...(init?.body ? { "Content-Type": "application/json" } : {}),
        ...init?.headers,
      },
    });
  } catch {
    throw new Error("No se pudo conectar con Nodo. Comprueba que el backend esté iniciado.");
  }

  const data = (await response.json().catch(() => ({}))) as {
    detail?: string;
  };
  if (!response.ok) {
    throw new Error(data.detail || `Error del servidor (${response.status})`);
  }
  return data as T;
}

function formatDate(value: string) {
  const date = new Date(value);
  const today = new Date();
  if (date.toDateString() === today.toDateString()) {
    return date.toLocaleTimeString("es-ES", { hour: "2-digit", minute: "2-digit" });
  }
  return date.toLocaleDateString("es-ES", { day: "2-digit", month: "short" });
}

export default function Home() {
  const [chats, setChats] = useState<Conversation[]>([]);
  const [selectedChatId, setSelectedChatId] = useState<string | null>(null);
  const [selectedChatsByProfile, setSelectedChatsByProfile] = useState<
    Partial<Record<ProfileId, string | null>>
  >({});
  const [activeProfile, setActiveProfile] = useState<Conversation["profile"]>("general");
  const [messages, setMessages] = useState<Message[]>([]);
  const [models, setModels] = useState<Model[]>([]);
  const [settings, setSettings] = useState<Settings>(DEFAULT_SETTINGS);
  const [draftSettings, setDraftSettings] = useState<Settings>(DEFAULT_SETTINGS);
  const [input, setInput] = useState("");
  const [selectedFiles, setSelectedFiles] = useState<File[]>([]);
  const [voiceEnabled, setVoiceEnabled] = useState(false);
  const [voiceListening, setVoiceListening] = useState(false);
  const [voiceSpeaking, setVoiceSpeaking] = useState(false);
  const [historySearch, setHistorySearch] = useState("");
  const [loading, setLoading] = useState(false);
  const [streamingStarted, setStreamingStarted] = useState(false);
  const [copiedMessageId, setCopiedMessageId] = useState<string | null>(null);
  const [settingsBusy, setSettingsBusy] = useState(false);
  const [settingsOpen, setSettingsOpen] = useState(false);
  const [contextNotice, setContextNotice] = useState("");
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [connected, setConnected] = useState<boolean | null>(null);
  const [services, setServices] = useState<ServiceStatus | null>(null);
  const [serviceError, setServiceError] = useState("");
  const [serviceRetrying, setServiceRetrying] = useState(false);
  const [serviceLogs, setServiceLogs] = useState<ServiceLogs | null>(null);
  const [serviceLogsLoading, setServiceLogsLoading] = useState(false);
  const [activeView, setActiveView] = useState<"nodo" | "openjarvis" | "agents">("nodo");
  const [sidebarOpen, setSidebarOpen] = useState(false);
  const [openJarvisStatus, setOpenJarvisStatus] = useState<OpenJarvisStatus | null>(null);
  const [openJarvisError, setOpenJarvisError] = useState("");
  const [openJarvisStarting, setOpenJarvisStarting] = useState(false);
  const [openJarvisCommandCopied, setOpenJarvisCommandCopied] = useState(false);
  const [managedAgents, setManagedAgents] = useState<ManagedAgent[]>([]);
  const [managedAgentsLoading, setManagedAgentsLoading] = useState(false);
  const [managedAgentsError, setManagedAgentsError] = useState("");
  const [busyAgentId, setBusyAgentId] = useState<string | null>(null);
  const [agentBuilderOpen, setAgentBuilderOpen] = useState(false);
  const bottomRef = useRef<HTMLDivElement>(null);
  const fileInputRef = useRef<HTMLInputElement>(null);
  const streamAbortRef = useRef<AbortController | null>(null);
  const profileLoadRef = useRef(0);
  const speechRecognitionRef = useRef<SpeechRecognitionLike | null>(null);
  const voiceModeRef = useRef(false);
  const voiceWaitingRef = useRef(false);
  const loadingRef = useRef(false);
  const sendVoiceMessageRef = useRef<((message: string) => void) | null>(null);
  const closeSettings = useCallback(() => setSettingsOpen(false), []);

  useEffect(() => {
    let active = true;
    async function initialize() {
      const results = await Promise.allSettled([
        api<{ models: Model[] }>("/api/models"),
        api<Settings>("/api/settings"),
        api<Conversation[]>("/api/conversations"),
      ]);
      if (!active) return;

      const [modelResult, settingsResult, conversationsResult] = results;
      if (modelResult.status === "fulfilled") {
        setModels(modelResult.value.models);
        setConnected(true);
      } else {
        setConnected(false);
        setError(modelResult.reason instanceof Error
          ? modelResult.reason.message
          : "No se pudo conectar con LM Studio.");
      }
      if (settingsResult.status === "fulfilled") {
        setSettings(settingsResult.value);
        setDraftSettings(settingsResult.value);
      } else if (modelResult.status === "fulfilled") {
        setError(settingsResult.reason instanceof Error
          ? settingsResult.reason.message
          : "No se pudieron cargar los ajustes.");
      }
      if (conversationsResult.status === "fulfilled") {
        const conversationList = conversationsResult.value;
        setChats(conversationList);
        const firstConversation = conversationList[0];
        if (firstConversation) {
          setSelectedChatId(firstConversation.id);
          setSelectedChatsByProfile((previous) => ({
            ...previous,
            [firstConversation.profile]: firstConversation.id,
          }));
          try {
            const conversation = await api<{ conversation: Conversation; messages: Message[] }>(
              `/api/conversations/${encodeURIComponent(firstConversation.id)}`,
            );
            if (active) {
              setActiveProfile(conversation.conversation.profile);
              setMessages(conversation.messages);
            }
          } catch (requestError) {
            if (active) setError(requestError instanceof Error
              ? requestError.message
              : "No se pudo cargar la conversación.");
          }
        }
      } else if (settingsResult.status === "fulfilled" || modelResult.status === "fulfilled") {
        setError(conversationsResult.reason instanceof Error
          ? conversationsResult.reason.message
          : "No se pudieron cargar las conversaciones.");
      }
    }

    void initialize();
    return () => {
      active = false;
    };
  }, []);

  const refreshServices = useCallback(async function refreshServices() {
    try {
      const status = await api<ServiceStatus>("/api/services/status");
      setServices(status);
      setConnected(status.llm.online);
      setServiceError("");
    } catch (requestError) {
      setServiceError(requestError instanceof Error
        ? requestError.message
        : "No se pudo consultar el estado de los servicios.");
    }
  }, []);

  useEffect(() => {
    const timer = window.setTimeout(() => {
      void refreshServices();
    }, 0);
    const interval = window.setInterval(() => void refreshServices(), 10_000);
    return () => {
      window.clearTimeout(timer);
      window.clearInterval(interval);
    };
  }, [refreshServices]);

  useEffect(() => {
    const voiceWindow = window as VoiceWindow;
    const SpeechRecognition = voiceWindow.SpeechRecognition
      ?? voiceWindow.webkitSpeechRecognition;
    if (!SpeechRecognition || !window.speechSynthesis) return;

    const recognition = new SpeechRecognition();
    recognition.lang = "es-ES";
    recognition.continuous = false;
    recognition.interimResults = false;
    recognition.onresult = (event) => {
      const transcript = Array.from({ length: event.results.length }, (_, index) => (
        event.results[index]
      ))
        .filter((result) => result.isFinal)
        .map((result) => result[0]?.transcript ?? "")
        .join(" ")
        .trim();
      if (!transcript) return;
      voiceWaitingRef.current = true;
      setInput(transcript);
      sendVoiceMessageRef.current?.(transcript);
    };
    recognition.onerror = (event) => {
      setVoiceListening(false);
      if (event.error === "no-speech") return;
      voiceModeRef.current = false;
      voiceWaitingRef.current = false;
      setVoiceEnabled(false);
      setError(event.error === "not-allowed"
        ? "Permite el acceso al micrófono en el navegador para usar la voz."
        : `No se pudo usar el reconocimiento de voz: ${event.error}.`);
    };
    recognition.onend = () => {
      setVoiceListening(false);
      if (
        voiceModeRef.current
        && !voiceWaitingRef.current
        && !loadingRef.current
        && !window.speechSynthesis.speaking
      ) {
        window.setTimeout(startVoiceListening, 350);
      }
    };
    speechRecognitionRef.current = recognition;

    return () => {
      voiceModeRef.current = false;
      recognition.stop();
      speechRecognitionRef.current = null;
      window.speechSynthesis.cancel();
    };
  }, []);

  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [messages, loading]);

  useEffect(() => {
    if (activeView !== "openjarvis" && activeView !== "agents") return;
    let active = true;

    async function checkOpenJarvis() {
      try {
        const status = await api<OpenJarvisStatus>("/api/openjarvis/status");
        if (active) {
          setOpenJarvisStatus(status);
          setOpenJarvisError("");
        }
      } catch (requestError) {
        if (active) {
          setOpenJarvisError(requestError instanceof Error
            ? requestError.message
            : "No se pudo comprobar el estado de OpenJarvis.");
        }
      }
    }

    void checkOpenJarvis();
    const interval = window.setInterval(() => void checkOpenJarvis(), 3000);
    return () => {
      active = false;
      window.clearInterval(interval);
    };
  }, [activeView]);

  const refreshManagedAgents = useCallback(async function refreshManagedAgents() {
    setManagedAgentsLoading(true);
    setManagedAgentsError("");
    try {
      const result = await api<{ agents: ManagedAgent[] }>("/api/openjarvis/agents");
      setManagedAgents(result.agents);
    } catch (requestError) {
      setManagedAgentsError(requestError instanceof Error
        ? requestError.message
        : "No se pudieron cargar los agentes.");
    } finally {
      setManagedAgentsLoading(false);
    }
  }, []);

  useEffect(() => {
    if (activeView !== "agents" || agentBuilderOpen) return;
    const initialRefresh = window.setTimeout(() => {
      void refreshManagedAgents();
    }, 0);
    const interval = window.setInterval(() => void refreshManagedAgents(), 15_000);
    return () => {
      window.clearTimeout(initialRefresh);
      window.clearInterval(interval);
    };
  }, [activeView, agentBuilderOpen, refreshManagedAgents]);

  async function submitAgentTask(agent: ManagedAgent, description: string) {
    setBusyAgentId(agent.id);
    setManagedAgentsError("");
    try {
      await api(
        `/api/openjarvis/agents/${encodeURIComponent(agent.id)}/task`,
        {
          method: "POST",
          body: JSON.stringify({ description }),
        },
      );
      await refreshManagedAgents();
    } catch (requestError) {
      setManagedAgentsError(requestError instanceof Error
        ? requestError.message
        : "No se pudo crear la tarea del agente.");
    } finally {
      setBusyAgentId(null);
    }
  }

  async function manageAgent(agent: ManagedAgent, action: "run" | "pause" | "resume") {
    if (action === "run" && !window.confirm(
      `¿Ejecutar «${agent.name}»? El agente podrá usar las herramientas configuradas.`,
    )) return;

    setBusyAgentId(agent.id);
    setManagedAgentsError("");
    try {
      await api(
        `/api/openjarvis/agents/${encodeURIComponent(agent.id)}/${action}`,
        { method: "POST" },
      );
      await refreshManagedAgents();
    } catch (requestError) {
      setManagedAgentsError(requestError instanceof Error
        ? requestError.message
        : `No se pudo ${action === "run" ? "iniciar" : action === "pause" ? "pausar" : "reanudar"} el agente.`);
    } finally {
      setBusyAgentId(null);
    }
  }

  async function loadServiceLogs() {
    setServiceLogsLoading(true);
    try {
      setServiceLogs(await api<ServiceLogs>("/api/services/logs"));
    } catch (requestError) {
      setServiceError(requestError instanceof Error
        ? requestError.message
        : "No se pudieron leer los registros.");
    } finally {
      setServiceLogsLoading(false);
    }
  }

  async function retryServices() {
    setServiceRetrying(true);
    setServiceError("");
    try {
      await api("/api/services/retry", { method: "POST" });
      await new Promise((resolve) => window.setTimeout(resolve, 1500));
      await refreshServices();
    } catch (requestError) {
      setServiceError(requestError instanceof Error
        ? requestError.message
        : "No se pudo reiniciar la comprobación de servicios.");
    } finally {
      setServiceRetrying(false);
    }
  }

  async function startOpenJarvis() {
    setOpenJarvisStarting(true);
    setOpenJarvisError("");
    try {
      await api("/api/openjarvis/start", { method: "POST" });
      setOpenJarvisStatus(await api<OpenJarvisStatus>("/api/openjarvis/status"));
    } catch (requestError) {
      setOpenJarvisError(requestError instanceof Error
        ? requestError.message
        : "No se pudo iniciar OpenJarvis.");
    } finally {
      setOpenJarvisStarting(false);
    }
  }

  async function copyOpenJarvisInstallCommand() {
    try {
      await navigator.clipboard.writeText(OPENJARVIS_INSTALL_COMMAND);
      setOpenJarvisCommandCopied(true);
      setOpenJarvisError("");
    } catch (requestError) {
      setOpenJarvisCommandCopied(false);
      setOpenJarvisError(requestError instanceof Error
        ? `No se pudo copiar el comando: ${requestError.message}`
        : "No se pudo copiar el comando de instalación.");
    }
  }

  async function openConversation(conversationId: string) {
    if (loading) return;
    const requestId = ++profileLoadRef.current;
    setError("");
    setSelectedFiles([]);
    setMessages([]);
    try {
      const data = await api<{ conversation: Conversation; messages: Message[] }>(
        `/api/conversations/${encodeURIComponent(conversationId)}`,
      );
      if (requestId !== profileLoadRef.current) return;
      setSelectedChatId(conversationId);
      setSelectedChatsByProfile((previous) => ({
        ...previous,
        [data.conversation.profile]: conversationId,
      }));
      setActiveProfile(data.conversation.profile);
      setMessages(data.messages);
    } catch (requestError) {
      if (requestId === profileLoadRef.current) {
        setError(requestError instanceof Error
          ? requestError.message
          : "No se pudo abrir la conversación.");
      }
    }
  }

  async function newConversation() {
    if (loading) return;
    setError("");
    setSelectedFiles([]);
    try {
      const conversation = await api<Conversation>("/api/conversations", {
        method: "POST",
        body: JSON.stringify({ profile: activeProfile, title: "Nueva conversación" }),
      });
      setChats((previous) => [conversation, ...previous]);
      setSelectedChatId(conversation.id);
      setSelectedChatsByProfile((previous) => ({
        ...previous,
        [activeProfile]: conversation.id,
      }));
      setMessages([]);
      setInput("");
    } catch (requestError) {
      setError(requestError instanceof Error ? requestError.message : "No se pudo crear la conversación.");
    }
  }

  async function deleteConversation(conversation: Conversation) {
    if (!window.confirm(`¿Eliminar «${conversation.title}» y todos sus mensajes?`)) return;
    setError("");
    try {
      await api(`/api/conversations/${encodeURIComponent(conversation.id)}`, { method: "DELETE" });
      const remaining = chats.filter((chat) => chat.id !== conversation.id);
      setChats(remaining);
      if (selectedChatId === conversation.id) {
        const nextConversation = remaining.find((chat) => chat.profile === activeProfile);
        setSelectedChatId(nextConversation?.id ?? null);
        setSelectedChatsByProfile((previous) => ({
          ...previous,
          [activeProfile]: nextConversation?.id ?? null,
        }));
        if (nextConversation) {
          const data = await api<{ conversation: Conversation; messages: Message[] }>(
            `/api/conversations/${encodeURIComponent(nextConversation.id)}`,
          );
          setActiveProfile(data.conversation.profile);
          setMessages(data.messages);
        } else {
          setMessages([]);
        }
      }
    } catch (requestError) {
      setError(requestError instanceof Error ? requestError.message : "No se pudo eliminar la conversación.");
    }
  }

  async function renameConversation(conversation: Conversation) {
    const title = window.prompt("Nuevo nombre para la conversación:", conversation.title)?.trim();
    if (!title || title === conversation.title) return;
    setError("");
    try {
      await api(`/api/conversations/${encodeURIComponent(conversation.id)}`, {
        method: "PATCH",
        body: JSON.stringify({ title }),
      });
      setChats((previous) => previous.map((chat) => (
        chat.id === conversation.id ? { ...chat, title } : chat
      )));
    } catch (requestError) {
      setError(requestError instanceof Error ? requestError.message : "No se pudo cambiar el nombre.");
    }
  }

  function addFiles(fileList: FileList | null) {
    if (!fileList?.length) return;
    const incomingFiles = Array.from(fileList);
    const combined = [...selectedFiles, ...incomingFiles].filter((file, index, list) => (
      list.findIndex((candidate) => (
        candidate.name === file.name
        && candidate.size === file.size
        && candidate.lastModified === file.lastModified
      )) === index
    ));
    if (combined.length > MAX_FILE_COUNT) {
      setError(`Puedes adjuntar hasta ${MAX_FILE_COUNT} archivos por mensaje.`);
      return;
    }
    const oversizedFile = combined.find((file) => file.size > MAX_FILE_SIZE);
    if (oversizedFile) {
      setError(`«${oversizedFile.name}» supera el límite de 10 MB.`);
      return;
    }
    if (combined.reduce((total, file) => total + file.size, 0) > MAX_TOTAL_FILE_SIZE) {
      setError("El total de archivos adjuntos no puede superar 20 MB.");
      return;
    }
    setError("");
    setSelectedFiles(combined);
  }

  function startVoiceListening() {
    const recognition = speechRecognitionRef.current;
    if (
      !recognition
      || !voiceModeRef.current
      || loadingRef.current
      || window.speechSynthesis.speaking
    ) return;
    try {
      recognition.start();
      setVoiceListening(true);
    } catch (requestError) {
      setVoiceListening(false);
      setError(requestError instanceof Error
        ? `No se pudo iniciar el micrófono: ${requestError.message}`
        : "No se pudo iniciar el micrófono.");
    }
  }

  function speakResponse(content: string) {
    const spokenText = content
      .replace(/```[\s\S]*?```/g, " código omitido ")
      .replace(/!\[([^\]]*)\]\([^)]+\)/g, "$1")
      .replace(/\[([^\]]+)\]\([^)]+\)/g, "$1")
      .replace(/[`*_>#|]/g, " ")
      .replace(/\s+/g, " ")
      .trim();
    const chunks = spokenText.match(/.{1,220}(?:\s|$)/g)?.map((part) => part.trim()).filter(Boolean) ?? [];
    if (!chunks.length) {
      voiceWaitingRef.current = false;
      startVoiceListening();
      return;
    }

    setVoiceSpeaking(true);
    let chunkIndex = 0;
    const speakNextChunk = () => {
      if (!voiceModeRef.current || chunkIndex >= chunks.length) {
        setVoiceSpeaking(false);
        voiceWaitingRef.current = false;
        if (voiceModeRef.current) window.setTimeout(startVoiceListening, 350);
        return;
      }

      const utterance = new SpeechSynthesisUtterance(chunks[chunkIndex]);
      chunkIndex += 1;
      utterance.lang = "es-ES";
      utterance.onend = speakNextChunk;
      utterance.onerror = () => {
        setVoiceSpeaking(false);
        voiceWaitingRef.current = false;
        if (voiceModeRef.current) window.setTimeout(startVoiceListening, 350);
      };
      window.speechSynthesis.speak(utterance);
    };
    window.speechSynthesis.cancel();
    speakNextChunk();
  }

  function toggleVoiceConversation() {
    if (voiceModeRef.current) {
      voiceModeRef.current = false;
      voiceWaitingRef.current = false;
      speechRecognitionRef.current?.stop();
      window.speechSynthesis.cancel();
      setVoiceEnabled(false);
      setVoiceListening(false);
      setVoiceSpeaking(false);
      return;
    }

    if (!speechRecognitionRef.current || !("speechSynthesis" in window)) {
      setError("La voz no está disponible en este navegador. Prueba con Chrome o Edge.");
      return;
    }
    setError("");
    voiceWaitingRef.current = false;
    voiceModeRef.current = true;
    setVoiceEnabled(true);
    startVoiceListening();
  }

  async function sendMessage(
    event?: FormEvent<HTMLFormElement>,
    overrideMessage?: string,
  ) {
    event?.preventDefault();
    const message = (overrideMessage ?? input).trim();
    const pendingFiles = selectedFiles;
    if ((!message && !pendingFiles.length) || loading) return;
    const visibleMessage = message || "Analiza los archivos adjuntos.";

    const controller = new AbortController();
    const assistantMessageId = crypto.randomUUID();
    let responseText = "";
    let responseCompleted = false;
    streamAbortRef.current = controller;
    setInput("");
    setSelectedFiles([]);
    setError("");
    setNotice("");
    setContextNotice("");
    setStreamingStarted(false);
    setMessages((previous) => [...previous, {
      role: "user",
      content: visibleMessage,
      attachments: pendingFiles.map((file) => file.name),
    }]);
    setLoading(true);
    loadingRef.current = true;

    try {
      let conversationId = selectedChatId;
      if (!conversationId) {
        const conversation = await api<Conversation>("/api/conversations", {
          method: "POST",
          body: JSON.stringify({ profile: activeProfile, title: "Nueva conversación" }),
        });
        conversationId = conversation.id;
        setSelectedChatId(conversationId);
        setSelectedChatsByProfile((previous) => ({
          ...previous,
          [activeProfile]: conversation.id,
        }));
        setChats((previous) => [conversation, ...previous]);
      }

      let requestBody: BodyInit;
      let requestHeaders: HeadersInit | undefined;
      let endpoint = "/api/chat/stream";
      if (pendingFiles.length) {
        const formData = new FormData();
        formData.append("message", message);
        formData.append("profile", activeProfile);
        if (conversationId) formData.append("conversation_id", conversationId);
        pendingFiles.forEach((file) => formData.append("files", file));
        requestBody = formData;
        endpoint = "/api/chat/stream-with-files";
      } else {
        requestHeaders = { "Content-Type": "application/json" };
        requestBody = JSON.stringify({
          message,
          conversation_id: conversationId,
          profile: activeProfile,
        });
      }

      const response = await fetch(`${API_URL}${endpoint}`, {
        method: "POST",
        headers: requestHeaders,
        signal: controller.signal,
        body: requestBody,
      });
      if (!response.ok) {
        const data = await response.json().catch(() => ({})) as { detail?: string };
        throw new Error(data.detail || `Error del servidor (${response.status})`);
      }
      if (!response.body) {
        throw new Error("El servidor no inició la respuesta en streaming.");
      }

      const reader = response.body.getReader();
      const decoder = new TextDecoder();
      let buffer = "";
      const handleEvent = (block: string) => {
        const data = block
          .split(/\r?\n/)
          .filter((line) => line.startsWith("data:"))
          .map((line) => line.slice(5).trimStart())
          .join("\n");
        if (!data) return;

        const event = JSON.parse(data) as {
          type?: string;
          content?: string;
          detail?: string;
          conversation_id?: string;
          attachment_context_truncated?: boolean;
          name?: string;
          label?: string;
          ok?: boolean;
        };
        const updateAssistant = (update: (message: Message) => Message) => {
          setMessages((previous) => {
            const existing = previous.find((item) => item.id === assistantMessageId);
            if (existing) {
              return previous.map((item) => item.id === assistantMessageId ? update(item) : item);
            }
            return [
              ...previous,
              update({ id: assistantMessageId, role: "assistant", content: "", tools: [] }),
            ];
          });
        };
        if (event.type === "start") {
          if (event.conversation_id) {
            conversationId = event.conversation_id;
            setSelectedChatId(event.conversation_id);
            setSelectedChatsByProfile((previous) => ({
              ...previous,
              [activeProfile]: event.conversation_id ?? null,
            }));
          }
          if (event.attachment_context_truncated) {
            setContextNotice(
              "Se acortó el texto extraído de adjuntos antiguos al límite de 60.000 caracteres; se mantienen los últimos 30 mensajes.",
            );
          }
          setStreamingStarted(true);
        } else if (event.type === "token" && event.content) {
          responseText += event.content;
          updateAssistant((item) => ({ ...item, content: responseText, status: undefined }));
        } else if (event.type === "thinking") {
          updateAssistant((item) => (item.content ? item : { ...item, status: "Pensando…" }));
        } else if (event.type === "tool_start" && event.name) {
          const toolName = event.name;
          updateAssistant((item) => ({
            ...item,
            status: `${event.label ?? toolName}…`,
            tools: [...(item.tools ?? []), { name: toolName, label: event.label }],
          }));
        } else if (event.type === "tool_result" && event.name) {
          const toolName = event.name;
          updateAssistant((item) => {
            const tools = [...(item.tools ?? [])];
            for (let i = tools.length - 1; i >= 0; i -= 1) {
              if (tools[i].name === toolName && tools[i].ok === undefined) {
                tools[i] = { ...tools[i], ok: event.ok };
                break;
              }
            }
            return { ...item, tools, status: "Redactando la respuesta…" };
          });
        } else if (event.type === "memory_proposal" && event.content) {
          const content = event.content;
          updateAssistant((item) => ({
            ...item,
            memoryProposals: [...(item.memoryProposals ?? []), { content, state: "pending" }],
          }));
        } else if (event.type === "error") {
          throw new Error(event.detail || "No se pudo completar la respuesta.");
        } else if (event.type === "done") {
          responseCompleted = true;
        }
      };

      while (true) {
        const { done, value } = await reader.read();
        buffer += decoder.decode(value, { stream: !done });
        let separator = buffer.search(/\r?\n\r?\n/);
        while (separator !== -1) {
          const block = buffer.slice(0, separator);
          const delimiter = buffer.slice(separator).startsWith("\r\n\r\n") ? 4 : 2;
          buffer = buffer.slice(separator + delimiter);
          handleEvent(block);
          separator = buffer.search(/\r?\n\r?\n/);
        }
        if (done) break;
      }
      if (buffer.trim()) handleEvent(buffer);
      if (!responseCompleted) {
        throw new Error("La conexión terminó antes de completar la respuesta.");
      }

      const updatedChats = await api<Conversation[]>("/api/conversations");
      setChats(updatedChats);
      if (voiceModeRef.current) {
        if (responseText) {
          speakResponse(responseText);
        } else {
          voiceWaitingRef.current = false;
        }
      }
    } catch (requestError) {
      voiceWaitingRef.current = false;
      if (controller.signal.aborted) {
        setNotice(responseText
          ? "Generación detenida. La respuesta parcial se ha conservado."
          : "Generación detenida.");
      } else {
        setError(requestError instanceof Error
          ? requestError.message
          : "No se pudo enviar el mensaje.");
      }
    } finally {
      if (streamAbortRef.current === controller) streamAbortRef.current = null;
      loadingRef.current = false;
      setLoading(false);
      setStreamingStarted(false);
      if (voiceModeRef.current && !voiceWaitingRef.current) {
        window.setTimeout(startVoiceListening, 350);
      }
    }
  }

  sendVoiceMessageRef.current = (transcript) => {
    void sendMessage(undefined, transcript);
  };

  function stopGenerating() {
    streamAbortRef.current?.abort();
  }

  async function switchProfile(profile: Conversation["profile"]) {
    if (loading) return;
    setActiveView("nodo");
    if (profile === activeProfile) return;
    const requestId = ++profileLoadRef.current;
    const conversationId = selectedChatsByProfile[profile]
      ?? chats.find((chat) => chat.profile === profile)?.id
      ?? null;
    setActiveProfile(profile);
    setSelectedChatId(conversationId);
    setSelectedFiles([]);
    setMessages([]);
    setInput("");
    setError("");
    if (!conversationId) return;

    setSelectedChatsByProfile((previous) => ({
      ...previous,
      [profile]: conversationId,
    }));
    try {
      const data = await api<{ conversation: Conversation; messages: Message[] }>(
        `/api/conversations/${encodeURIComponent(conversationId)}`,
      );
      if (requestId === profileLoadRef.current) {
        setMessages(data.messages);
      }
    } catch (requestError) {
      if (requestId === profileLoadRef.current) {
        setError(requestError instanceof Error
          ? requestError.message
          : "No se pudo cargar la conversación del espacio.");
      }
    }
  }

  async function changeModel(model: string) {
    if (!model || model === settings.model) return;
    setError("");
    try {
      const updated = await api<Settings>("/api/settings", {
        method: "PUT",
        body: JSON.stringify({ ...settings, model }),
      });
      setSettings(updated);
      setDraftSettings(updated);
    } catch (requestError) {
      setError(requestError instanceof Error ? requestError.message : "No se pudo cambiar el modelo.");
    }
  }

  async function saveSettings(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setSettingsBusy(true);
    setError("");
    try {
      const updated = await api<Settings>("/api/settings", {
        method: "PUT",
        body: JSON.stringify(draftSettings),
      });
      setSettings(updated);
      setDraftSettings(updated);
      setNotice("Configuración guardada.");
    } catch (requestError) {
      setError(requestError instanceof Error ? requestError.message : "No se pudo guardar la configuración.");
    } finally {
      setSettingsBusy(false);
    }
  }

  // El usuario confirma o descarta un recuerdo propuesto por Nodo.
  // Solo «Guardar» escribe en la memoria, con la misma API que Ajustes.
  async function decideMemory(messageId: string | undefined, proposalIndex: number, save: boolean) {
    if (!messageId) return;
    const setProposal = (update: Partial<MemoryProposal>) => {
      setMessages((previous) => previous.map((item) => {
        if (item.id !== messageId || !item.memoryProposals) return item;
        const proposals = item.memoryProposals.map((proposal, index) =>
          index === proposalIndex ? { ...proposal, ...update } : proposal);
        return { ...item, memoryProposals: proposals };
      }));
    };
    const proposal = messages.find((item) => item.id === messageId)?.memoryProposals?.[proposalIndex];
    if (!proposal) return;
    if (!save) {
      setProposal({ state: "dismissed", error: undefined });
      return;
    }
    setProposal({ state: "saving", error: undefined });
    try {
      await api("/api/memories", { method: "POST", body: JSON.stringify({ content: proposal.content }) });
      setProposal({ state: "saved" });
    } catch (error) {
      setProposal({ state: "error", error: error instanceof Error ? error.message : "No se pudo guardar." });
    }
  }

  async function copyMessage(message: Message, messageId: string) {
    try {
      await navigator.clipboard.writeText(assistantContent(message.content));
      setCopiedMessageId(messageId);
      window.setTimeout(() => setCopiedMessageId(null), 1500);
    } catch (requestError) {
      setError(requestError instanceof Error
        ? `No se pudo copiar la respuesta: ${requestError.message}`
        : "No se pudo copiar la respuesta.");
    }
  }

  const currentProfile = profileInfo(activeProfile);
  const visibleChats = chats.filter((chat) => (
    chat.profile === activeProfile
    && chat.title.toLocaleLowerCase("es").includes(historySearch.trim().toLocaleLowerCase("es"))
  ));

  return (
    <main className="app-shell">
      {sidebarOpen && (
        <button
          className="sidebar-backdrop"
          aria-label="Cerrar menú de navegación"
          onClick={() => setSidebarOpen(false)}
        />
      )}
      <aside
        id="app-sidebar"
        className={`sidebar ${sidebarOpen ? "sidebar-open" : ""}`}
        aria-label="Navegación principal"
      >
        <div className="brand">
          <div className="brand-mark" aria-hidden="true" />
          <div>
            <div className="brand-name">Nodo<span> AI</span></div>
            <div className="brand-caption">TU IA, TU ESPACIO</div>
          </div>
        </div>

        {activeView === "nodo" ? (
          <button className="new-chat" onClick={() => {
            setSidebarOpen(false);
            void newConversation();
          }}>
            <span>＋</span> Nueva conversación
          </button>
        ) : (
          <button className="new-chat" onClick={() => {
            setSidebarOpen(false);
            setActiveView("nodo");
          }}>
            <span>←</span> Volver a Nodo
          </button>
        )}

        {([
          ["asistente", "ASISTENTE"],
          ["aprender", "APRENDER Y PRACTICAR"],
        ] as const).map(([group, label]) => (
          <div className="sidebar-section" key={group}>
            <div className="section-label">{label}</div>
            {PROFILES.filter((profile) => profile.group === group).map((profile) => {
              const isActive = activeView === "nodo" && activeProfile === profile.id;
              return (
                <button
                  key={profile.id}
                  className={`workspace-item ${isActive ? "active" : ""}`}
                  style={{ "--mode-accent": profile.accent } as React.CSSProperties}
                  aria-current={isActive ? "page" : undefined}
                  onClick={() => {
                    setSidebarOpen(false);
                    void switchProfile(profile.id);
                  }}
                >
                  <span className="workspace-icon mode-icon" aria-hidden="true">{profile.icon}</span>
                  <span>{profile.name}</span>
                  {isActive && <span className="active-dot" />}
                </button>
              );
            })}
          </div>
        ))}

        <div className="sidebar-section">
          <div className="section-label">HERRAMIENTAS</div>
          <button
            className={`workspace-item ${activeView === "openjarvis" ? "active" : ""}`}
            onClick={() => {
              setSidebarOpen(false);
              setActiveView("openjarvis");
            }}
          >
            <span className="workspace-icon">◉</span>
            <span>DAX · Chat</span>
            {activeView === "openjarvis" && <span className="active-dot" />}
          </button>
          <button
            className={`workspace-item ${activeView === "agents" ? "active" : ""}`}
            onClick={() => {
              setSidebarOpen(false);
              setActiveView("agents");
            }}
          >
            <span className="workspace-icon">✳</span>
            <span>Mis agentes</span>
            {activeView === "agents" && <span className="active-dot" />}
          </button>
          <Link className="workspace-item" href="/labs">
            <span className="workspace-icon">⌬</span>
            <span>Laboratorios CCNA</span>
          </Link>
        </div>

        {activeView === "nodo" && (
          <div className="sidebar-section history-section">
            <div className="section-label history-heading">
              <span>CONVERSACIONES</span>
              <span>{visibleChats.length}</span>
            </div>
            <label className="history-search">
              <span className="visually-hidden">Buscar conversaciones de {profileInfo(activeProfile).name}</span>
              <input
                type="search"
                placeholder="Buscar conversaciones…"
                value={historySearch}
                onChange={(event) => setHistorySearch(event.target.value)}
              />
            </label>
            <div className="history-list">
              {visibleChats.length > 0 ? visibleChats.map((chat) => (
                <div
                  className={`history-row ${selectedChatId === chat.id ? "selected" : ""}`}
                  key={chat.id}
                >
                  <button className="history-item" onClick={() => {
                    setSidebarOpen(false);
                    void openConversation(chat.id);
                  }}>
                    <span className="history-clock">◷</span>
                    <span className="history-copy">
                      <span className="history-title">{chat.title}</span>
                      <span className="history-date">{formatDate(chat.updated_at)}</span>
                    </span>
                  </button>
                  <div className="history-actions">
                    <button
                      aria-label={`Renombrar ${chat.title}`}
                      title="Renombrar"
                      onClick={() => void renameConversation(chat)}
                    >✎</button>
                    <button
                      aria-label={`Eliminar ${chat.title}`}
                      title="Eliminar"
                      onClick={() => void deleteConversation(chat)}
                    >×</button>
                  </div>
                </div>
              )) : (
                <div className="empty-history">
                  {historySearch.trim()
                    ? "No hay conversaciones que coincidan con la búsqueda."
                    : "Aún no hay conversaciones en este espacio. Crea una para empezar."}
                </div>
              )}
            </div>
          </div>
        )}

        <div className="sidebar-bottom">
          <div className="connection-card">
            <span className={`connection-indicator ${connected ? "online" : ""}`} />
            <div>
              <div className="connection-title">
                {services === null ? "Comprobando servicios…" : services.llm.online ? `${services.llm.provider} conectado` : `${services.llm.provider} desconectado`}
              </div>
              <div className="connection-subtitle">{services?.llm.model_count ?? models.length} modelos disponibles</div>
            </div>
          </div>
          <details
            className="diagnostics-panel"
            onToggle={(event) => {
              if (event.currentTarget.open && serviceLogs === null) void loadServiceLogs();
            }}
          >
            <summary>Diagnóstico de servicios</summary>
            <div className="diagnostics-content">
              {serviceError && <p className="diagnostics-error" role="alert">{serviceError}</p>}
              <div className="diagnostic-row">
                <span>Nodo API</span>
                <strong className={services?.nodo.online ? "status-online" : "status-offline"}>
                  {services?.nodo.online ? "En línea" : services ? "Sin conexión" : "Comprobando"}
                </strong>
              </div>
              <div className="diagnostic-row">
                <span>LM Studio</span>
                <strong className={services?.llm.online ? "status-online" : "status-offline"}>
                  {services?.llm.online ? `${services.llm.model_count} modelos` : services ? "Sin conexión" : "Comprobando"}
                </strong>
              </div>
              <div className="diagnostic-row">
                <span>DAX · API</span>
                <strong className={services?.dax.api_online ? "status-online" : "status-offline"}>
                  {services?.dax.api_online ? "En línea" : services ? "Sin conexión" : "Comprobando"}
                </strong>
              </div>
              <div className="diagnostic-row">
                <span>DAX · interfaz</span>
                <strong className={services?.dax.web_online ? "status-online" : "status-offline"}>
                  {services?.dax.web_online ? "En línea" : services ? "Sin conexión" : "Comprobando"}
                </strong>
              </div>
              <div className="diagnostic-row">
                <span>Dictado</span>
                <strong className={services?.dax.speech_input.available ? "status-online" : "status-offline"}>
                  {services?.dax.speech_input.available === null
                    ? "No comprobado"
                    : services?.dax.speech_input.available ? "Disponible" : "No disponible"}
                </strong>
              </div>
              <div className="diagnostic-row">
                <span>Voz de respuesta</span>
                <strong className={services?.dax.speech_output.available ? "status-online" : "status-offline"}>
                  {services?.dax.speech_output.available === null
                    ? "No comprobada"
                    : services?.dax.speech_output.available ? "Disponible" : "No disponible"}
                </strong>
              </div>
              {!services?.dax.speech_output.available && services?.dax.speech_output.reason && (
                <p className="diagnostics-note">{services.dax.speech_output.reason}</p>
              )}
              <div className="diagnostics-actions">
                <button onClick={() => void refreshServices()}>Comprobar ahora</button>
                <button onClick={() => void retryServices()} disabled={serviceRetrying}>
                  {serviceRetrying ? "Revisando…" : "Reintentar servicios"}
                </button>
              </div>
              <div className="diagnostics-logs">
                <strong>Registros locales</strong>
                {serviceLogsLoading ? <p>Cargando registros…</p> : serviceLogs ? (
                  Object.entries(serviceLogs).map(([name, content]) => (
                    <details key={name}>
                      <summary>{name.replace("_", " ").toUpperCase()}</summary>
                      <pre>{content}</pre>
                    </details>
                  ))
                ) : <p>Aún no se han cargado los registros.</p>}
                <button onClick={() => void loadServiceLogs()} disabled={serviceLogsLoading}>
                  Actualizar registros
                </button>
              </div>
            </div>
          </details>
          <div className="user-profile">
            <div className="avatar">AJ</div>
            <div className="user-details">
              <div className="user-name">Nodo</div>
              <div className="user-plan">INSTANCIA LOCAL</div>
            </div>
            <span className="profile-menu">●</span>
          </div>
        </div>
      </aside>

      <section className="main-panel">
        <header className="topbar">
          <button
            className="sidebar-toggle"
            type="button"
            aria-label={sidebarOpen ? "Cerrar navegación" : "Abrir navegación"}
            aria-controls="app-sidebar"
            aria-expanded={sidebarOpen}
            onClick={() => setSidebarOpen((open) => !open)}
          >
            <span aria-hidden="true">{sidebarOpen ? "×" : "☰"}</span>
          </button>
          <div className="breadcrumb">
            <span>Espacio local</span>
            <span className="breadcrumb-separator">/</span>
            <strong>
              {activeView === "openjarvis"
                ? "DAX"
                : activeView === "agents"
                  ? "Agentes"
                : profileInfo(activeProfile).name}
            </strong>
          </div>
          <div className="topbar-right">
            <div className="privacy-label">
              <span className="privacy-dot" />
              INSTANCIA LOCAL
            </div>
            {activeView === "nodo" && (
              <>
                <label className="model-picker">
                  <span className="model-picker-label">MODELO</span>
                  <select
                    aria-label="Seleccionar modelo"
                    value={settings.model}
                    onChange={(event) => void changeModel(event.target.value)}
                    disabled={models.length === 0}
                  >
                    {models.length === 0 && <option value={settings.model}>{settings.model}</option>}
                    {models.map((model) => <option key={model.name} value={model.name}>{model.name}</option>)}
                  </select>
                </label>
                <button
                  className="settings-button"
                  onClick={() => {
                    setDraftSettings(settings);
                    setNotice("");
                    setSettingsOpen(true);
                  }}
                >
                  <span>⚙</span><span className="settings-button-text">Ajustes</span>
                </button>
              </>
            )}
          </div>
        </header>

        {activeView !== "nodo" ? (
          <div className="openjarvis-screen">
            <nav className="assistant-tabs" aria-label="Secciones de OpenJarvis">
              <button
                className={activeView === "openjarvis" ? "active" : ""}
                onClick={() => setActiveView("openjarvis")}
              >
                <span>◉</span> Chat DAX
              </button>
              <button
                className={activeView === "agents" ? "active" : ""}
                onClick={() => {
                  setAgentBuilderOpen(false);
                  setActiveView("agents");
                }}
              >
                <span>✳</span> Mis agentes
              </button>
              <div className="assistant-tabs-status">
                <span className={`connection-indicator ${openJarvisStatus?.api_ready ? "online" : ""}`} />
                {activeView === "agents" && openJarvisStatus?.api_ready
                  ? openJarvisStatus.managed_agents_count === null
                    ? "No se pudo consultar agentes"
                    : `${openJarvisStatus.managed_agents_count} agentes personalizados`
                  : openJarvisStatus?.api_ready ? "OpenJarvis en línea" : "OpenJarvis"}
              </div>
            </nav>
            {openJarvisStatus?.frontend_ready
              || (activeView === "agents" && openJarvisStatus?.api_ready) ? (
              <>
                {activeView === "openjarvis" && !openJarvisStatus?.api_ready && (
                  <div className="openjarvis-banner" role="status">
                    La interfaz está activa, pero el servicio de OpenJarvis aún no responde en el puerto 8001.
                    Comprueba que OpenJarvis esté ejecutándose y que el puerto de la API esté disponible.
                  </div>
                )}
                {activeView === "agents" && agentBuilderOpen && openJarvisStatus?.frontend_ready ? (
                  <div className="agent-builder">
                    <div className="agent-builder-toolbar">
                      <button
                        type="button"
                        className="agent-secondary-button"
                        onClick={() => setAgentBuilderOpen(false)}
                      >
                        ← Volver a mis agentes
                      </button>
                    </div>
                    <iframe
                      className="openjarvis-frame"
                      src="http://127.0.0.1:5173/agents"
                      title="Constructor de agentes de OpenJarvis"
                    />
                  </div>
                ) : activeView === "agents" ? (
                  <>
                    {!openJarvisStatus?.frontend_ready && (
                      <div className="openjarvis-banner agent-builder-notice" role="status">
                        El catálogo está disponible. Para crear o editar agentes, inicia la interfaz de OpenJarvis.
                        <button
                          type="button"
                          className="agent-secondary-button"
                          onClick={() => void startOpenJarvis()}
                          disabled={openJarvisStarting}
                        >
                          {openJarvisStarting ? "Iniciando…" : "Iniciar constructor"}
                        </button>
                      </div>
                    )}
                    <AgentCatalog
                      agents={managedAgents}
                      loading={managedAgentsLoading}
                      busyAgentId={busyAgentId}
                      error={managedAgentsError}
                      builderAvailable={Boolean(openJarvisStatus?.frontend_ready)}
                      onRefresh={() => void refreshManagedAgents()}
                      onAction={(agent, action) => void manageAgent(agent, action)}
                      onTask={(agent, description) => submitAgentTask(agent, description)}
                      onOpenBuilder={() => setAgentBuilderOpen(true)}
                    />
                  </>
                ) : (
                  <>
                    {openJarvisStatus?.api_ready
                      && !openJarvisStatus.speech_output.available && (
                      <div className="openjarvis-banner" role="status">
                        El chat está disponible. La voz de respuesta está desactivada
                        {openJarvisStatus.speech_output.reason
                          ? `: ${openJarvisStatus.speech_output.reason}`
                          : "."}
                      </div>
                    )}
                    <iframe
                      className="openjarvis-frame"
                      src="http://127.0.0.1:5173/"
                      title="Chat de DAX, basado en OpenJarvis"
                      allow="microphone; autoplay"
                    />
                  </>
                )}
              </>
            ) : (
              <div className="openjarvis-setup">
                <div className="openjarvis-orb">D</div>
                <div className="eyebrow">ASISTENTES LOCALES · OPENJARVIS</div>
                <h1>{activeView === "agents" ? "Tus agentes" : "DAX"}</h1>
                <p className="openjarvis-description">
                  {activeView === "agents"
                    ? "Crea asistentes con instrucciones, herramientas y tareas programadas desde OpenJarvis."
                    : "Tu asistente DAX funciona con OpenJarvis y ofrece chat y voz local. Se ejecuta junto a Nodo sin ocupar sus puertos."}
                </p>

                {openJarvisError && (
                  <div className="error-message openjarvis-error" role="alert">{openJarvisError}</div>
                )}
                {openJarvisStatus?.startup_error && (
                  <details className="openjarvis-log">
                    <summary>Ver detalle del error de inicio</summary>
                    <pre>{openJarvisStatus.startup_error}</pre>
                  </details>
                )}
                {openJarvisStatus === null ? (
                  <p className="openjarvis-status">Comprobando instalación…</p>
                ) : openJarvisStatus.installed ? (
                  <div className="openjarvis-card">
                    <div className="openjarvis-card-heading">
                      <span className={`connection-indicator ${openJarvisStatus.api_ready ? "online" : ""}`} />
                      <strong>{openJarvisStatus.api_ready ? "DAX está activo" : "OpenJarvis está instalado"}</strong>
                    </div>
                    <p>
                      Inicia su interfaz web para abrir el chat y las funciones de voz.
                      La API usará el puerto 8001 y la interfaz el 5173.
                    </p>
                    <button
                      className="openjarvis-primary"
                      onClick={() => void startOpenJarvis()}
                      disabled={openJarvisStarting}
                    >
                      {openJarvisStarting ? "Iniciando DAX…" : "Iniciar DAX"}
                    </button>
                  </div>
                ) : (
                  <div className="openjarvis-card">
                    <div className="openjarvis-card-heading">
                      <span className="connection-indicator" />
                      <strong>Instala OpenJarvis</strong>
                    </div>
                    <p>
                      Ejecuta el instalador oficial en PowerShell. Instalará OpenJarvis y sus dependencias;
                      se omite el inicio automático para no interferir con el backend de Nodo.
                    </p>
                    <pre className="openjarvis-command">{OPENJARVIS_INSTALL_COMMAND}</pre>
                    <div className="openjarvis-actions">
                      <button className="openjarvis-primary" onClick={() => void copyOpenJarvisInstallCommand()}>
                        {openJarvisCommandCopied ? "Comando copiado" : "Copiar comando de instalación"}
                      </button>
                      <a
                        className="openjarvis-doc-link"
                        href="https://open-jarvis.github.io/OpenJarvis/getting-started/windows-native/"
                        target="_blank"
                        rel="noreferrer"
                      >
                        Guía oficial de Windows ↗
                      </a>
                    </div>
                    <p className="openjarvis-footnote">
                      Pega el comando en PowerShell y espera a que termine. Después, vuelve aquí e inicia OpenJarvis.
                    </p>
                  </div>
                )}
                {openJarvisStatus && (
                  <p className="openjarvis-status">
                    {openJarvisStatus.installed
                      ? "La disponibilidad se actualiza automáticamente."
                      : "OpenJarvis todavía no se encuentra en este equipo."}
                  </p>
                )}
              </div>
            )}
          </div>
        ) : (
          <>
        <div className="chat-scroll">
          {messages.length === 0 ? (
            <div
              className="welcome"
              key={activeProfile}
              style={{ "--mode-accent": currentProfile.accent } as React.CSSProperties}
            >
              <div className="welcome-orb">
                {currentProfile.id === "general"
                  ? <div className="orb-core nodo-mark" aria-hidden="true" />
                  : <div className="orb-core">{currentProfile.icon}</div>}
                <div className="orb-ring ring-one" />
                <div className="orb-ring ring-two" />
              </div>
              <div className="eyebrow">{currentProfile.eyebrow}</div>
              <h1>{currentProfile.title}</h1>
              <p className="welcome-description">{currentProfile.description}</p>
              {currentProfile.steps.length > 0 && (
                <ol className="mode-steps" aria-label="Cómo funciona">
                  {currentProfile.steps.map((step, index) => (
                    <li key={step}><span>{index + 1}</span>{step}</li>
                  ))}
                </ol>
              )}
              <div className="suggestion-grid">
                {currentProfile.starters.map((starter) => (
                  <button
                    key={starter.title}
                    disabled={loading}
                    onClick={() => void sendMessage(undefined, starter.prompt)}
                  >
                    <span className="suggestion-icon" aria-hidden="true">{starter.icon}</span>
                    <span><strong>{starter.title}</strong><small>{starter.hint}</small></span>
                    <span className="suggestion-arrow" aria-hidden="true">→</span>
                  </button>
                ))}
              </div>
              <p className="welcome-footnote">
                Pulsa una tarjeta para empezar o escribe abajo lo que quieras.
              </p>
            </div>
          ) : (
            <div className="messages">
              {messages.map((message, index) => (
                <article className={`message ${message.role}`} key={message.id ?? `${message.role}-${index}`}>
                  {message.role === "assistant"
                    ? <div className="message-avatar nodo-mark" aria-hidden="true" />
                    : <div className="message-avatar">AJ</div>}
                  <div className="message-body">
                    <div className="message-author">
                      {message.role === "assistant"
                        ? currentProfile.id === "general" ? "Nodo" : `Nodo · ${currentProfile.name}`
                        : "TÚ"}
                      <span>{message.role === "assistant" ? settings.model : "USUARIO"}</span>
                      {message.role === "assistant" && message.content && (
                        <button
                          className="copy-message"
                          aria-label={copiedMessageId === (message.id ?? `assistant-${index}`)
                            ? "Respuesta copiada"
                            : "Copiar respuesta"}
                          onClick={() => void copyMessage(
                            message,
                            message.id ?? `assistant-${index}`,
                          )}
                        >
                          {copiedMessageId === (message.id ?? `assistant-${index}`)
                            ? "Copiado"
                            : "Copiar"}
                        </button>
                      )}
                    </div>
                    {messageAttachments(message).length > 0 && (
                      <div className="message-attachments">
                        {messageAttachments(message).map((name) => (
                          <span className="message-attachment" key={name}>📎 {name}</span>
                        ))}
                      </div>
                    )}
                    {message.role === "assistant" && messageTools(message).length > 0 && (
                      <div className="message-tools" aria-label="Herramientas usadas">
                        {messageTools(message).map((tool, toolIndex) => (
                          <span
                            className={`tool-chip${tool.ok === false ? " failed" : ""}`}
                            key={`${tool.name}-${toolIndex}`}
                          >
                            🔧 {TOOL_LABELS[tool.name] ?? tool.label ?? tool.name}
                          </span>
                        ))}
                      </div>
                    )}
                    {message.role === "assistant" && (message.memoryProposals?.length ?? 0) > 0 && (
                      <div className="memory-proposals">
                        {message.memoryProposals!.map((proposal, proposalIndex) => (
                          <div className={`memory-proposal ${proposal.state}`} key={`${proposal.content}-${proposalIndex}`}>
                            <span className="memory-proposal-text">
                              🧠 Nodo quiere recordar: «{proposal.content}»
                            </span>
                            {proposal.state === "pending" || proposal.state === "error" ? (
                              <span className="memory-proposal-actions">
                                <button type="button" onClick={() => void decideMemory(message.id, proposalIndex, true)}>
                                  Guardar
                                </button>
                                <button type="button" className="secondary" onClick={() => void decideMemory(message.id, proposalIndex, false)}>
                                  Descartar
                                </button>
                                {proposal.error && <span className="memory-proposal-error">{proposal.error}</span>}
                              </span>
                            ) : (
                              <span className="memory-proposal-state" aria-live="polite">
                                {proposal.state === "saving" ? "Guardando…" : proposal.state === "saved" ? "✓ Guardado" : "Descartado"}
                              </span>
                            )}
                          </div>
                        ))}
                      </div>
                    )}
                    {message.status && !message.content && (
                      <div className="message-status" aria-live="polite">
                        <div className="typing"><i /><i /><i /></div>
                        <span>{message.status}</span>
                      </div>
                    )}
                    <div className="message-content">
                      {message.role === "assistant" ? (
                        <ReactMarkdown remarkPlugins={[remarkGfm]} components={MARKDOWN_COMPONENTS}>
                          {assistantContent(message.content)}
                        </ReactMarkdown>
                      ) : visibleMessageContent(message.content)}
                    </div>
                  </div>
                </article>
              ))}
              {loading && messages[messages.length - 1]?.role !== "assistant" && (
                <article className="message assistant">
                  <div className="message-avatar nodo-mark" aria-hidden="true" />
                  <div className="message-body">
                    <div className="message-author" aria-live="polite">
                      Nodo <span>{streamingStarted ? "GENERANDO" : "CONECTANDO"}</span>
                    </div>
                    <div className="typing"><i /><i /><i /></div>
                  </div>
                </article>
              )}
              <div ref={bottomRef} />
            </div>
          )}
        </div>

        <div className="composer-area">
          {error && <div className="error-message" role="alert">{error}</div>}
          {contextNotice && <div className="notice-message" role="status">{contextNotice}</div>}
          <form className="composer" onSubmit={sendMessage}>
            {selectedFiles.length > 0 && (
              <div className="attachment-list" aria-label="Archivos adjuntos">
                {selectedFiles.map((file, index) => (
                  <div className="attachment-chip" key={`${file.name}-${file.lastModified}`}>
                    <span aria-hidden="true">📎</span>
                    <span className="attachment-name" title={file.name}>{file.name}</span>
                    <button
                      type="button"
                      aria-label={`Quitar ${file.name}`}
                      onClick={() => setSelectedFiles((previous) => (
                        previous.filter((_, fileIndex) => fileIndex !== index)
                      ))}
                    >×</button>
                  </div>
                ))}
                {selectedFiles.some((file) => /\.(png|jpe?g|webp)$/i.test(file.name)) && (
                  <p className="attachment-hint" role="status">
                    Para analizar imágenes, el modelo {settings.model} debe admitir visión.
                  </p>
                )}
              </div>
            )}
            <textarea
              value={input}
              onChange={(event) => setInput(event.target.value)}
              onKeyDown={(event) => {
                if (event.key === "Enter" && !event.shiftKey) {
                  event.preventDefault();
                  event.currentTarget.form?.requestSubmit();
                }
              }}
              aria-label="Mensaje para Nodo"
              placeholder={currentProfile.id === "logs"
                ? "Pega aquí el log, el evento o la alerta…"
                : currentProfile.id === "casos" || currentProfile.id === "entrevista"
                  ? "Escribe tu respuesta…"
                  : "Escribe un mensaje a Nodo..."}
              rows={1}
              disabled={loading}
            />
            <div className="composer-footer">
              <div className="composer-tools">
                <input
                  ref={fileInputRef}
                  className="visually-hidden"
                  type="file"
                  multiple
                  onChange={(event) => {
                    addFiles(event.currentTarget.files);
                    event.currentTarget.value = "";
                  }}
                  aria-label="Seleccionar archivos para adjuntar"
                />
                <button
                  className="composer-tool-button"
                  type="button"
                  aria-label="Adjuntar archivos"
                  title="Hasta 5 archivos, 10 MB cada uno. PDF, Office, imágenes y texto."
                  disabled={loading}
                  onClick={() => fileInputRef.current?.click()}
                >＋</button>
                <button
                  className={`composer-tool-button voice-button ${voiceEnabled ? "active" : ""} ${voiceListening ? "listening" : ""}`}
                  type="button"
                  aria-label={voiceEnabled ? "Desactivar conversación por voz" : "Iniciar conversación por voz"}
                  aria-pressed={voiceEnabled}
                  title={voiceEnabled
                    ? voiceListening ? "Escuchando… pulsa para desactivar" : voiceSpeaking ? "Nodo está hablando" : "Desactivar conversación por voz"
                    : "Hablar con Nodo"}
                  onClick={toggleVoiceConversation}
                >{voiceListening ? "●" : voiceEnabled && voiceSpeaking ? "◖" : "🎙"}</button>
                <span className="composer-hint">
                  {voiceEnabled
                    ? voiceListening ? "Escuchando…" : voiceSpeaking ? "Nodo está hablando…" : "Conversación por voz activa"
                    : "ENTER para enviar · SHIFT + ENTER para nueva línea"}
                </span>
              </div>
              {loading ? (
                <button
                  className="stop-button"
                  type="button"
                  onClick={stopGenerating}
                  aria-label="Detener respuesta"
                >
                  Detener <span>■</span>
                </button>
              ) : (
                <button className="send-button" type="submit" disabled={!input.trim() && selectedFiles.length === 0}>
                  <span>Enviar</span>
                  <span>↑</span>
                </button>
              )}
            </div>
          </form>
          <div className="disclaimer">
            Por defecto, Nodo usa un modelo local y guarda aquí las conversaciones y adjuntos. Si configuras un proveedor remoto, recibirá el contenido enviado. El dictado depende del navegador y podría procesarse externamente.
          </div>
        </div>
          </>
        )}
      </section>

      {settingsOpen && (
        <SettingsDialog
          apiUrl={API_URL}
          models={models}
          settings={settings}
          draftSettings={draftSettings}
          setDraftSettings={setDraftSettings}
          provider={services?.llm.provider ?? null}
          notice={notice}
          error={error}
          settingsBusy={settingsBusy}
          onClose={closeSettings}
          onModelChange={changeModel}
          onSave={saveSettings}
        />
      )}
    </main>
  );
}
