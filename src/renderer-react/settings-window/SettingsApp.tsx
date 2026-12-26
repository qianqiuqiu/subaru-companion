import { useCallback, useEffect, useRef, useState } from "react";
import type { DesktopSettings, DesktopSettingsPatch } from "../../shared/ipc";
import type { InferenceBackend, ShortcutSettings, TtsSettings, AsrProvider, AsrSettings, ListModelsRequest } from "../../shared/contracts";

const api = window.desktopCompanion;

/* ---------- helpers ---------- */

function useTemporaryLabel(
  defaultLabel: string,
  flashLabel: string,
  durationMs = 1800
) {
  const [label, setLabel] = useState(defaultLabel);
  const [disabled, setDisabled] = useState(false);
  const flash = useCallback(() => {
    setLabel(flashLabel);
    setDisabled(true);
    setTimeout(() => {
      setLabel(defaultLabel);
      setDisabled(false);
    }, durationMs);
  }, [defaultLabel, flashLabel, durationMs]);
  return { label, disabled, flash };
}

/* ================================================================== *
 * Provider Presets                                                     *
 * ================================================================== */

interface ProviderField {
  /** key in DesktopSettingsPatch */
  key: keyof DesktopSettingsPatch;
  label: string;
  type: "text" | "password";
  placeholder: string;
  hint?: string;
  /** If true, this field is the model selector and gets the query button */
  isModel?: boolean;
}

interface ProviderPreset {
  id: string;
  name: string;
  desc: string;
  tag?: string;
  /** Which Python backend this maps to */
  backendType: InferenceBackend;
  /** Default values to auto-fill when selected */
  defaults: Partial<Record<keyof DesktopSettingsPatch, string>>;
  fields: ProviderField[];
}

const PRESETS: ProviderPreset[] = [
  // ── Anthropic ─────────────────────────────────────────
  {
    id: "anthropic",
    name: "Claude Official",
    desc: "直连 Anthropic Messages API",
    backendType: "anthropic",
    defaults: {},
    fields: [
      { key: "anthropic_api_key", label: "API Key", type: "password", placeholder: "sk-ant-..." },
      { key: "anthropic_model", label: "模型", type: "text", placeholder: "claude-sonnet-4-6-20250514", isModel: true },
    ],
  },

  // ── AWS Bedrock ───────────────────────────────────────
  {
    id: "bedrock_aksk",
    name: "AWS Bedrock (AKSK)",
    desc: "使用 AWS IAM Access Key / Secret Key 访问 Bedrock",
    backendType: "anthropic",
    defaults: { aws_region: "us-east-1" },
    fields: [
      { key: "aws_access_key", label: "Access Key ID", type: "password", placeholder: "AKIA..." },
      { key: "aws_secret_key", label: "Secret Access Key", type: "password", placeholder: "..." },
      { key: "aws_region", label: "Region", type: "text", placeholder: "us-east-1" },
      { key: "anthropic_model", label: "模型", type: "text", placeholder: "us.anthropic.claude-sonnet-4-20250514-v1:0", isModel: true },
    ],
  },
  {
    id: "bedrock_apikey",
    name: "AWS Bedrock (API Key)",
    desc: "通过 API Key 网关访问 Bedrock（兼容 OpenAI 格式）",
    backendType: "openai",
    defaults: {},
    fields: [
      { key: "openai_api_key", label: "API Key", type: "password", placeholder: "网关 API Key" },
      { key: "openai_base_url", label: "网关 Base URL", type: "text", placeholder: "https://your-bedrock-gateway/v1" },
      { key: "openai_model", label: "模型", type: "text", placeholder: "anthropic.claude-sonnet-4-...", isModel: true },
    ],
  },

  // ── OpenAI ────────────────────────────────────────────
  {
    id: "openai",
    name: "OpenAI",
    desc: "OpenAI Chat Completions API",
    backendType: "openai",
    defaults: { openai_base_url: "" },
    fields: [
      { key: "openai_api_key", label: "API Key", type: "password", placeholder: "sk-..." },
      { key: "openai_base_url", label: "Base URL", type: "text", placeholder: "https://api.openai.com/v1（默认）", hint: "留空使用官方地址" },
      { key: "openai_model", label: "模型", type: "text", placeholder: "gpt-4.1-mini", isModel: true },
    ],
  },

  // ── Chinese providers (all OpenAI-compatible) ─────────
  {
    id: "doubao",
    name: "DouBaoSeed (豆包)",
    desc: "字节跳动火山引擎 · 豆包大模型，兼容 OpenAI 格式",
    backendType: "openai",
    defaults: { openai_base_url: "https://ark.cn-beijing.volces.com/api/v3" },
    fields: [
      { key: "openai_api_key", label: "API Key", type: "password", placeholder: "..." },
      { key: "openai_base_url", label: "Base URL", type: "text", placeholder: "https://ark.cn-beijing.volces.com/api/v3" },
      { key: "openai_model", label: "模型 (Endpoint ID)", type: "text", placeholder: "ep-xxxxxxxxxx", isModel: true },
    ],
  },
  {
    id: "zhipu",
    name: "智谱 GLM",
    desc: "智谱 AI · GLM 系列模型，兼容 OpenAI 格式",
    backendType: "openai",
    defaults: { openai_base_url: "https://open.bigmodel.cn/api/paas/v4" },
    fields: [
      { key: "openai_api_key", label: "API Key", type: "password", placeholder: "..." },
      { key: "openai_base_url", label: "Base URL", type: "text", placeholder: "https://open.bigmodel.cn/api/paas/v4" },
      { key: "openai_model", label: "模型", type: "text", placeholder: "glm-4-plus", isModel: true },
    ],
  },
  {
    id: "kimi",
    name: "Kimi (Moonshot)",
    desc: "月之暗面 · Kimi 模型，兼容 OpenAI 格式",
    backendType: "openai",
    defaults: { openai_base_url: "https://api.moonshot.cn/v1" },
    fields: [
      { key: "openai_api_key", label: "API Key", type: "password", placeholder: "sk-..." },
      { key: "openai_base_url", label: "Base URL", type: "text", placeholder: "https://api.moonshot.cn/v1" },
      { key: "openai_model", label: "模型", type: "text", placeholder: "moonshot-v1-auto", isModel: true },
    ],
  },
  {
    id: "minimax",
    name: "MiniMax",
    desc: "MiniMax · 大语言模型，兼容 OpenAI 格式",
    backendType: "openai",
    defaults: { openai_base_url: "https://api.minimax.chat/v1" },
    fields: [
      { key: "openai_api_key", label: "API Key", type: "password", placeholder: "..." },
      { key: "openai_base_url", label: "Base URL", type: "text", placeholder: "https://api.minimax.chat/v1" },
      { key: "openai_model", label: "模型", type: "text", placeholder: "MiniMax-Text-01", isModel: true },
    ],
  },
  {
    id: "modelscope",
    name: "ModelScope (阿里)",
    desc: "阿里云百炼 · DashScope 兼容模式",
    backendType: "openai",
    defaults: { openai_base_url: "https://dashscope.aliyuncs.com/compatible-mode/v1" },
    fields: [
      { key: "openai_api_key", label: "API Key", type: "password", placeholder: "sk-..." },
      { key: "openai_base_url", label: "Base URL", type: "text", placeholder: "https://dashscope.aliyuncs.com/compatible-mode/v1" },
      { key: "openai_model", label: "模型", type: "text", placeholder: "qwen-max", isModel: true },
    ],
  },

  // ── Aggregators ───────────────────────────────────────
  {
    id: "openrouter",
    name: "OpenRouter",
    desc: "API 聚合平台，可访问多家模型",
    backendType: "openai",
    defaults: { openai_base_url: "https://openrouter.ai/api/v1" },
    fields: [
      { key: "openai_api_key", label: "API Key", type: "password", placeholder: "sk-or-..." },
      { key: "openai_base_url", label: "Base URL", type: "text", placeholder: "https://openrouter.ai/api/v1" },
      { key: "openai_model", label: "模型", type: "text", placeholder: "anthropic/claude-sonnet-4", isModel: true },
    ],
  },

  // ── Self-hosted ───────────────────────────────────────
  {
    id: "self_hosted",
    name: "自托管 / 本地推理",
    desc: "本地或远程部署的 OpenAI 兼容推理服务",
    backendType: "self_hosted",
    defaults: {},
    fields: [
      { key: "self_hosted_base_url", label: "Base URL", type: "text", placeholder: "http://127.0.0.1:8001/v1" },
      { key: "self_hosted_model", label: "模型名称", type: "text", placeholder: "qwen3-vl-8b-instruct", isModel: true },
      { key: "self_hosted_api_key", label: "API Key", type: "password", placeholder: "可选" },
    ],
  },
];

/* ================================================================== *
 * TTS Presets                                                         *
 * ================================================================== */

declare const __LOCAL_TTS_ENABLED__: boolean;
const LOCAL_TTS_ENABLED: boolean = typeof __LOCAL_TTS_ENABLED__ !== "undefined" ? __LOCAL_TTS_ENABLED__ : true;

type TtsProvider = TtsSettings["ttsProvider"];

const TTS_ENGINES: { id: TtsProvider; name: string; desc: string; tag?: string }[] = [
  { id: "qwen_local", name: "本地 Qwen TTS", desc: "WebSocket 连接本地部署的 Qwen TTS 模型", tag: "低延迟" },
  { id: "qwen_realtime", name: "云端 Qwen Realtime", desc: "通过 API 调用云端 Qwen 语音服务" },
  { id: "windows_fallback", name: "系统语音", desc: "使用操作系统内置语音引擎，无需配置" },
];
const TTS_ENGINES_VISIBLE = LOCAL_TTS_ENABLED ? TTS_ENGINES : TTS_ENGINES.filter(e => e.id !== "qwen_local");

/* ================================================================== *
 * App Component                                                       *
 * ================================================================== */

type FieldStore = Record<string, string>;

/** Identify which preset matches the saved settings (best effort). */
function detectPreset(s: DesktopSettings): string {
  const backend = s.inference_backend;
  if (backend === "self_hosted") return "self_hosted";
  if (backend === "anthropic") {
    // If AWS keys present → Bedrock AKSK
    if (s.aws_access_key) return "bedrock_aksk";
    return "anthropic";
  }
  // backend === "openai" — match by base_url
  const url = (s.openai_base_url ?? "").toLowerCase();
  if (url.includes("volces.com") || url.includes("ark.cn")) return "doubao";
  if (url.includes("bigmodel.cn")) return "zhipu";
  if (url.includes("moonshot.cn")) return "kimi";
  if (url.includes("minimax.chat")) return "minimax";
  if (url.includes("dashscope.aliyuncs.com")) return "modelscope";
  if (url.includes("openrouter.ai")) return "openrouter";
  if (url.includes("bedrock") || url.includes("amazonaws.com")) return "bedrock_apikey";
  return "openai";
}

export function SettingsApp() {
  const [presetId, setPresetId] = useState("anthropic");
  const [fields, setFields] = useState<FieldStore>({});

  // TTS state
  const [engine, setEngine] = useState<TtsProvider>("qwen_local");
  const [localWsUrl, setLocalWsUrl] = useState("ws://127.0.0.1:9100");
  const [localModelPath, setLocalModelPath] = useState("");
  const [localProfile, setLocalProfile] = useState("default");
  const [profiles, setProfiles] = useState<string[]>([]);
  const [voiceId, setVoiceId] = useState("");
  const [cloudApiKey, setCloudApiKey] = useState("");
  const [statusConnected, setStatusConnected] = useState<boolean | null>(null);
  const [statusText, setStatusText] = useState("");

  // Shortcut state
  const [shortcuts, setShortcuts] = useState<ShortcutSettings>({
    screenCapture: "CommandOrControl+Shift+S",
    regionCapture: "CommandOrControl+Shift+R",
    showWindow: "CommandOrControl+Shift+A",
    voiceInput: "CommandOrControl+Shift+V",
  });

  // Model listing state
  const [availableModels, setAvailableModels] = useState<string[]>([]);
  const [modelListLoading, setModelListLoading] = useState(false);
  const [modelListError, setModelListError] = useState<string | null>(null);

  // ASR settings state
  const [asrProvider, setAsrProvider] = useState<AsrProvider>("dashscope");
  const [asrModel, setAsrModel] = useState("paraformer-realtime-v2");
  const [asrCloudApiKey, setAsrCloudApiKey] = useState("");
  const [asrModels, setAsrModels] = useState<string[]>([]);
  const [asrModelListLoading, setAsrModelListLoading] = useState(false);
  const [asrModelListError, setAsrModelListError] = useState<string | null>(null);

  const saveInference = useTemporaryLabel("保存配置", "已保存 ✓");
  const saveTts = useTemporaryLabel("保存", "已保存 ✓");
  const saveAsr = useTemporaryLabel("保存", "已保存 ✓");
  const saveShortcuts = useTemporaryLabel("保存快捷键", "已保存 ✓");
  const audition = useTemporaryLabel("试听", "播放中…", 3000);
  const replay = useTemporaryLabel("重播引导", "已重置 ✓");

  // Load on mount
  useEffect(() => {
    void api.getSettings().then((s: DesktopSettings) => {
      setPresetId(detectPreset(s));
      setFields({
        openai_api_key: s.openai_api_key ?? "",
        openai_base_url: s.openai_base_url ?? "",
        openai_model: s.openai_model ?? "",
        anthropic_api_key: s.anthropic_api_key ?? "",
        anthropic_model: s.anthropic_model ?? "",
        aws_access_key: s.aws_access_key ?? "",
        aws_secret_key: s.aws_secret_key ?? "",
        aws_region: s.aws_region ?? "",
        self_hosted_base_url: s.self_hosted_base_url ?? "",
        self_hosted_model: s.self_hosted_model ?? "",
        self_hosted_api_key: s.self_hosted_api_key ?? "",
      });
    });
    void api.getTtsSettings().then((s) => {
      setEngine(s.ttsProvider);
      setLocalWsUrl(s.ttsLocalWsUrl ?? "ws://127.0.0.1:9100");
      setLocalModelPath(s.ttsLocalModelPath ?? "");
      setLocalProfile(s.ttsLocalProfile ?? "default");
      if (s.ttsVoiceId) setVoiceId(s.ttsVoiceId);
      if (s.ttsCloudApiKey) setCloudApiKey(s.ttsCloudApiKey);
    });
    void api.getShortcuts().then(setShortcuts);
    void api.getAsrSettings().then((s) => {
      setAsrProvider(s.asrProvider);
      setAsrModel(s.asrModel);
      if (s.asrCloudApiKey) setAsrCloudApiKey(s.asrCloudApiKey);
    });
  }, []);

  const preset = PRESETS.find((p) => p.id === presetId) ?? PRESETS[0];

  const selectPreset = (id: string) => {
    const next = PRESETS.find((p) => p.id === id);
    if (!next) return;
    setPresetId(id);
    // Auto-fill defaults (don't overwrite existing values if present)
    setFields((prev) => {
      const patched = { ...prev };
      for (const [k, v] of Object.entries(next.defaults)) {
        if (!patched[k]) patched[k] = v;
      }
      return patched;
    });
  };

  const setField = (key: string, value: string) =>
    setFields((prev) => ({ ...prev, [key]: value }));

  // ── Save inference ──
  const handleSaveInference = () => {
    const patch: DesktopSettingsPatch = {
      inference_backend: preset.backendType,
    };
    // Always send all fields so Python agent has the latest
    for (const f of preset.fields) {
      (patch as Record<string, string>)[f.key] = (fields[f.key] ?? "").trim();
    }
    // Also send defaults that aren't editable fields (like pre-filled base_url)
    for (const [k, v] of Object.entries(preset.defaults)) {
      if (!(k in patch)) {
        (patch as Record<string, string>)[k] = (fields[k] ?? v ?? "").trim();
      }
    }
    api.updateSettings(patch);
    saveInference.flash();
  };

  // ── List models ──
  const handleListModels = () => {
    setModelListLoading(true);
    setModelListError(null);
    setAvailableModels([]);
    const req: ListModelsRequest = { backendType: preset.backendType };
    if (preset.backendType === "anthropic") {
      if (fields.aws_access_key) {
        req.awsAccessKey = fields.aws_access_key;
        req.awsSecretKey = fields.aws_secret_key;
        req.awsRegion = fields.aws_region || "us-east-1";
      } else {
        req.apiKey = fields.anthropic_api_key;
      }
    } else if (preset.backendType === "openai") {
      req.apiKey = fields.openai_api_key;
      req.baseUrl = fields.openai_base_url;
    } else if (preset.backendType === "self_hosted") {
      req.baseUrl = fields.self_hosted_base_url;
      req.apiKey = fields.self_hosted_api_key;
    }
    void api.listModels(req).then((result) => {
      setModelListLoading(false);
      if (result.ok) {
        setAvailableModels(result.models);
      } else {
        setModelListError(result.error ?? "查询失败");
      }
    });
  };

  // Reset model list when switching preset
  const selectPresetAndReset = (id: string) => {
    selectPreset(id);
    setAvailableModels([]);
    setModelListError(null);
  };

  // ── TTS handlers ──
  const handleSaveTts = () => {
    const patch: Partial<TtsSettings> = { ttsProvider: engine };
    if (engine === "qwen_local") {
      patch.ttsLocalWsUrl = localWsUrl;
      patch.ttsLocalModelPath = localModelPath;
      patch.ttsLocalProfile = localProfile;
    } else if (engine === "qwen_realtime") {
      if (voiceId) patch.ttsVoiceId = voiceId;
      if (cloudApiKey) patch.ttsCloudApiKey = cloudApiKey;
    }
    void api.updateTtsSettings(patch).then(() => saveTts.flash());
  };

  // Auto-trigger health check when switching to qwen_local
  useEffect(() => {
    if (engine === "qwen_local") {
      handleHealthCheck();
    }
  }, [engine]); // eslint-disable-line react-hooks/exhaustive-deps

  const handleHealthCheck = () => {
    setStatusConnected(null);
    setStatusText("检测中…");
    void api.ttsHealthCheck().then((result) => {
      if (result.connected) {
        const info = [result.model, result.device].filter(Boolean).join(" · ");
        setStatusConnected(true);
        setStatusText(`已连接${info ? ` · ${info}` : ""}`);
        if (result.profiles.length > 0) setProfiles(result.profiles);
        void api.getTtsSettings().then((s) => setLocalProfile(s.ttsLocalProfile));
      } else {
        setStatusConnected(false);
        setStatusText("无法连接");
      }
    });
  };

  const handleAudition = () => {
    const currentTts: Partial<TtsSettings> = { ttsProvider: engine };
    if (engine === "qwen_local") {
      currentTts.ttsLocalWsUrl = localWsUrl;
      currentTts.ttsLocalProfile = localProfile;
    } else if (engine === "qwen_realtime") {
      if (voiceId) currentTts.ttsVoiceId = voiceId;
      if (cloudApiKey) currentTts.ttsCloudApiKey = cloudApiKey;
    }
    api.ttsAudition("晚上好，我来陪你了。", currentTts);
    audition.flash();
  };

  // ── ASR handlers ──
  const handleSaveAsr = () => {
    const patch: Partial<AsrSettings> = {
      asrProvider: asrProvider,
      asrModel: asrModel,
    };
    if (asrProvider === "dashscope" && asrCloudApiKey) {
      patch.asrCloudApiKey = asrCloudApiKey;
    }
    void api.updateAsrSettings(patch).then(() => saveAsr.flash());
  };

  const handleListAsrModels = () => {
    const key = asrCloudApiKey || cloudApiKey;
    if (!key) {
      setAsrModelListError("请先输入 API Key");
      return;
    }
    setAsrModelListLoading(true);
    setAsrModelListError(null);
    setAsrModels([]);
    void api.listAsrModels(key).then((result) => {
      setAsrModelListLoading(false);
      if (result.ok) {
        setAsrModels(result.models);
      } else {
        setAsrModelListError(result.error ?? "查询失败");
      }
    });
  };

  const handleSaveShortcuts = () => {
    void api.updateShortcuts(shortcuts).then((s) => {
      setShortcuts(s);
      saveShortcuts.flash();
    });
  };

  const handleReplay = () => {
    void api.resetOnboarding().then(() => replay.flash());
  };

  return (
    <div className="settings-page">
      <div className="settings-scroll">
        {/* ── Header ── */}
        <header className="page-header">
          <div className="header-brand">
            <span className="brand-dot" />
            <h1 className="brand-title">Awa Subaru</h1>
          </div>
          <p className="header-subtitle">桌面伴侣 · 设置</p>
        </header>

        {/* ══════════ Inference ══════════ */}
        <section className="config-section">
          <div className="section-head">
            <h2 className="section-title">推理后端</h2>
            <p className="section-desc">选择驱动对话的 AI 模型服务</p>
          </div>

          <div className="preset-grid">
            {PRESETS.map((p) => (
              <button
                key={p.id}
                className={`preset-chip${presetId === p.id ? " active" : ""}`}
                onClick={() => selectPresetAndReset(p.id)}
              >
                {p.name}
                {p.tag && <span className="chip-tag">{p.tag}</span>}
              </button>
            ))}
          </div>

          <div className="provider-config animate-in" key={preset.id}>
            <p className="provider-desc">{preset.desc}</p>
            <div className="config-fields">
              {preset.fields.map((f) => (
                <label className="field" key={f.key}>
                  <span className="field-label">{f.label}</span>
                  {f.isModel && availableModels.length > 0 ? (
                    <select
                      className="text-input"
                      value={fields[f.key as string] ?? ""}
                      onChange={(e) => setField(f.key as string, e.target.value)}
                    >
                      <option value="">选择模型…</option>
                      {availableModels.map((m) => (
                        <option key={m} value={m}>{m}</option>
                      ))}
                    </select>
                  ) : (
                    <input
                      type={f.type}
                      className="text-input"
                      value={fields[f.key as string] ?? ""}
                      onChange={(e) => setField(f.key as string, e.target.value)}
                      placeholder={f.placeholder}
                    />
                  )}
                  {f.isModel && (
                    <div className="model-query-row">
                      <button
                        className="btn-outline"
                        type="button"
                        disabled={modelListLoading}
                        onClick={(e) => { e.preventDefault(); handleListModels(); }}
                      >
                        {modelListLoading ? "查询中…" : "查询可用模型"}
                      </button>
                      {modelListError && (
                        <span className="model-query-error">{modelListError}</span>
                      )}
                      {!modelListError && availableModels.length > 0 && (
                        <span className="model-query-count">{availableModels.length} 个模型</span>
                      )}
                    </div>
                  )}
                  {f.hint && <span className="field-hint">{f.hint}</span>}
                </label>
              ))}
            </div>
          </div>

          <div className="section-actions">
            <button className="btn-save" disabled={saveInference.disabled} onClick={handleSaveInference}>
              {saveInference.label}
            </button>
          </div>
        </section>

        <hr className="section-divider" />

        {/* ══════════ TTS ══════════ */}
        <section className="config-section">
          <div className="section-head">
            <h2 className="section-title">语音合成</h2>
            <p className="section-desc">选择文字转语音引擎</p>
          </div>

          <div className="preset-grid">
            {TTS_ENGINES_VISIBLE.map((e) => (
              <button
                key={e.id}
                className={`preset-chip${engine === e.id ? " active" : ""}`}
                onClick={() => setEngine(e.id)}
              >
                {e.name}
                {e.tag && <span className="chip-tag">{e.tag}</span>}
              </button>
            ))}
          </div>

          <div className="provider-config animate-in" key={engine}>
            <p className="provider-desc">
              {TTS_ENGINES_VISIBLE.find((e) => e.id === engine)?.desc ?? TTS_ENGINES.find((e) => e.id === engine)?.desc}
            </p>

            {engine === "qwen_local" && (
              <div className="config-fields">
                <label className="field">
                  <span className="field-label">模型路径</span>
                  <input type="text" className="text-input" value={localModelPath}
                    onChange={(e) => setLocalModelPath(e.target.value)} placeholder="Qwen3-TTS 权重文件夹路径" />
                  <span className="field-hint">下载 Qwen3-TTS-12Hz-1.7B-Base 后填入文件夹路径</span>
                </label>
                <label className="field">
                  <span className="field-label">WebSocket URL</span>
                  <input type="text" className="text-input" value={localWsUrl}
                    onChange={(e) => setLocalWsUrl(e.target.value)} placeholder="ws://127.0.0.1:9100" />
                </label>
                <label className="field">
                  <span className="field-label">语音配置 (Profile)</span>
                  <select className="text-input" value={localProfile}
                    onChange={(e) => setLocalProfile(e.target.value)}>
                    {profiles.length === 0
                      ? <option value={localProfile}>{localProfile}</option>
                      : profiles.map((p) => <option key={p} value={p}>{p}</option>)}
                  </select>
                </label>
                <div className="health-row">
                  <button className="btn-outline" onClick={handleHealthCheck}>连接检测</button>
                  {statusText && (
                    <span className="status-badge">
                      <span className={`status-pip${statusConnected === true ? " ok" : statusConnected === false ? " fail" : ""}`} />
                      <span className="status-label">{statusText}</span>
                    </span>
                  )}
                </div>

                {/* Setup guide: only shown when not connected */}
                {statusConnected === false && (
                  <div className="dep-check-section">
                    <span className="field-label">启动指引</span>
                    <p className="dep-remote-hint">
                      TTS 服务未连接。请在安装了 PyTorch + qwen_tts 的环境中启动服务：
                    </p>
                    <pre className="dep-command">
                      python -m tts_server --model-path /path/to/Qwen3-TTS{"\n"}  --port 9100 --backend vllm_direct
                    </pre>
                    <p className="dep-remote-hint">
                      支持 conda / venv / 系统 Python，只需确保该环境有 torch 和 qwen_tts。
                      服务可运行在本机或远程服务器（修改上方 WebSocket URL 指向远程地址）。
                    </p>
                  </div>
                )}
              </div>
            )}

            {engine === "qwen_realtime" && (
              <div className="config-fields">
                <label className="field">
                  <span className="field-label">Model</span>
                  <input type="text" className="text-input" value="qwen3-tts-vc-realtime-2026-01-15" readOnly />
                </label>
                <label className="field">
                  <span className="field-label">Voice ID</span>
                  <input type="text" className="text-input" value={voiceId}
                    onChange={(e) => setVoiceId(e.target.value)} placeholder="voice-id" />
                </label>
                <label className="field">
                  <span className="field-label">API Key</span>
                  <input type="password" className="text-input" value={cloudApiKey}
                    onChange={(e) => setCloudApiKey(e.target.value)} placeholder="可选" />
                </label>
              </div>
            )}
          </div>

          <div className="section-actions">
            <button className="btn-save" disabled={saveTts.disabled} onClick={handleSaveTts}>{saveTts.label}</button>
            <button className="btn-ghost" disabled={audition.disabled} onClick={handleAudition}>{audition.label}</button>
          </div>
        </section>

        <hr className="section-divider" />

        {/* ══════════ ASR ══════════ */}
        <section className="config-section">
          <div className="section-head">
            <h2 className="section-title">语音识别</h2>
            <p className="section-desc">选择语音转文字引擎</p>
          </div>

          <div className="preset-grid">
            {([
              { id: "dashscope" as const, name: "百炼 Paraformer", desc: "阿里百炼语音识别，支持中日英" },
              { id: "openai" as const, name: "OpenAI Whisper", desc: "OpenAI 语音识别 API" },
              { id: "disabled" as const, name: "禁用", desc: "不启用语音识别" },
            ] as const).map((opt) => (
              <button
                key={opt.id}
                className={`preset-chip${asrProvider === opt.id ? " active" : ""}`}
                onClick={() => setAsrProvider(opt.id)}
              >
                {opt.name}
              </button>
            ))}
          </div>

          {asrProvider === "dashscope" && (
            <div className="provider-config animate-in" key="asr-dashscope">
              <p className="provider-desc">阿里百炼语音识别，支持中日英</p>
              <div className="config-fields">
                <label className="field">
                  <span className="field-label">API Key</span>
                  <input
                    type="password"
                    className="text-input"
                    placeholder="留空则复用语音合成的 API Key"
                    value={asrCloudApiKey}
                    onChange={(e) => setAsrCloudApiKey(e.target.value)}
                  />
                </label>
                <label className="field">
                  <span className="field-label">模型</span>
                  {asrModels.length > 0 ? (
                    <select className="text-input" value={asrModel} onChange={(e) => setAsrModel(e.target.value)}>
                      {asrModels.map((m) => (
                        <option key={m} value={m}>{m}</option>
                      ))}
                    </select>
                  ) : (
                    <input
                      type="text"
                      className="text-input"
                      value={asrModel}
                      onChange={(e) => setAsrModel(e.target.value)}
                    />
                  )}
                  <div className="model-query-row">
                    <button
                      className="btn-outline"
                      type="button"
                      disabled={asrModelListLoading}
                      onClick={(e) => { e.preventDefault(); handleListAsrModels(); }}
                    >
                      {asrModelListLoading ? "查询中…" : "查询可用模型"}
                    </button>
                    {asrModelListError && (
                      <span className="model-query-error">{asrModelListError}</span>
                    )}
                    {!asrModelListError && asrModels.length > 0 && (
                      <span className="model-query-count">{asrModels.length} 个模型</span>
                    )}
                  </div>
                </label>
              </div>
            </div>
          )}

          {asrProvider === "openai" && (
            <div className="provider-config animate-in" key="asr-openai">
              <p className="provider-desc">使用推理后端配置的 OpenAI API Key</p>
              <div className="config-fields">
                <label className="field">
                  <span className="field-label">模型</span>
                  <input
                    type="text"
                    className="text-input"
                    value={asrModel}
                    onChange={(e) => setAsrModel(e.target.value)}
                    placeholder="gpt-4o-mini-transcribe"
                  />
                </label>
              </div>
            </div>
          )}

          {asrProvider === "disabled" && (
            <div className="provider-config animate-in" key="asr-disabled">
              <p className="provider-desc">语音识别已禁用</p>
            </div>
          )}

          <div className="section-actions">
            <button className="btn-save" disabled={saveAsr.disabled} onClick={handleSaveAsr}>
              {saveAsr.label}
            </button>
          </div>
        </section>

        <hr className="section-divider" />

        {/* ══════════ Shortcuts ══════════ */}
        <section className="config-section">
          <div className="section-head">
            <h2 className="section-title">快捷键</h2>
            <p className="section-desc">全局键盘快捷键（修改后需保存生效）</p>
          </div>

          <div className="provider-config">
            <div className="config-fields">
              <ShortcutField
                label="全屏截图"
                value={shortcuts.screenCapture}
                onChange={(v) => setShortcuts((s) => ({ ...s, screenCapture: v }))}
              />
              <ShortcutField
                label="区域截图"
                value={shortcuts.regionCapture}
                onChange={(v) => setShortcuts((s) => ({ ...s, regionCapture: v }))}
              />
              <ShortcutField
                label="显示窗口"
                value={shortcuts.showWindow}
                onChange={(v) => setShortcuts((s) => ({ ...s, showWindow: v }))}
              />
              <ShortcutField
                label="语音输入"
                value={shortcuts.voiceInput}
                onChange={(v) => setShortcuts((s) => ({ ...s, voiceInput: v }))}
              />
            </div>
          </div>

          <div className="section-actions">
            <button className="btn-save" disabled={saveShortcuts.disabled} onClick={handleSaveShortcuts}>
              {saveShortcuts.label}
            </button>
          </div>
        </section>

        {/* ── Footer ── */}
        <footer className="page-footer">
          <div className="footer-actions">
            <button className="btn-ghost footer-action" disabled={replay.disabled} onClick={handleReplay}>
              {replay.label}
            </button>
            <button className="btn-ghost footer-action" onClick={() => api.openMemoryDashboard()}>
              Memory Dashboard
            </button>
          </div>
          <span className="footer-copy">Awa Subaru Companion &middot; Electron + React</span>
        </footer>
      </div>
    </div>
  );
}

/* ================================================================== *
 * ShortcutField — inline keyboard shortcut recorder                   *
 * ================================================================== */

function ShortcutField({
  label,
  value,
  onChange,
}: {
  label: string;
  value: string;
  onChange: (v: string) => void;
}) {
  const [recording, setRecording] = useState(false);
  const inputRef = useRef<HTMLDivElement>(null);

  const displayValue = acceleratorToDisplay(value);

  const handleKeyDown = useCallback(
    (e: React.KeyboardEvent) => {
      if (!recording) return;
      e.preventDefault();
      e.stopPropagation();

      // Ignore lone modifier presses
      if (["Control", "Shift", "Alt", "Meta"].includes(e.key)) return;

      const parts: string[] = [];
      if (e.metaKey || e.ctrlKey) parts.push("CommandOrControl");
      if (e.altKey) parts.push("Alt");
      if (e.shiftKey) parts.push("Shift");

      // Map key to Electron accelerator format
      let key = e.key;
      if (key === " ") key = "Space";
      else if (key.length === 1) key = key.toUpperCase();
      else if (key === "ArrowUp") key = "Up";
      else if (key === "ArrowDown") key = "Down";
      else if (key === "ArrowLeft") key = "Left";
      else if (key === "ArrowRight") key = "Right";
      else if (key === "Escape") {
        // Cancel recording on Escape
        setRecording(false);
        return;
      }

      parts.push(key);
      onChange(parts.join("+"));
      setRecording(false);
    },
    [recording, onChange]
  );

  return (
    <div className="shortcut-field">
      <span className="field-label">{label}</span>
      <div
        ref={inputRef}
        className={`shortcut-input${recording ? " recording" : ""}`}
        tabIndex={0}
        onClick={() => setRecording(true)}
        onBlur={() => setRecording(false)}
        onKeyDown={handleKeyDown}
      >
        {recording ? (
          <span className="shortcut-recording">按下快捷键…</span>
        ) : (
          <span className="shortcut-keys">{displayValue}</span>
        )}
      </div>
    </div>
  );
}

/** Convert Electron accelerator string to display-friendly format. */
function acceleratorToDisplay(accel: string): string {
  const isMac = navigator.platform.includes("Mac");
  return accel
    .replace(/CommandOrControl/g, isMac ? "⌘" : "Ctrl")
    .replace(/Command/g, "⌘")
    .replace(/Control/g, "Ctrl")
    .replace(/Shift/g, isMac ? "⇧" : "Shift")
    .replace(/Alt/g, isMac ? "⌥" : "Alt")
    .replace(/\+/g, " + ");
}
