"use client";

// Laboratorios CCNA: guía de 4 pasos, generación (POST /api/labs/generate), pestañas
// Enunciado / Corregir / Laboratorio en vivo / Solución, progreso por dominio del
// temario y «Mejora con ejemplos». El backend de esta página está en app/backend/labs/.

import Link from "next/link";
import { type FormEvent, useCallback, useEffect, useMemo, useState } from "react";
import "./labs.css";

const API_URL = process.env.NEXT_PUBLIC_API_URL ?? "http://127.0.0.1:8000";

type Topic = { id: string; title: string; labable: boolean; lab_hint?: string };
type Domain = { id: string; name: string; weight: number; topics: Topic[] };
type Blueprint = { exam: string; version: string; note: string; domains: Domain[] };

type Issue = { level: "error" | "warning"; where: string; message: string };

type LabSummary = {
  id: string;
  title: string;
  topic_ids: string[];
  difficulty: string;
  platform: string;
  troubleshooting: boolean;
  errors: number;
  warnings: number;
  best_score: number | null;
  created_at: string;
};

type Device = { name: string; role: string; model: string };
type LabData = {
  title: string;
  scenario: string;
  topic_ids: string[];
  difficulty: string;
  platform: "packet_tracer" | "iol";
  objectives: string[];
  devices: Device[];
  links: { a: string; a_if: string; b: string; b_if: string }[];
  vlans: { id: number; name: string }[];
  addressing: {
    device: string;
    interface: string;
    ipv4: string | null;
    ipv6: string | null;
    gateway: string | null;
    vlan: number | null;
  }[];
  tasks: { id: string; title: string; detail: string; topic_id: string }[];
  initial_configs: { device: string; config: string }[];
  solution_configs: { device: string; config: string }[];
  checks: {
    id: string;
    task_id: string;
    device: string;
    command: string;
    expect?: string[];
    expect_absent?: string[];
    description?: string;
  }[];
  faults: { device: string; description: string; hint: string }[];
};

type LabDetail = {
  id: string;
  troubleshooting: boolean;
  issues: Issue[];
  repair_rounds: number;
  created_at: string;
  attempts: { id: string; mode: string; score: number; created_at: string }[];
  lab: LabData;
  commands: { key: string; device: string; command: string }[];
  solution_revealed: boolean;
  native_job: NativeJob | null;
};

type NativeJob = {
  id: string;
  lab_id: string;
  status: "pending" | "claimed" | "succeeded" | "failed";
  output_path: string;
  error: string;
  created_at: string;
  updated_at: string;
};

type GradeResult = {
  score: number;
  passed: number;
  evaluated: number;
  total: number;
  results: {
    id: string;
    source: "auto" | "ia";
    device: string;
    command: string;
    description: string;
    status: "ok" | "fallo" | "sin_datos";
    missing: string[];
  }[];
  connection_errors?: Record<string, string>;
};

type Progress = {
  domains: { id: string; name: string; weight: number; labable_topics: number; mastered_topics: number }[];
  topics: Record<string, { labs: number; completed: number; best_score: number | null }>;
};

type Access = {
  host: string;
  port: number;
  device_type: string;
  username: string;
  password: string;
  secret: string;
};

type Tab = "enunciado" | "corregir" | "vivo" | "solucion";

const DIFFICULTY_LABEL: Record<string, string> = {
  basico: "Básico",
  intermedio: "Intermedio",
  avanzado: "Avanzado",
};
const PLATFORM_LABEL: Record<string, string> = {
  packet_tracer: "Packet Tracer",
  iol: "Containerlab / CML",
};
const NETWORK_ROLES = new Set(["router", "switch", "l3switch"]);

type SelfTrainStats = {
  examples: Record<string, { count: number; avg_quality: number; largest: number }>;
  mistakes_by_topic: Record<string, number>;
  top_mistakes: { pattern: string; count: number }[];
  dataset_ready: boolean;
  training: { running: boolean; done: number; total: number; accepted: number; failed: number; last: string; error: string };
};

type LabsStatus = {
  model: { provider: string; model: string; online: boolean; loaded: boolean; available: string[]; detail: string };
  labs: number;
  graded: number;
  bridge: { online: boolean; last_seen: string | null };
  template: boolean;
  selftrain: SelfTrainStats;
};

const QUICK_STARTS: { title: string; detail: string; prompt: string; scale: string; needsModel: boolean }[] = [
  {
    title: "VLAN y trunk (básico)",
    detail: "2 switches y 4 PCs. Ideal para empezar.",
    prompt: "Laboratorio básico de VLAN y trunk 802.1Q con dos switches y cuatro PCs en Packet Tracer",
    scale: "small",
    needsModel: true,
  },
  {
    title: "Oficina con router-on-a-stick",
    detail: "Ventas, Administración e invitados, DHCP y SSH.",
    prompt: "Oficina de 40 usuarios con router-on-a-stick, DHCP, SSH y red de invitados aislada",
    scale: "large",
    needsModel: false,
  },
  {
    title: "Empresa con 3 sedes",
    detail: "OSPF, HSRP, EtherChannel y salida a Internet con PAT.",
    prompt: "Empresa con 3 sedes y 300 empleados, OSPF, HSRP y salida a Internet con PAT",
    scale: "large",
    needsModel: false,
  },
];

async function api<T>(path: string, init?: RequestInit): Promise<T> {
  let response: Response;
  try {
    response = await fetch(`${API_URL}${path}`, {
      ...init,
      headers: { ...(init?.body ? { "Content-Type": "application/json" } : {}), ...init?.headers },
    });
  } catch {
    throw new Error("No se pudo conectar con el backend de Nodo.");
  }
  const data = (await response.json().catch(() => ({}))) as { detail?: unknown };
  if (!response.ok) {
    const detail = typeof data.detail === "string" ? data.detail : JSON.stringify(data.detail ?? "");
    throw new Error(detail || `Error del servidor (${response.status})`);
  }
  return data as T;
}

async function download(path: string, fallbackName: string) {
  const response = await fetch(`${API_URL}${path}`);
  if (!response.ok) {
    const data = (await response.json().catch(() => ({}))) as { detail?: string };
    throw new Error(data.detail || `Error del servidor (${response.status})`);
  }
  const disposition = response.headers.get("Content-Disposition") ?? "";
  const name = /filename="([^"]+)"/.exec(disposition)?.[1] ?? fallbackName;
  const url = URL.createObjectURL(await response.blob());
  const link = document.createElement("a");
  link.href = url;
  link.download = name;
  link.click();
  URL.revokeObjectURL(url);
}

function formatElapsed(seconds: number) {
  return `${Math.floor(seconds / 60)}:${String(seconds % 60).padStart(2, "0")}`;
}

function scoreBadge(score: number | null) {
  if (score === null) return "labs-badge";
  if (score >= 80) return `labs-badge labs-badge-ok`;
  if (score >= 50) return `labs-badge labs-badge-warn`;
  return `labs-badge labs-badge-err`;
}

export default function LabsPage() {
  const [blueprint, setBlueprint] = useState<Blueprint | null>(null);
  const [labs, setLabs] = useState<LabSummary[]>([]);
  const [progress, setProgress] = useState<Progress | null>(null);
  const [prompt, setPrompt] = useState("");
  const [selectedTopics, setSelectedTopics] = useState<string[]>([]);
  const [difficulty, setDifficulty] = useState("auto");
  const [platform, setPlatform] = useState("auto");
  const [troubleshooting, setTroubleshooting] = useState<boolean | null>(null);
  const [notes, setNotes] = useState("");
  const [scale, setScale] = useState("auto");
  const [ptChecking, setPtChecking] = useState(false);
  const [ptAuto, setPtAuto] = useState(false);
  const [ptInfo, setPtInfo] = useState("");
  const [training, setTraining] = useState<SelfTrainStats | null>(null);
  const [trainRounds, setTrainRounds] = useState(20);
  const [status, setStatus] = useState<LabsStatus | null>(null);
  const [checking, setChecking] = useState(false);
  const [generating, setGenerating] = useState(false);
  const [elapsed, setElapsed] = useState(0);
  const [error, setError] = useState("");

  const [detail, setDetail] = useState<LabDetail | null>(null);
  const [tab, setTab] = useState<Tab>("enunciado");
  const [pasted, setPasted] = useState<Record<string, string>>({});
  const [grade, setGrade] = useState<GradeResult | null>(null);
  const [busy, setBusy] = useState(false);
  const [access, setAccess] = useState<Record<string, Access>>({});
  const [clabJson, setClabJson] = useState("");
  const [deployConfirm, setDeployConfirm] = useState(false);
  const [deployResult, setDeployResult] = useState<Record<string, { status: string; detail: string }> | null>(null);

  const refresh = useCallback(async () => {
    const [labList, progressData] = await Promise.all([
      api<LabSummary[]>("/api/labs"),
      api<Progress>("/api/labs/progress"),
    ]);
    setLabs(labList);
    setProgress(progressData);
  }, []);

  useEffect(() => {
    Promise.all([
      api<{ blueprint: Blueprint }>("/api/labs/topics"),
      api<LabSummary[]>("/api/labs"),
      api<Progress>("/api/labs/progress"),
    ])
      .then(([topics, labList, progressData]) => {
        setBlueprint(topics.blueprint);
        setLabs(labList);
        setProgress(progressData);
      })
      .catch((err: Error) => setError(err.message));
  }, []);

  useEffect(() => {
    if (!generating) return;
    const started = Date.now();
    const timer = window.setInterval(() => setElapsed(Math.round((Date.now() - started) / 1000)), 1000);
    return () => window.clearInterval(timer);
  }, [generating]);

  const loadStatus = useCallback(async () => {
    setChecking(true);
    try {
      setStatus(await api<LabsStatus>("/api/labs/status"));
    } catch {
      setStatus(null);
    } finally {
      setChecking(false);
    }
  }, []);

  useEffect(() => {
    void Promise.resolve().then(loadStatus);
  }, [loadStatus]);

  const loadTraining = useCallback(async () => {
    try {
      setTraining(await api<SelfTrainStats>("/api/labs/selftrain"));
    } catch {
      /* el panel es informativo: si falla no bloquea la página */
    }
  }, []);

  useEffect(() => {
    void Promise.resolve().then(loadTraining);
  }, [loadTraining]);

  const trainingRunning = training?.training.running ?? false;
  useEffect(() => {
    if (!trainingRunning) return;
    const timer = window.setInterval(() => void loadTraining(), 3000);
    return () => window.clearInterval(timer);
  }, [trainingRunning, loadTraining]);

  async function toggleTraining() {
    try {
      if (trainingRunning) {
        await api("/api/labs/selftrain/stop", { method: "POST" });
      } else {
        await api("/api/labs/selftrain/start", {
          method: "POST",
          body: JSON.stringify({ rounds: trainRounds, include_large: true }),
        });
      }
      await loadTraining();
    } catch (err) {
      setError((err as Error).message);
    }
  }

  const openLab = useCallback(async (id: string, reveal = false) => {
    try {
      const data = await api<LabDetail>(`/api/labs/${id}${reveal ? "?reveal=true" : ""}`);
      setError("");
      setDetail(data);
      if (!reveal) {
        setTab("enunciado");
        setGrade(null);
        setPasted({});
        setDeployResult(null);
        setDeployConfirm(false);
        const defaults: Record<string, Access> = {};
        for (const device of data.lab.devices) {
          if (NETWORK_ROLES.has(device.role)) {
            defaults[device.name] = {
              host: "",
              port: 22,
              device_type: "cisco_ios",
              username: "admin",
              password: "admin",
              secret: "",
            };
          }
        }
        setAccess(defaults);
      }
    } catch (err) {
      setError((err as Error).message);
    }
  }, []);

  useEffect(() => {
    const labId = new URLSearchParams(window.location.search).get("lab_id");
    if (labId) void Promise.resolve().then(() => openLab(labId));
  }, [openLab]);

  const nativeJobLabId = detail?.id;
  const nativeJobStatus = detail?.native_job?.status;
  useEffect(() => {
    if (!nativeJobLabId || !nativeJobStatus || !["pending", "claimed"].includes(nativeJobStatus)) return;
    const labId = nativeJobLabId;
    const timer = window.setInterval(() => {
      void api<NativeJob | null>(`/api/labs/${labId}/native-job`)
        .then((job) => {
          if (job) {
            setDetail((current) =>
              current?.id === labId ? { ...current, native_job: job } : current,
            );
          }
        })
        .catch((err: Error) => {
          window.clearInterval(timer);
          setError(err.message);
        });
    }, 2000);
    return () => window.clearInterval(timer);
  }, [nativeJobLabId, nativeJobStatus]);

  function toggleTopic(id: string) {
    setSelectedTopics((current) =>
      current.includes(id) ? current.filter((t) => t !== id) : current.length >= 4 ? current : [...current, id],
    );
  }

  async function requestLab(body: Record<string, unknown>) {
    setError("");
    setElapsed(0);
    setGenerating(true);
    try {
      const data = await api<LabDetail>("/api/labs/generate", { method: "POST", body: JSON.stringify(body) });
      await refresh();
      await openLab(data.id);
      void loadStatus();
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setGenerating(false);
    }
  }

  async function generate(event: FormEvent) {
    event.preventDefault();
    if (!prompt.trim() && !selectedTopics.length) {
      setError("Describe el laboratorio o elige al menos un tema del temario.");
      return;
    }
    await requestLab({
      prompt: prompt.trim(),
      topic_ids: selectedTopics,
      difficulty: difficulty === "auto" ? null : difficulty,
      platform: platform === "auto" ? null : platform,
      troubleshooting,
      notes,
      scale: scale === "auto" ? null : scale,
    });
  }

  function quickStart(item: (typeof QUICK_STARTS)[number]) {
    setPrompt(item.prompt);
    setScale(item.scale);
    void requestLab({ prompt: item.prompt, platform: "packet_tracer", scale: item.scale });
  }

  async function removeLab() {
    if (!detail || !window.confirm("¿Borrar este laboratorio y sus intentos?")) return;
    try {
      await api(`/api/labs/${detail.id}`, { method: "DELETE" });
      setDetail(null);
      await refresh();
    } catch (err) {
      setError((err as Error).message);
    }
  }

  async function gradePasted() {
    if (!detail) return;
    setBusy(true);
    setError("");
    try {
      const result = await api<GradeResult>(`/api/labs/${detail.id}/grade`, {
        method: "POST",
        body: JSON.stringify({ outputs: pasted }),
      });
      setGrade(result);
      await refresh();
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setBusy(false);
    }
  }

  // Corrección en directo: el módulo de Packet Tracer ejecuta los show en el .pkt abierto.
  const checkPacketTracer = useCallback(async (labId: string, auto: boolean) => {
    setPtChecking(true);
    if (!auto) setError("");
    try {
      const job = await api<{ id: string }>(`/api/labs/${labId}/grade/packet-tracer`, {
        method: "POST",
        body: JSON.stringify({ auto }),
      });
      setPtInfo("Packet Tracer está ejecutando los comandos…");
      for (let attempt = 0; attempt < 40; attempt += 1) {
        await new Promise((resolve) => window.setTimeout(resolve, 1500));
        const state = await api<{ status: string; result: GradeResult | null; errors: Record<string, string> }>(
          `/api/labs/${labId}/grade/packet-tracer/${job.id}`,
        );
        if (state.status === "done" && state.result) {
          setGrade(state.result);
          const problems = Object.entries(state.errors);
          setPtInfo(
            `Corregido a las ${new Date().toLocaleTimeString("es-ES", { hour: "2-digit", minute: "2-digit" })}: ` +
              `${state.result.score}% (${state.result.passed}/${state.result.evaluated} comprobaciones)` +
              (problems.length ? ` · ${problems.map(([d, m]) => `${d}: ${m}`).join(" · ")}` : ""),
          );
          if (!auto || state.result.score === 100) await refresh();
          return;
        }
        if (state.status === "failed" || state.status === "expired") throw new Error("Packet Tracer no pudo hacer la corrección.");
      }
      throw new Error("Packet Tracer no respondió en 60 s. ¿Sigue abierto el módulo de ADRIA?");
    } catch (err) {
      setPtInfo("");
      setError((err as Error).message);
      setPtAuto(false);
    } finally {
      setPtChecking(false);
    }
  }, [refresh]);

  const ptLabId = detail?.lab.platform === "packet_tracer" ? detail.id : null;
  useEffect(() => {
    if (!ptAuto || !ptLabId) return;
    void Promise.resolve().then(() => checkPacketTracer(ptLabId, true));
    const timer = window.setInterval(() => void checkPacketTracer(ptLabId, true), 60000);
    return () => window.clearInterval(timer);
  }, [ptAuto, ptLabId, checkPacketTracer]);

  function filledDevices() {
    return Object.fromEntries(Object.entries(access).filter(([, value]) => value.host.trim()));
  }

  async function gradeLive() {
    if (!detail) return;
    const devices = filledDevices();
    if (!Object.keys(devices).length) {
      setError("Indica la IP de gestión de al menos un equipo.");
      return;
    }
    setBusy(true);
    setError("");
    try {
      const result = await api<GradeResult>(`/api/labs/${detail.id}/grade/live`, {
        method: "POST",
        body: JSON.stringify({ devices }),
      });
      setGrade(result);
      await refresh();
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setBusy(false);
    }
  }

  async function deploy(which: "initial" | "solution") {
    if (!detail) return;
    setBusy(true);
    setError("");
    setDeployResult(null);
    try {
      const result = await api<{ results: Record<string, { status: string; detail: string }> }>(
        `/api/labs/${detail.id}/deploy`,
        { method: "POST", body: JSON.stringify({ devices: filledDevices(), which, confirm: deployConfirm }) },
      );
      setDeployResult(result.results);
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setBusy(false);
    }
  }

  async function importClab() {
    if (!detail) return;
    setError("");
    try {
      const result = await api<{ devices: Record<string, Access> }>(
        `/api/labs/${detail.id}/inventory/containerlab`,
        { method: "POST", body: JSON.stringify({ inspect_json: clabJson }) },
      );
      setAccess((current) => ({ ...current, ...result.devices }));
    } catch (err) {
      setError((err as Error).message);
    }
  }

  const topicTitles = useMemo(() => {
    const map: Record<string, string> = {};
    for (const domain of blueprint?.domains ?? []) for (const topic of domain.topics) map[topic.id] = topic.title;
    return map;
  }, [blueprint]);

  const lab = detail?.lab;
  const errors = detail?.issues.filter((i) => i.level === "error") ?? [];
  const warnings = detail?.issues.filter((i) => i.level === "warning") ?? [];

  return (
    <div className="labs-shell">
      <aside className="labs-sidebar">
        <Link href="/" className="labs-back">← Volver a Nodo</Link>
        <h1 className="labs-title">Laboratorios <span>CCNA</span></h1>
        <p className="labs-subtitle">
          {blueprint ? `${blueprint.exam} v${blueprint.version}. ` : ""}
          La IA diseña el laboratorio y Nodo lo valida antes de dártelo.
        </p>
        {detail && (
          <button type="button" className="labs-secondary labs-full labs-guide-link" onClick={() => { setDetail(null); void loadStatus(); }}>
            ¿Qué hago ahora? Ver la guía paso a paso
          </button>
        )}

        <form className="labs-section" onSubmit={generate}>
          <div className="labs-section-title">Nuevo laboratorio</div>
          <label className="labs-field">
            Describe lo que necesitas
            <textarea
              className="labs-textarea"
              value={prompt}
              maxLength={4000}
              onChange={(e) => setPrompt(e.target.value)}
              placeholder="Ej.: Crea un laboratorio avanzado de OSPF y VLAN para una sucursal, en Containerlab, con dos averías realistas"
              style={{ minHeight: 110 }}
            />
          </label>
          <div className="labs-hint">
            Pulsa una vez y Nodo genera, valida, corrige y guarda el laboratorio. Las opciones se infieren del texto.
            Las correcciones anteriores ayudan a adaptar las siguientes prácticas; no se reentrena el modelo.
          </div>

          <details className="labs-advanced">
            <summary>Ajustes opcionales</summary>
            <div className="labs-advanced-content">
              <div className="labs-section-title">Temas</div>
              {blueprint?.domains.map((domain) => (
                <div key={domain.id} className="labs-domain">
                  <div className="labs-domain-name">{domain.id}. {domain.name} · {domain.weight}%</div>
                  {domain.topics.filter((t) => t.labable).map((topic) => (
                    <label key={topic.id} className="labs-topic" title={topic.lab_hint}>
                      <input
                        type="checkbox"
                        checked={selectedTopics.includes(topic.id)}
                        onChange={() => toggleTopic(topic.id)}
                        disabled={generating}
                      />
                      <span><span className="labs-topic-id">{topic.id}</span> {topic.title}</span>
                    </label>
                  ))}
                </div>
              ))}
              <div className="labs-hint">Máximo 4 temas por laboratorio.</div>

              <label className="labs-field">
                Dificultad
                <select className="labs-select" value={difficulty} onChange={(e) => setDifficulty(e.target.value)}>
                  <option value="auto">Elegir automáticamente</option>
                  <option value="basico">Básico</option>
                  <option value="intermedio">Intermedio</option>
                  <option value="avanzado">Avanzado</option>
                </select>
              </label>
              <label className="labs-field">
                Plataforma
                <select className="labs-select" value={platform} onChange={(e) => setPlatform(e.target.value)}>
                  <option value="auto">Elegir automáticamente</option>
                  <option value="packet_tracer">Cisco Packet Tracer</option>
                  <option value="iol">Containerlab / CML (IOL)</option>
                </select>
              </label>
              <label className="labs-field">
                Tamaño de la red
                <select className="labs-select" value={scale} onChange={(e) => setScale(e.target.value)}>
                  <option value="auto">Automático (según la petición)</option>
                  <option value="small">Pequeña: la IA escribe todo el laboratorio</option>
                  <option value="large">Grande: la IA diseña y Nodo construye la red</option>
                </select>
              </label>
              <label className="labs-check">
                <input type="checkbox" checked={troubleshooting === true} onChange={(e) => setTroubleshooting(e.target.checked ? true : null)} />
                Modo troubleshooting (la red viene con averías)
              </label>
              <label className="labs-field">
                Peticiones extra (opcional)
                <textarea
                  className="labs-textarea"
                  value={notes}
                  maxLength={1000}
                  onChange={(e) => setNotes(e.target.value)}
                  placeholder="Ej.: que incluya un servidor web y DHCP en el router"
                />
              </label>
            </div>
          </details>
          <button className={`labs-button labs-full`} disabled={generating || (!prompt.trim() && !selectedTopics.length)}>
            {generating ? `Generando… ${formatElapsed(elapsed)}` : "Generar laboratorio"}
          </button>
          {generating && (
            <div className="labs-hint">
              El modelo local puede tardar varios minutos. Si el validador encuentra errores, se los devuelve al
              modelo para que los corrija.
            </div>
          )}
        </form>

        {training && (
          <div className="labs-section">
            <div className="labs-section-title">Mejora con ejemplos</div>
            <div className="labs-hint">
              Ejemplos aprendidos: {Object.values(training.examples).reduce((n, e) => n + e.count, 0)}
              {" · "}errores recordados: {Object.values(training.mistakes_by_topic).reduce((n, e) => n + e, 0)}
            </div>
            {training.training.total > 0 && (
              <div className="labs-hint">
                {training.training.running ? "Generando ejemplos" : "Última sesión"}: {training.training.done}/{training.training.total}
                {" · "}aceptados {training.training.accepted}
                {training.training.last && <><br />{training.training.last}</>}
                {training.training.error && <><br />{training.training.error}</>}
              </div>
            )}
            <div style={{ display: "flex", gap: 8, alignItems: "center", marginTop: 8 }}>
              {!training.training.running && (
                <input
                  className="labs-select"
                  type="number"
                  min={1}
                  max={500}
                  value={trainRounds}
                  onChange={(e) => setTrainRounds(Math.max(1, Math.min(500, Number(e.target.value) || 1)))}
                  style={{ width: 80 }}
                  aria-label="Rondas de ejemplos"
                />
              )}
              <button type="button" className="labs-button" onClick={() => void toggleTraining()}>
                {training.training.running ? "Detener" : "Generar"}
              </button>
              <button
                type="button"
                className="labs-button"
                onClick={() => void download("/api/labs/selftrain/dataset", "adria-ccna-dataset.jsonl")}
              >
                Dataset JSONL
              </button>
            </div>
          </div>
        )}

        {progress && (
          <div className="labs-section">
            <div className="labs-section-title">Progreso (nota ≥ 80%)</div>
            {progress.domains.map((domain) => (
              <div key={domain.id} className="labs-progress-row">
                <div className="labs-progress-label">
                  <span>{domain.id}. {domain.name}</span>
                  <span>{domain.mastered_topics}/{domain.labable_topics}</span>
                </div>
                <div className="labs-bar">
                  <div
                    className="labs-bar-fill"
                    style={{ width: `${domain.labable_topics ? (100 * domain.mastered_topics) / domain.labable_topics : 0}%` }}
                  />
                </div>
              </div>
            ))}
          </div>
        )}

        <div className="labs-section">
          <div className="labs-section-title">Mis laboratorios ({labs.length})</div>
          {!labs.length && <div className="labs-hint">Todavía no has generado ninguno.</div>}
          {labs.map((item) => (
            <button
              key={item.id}
              className={`labs-lab-item ${detail?.id === item.id ? "labs-lab-item-active" : ""}`}
              onClick={() => void openLab(item.id)}
            >
              <div className="labs-lab-item-title">{item.title}</div>
              <div className={`labs-lab-item-meta labs-row`}>
                <span>{item.topic_ids.join(", ")}</span>
                <span>· {DIFFICULTY_LABEL[item.difficulty] ?? item.difficulty}</span>
                {item.troubleshooting && <span>· averías</span>}
                <span className={scoreBadge(item.best_score)}>
                  {item.best_score === null ? "sin hacer" : `${item.best_score}%`}
                </span>
                {item.errors > 0 && <span className={`labs-badge labs-badge-err`}>{item.errors} errores</span>}
              </div>
            </button>
          ))}
        </div>
      </aside>

      <main className="labs-main">
        {error && <div className="labs-error">{error}</div>}

        {!lab || !detail ? (
          <Guide
            status={status}
            checking={checking}
            generating={generating}
            elapsed={elapsed}
            trainingRunning={trainingRunning}
            onCheck={() => void loadStatus()}
            onQuickStart={quickStart}
            onOpenLast={() => labs[0] && void openLab(labs[0].id)}
            onTrain={() => void toggleTraining().then(loadStatus)}
          />
        ) : (
          <>
            <header className="labs-lab-header">
              <div className="labs-row">
                <span className="labs-badge">{PLATFORM_LABEL[lab.platform]}</span>
                <span className="labs-badge">{DIFFICULTY_LABEL[lab.difficulty]}</span>
                {detail.troubleshooting && <span className={`labs-badge labs-badge-warn`}>Troubleshooting</span>}
                {lab.topic_ids.map((id) => (
                  <span key={id} className="labs-badge" title={topicTitles[id]}>{id}</span>
                ))}
              </div>
              <h1>{lab.title}</h1>
              <p className="labs-scenario">{lab.scenario}</p>
            </header>

            {detail.native_job && (
              <div className={`labs-native-status labs-native-status-${detail.native_job.status}`}>
                <strong>
                  Archivo nativo Packet Tracer:{" "}
                  {detail.native_job.status === "pending" && "en cola"}
                  {detail.native_job.status === "claimed" && "generándose"}
                  {detail.native_job.status === "succeeded" && "creado"}
                  {detail.native_job.status === "failed" && "falló"}
                </strong>
                {detail.native_job.status === "succeeded" ? (
                  <div>
                    Este es el archivo del laboratorio. Ábrelo en Packet Tracer (Archivo &gt; Abrir) y haz las tareas del enunciado:
                  </div>
                ) : detail.native_job.status === "failed" ? (
                  <div>No se pudo crear el archivo. El motivo está debajo; puedes montar la topología a mano con el enunciado.</div>
                ) : (
                  <div>
                    El archivo todavía no existe. Para crearlo, abre Packet Tracer con el módulo de ADRIA activo
                    (Extensions &gt; Scripting &gt; Configure PT Script Modules &gt; «ADRIA — Generador Packet Tracer» &gt; Launch).
                    Lo recogerá solo y lo guardará aquí:
                  </div>
                )}
                <div className="labs-row" style={{ marginTop: 6 }}>
                  <span className="labs-mono">{detail.native_job.output_path}</span>
                  <button
                    type="button"
                    className="labs-secondary"
                    onClick={() => void navigator.clipboard.writeText(detail.native_job?.output_path ?? "")}
                  >
                    Copiar ruta
                  </button>
                </div>
                {detail.native_job.error && <div>{detail.native_job.error}</div>}
              </div>
            )}

            {(errors.length > 0 || warnings.length > 0) && (
              <div className="labs-issues">
                <strong>
                  {errors.length
                    ? `El validador encontró ${errors.length} error(es) que el modelo no consiguió corregir. Revísalos antes de confiar en este laboratorio.`
                    : `${warnings.length} aviso(s) del validador: probablemente está bien, pero revísalos.`}
                </strong>
                <ul>
                  {[...errors, ...warnings].map((issue, index) => (
                    <li key={index}>
                      {issue.level === "error" ? "✗" : "⚠"} <em>{issue.where}:</em> {issue.message}
                    </li>
                  ))}
                </ul>
              </div>
            )}

            <nav className="labs-tabs">
              {([
                ["enunciado", "Enunciado"],
                ["corregir", "Corregir (pegar salidas)"],
                ["vivo", "Laboratorio en vivo"],
                ["solucion", "Solución"],
              ] as [Tab, string][]).map(([id, label]) => (
                <button
                  key={id}
                  className={`labs-tab ${tab === id ? "labs-tab-active" : ""}`}
                  onClick={() => {
                    setTab(id);
                    if (id === "solucion" && !detail.solution_revealed) setGrade(null);
                  }}
                >
                  {label}
                </button>
              ))}
            </nav>

            {tab === "enunciado" && (
              <section>
                <div className="labs-row">
                  <button
                    className="labs-secondary"
                    onClick={() => download(`/api/labs/${detail.id}/export/markdown`, "laboratorio.md").catch((e: Error) => setError(e.message))}
                  >
                    Descargar guía (.md)
                  </button>
                  {lab.platform === "packet_tracer" && (
                    <button
                      className="labs-secondary"
                      onClick={() => download(`/api/labs/${detail.id}/export/packet-tracer`, "kit-packet-tracer.zip").catch((e: Error) => setError(e.message))}
                    >
                      Descargar kit Packet Tracer (.zip)
                    </button>
                  )}
                  {lab.platform === "iol" && (
                    <button
                      className="labs-secondary"
                      onClick={() => download(`/api/labs/${detail.id}/export/containerlab`, "lab.zip").catch((e: Error) => setError(e.message))}
                    >
                      Descargar topología Containerlab (.zip)
                    </button>
                  )}
                  <button className="labs-danger" onClick={() => void removeLab()}>Borrar</button>
                </div>

                <h2 className="labs-h2">Objetivos</h2>
                <ul>{lab.objectives.map((o, i) => <li key={i}>{o}</li>)}</ul>

                <h2 className="labs-h2">Equipos y cableado</h2>
                <table className="labs-table">
                  <thead><tr><th>Desde</th><th>Interfaz</th><th>Hasta</th><th>Interfaz</th></tr></thead>
                  <tbody>
                    {lab.links.map((l, i) => (
                      <tr key={i}><td>{l.a}</td><td className="labs-mono">{l.a_if}</td><td>{l.b}</td><td className="labs-mono">{l.b_if}</td></tr>
                    ))}
                  </tbody>
                </table>
                <p className="labs-hint">
                  {lab.devices.map((d) => `${d.name} (${d.model || d.role})`).join(" · ")}
                </p>

                {lab.vlans.length > 0 && (
                  <>
                    <h2 className="labs-h2">VLAN</h2>
                    <table className="labs-table">
                      <thead><tr><th>ID</th><th>Nombre</th></tr></thead>
                      <tbody>{lab.vlans.map((v) => <tr key={v.id}><td>{v.id}</td><td>{v.name}</td></tr>)}</tbody>
                    </table>
                  </>
                )}

                <h2 className="labs-h2">Direccionamiento</h2>
                <table className="labs-table">
                  <thead><tr><th>Equipo</th><th>Interfaz</th><th>IPv4</th><th>IPv6</th><th>Gateway</th><th>VLAN</th></tr></thead>
                  <tbody>
                    {lab.addressing.map((a, i) => (
                      <tr key={i}>
                        <td>{a.device}</td>
                        <td className="labs-mono">{a.interface}</td>
                        <td className="labs-mono">{a.ipv4}</td>
                        <td className="labs-mono">{a.ipv6}</td>
                        <td className="labs-mono">{a.gateway}</td>
                        <td>{a.vlan}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>

                <h2 className="labs-h2">Tareas</h2>
                {lab.tasks.map((task) => (
                  <div key={task.id} className="labs-task">
                    <div className="labs-task-title">
                      {task.id}. {task.title} <span className="labs-badge" title={topicTitles[task.topic_id]}>{task.topic_id}</span>
                    </div>
                    <div className="labs-task-detail">{task.detail}</div>
                  </div>
                ))}

                {lab.initial_configs.length > 0 && (
                  <>
                    <h2 className="labs-h2">Configuración inicial</h2>
                    {lab.initial_configs.map((c) => (
                      <div key={c.device}>
                        <strong>{c.device}</strong>
                        <pre className="labs-pre">{c.config}</pre>
                      </div>
                    ))}
                  </>
                )}
              </section>
            )}

            {tab === "corregir" && (
              <section>
                {lab.platform === "packet_tracer" && (
                  <div className="labs-pt-live">
                    <strong>Corregir desde Packet Tracer (en directo)</strong>
                    <p className="labs-hint">
                      Deja abierto en Packet Tracer el .pkt de este laboratorio con el módulo de ADRIA activo. Nodo
                      ejecuta los <span className="labs-mono">show</span> en tus routers y switches y te dice qué tareas
                      están bien, sin copiar ni pegar nada.
                    </p>
                    <div className="labs-row">
                      <button
                        type="button"
                        className="labs-button"
                        disabled={ptChecking}
                        onClick={() => void checkPacketTracer(detail.id, false)}
                      >
                        {ptChecking ? "Corrigiendo…" : "Corregir ahora"}
                      </button>
                      <label className="labs-check" style={{ marginTop: 0 }}>
                        <input type="checkbox" checked={ptAuto} onChange={(e) => setPtAuto(e.target.checked)} />
                        Corregir solo cada minuto mientras trabajo
                      </label>
                    </div>
                    {ptInfo && <div className="labs-hint">{ptInfo}</div>}
                  </div>
                )}
                <p className="labs-hint">
                  Ejecuta cada comando en el equipo indicado y pega la salida completa. Puedes corregir con solo una
                  parte: lo que no pegues no cuenta.
                </p>
                {detail.commands.map((cmd) => (
                  <div key={cmd.key} className="labs-command-box">
                    <div className="labs-command-label">
                      <strong>{cmd.device}</strong># <span className="labs-mono">{cmd.command}</span>
                    </div>
                    <textarea
                      className="labs-textarea"
                      value={pasted[cmd.key] ?? ""}
                      onChange={(e) => setPasted((current) => ({ ...current, [cmd.key]: e.target.value }))}
                      placeholder="Pega aquí la salida…"
                    />
                  </div>
                ))}
                <button className="labs-button" disabled={busy} onClick={() => void gradePasted()}>
                  {busy ? "Corrigiendo…" : "Corregir"}
                </button>
                <GradeView grade={grade} />
              </section>
            )}

            {tab === "vivo" && (
              <section>
                <p className="labs-hint">
                  Nodo se conecta por SSH a tus routers y switches de laboratorio (solo IPs privadas), ejecuta los show
                  y te corrige. Las contraseñas no se guardan.
                  {lab.platform === "iol"
                    ? " Con Containerlab, pega la salida de «containerlab inspect --format json» para rellenar las IPs."
                    : " Packet Tracer no permite conexiones desde fuera: usa la pestaña «Corregir» o genera el laboratorio para Containerlab/CML."}
                </p>

                {lab.platform === "iol" && (
                  <div className="labs-section">
                    <div className="labs-section-title">Importar desde Containerlab</div>
                    <textarea
                      className="labs-textarea"
                      value={clabJson}
                      onChange={(e) => setClabJson(e.target.value)}
                      placeholder='{"adria-xxxx": [{"name": "clab-adria-xxxx-R1", "ipv4_address": "172.20.20.2/24", ...}]}'
                    />
                    <button className="labs-secondary" style={{ marginTop: 8 }} onClick={() => void importClab()}>
                      Rellenar IPs
                    </button>
                  </div>
                )}

                <div className="labs-device-grid">
                  {Object.entries(access).map(([name, value]) => {
                    const update = (patch: Partial<Access>) =>
                      setAccess((current) => ({ ...current, [name]: { ...current[name], ...patch } }));
                    return (
                      <div key={name} className="labs-device-card">
                        <strong>{name}</strong>
                        <input className="labs-input" placeholder="IP de gestión" value={value.host} onChange={(e) => update({ host: e.target.value })} />
                        <div className="labs-row">
                          <input className="labs-input" style={{ flex: 1 }} placeholder="Usuario" value={value.username} onChange={(e) => update({ username: e.target.value })} />
                          <input className="labs-input" style={{ flex: 1 }} type="password" placeholder="Contraseña" value={value.password} onChange={(e) => update({ password: e.target.value })} />
                        </div>
                        <div className="labs-row">
                          <select className="labs-select" style={{ flex: 2 }} value={value.device_type} onChange={(e) => update({ device_type: e.target.value, port: e.target.value === "cisco_ios_telnet" ? 23 : 22 })}>
                            <option value="cisco_ios">SSH (cisco_ios)</option>
                            <option value="cisco_ios_telnet">Telnet (cisco_ios_telnet)</option>
                            <option value="cisco_xe">SSH (cisco_xe)</option>
                          </select>
                          <input className="labs-input" style={{ flex: 1 }} type="number" value={value.port} onChange={(e) => update({ port: Number(e.target.value) })} />
                        </div>
                      </div>
                    );
                  })}
                </div>

                <div className="labs-row" style={{ marginTop: 16 }}>
                  <button className="labs-button" disabled={busy} onClick={() => void gradeLive()}>
                    {busy ? "Trabajando…" : "Corregir en vivo"}
                  </button>
                </div>

                <div className="labs-section" style={{ marginTop: 20 }}>
                  <div className="labs-section-title">Desplegar configuración</div>
                  <p className="labs-hint">
                    Carga la configuración inicial del laboratorio (con sus averías, si es de troubleshooting) en los
                    equipos que tengan IP. Sobrescribe lo que tengan.
                  </p>
                  <label className="labs-check">
                    <input type="checkbox" checked={deployConfirm} onChange={(e) => setDeployConfirm(e.target.checked)} />
                    Entiendo que se sobrescribirá la configuración de estos equipos de laboratorio
                  </label>
                  <div className="labs-row" style={{ marginTop: 10 }}>
                    <button className="labs-secondary" disabled={busy || !deployConfirm} onClick={() => void deploy("initial")}>
                      Desplegar configuración inicial
                    </button>
                  </div>
                  {deployResult && (
                    <div style={{ marginTop: 10 }}>
                      {Object.entries(deployResult).map(([name, r]) => (
                        <div key={name} className="labs-result">
                          <span className="labs-result-icon">{r.status === "ok" ? "✓" : r.status === "omitido" ? "–" : "✗"}</span>
                          <div><strong>{name}</strong>: {r.status}{r.status === "error" && <div className="labs-result-missing">{r.detail}</div>}</div>
                        </div>
                      ))}
                    </div>
                  )}
                </div>

                <GradeView grade={grade} />
              </section>
            )}

            {tab === "solucion" && (
              <section>
                {!detail.solution_revealed ? (
                  <>
                    <p className="labs-hint">Intenta resolverlo antes de mirar. La solución incluye las averías introducidas.</p>
                    <button className="labs-button" onClick={() => void openLab(detail.id, true)}>Mostrar solución</button>
                  </>
                ) : (
                  <>
                    <button
                      className="labs-secondary"
                      onClick={() => download(`/api/labs/${detail.id}/export/markdown?solution=true`, "solucion.md").catch((e: Error) => setError(e.message))}
                    >
                      Descargar guía con solución (.md)
                    </button>
                    {lab.faults.length > 0 && (
                      <>
                        <h2 className="labs-h2">Averías introducidas</h2>
                        <ul>{lab.faults.map((f, i) => <li key={i}><strong>{f.device}:</strong> {f.description}</li>)}</ul>
                      </>
                    )}
                    <h2 className="labs-h2">Configuración de solución</h2>
                    {lab.solution_configs.map((c) => (
                      <div key={c.device}>
                        <strong>{c.device}</strong>
                        <pre className="labs-pre">{c.config}</pre>
                      </div>
                    ))}
                    <h2 className="labs-h2">Comprobaciones propuestas por la IA</h2>
                    <table className="labs-table">
                      <thead><tr><th>Equipo</th><th>Comando</th><th>Debe aparecer</th><th>No debe aparecer</th></tr></thead>
                      <tbody>
                        {lab.checks.map((c) => (
                          <tr key={c.id}>
                            <td>{c.device}</td>
                            <td className="labs-mono">{c.command}</td>
                            <td className="labs-mono">{(c.expect ?? []).join(" · ")}</td>
                            <td className="labs-mono">{(c.expect_absent ?? []).join(" · ")}</td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </>
                )}
              </section>
            )}
          </>
        )}
      </main>
    </div>
  );
}

function GradeView({ grade }: { grade: GradeResult | null }) {
  if (!grade) return null;
  const errors = Object.entries(grade.connection_errors ?? {});
  return (
    <div>
      {errors.length > 0 && (
        <div className="labs-error">
          {errors.map(([name, message]) => `${name}: ${message}`).join("\n")}
        </div>
      )}
      <div className="labs-score">
        <span className="labs-score-value">{grade.score}%</span>
        <span className="labs-hint">
          {grade.passed} de {grade.evaluated} comprobaciones superadas ({grade.total - grade.evaluated} sin datos)
        </span>
      </div>
      {grade.results.map((r) => (
        <div key={r.id} className="labs-result">
          <span className="labs-result-icon">{r.status === "ok" ? "✓" : r.status === "fallo" ? "✗" : "·"}</span>
          <div>
            <div>
              {r.description}{" "}
              <span className="labs-badge" title={r.source === "ia" ? "Comprobación propuesta por la IA: puede estar mal planteada" : "Comprobación generada por Nodo a partir del direccionamiento"}>
                {r.source === "ia" ? "IA" : "auto"}
              </span>
            </div>
            <div className="labs-hint" style={{ marginTop: 2 }}>
              {r.device}# <span className="labs-mono">{r.command}</span>
              {r.status === "sin_datos" && " · sin salida"}
            </div>
            {r.status === "fallo" && r.missing.length > 0 && (
              <div className="labs-result-missing">Falta: {r.missing.join(" · ")}</div>
            )}
          </div>
        </div>
      ))}
    </div>
  );
}

type GuideProps = {
  status: LabsStatus | null;
  checking: boolean;
  generating: boolean;
  elapsed: number;
  trainingRunning: boolean;
  onCheck: () => void;
  onQuickStart: (item: (typeof QUICK_STARTS)[number]) => void;
  onOpenLast: () => void;
  onTrain: () => void;
};

function Step({ n, state, title, children }: { n: number; state: "done" | "todo" | "warn" | "off"; title: string; children: React.ReactNode }) {
  const mark = state === "done" ? "✓" : state === "warn" ? "!" : String(n);
  return (
    <section className={`labs-step labs-step-${state}`}>
      <div className="labs-step-mark" aria-hidden>{mark}</div>
      <div className="labs-step-body">
        <h3>
          {title}
          {state === "done" && <span className="labs-badge labs-badge-ok">Hecho</span>}
        </h3>
        {children}
      </div>
    </section>
  );
}

function Guide({ status, checking, generating, elapsed, trainingRunning, onCheck, onQuickStart, onOpenLast, onTrain }: GuideProps) {
  if (!status) {
    return (
      <div className="labs-guide">
        <h2>Cómo empezar</h2>
        <div className="labs-error">
          No se puede hablar con el backend de Nodo. Arráncalo (ver docs/LABORATORIOS.md) y pulsa «Comprobar de nuevo».
        </div>
        <button type="button" className="labs-button" onClick={onCheck} disabled={checking}>
          {checking ? "Comprobando…" : "Comprobar de nuevo"}
        </button>
      </div>
    );
  }
  const model = status.model;
  const ready = model.online && model.loaded;
  const examples = Object.values(status.selftrain.examples).reduce((n, e) => n + e.count, 0);
  const modelState = ready ? "done" : model.online ? "warn" : "todo";
  const next = !status.labs ? 2 : !status.graded ? 3 : 4;

  return (
    <div className="labs-guide">
      <h2>Cómo empezar</h2>
      <p className="labs-guide-intro">
        Sigue los pasos en orden. Cada uno se marca solo cuando está hecho. Ahora te toca el <strong>paso {ready || next > 2 ? next : 1}</strong>.
      </p>

      <Step n={1} state={modelState} title={ready ? `Modelo local listo (${model.model})` : "Enciende el modelo local"}>
        {ready ? (
          <p>LM Studio responde y tiene {model.model} cargado. La IA puede escribir laboratorios y mejorar con ejemplos.</p>
        ) : (
          <>
            <p>{model.online ? model.detail : "LM Studio no está encendido (o su servidor está parado)."} Para encenderlo:</p>
            <ol>
              <li>Abre <strong>LM Studio</strong>.</li>
              <li>Carga el modelo <span className="labs-mono">{model.model}</span> (si te deja, contexto de 16000 o más).</li>
              <li>En la pestaña <strong>Developer</strong>, pulsa <strong>Start Server</strong> (puerto 1234).</li>
            </ol>
            <p className="labs-hint">
              Sin modelo también puedes seguir: las redes de los pasos 2 marcadas como «funciona sin IA» las construye Nodo solo.
            </p>
          </>
        )}
        <button type="button" className="labs-secondary" onClick={onCheck} disabled={checking}>
          {checking ? "Comprobando…" : "Comprobar de nuevo"}
        </button>
      </Step>

      <Step n={2} state={status.labs ? "done" : "todo"} title="Genera un laboratorio">
        <p>
          Pulsa uno de estos ejemplos y Nodo lo crea entero: topología, IPs, tareas, solución oculta y el archivo
          <span className="labs-mono"> .pkt</span>. También puedes escribir el tuyo en «Nuevo laboratorio», a la izquierda.
        </p>
        <div className="labs-quick">
          {QUICK_STARTS.map((item) => {
            const blocked = item.needsModel && !ready;
            return (
              <button
                key={item.title}
                type="button"
                className="labs-quick-card"
                disabled={generating || blocked}
                onClick={() => onQuickStart(item)}
                title={blocked ? "Necesita el modelo local encendido (paso 1)" : item.prompt}
              >
                <strong>{item.title}</strong>
                <span>{item.detail}</span>
                <em>{item.needsModel ? (blocked ? "Necesita el paso 1" : "Lo escribe la IA") : "Funciona sin IA"}</em>
              </button>
            );
          })}
        </div>
        {generating && <p className="labs-hint">Generando… {formatElapsed(elapsed)}. Con la IA local puede tardar varios minutos.</p>}
      </Step>

      <Step n={3} state={status.graded ? "done" : status.labs ? "todo" : "off"} title="Hazlo en Packet Tracer y corrígelo">
        <ol>
          <li>Abre el laboratorio y lee el <strong>Enunciado</strong>: escenario, tareas e IPs.</li>
          <li>
            Abre en Packet Tracer el <span className="labs-mono">.pkt</span> que indica arriba del laboratorio y configura los
            equipos.
          </li>
          <li>
            Ve a la pestaña <strong>Corregir</strong>, ejecuta en cada equipo los <span className="labs-mono">show</span> que te pide y
            pega la salida. Nodo te pone nota.
          </li>
        </ol>
        <button type="button" className="labs-secondary" onClick={onOpenLast} disabled={!status.labs}>
          Abrir mi último laboratorio
        </button>
      </Step>

      <Step n={4} state={examples ? "done" : ready ? "todo" : "off"} title="Mejora a Nodo con ejemplos (opcional)">
        <p>
          Nodo genera laboratorios él solo, apunta los errores que comete y guarda los que le salen bien para hacerlo
          mejor la próxima vez. Tus notas del paso 3 también le enseñan. Ejemplos aprendidos: <strong>{examples}</strong>.
        </p>
        <button type="button" className="labs-button" onClick={onTrain} disabled={!ready && !trainingRunning}>
          {trainingRunning ? "Detener" : ready ? "Generar 20 ejemplos" : "Necesita el paso 1"}
        </button>
        {trainingRunning && <p className="labs-hint">Generando ejemplos en segundo plano. Puedes seguir usando la página.</p>}
      </Step>

      <p className="labs-hint">
        Módulo de Packet Tracer: {status.bridge.online ? "conectado" : "no conectado"} · plantilla de modelos:{" "}
        {status.template ? "lista" : "pendiente (se crea sola la primera vez que abras Packet Tracer con el módulo)"}.
      </p>
    </div>
  );
}
