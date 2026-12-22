"use client";

import { useEffect, useRef, type Dispatch, type FormEvent, type SetStateAction } from "react";
import BrainPanel from "./BrainPanel";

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

type SettingsDialogProps = {
  apiUrl: string;
  models: Model[];
  settings: Settings;
  draftSettings: Settings;
  setDraftSettings: Dispatch<SetStateAction<Settings>>;
  provider: string | null;
  notice: string;
  error: string;
  settingsBusy: boolean;
  onClose: () => void;
  onModelChange: (model: string) => Promise<void>;
  onSave: (event: FormEvent<HTMLFormElement>) => void;
};

function formatSize(bytes?: number) {
  if (!bytes) return "Tamaño desconocido";
  const units = ["B", "KB", "MB", "GB", "TB"];
  let size = bytes;
  let unit = 0;
  while (size >= 1024 && unit < units.length - 1) {
    size /= 1024;
    unit += 1;
  }
  return `${size.toFixed(unit > 1 ? 1 : 0)} ${units[unit]}`;
}

export default function SettingsDialog({
  apiUrl,
  models,
  settings,
  draftSettings,
  setDraftSettings,
  provider,
  notice,
  error,
  settingsBusy,
  onClose,
  onModelChange,
  onSave,
}: SettingsDialogProps) {
  const dialogRef = useRef<HTMLElement>(null);
  const closeButtonRef = useRef<HTMLButtonElement>(null);

  useEffect(() => {
    const previousFocus = document.activeElement instanceof HTMLElement
      ? document.activeElement
      : null;
    const dialog = dialogRef.current;
    closeButtonRef.current?.focus();

    function handleKeyDown(event: KeyboardEvent) {
      if (event.key === "Escape") {
        event.preventDefault();
        onClose();
        return;
      }
      if (event.key !== "Tab" || !dialog) return;

      const focusable = Array.from(dialog.querySelectorAll<HTMLElement>(
        'button:not([disabled]), input:not([disabled]), select:not([disabled]), textarea:not([disabled]), a[href], [tabindex]:not([tabindex="-1"])',
      ));
      if (focusable.length === 0) {
        event.preventDefault();
        dialog.focus();
        return;
      }

      const first = focusable[0];
      const last = focusable[focusable.length - 1];
      if (event.shiftKey && (
        document.activeElement === first || !dialog.contains(document.activeElement)
      )) {
        event.preventDefault();
        last.focus();
      } else if (!event.shiftKey && (
        document.activeElement === last || !dialog.contains(document.activeElement)
      )) {
        event.preventDefault();
        first.focus();
      }
    }

    document.addEventListener("keydown", handleKeyDown);
    return () => {
      document.removeEventListener("keydown", handleKeyDown);
      previousFocus?.focus();
    };
  }, [onClose]);

  return (
    <div className="modal-backdrop" onMouseDown={(event) => {
      if (event.target === event.currentTarget) onClose();
    }}>
      <section
        ref={dialogRef}
        className="settings-modal"
        role="dialog"
        aria-modal="true"
        aria-labelledby="settings-title"
        aria-describedby="settings-description"
        tabIndex={-1}
      >
        <div className="modal-header">
          <div>
            <div className="eyebrow">PERSONALIZA TU INSTANCIA</div>
            <h2 id="settings-title">Modelos, memoria y ajustes</h2>
            <p id="settings-description" className="visually-hidden">
              Elige el modelo y configura cómo genera las respuestas.
            </p>
          </div>
          <button
            ref={closeButtonRef}
            className="modal-close"
            aria-label="Cerrar ajustes"
            onClick={onClose}
          >×</button>
        </div>

        <div className="settings-section">
          <div className="settings-section-heading">
            <div><h3>Tus modelos</h3><p>Modelos disponibles en el servidor local de LM Studio</p></div>
            <span className="model-count">{models.length} disponibles</span>
          </div>
          <p className="field-hint">
            Descarga y carga modelos desde LM Studio. Aquí puedes seleccionar el modelo activo de PacketMentor.
          </p>
          <div className="model-list">
            {models.length === 0 ? (
              <div className="empty-models">No se encontraron modelos. Comprueba que LM Studio está iniciado y que tienes modelos cargados.</div>
            ) : models.map((model) => (
              <div className="model-row" key={model.name}>
                <div className="model-avatar">◈</div>
                <div className="model-info">
                  <strong>{model.name}</strong>
                  <span>{model.details?.parameter_size ?? model.details?.family ?? "Modelo local"} · {formatSize(model.size)}</span>
                </div>
                {model.name === settings.model ? (
                  <span className="active-model">EN USO</span>
                ) : (
                  <button className="use-model" onClick={() => void onModelChange(model.name)}>Usar</button>
                )}
              </div>
            ))}
          </div>
        </div>

        <BrainPanel apiUrl={apiUrl} />

        <form className="settings-section generation-settings" onSubmit={onSave}>
          <div className="settings-section-heading">
            <div><h3>Generación</h3><p>Ajusta cómo responde el modelo activo</p></div>
          </div>
          <label className="range-setting">
            <span><strong>Creatividad</strong><output>{draftSettings.temperature.toFixed(1)}</output></span>
            <input
              type="range"
              min="0"
              max="2"
              step="0.1"
              value={draftSettings.temperature}
              onChange={(event) => setDraftSettings((previous) => ({
                ...previous,
                temperature: Number(event.target.value),
              }))}
            />
            <small>Más bajo: respuestas precisas · Más alto: respuestas variadas</small>
          </label>
          {provider === "LM Studio" ? (
            <p className="field-hint">
              Configura la ventana de contexto al cargar el modelo en LM Studio.
              PacketMentor limita cada respuesta a 4.096 tokens.
            </p>
          ) : (
            <label className="range-setting context-setting">
              <span><strong>Ventana de contexto</strong><output>{draftSettings.num_ctx.toLocaleString("es-ES")} tokens</output></span>
              <select
                value={draftSettings.num_ctx}
                onChange={(event) => setDraftSettings((previous) => ({
                  ...previous,
                  num_ctx: Number(event.target.value),
                }))}
              >
                <option value={2048}>2.048 tokens · Menos memoria</option>
                <option value={4096}>4.096 tokens</option>
                <option value={8192}>8.192 tokens · Equilibrado</option>
                <option value={16384}>16.384 tokens</option>
                <option value={32768}>32.768 tokens · Más memoria</option>
                <option value={65536}>65.536 tokens · Alto consumo</option>
              </select>
            </label>
          )}
          {notice && <div className="success-message" role="status">{notice}</div>}
          {error && <div className="error-message" role="alert">{error}</div>}
          <div className="modal-footer">
            <button type="button" className="cancel-button" onClick={onClose}>Cerrar</button>
            <button type="submit" className="save-button" disabled={settingsBusy}>
              {settingsBusy ? "Guardando…" : "Guardar ajustes"}
            </button>
          </div>
        </form>
      </section>
    </div>
  );
}
