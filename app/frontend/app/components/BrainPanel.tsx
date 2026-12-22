"use client";

import { useCallback, useEffect, useRef, useState, type FormEvent } from "react";

type AssistantSettings = {
  tools_enabled: boolean;
  web_access: boolean;
  embedding_model: string;
};

type MemoryItem = {
  id: string;
  content: string;
  source: "user" | "adria" | string;
  created_at: string;
};

type KnowledgeDocument = {
  id: string;
  name: string;
  source: string;
  chars: number;
  chunks: number;
  embedded: number;
  created_at: string;
};

type KnowledgeList = {
  documents: KnowledgeDocument[];
  folder: string;
  pending_embeddings: number;
};

type SyncResult = {
  added: string[];
  unchanged: number;
  errors: string[];
  reembedded_chunks: number;
};

async function request<T>(apiUrl: string, path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(`${apiUrl}${path}`, init);
  const data = await response.json().catch(() => ({}));
  if (!response.ok) {
    const detail = (data as { detail?: unknown }).detail;
    throw new Error(typeof detail === "string" ? detail : `Error del servidor (${response.status})`);
  }
  return data as T;
}

export default function BrainPanel({ apiUrl }: { apiUrl: string }) {
  const [assistant, setAssistant] = useState<AssistantSettings | null>(null);
  const [memories, setMemories] = useState<MemoryItem[]>([]);
  const [knowledge, setKnowledge] = useState<KnowledgeList | null>(null);
  const [newMemory, setNewMemory] = useState("");
  const [busy, setBusy] = useState<string | null>(null);
  const [message, setMessage] = useState("");
  const [error, setError] = useState("");
  const fileInputRef = useRef<HTMLInputElement>(null);

  const refresh = useCallback(async () => {
    try {
      const [settings, memoryList, knowledgeList] = await Promise.all([
        request<AssistantSettings>(apiUrl, "/api/assistant/settings"),
        request<MemoryItem[]>(apiUrl, "/api/memories"),
        request<KnowledgeList>(apiUrl, "/api/knowledge"),
      ]);
      setAssistant(settings);
      setMemories(memoryList);
      setKnowledge(knowledgeList);
    } catch (requestError) {
      setError(requestError instanceof Error ? requestError.message : "No se pudo cargar.");
    }
  }, [apiUrl]);

  useEffect(() => {
    // Carga inicial del panel.
    // eslint-disable-next-line react-hooks/set-state-in-effect
    void refresh();
  }, [refresh]);

  async function run(label: string, action: () => Promise<string | void>) {
    setBusy(label);
    setError("");
    setMessage("");
    try {
      const result = await action();
      if (result) setMessage(result);
      await refresh();
    } catch (requestError) {
      setError(requestError instanceof Error ? requestError.message : "La operación falló.");
    } finally {
      setBusy(null);
    }
  }

  function toggle(key: "tools_enabled" | "web_access", value: boolean) {
    void run(key, async () => {
      await request(apiUrl, "/api/assistant/settings", {
        method: "PUT",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ [key]: value }),
      });
    });
  }

  function addMemory(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const content = newMemory.trim();
    if (!content) return;
    void run("memory", async () => {
      await request(apiUrl, "/api/memories", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ content }),
      });
      setNewMemory("");
    });
  }

  function deleteMemory(memory: MemoryItem) {
    void run(`del-${memory.id}`, async () => {
      await request(apiUrl, `/api/memories/${encodeURIComponent(memory.id)}`, { method: "DELETE" });
    });
  }

  function uploadDocuments(files: FileList | null) {
    if (!files?.length) return;
    const formData = new FormData();
    Array.from(files).forEach((file) => formData.append("files", file));
    void run("upload", async () => {
      const result = await request<{ documents: (KnowledgeDocument & { duplicate: boolean })[] }>(
        apiUrl, "/api/knowledge", { method: "POST", body: formData },
      );
      const added = result.documents.filter((doc) => !doc.duplicate).length;
      const withoutEmbeddings = result.documents.filter((doc) => !doc.duplicate && !doc.embedded).length;
      return `${added} documento(s) indexado(s)`
        + (added < result.documents.length ? `, ${result.documents.length - added} ya estaban` : "")
        + (withoutEmbeddings ? ". Sin modelo de embeddings cargado: búsqueda solo por palabras." : ".");
    });
    if (fileInputRef.current) fileInputRef.current.value = "";
  }

  function syncFolder() {
    void run("sync", async () => {
      const result = await request<SyncResult>(apiUrl, "/api/knowledge/sync", { method: "POST" });
      const parts = [`${result.added.length} nuevo(s)`, `${result.unchanged} sin cambios`];
      if (result.reembedded_chunks) parts.push(`${result.reembedded_chunks} fragmentos vectorizados`);
      if (result.errors.length) parts.push(`errores: ${result.errors.join("; ")}`);
      return `Carpeta sincronizada: ${parts.join(", ")}.`;
    });
  }

  function deleteDocument(doc: KnowledgeDocument) {
    void run(`doc-${doc.id}`, async () => {
      await request(apiUrl, `/api/knowledge/${encodeURIComponent(doc.id)}`, { method: "DELETE" });
    });
  }

  return (
    <>
      <div className="settings-section">
        <div className="settings-section-heading">
          <div><h3>Herramientas</h3><p>Lo que PacketMentor puede hacer mientras te responde</p></div>
        </div>
        <label className="brain-toggle">
          <input
            type="checkbox"
            checked={assistant?.tools_enabled ?? true}
            disabled={!assistant || busy !== null}
            onChange={(event) => toggle("tools_enabled", event.target.checked)}
          />
          <span>
            <strong>Usar herramientas</strong>
            <small>Calculadora, subredes IPv4/IPv6, búsqueda en tus documentos, memoria y fecha.</small>
          </span>
        </label>
        <label className="brain-toggle">
          <input
            type="checkbox"
            checked={assistant?.web_access ?? false}
            disabled={!assistant || busy !== null || !assistant.tools_enabled}
            onChange={(event) => toggle("web_access", event.target.checked)}
          />
          <span>
            <strong>Acceso a Internet</strong>
            <small>
              Permite buscar en DuckDuckGo y leer páginas públicas. Las búsquedas salen de tu PC;
              las conversaciones no.
            </small>
          </span>
        </label>
      </div>

      <div className="settings-section">
        <div className="settings-section-heading">
          <div><h3>Memoria</h3><p>Lo que PacketMentor recuerda de ti en todas las conversaciones</p></div>
          <span className="model-count">{memories.length} recuerdos</span>
        </div>
        <form className="brain-row-form" onSubmit={addMemory}>
          <input
            value={newMemory}
            maxLength={500}
            placeholder="Ej.: Estudio el CCNA y me examino en febrero"
            aria-label="Nuevo recuerdo"
            onChange={(event) => setNewMemory(event.target.value)}
          />
          <button type="submit" className="use-model" disabled={!newMemory.trim() || busy !== null}>
            Añadir
          </button>
        </form>
        <ul className="brain-list">
          {memories.length === 0 && (
            <li className="brain-empty">
              Aún no hay recuerdos. Dile a PacketMentor «recuerda que…» o añádelos aquí.
            </li>
          )}
          {memories.map((memory) => (
            <li key={memory.id}>
              <span>{memory.content}</span>
              <small>{memory.source === "adria" ? "guardado por PacketMentor" : "añadido por ti"}</small>
              <button
                className="brain-delete"
                aria-label={`Borrar recuerdo: ${memory.content}`}
                disabled={busy !== null}
                onClick={() => deleteMemory(memory)}
              >×</button>
            </li>
          ))}
        </ul>
      </div>

      <div className="settings-section">
        <div className="settings-section-heading">
          <div><h3>Base de conocimiento</h3><p>Apuntes y documentos en los que PacketMentor busca antes de responder</p></div>
          <span className="model-count">{knowledge?.documents.length ?? 0} documentos</span>
        </div>
        <div className="brain-actions">
          <input
            ref={fileInputRef}
            type="file"
            multiple
            hidden
            accept=".txt,.md,.pdf,.docx,.xlsx,.pptx,.csv,.json,.log,.cfg,.conf,.ini,.yaml,.yml,.py,.html"
            onChange={(event) => uploadDocuments(event.target.files)}
          />
          <button className="use-model" disabled={busy !== null} onClick={() => fileInputRef.current?.click()}>
            {busy === "upload" ? "Indexando…" : "Subir documentos"}
          </button>
          <button className="cancel-button" disabled={busy !== null} onClick={syncFolder}>
            {busy === "sync" ? "Sincronizando…" : "Sincronizar carpeta"}
          </button>
        </div>
        {knowledge && (
          <p className="field-hint">
            También puedes dejar archivos en <code>{knowledge.folder}</code> y pulsar «Sincronizar carpeta».
            {knowledge.pending_embeddings > 0 && (
              <> {knowledge.pending_embeddings} documento(s) sin vectorizar: carga el modelo de
              embeddings en LM Studio y sincroniza.</>
            )}
          </p>
        )}
        <ul className="brain-list">
          {knowledge?.documents.length === 0 && (
            <li className="brain-empty">Sin documentos. Sube tus apuntes del CCNA, PDFs o manuales.</li>
          )}
          {knowledge?.documents.map((doc) => (
            <li key={doc.id}>
              <span>{doc.name}</span>
              <small>
                {doc.chunks} fragmentos · {Math.round(doc.chars / 1000)}k caracteres
                {doc.embedded ? " · búsqueda semántica" : " · solo palabras"}
              </small>
              <button
                className="brain-delete"
                aria-label={`Quitar ${doc.name}`}
                disabled={busy !== null}
                onClick={() => deleteDocument(doc)}
              >×</button>
            </li>
          ))}
        </ul>
        {message && <div className="success-message" role="status">{message}</div>}
        {error && <div className="error-message" role="alert">{error}</div>}
      </div>
    </>
  );
}
