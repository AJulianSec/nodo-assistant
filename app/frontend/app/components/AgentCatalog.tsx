import { useState, type FormEvent } from "react";

type AgentConfig = Record<string, unknown> & {
  instruction?: string;
  schedule_type?: string;
  schedule_value?: string | number;
  tools?: string[];
};

export type ManagedAgent = {
  id: string;
  name: string;
  agent_type: string;
  config: AgentConfig;
  status: string;
  summary_memory?: string;
  current_activity?: string;
  total_runs?: number;
  total_tokens?: number;
  last_run_at?: number | null;
};

type AgentCatalogProps = {
  agents: ManagedAgent[];
  loading: boolean;
  busyAgentId: string | null;
  error: string;
  builderAvailable: boolean;
  onRefresh: () => void;
  onAction: (agent: ManagedAgent, action: "run" | "pause" | "resume") => void;
  onTask: (agent: ManagedAgent, description: string) => Promise<void>;
  onOpenBuilder: () => void;
};

const STATUS_LABELS: Record<string, string> = {
  idle: "En espera",
  running: "En ejecución",
  paused: "Pausado",
  error: "Error",
  needs_attention: "Requiere atención",
  budget_exceeded: "Límite de gasto",
  stalled: "Sin progreso",
};

function agentSchedule(agent: ManagedAgent) {
  const type = agent.config.schedule_type;
  const value = agent.config.schedule_value;
  if (!type || type === "manual") return "Ejecución manual";
  if (type === "interval" && value) return `Cada ${value} s`;
  if (type === "cron" && value) return `Programado · ${value}`;
  return "Programado";
}

function formatLastRun(timestamp?: number | null) {
  if (!timestamp) return "Sin ejecuciones";
  return new Date(timestamp * 1000).toLocaleString("es-ES", {
    dateStyle: "short",
    timeStyle: "short",
  });
}

export default function AgentCatalog({
  agents,
  loading,
  busyAgentId,
  error,
  builderAvailable,
  onRefresh,
  onAction,
  onTask,
  onOpenBuilder,
}: AgentCatalogProps) {
  const [taskDescriptions, setTaskDescriptions] = useState<Record<string, string>>({});

  async function submitTask(event: FormEvent<HTMLFormElement>, agent: ManagedAgent) {
    event.preventDefault();
    const description = taskDescriptions[agent.id]?.trim();
    if (!description) return;
    await onTask(agent, description);
  }

  return (
    <section className="agent-catalog" aria-labelledby="agents-title">
      <header className="agent-catalog-header">
        <div>
          <div className="eyebrow">OPENJARVIS · AGENTES LOCALES</div>
          <h1 id="agents-title">Mis agentes</h1>
          <p>Consulta su estado y ejecútalos. La configuración avanzada sigue en el constructor de OpenJarvis.</p>
        </div>
        <div className="agent-catalog-actions">
          <button type="button" className="agent-secondary-button" onClick={onRefresh} disabled={loading}>
            {loading ? "Actualizando…" : "Actualizar"}
          </button>
          <button
            type="button"
            className="openjarvis-primary"
            onClick={onOpenBuilder}
            disabled={!builderAvailable}
            title={!builderAvailable ? "Inicia la interfaz de OpenJarvis para abrir el constructor." : undefined}
          >
            Crear o configurar
          </button>
        </div>
      </header>

      {error && <div className="error-message agent-catalog-error" role="alert">{error}</div>}
      {loading && agents.length === 0 ? (
        <p className="agent-catalog-empty" role="status">Cargando agentes…</p>
      ) : agents.length === 0 && !error ? (
        <div className="agent-catalog-empty">
          <strong>Aún no hay agentes</strong>
          <p>Crea uno desde OpenJarvis para que aparezca aquí.</p>
        </div>
      ) : agents.length > 0 ? (
        <div className="agent-card-grid">
          {agents.map((agent) => {
            const busy = busyAgentId === agent.id;
            const running = agent.status === "running";
            const paused = agent.status === "paused";
            const tools = Array.isArray(agent.config.tools) ? agent.config.tools : [];
            const summary = agent.current_activity || agent.summary_memory || "";

            return (
              <article className="agent-card" key={agent.id}>
                <div className="agent-card-heading">
                  <div className="agent-avatar" aria-hidden="true">✳</div>
                  <div className="agent-card-title">
                    <h2>{agent.name}</h2>
                    <span>{agent.agent_type.replace(/_/g, " ")}</span>
                  </div>
                  <span className={`agent-status agent-status-${agent.status}`}>
                    {STATUS_LABELS[agent.status] ?? agent.status.replace(/_/g, " ")}
                  </span>
                </div>
                <p className="agent-card-summary">
                  {summary || agent.config.instruction || "Sin descripción configurada."}
                </p>
                <dl className="agent-card-details">
                  <div><dt>Horario</dt><dd>{agentSchedule(agent)}</dd></div>
                  <div><dt>Última ejecución</dt><dd>{formatLastRun(agent.last_run_at)}</dd></div>
                  <div><dt>Ejecuciones</dt><dd>{agent.total_runs ?? 0}</dd></div>
                  <div><dt>Herramientas</dt><dd>{tools.length}</dd></div>
                </dl>
                <form
                  className="agent-task-form"
                  onSubmit={(event) => void submitTask(event, agent)}
                >
                  <label htmlFor={`task-${agent.id}`}>Nueva tarea</label>
                  <textarea
                    id={`task-${agent.id}`}
                    value={taskDescriptions[agent.id] ?? ""}
                    onChange={(event) => setTaskDescriptions((previous) => ({
                      ...previous,
                      [agent.id]: event.target.value,
                    }))}
                    placeholder="Ejemplo: corrige el error del backend y ejecuta las pruebas"
                    disabled={busy || running}
                  />
                  <button
                    type="submit"
                    className="agent-run-button"
                    disabled={busy || running || !(taskDescriptions[agent.id]?.trim())}
                  >
                    {busy ? "Enviando…" : "Enviar y ejecutar"}
                  </button>
                </form>
                <div className="agent-card-footer">
                  {running ? (
                    <button
                      type="button"
                      className="agent-secondary-button"
                      disabled={busy}
                      onClick={() => onAction(agent, "pause")}
                    >
                      {busy ? "Procesando…" : "Pausar"}
                    </button>
                  ) : paused ? (
                    <button
                      type="button"
                      className="agent-secondary-button"
                      disabled={busy}
                      onClick={() => onAction(agent, "resume")}
                    >
                      {busy ? "Procesando…" : "Reanudar"}
                    </button>
                  ) : (
                    <button
                      type="button"
                      className="agent-run-button"
                      disabled={busy}
                      onClick={() => onAction(agent, "run")}
                    >
                      {busy ? "Iniciando…" : "Ejecutar ahora"}
                    </button>
                  )}
                  <span>{agent.total_tokens?.toLocaleString("es-ES") ?? 0} tokens usados</span>
                </div>
              </article>
            );
          })}
        </div>
      ) : null}
    </section>
  );
}
