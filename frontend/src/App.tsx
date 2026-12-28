import { useCallback, useEffect, useState } from "react";
import { api, apiBlob, getAdminKey, setAdminKey } from "./api";
import { dict, Lang } from "./i18n";

type Page =
  | "dashboard" | "chat" | "image" | "video" | "accounts" | "scheduler"
  | "tasks" | "media" | "apiKeys" | "apiTest" | "browser" | "logs" | "settings";

const NAV: { id: Page; icon: string }[] = [
  { id: "dashboard", icon: "▦" }, { id: "chat", icon: "💬" }, { id: "image", icon: "🖼" },
  { id: "video", icon: "🎬" }, { id: "accounts", icon: "👥" }, { id: "scheduler", icon: "⚙" },
  { id: "tasks", icon: "☰" }, { id: "media", icon: "🗂" }, { id: "apiKeys", icon: "🔑" },
  { id: "apiTest", icon: "🧪" }, { id: "browser", icon: "🌐" }, { id: "logs", icon: "📜" },
  { id: "settings", icon: "⚒" },
];

function useFetch<T>(path: string, deps: unknown[] = []) {
  const [data, setData] = useState<T | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const reload = useCallback(() => {
    setLoading(true);
    setError("");
    api<T>(path)
      .then(setData)
      .catch((e) => setError(e.message || String(e)))
      .finally(() => setLoading(false));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [path, ...deps]);
  useEffect(reload, [reload]);
  return { data, loading, error, reload };
}

const inputCls = "w-full rounded-lg border border-line bg-ink px-3 py-2 text-sm text-slate-100 placeholder:text-slate-500";
const btnCls = "rounded-lg bg-accent px-4 py-2 text-sm font-medium text-white hover:bg-green-600 disabled:opacity-50";
const ghostCls = "rounded-lg border border-line bg-panel2 px-3 py-1.5 text-sm text-slate-200 hover:border-accent disabled:opacity-50";
const cardCls = "rounded-2xl border border-line bg-panel p-5 shadow";

function StateBox({ loading, error, empty, t, onRetry }: any) {
  if (loading) return <div className="py-10 text-center text-slate-400">{t.loading}</div>;
  if (error)
    return (
      <div className="py-10 text-center">
        <p className="text-red-400">{t.error}：{error}</p>
        <button className={`${ghostCls} mt-3`} onClick={onRetry}>{t.retry}</button>
      </div>
    );
  if (empty) return <div className="py-10 text-center text-slate-500">{t.empty}</div>;
  return null;
}

function statusBadge(status: string) {
  const color =
    status === "succeeded" || status === "ok" ? "bg-green-500/15 text-green-400"
    : status === "failed" || status === "error" ? "bg-red-500/15 text-red-400"
    : status === "running" ? "bg-blue-500/15 text-blue-400"
    : "bg-slate-500/15 text-slate-300";
  return <span className={`rounded-full px-2 py-0.5 text-xs ${color}`}>{status}</span>;
}

export default function App() {
  const [lang, setLang] = useState<Lang>((localStorage.getItem("musebridge_lang") as Lang) || "zh");
  const t = dict[lang];
  const [authed, setAuthed] = useState(!!getAdminKey());
  const [page, setPage] = useState<Page>("dashboard");
  const [toast, setToast] = useState("");
  const [updateInfo, setUpdateInfo] = useState<any>(null);
  const [updating, setUpdating] = useState(false);
  useEffect(() => {
    if (!authed) return;
    api<any>("/admin/update/check").then((r) => {
      if (r?.has_update) setUpdateInfo(r);
    }).catch(() => undefined);
  }, [authed]);

  const notify = (msg: string) => {
    setToast(msg);
    setTimeout(() => setToast(""), 3500);
  };
  const switchLang = (l: Lang) => {
    setLang(l);
    localStorage.setItem("musebridge_lang", l);
    api("/admin/settings/language", {
      method: "PUT",
      body: JSON.stringify({ value: l === "zh" ? "zh-CN" : "en" }),
    }).catch(() => undefined);
  };

  if (!authed) return <Login t={t} onOk={() => setAuthed(true)} />;

  return (
    <div className="flex min-h-screen bg-ink">
      <aside className="fixed inset-y-0 left-0 flex w-56 flex-col border-r border-line bg-panel max-md:w-16">
        <div className="border-b border-line px-5 py-5">
          <div className="text-lg font-bold text-white max-md:hidden">{t.appName}</div>
          <div className="mt-1 flex items-center gap-2 text-xs text-green-400">
            <span className="h-2 w-2 rounded-full bg-green-400" />
            <span className="max-md:hidden">{t.serviceOk}</span>
          </div>
        </div>
        <nav className="flex-1 overflow-y-auto p-3">
          {NAV.map((item) => (
            <button
              key={item.id}
              onClick={() => setPage(item.id)}
              className={`mb-1 flex w-full items-center gap-3 rounded-xl px-3 py-2.5 text-left text-sm ${
                page === item.id ? "bg-accent/15 font-medium text-green-300" : "text-slate-300 hover:bg-panel2"
              }`}
            >
              <span>{item.icon}</span>
              <span className="max-md:hidden">{t[item.id]}</span>
            </button>
          ))}
        </nav>
        <div className="border-t border-line p-3">
          <div className="mb-2 flex gap-2 max-md:flex-col">
            <button className={ghostCls} onClick={() => switchLang("zh")}>中文</button>
            <button className={ghostCls} onClick={() => switchLang("en")}>EN</button>
          </div>
          <button
            className={`${ghostCls} w-full`}
            onClick={() => { setAdminKey(""); setAuthed(false); }}
          >
            {t.logout}
          </button>
        </div>
      </aside>

      <main className="ml-56 flex-1 p-6 max-md:ml-16 max-md:p-4">
        <h1 className="mb-5 text-2xl font-bold text-white">{t[page]}</h1>
        {page === "dashboard" && <Dashboard t={t} go={setPage} />}
        {(page === "chat" || page === "image" || page === "video") && (
          <GeneratePage t={t} kind={page} notify={notify} />
        )}
        {page === "accounts" && <Accounts t={t} notify={notify} />}
        {page === "scheduler" && <Scheduler t={t} notify={notify} />}
        {page === "tasks" && <Tasks t={t} notify={notify} />}
        {page === "media" && <Media t={t} notify={notify} />}
        {page === "apiKeys" && <ApiKeys t={t} notify={notify} />}
        {page === "apiTest" && <ApiTest t={t} notify={notify} />}
        {page === "browser" && <BrowserPage t={t} notify={notify} />}
        {page === "logs" && <Logs t={t} notify={notify} />}
        {page === "settings" && <SettingsPage t={t} notify={notify} lang={lang} switchLang={switchLang} />}
      </main>

      {updateInfo && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/60 p-4">
          <div className="w-full max-w-md rounded-2xl border border-line bg-panel p-6 shadow-2xl">
            <h3 className="text-lg font-bold text-white">发现新版本 v{updateInfo.version}</h3>
            <p className="mt-2 text-sm text-slate-400">
              当前版本 v{updateInfo.current_version}，升级不会覆盖账号、数据库和媒体。
            </p>
            {updateInfo.notes && (
              <pre className="mt-3 max-h-32 overflow-auto whitespace-pre-wrap rounded-xl bg-ink p-3 text-xs text-slate-300">{updateInfo.notes}</pre>
            )}
            <div className="mt-5 flex gap-2">
              <button className={btnCls} disabled={updating} onClick={async () => {
                setUpdating(true);
                try {
                  const r = await api<any>("/admin/update/apply", { method: "POST" });
                  notify(r.message || "安装程序已启动");
                  setUpdateInfo(null);
                } catch (e: any) { notify(String(e?.message || e)); }
                setUpdating(false);
              }}>{updating ? "下载中…" : "立即升级"}</button>
              <button className={ghostCls} onClick={() => setUpdateInfo(null)}>稍后再说</button>
            </div>
          </div>
        </div>
      )}

      {toast && (
        <div className="fixed bottom-6 right-6 z-50 rounded-xl border border-accent/40 bg-panel2 px-4 py-3 text-sm text-green-200 shadow-xl">
          {toast}
        </div>
      )}
    </div>
  );
}

function Login({ t, onOk }: any) {
  const [key, setKey] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const submit = async () => {
    setBusy(true);
    setError("");
    setAdminKey(key.trim());
    try {
      await api("/admin/status");
      onOk();
    } catch (e: any) {
      setAdminKey("");
      setError(e.message || "登录失败");
    } finally {
      setBusy(false);
    }
  };
  return (
    <div className="flex min-h-screen items-center justify-center bg-ink p-4">
      <div className={`${cardCls} w-full max-w-md`}>
        <h1 className="mb-2 text-xl font-bold text-white">{t.appName}</h1>
        <h2 className="mb-3 text-slate-300">{t.loginTitle}</h2>
        <p className="mb-4 text-sm text-slate-400">{t.loginHint}</p>
        <input
          className={inputCls}
          type="password"
          value={key}
          onChange={(e) => setKey(e.target.value)}
          onKeyDown={(e) => e.key === "Enter" && submit()}
          placeholder="mbk_..."
        />
        {error && <p className="mt-3 text-sm text-red-400">{error}</p>}
        <button className={`${btnCls} mt-4 w-full`} disabled={busy || !key.trim()} onClick={submit}>
          {t.login}
        </button>
      </div>
    </div>
  );
}

function Dashboard({ t, go }: any) {
  const { data, loading, error, reload } = useFetch<any>("/admin/dashboard");
  const status = useFetch<any>("/admin/status");
  if (loading || error || !data)
    return <StateBox loading={loading} error={error} t={t} onRetry={reload} />;
  const cards = [
    [t.serviceOk, status.data ? `v${status.data.version}` : "-"],
    [t.accountsTotal, data.accounts_total],
    [t.accountsOk, data.accounts_ok],
    [t.accountsError, data.accounts_error],
    [t.accountsAvailable, data.accounts_available],
    [t.tasksToday, data.tasks_today],
    [t.tasksRunning, `${data.tasks_running} / ${data.tasks_queued} queued`],
    [t.imageStats, `${data.image_succeeded}/${data.image_tasks}`],
    [t.videoStats, `${data.video_succeeded}/${data.video_tasks}`],
  ];
  return (
    <div>
      <div className="mb-4 flex justify-end">
        <button className={ghostCls} onClick={reload}>{t.refresh}</button>
      </div>
      <div className="grid grid-cols-3 gap-4 max-lg:grid-cols-2 max-sm:grid-cols-1">
        {cards.map(([label, value]) => (
          <div key={label as string} className={cardCls}>
            <div className="text-sm text-slate-400">{label}</div>
            <div className="mt-2 text-3xl font-bold text-white">{value}</div>
          </div>
        ))}
      </div>
      <div className="mt-6 grid grid-cols-2 gap-4 max-lg:grid-cols-1">
        <div className={cardCls}>
          <div className="mb-3 flex items-center justify-between">
            <h3 className="font-semibold text-white">{t.recentTasks}</h3>
            <button className={ghostCls} onClick={() => go("tasks")}>{t.tasks}</button>
          </div>
          {data.recent_tasks.length === 0 ? (
            <p className="text-slate-500">{t.empty}</p>
          ) : (
            data.recent_tasks.map((task: any) => (
              <div key={task.id} className="flex items-center justify-between border-b border-line/50 py-2 text-sm">
                <span className="text-slate-300">{task.kind} · {task.id.slice(0, 14)}…</span>
                {statusBadge(task.status)}
              </div>
            ))
          )}
        </div>
        <div className={cardCls}>
          <div className="mb-3 flex items-center justify-between">
            <h3 className="font-semibold text-white">{t.recentLogs}</h3>
            <button className={ghostCls} onClick={() => go("logs")}>{t.logs}</button>
          </div>
          {data.recent_logs.length === 0 ? (
            <p className="text-slate-500">{t.empty}</p>
          ) : (
            data.recent_logs.map((log: any) => (
              <div key={log.id} className="border-b border-line/50 py-2 text-sm text-slate-300">
                <span className="mr-2 text-xs text-slate-500">{log.level}</span>
                {log.message}
              </div>
            ))
          )}
        </div>
      </div>
    </div>
  );
}

function GeneratePage({ t, kind, notify }: any) {
  const [prompt, setPrompt] = useState("");
  const [busy, setBusy] = useState(false);
  const [result, setResult] = useState("");
  const models = useFetch<any>("/v1/models");
  const modelId = kind === "chat" ? "muse-spark" : kind === "image" ? "muse-image" : "muse-video";
  const submit = async () => {
    setBusy(true);
    setResult("");
    try {
      const task = await api<any>("/v1/tasks", {
        method: "POST",
        body: JSON.stringify({ kind, prompt, model_id: modelId }),
      });
      setResult(`${t.taskCreated}：${task.id}（${task.status}）`);
      notify(t.taskCreated);
      setPrompt("");
    } catch (e: any) {
      setResult(`${t.error}：${e.message}`);
    } finally {
      setBusy(false);
    }
  };
  return (
    <div className={`${cardCls} max-w-3xl`}>
      <p className="mb-4 rounded-xl border border-amber-500/30 bg-amber-500/10 px-4 py-3 text-sm text-amber-200">
        {t.enginePending}
      </p>
      <label className="mb-2 block text-sm text-slate-400">
        Model: {modelId}
        {models.data ? ` · ${models.data.data.map((m: any) => m.id).join(", ")}` : ""}
      </label>
      <textarea
        className={`${inputCls} min-h-32`}
        value={prompt}
        onChange={(e) => setPrompt(e.target.value)}
        placeholder={t.prompt}
      />
      <button className={`${btnCls} mt-4`} disabled={busy || !prompt.trim()} onClick={submit}>
        {t.createTask}
      </button>
      {result && <p className="mt-4 break-all text-sm text-slate-200">{result}</p>}
    </div>
  );
}

function Accounts({ t, notify }: any) {
  const { data, loading, error, reload } = useFetch<any>("/admin/accounts");
  const [selected, setSelected] = useState<Set<string>>(new Set());
  const [label, setLabel] = useState("");
  const [cookieText, setCookieText] = useState("");
  const [importText, setImportText] = useState("");
  const [editing, setEditing] = useState<any>(null);
  const [proxyEdit, setProxyEdit] = useState<any>(null);

  const parseCookies = (text: string) => {
    const cookies: Record<string, string> = {};
    text.split(";").forEach((part) => {
      const i = part.indexOf("=");
      if (i > 0) cookies[part.slice(0, i).trim()] = part.slice(i + 1).trim();
    });
    return cookies;
  };
  const act = async (fn: () => Promise<any>, msg: string) => {
    try {
      const r = await fn();
      notify(r?.message || msg);
      reload();
    } catch (e: any) {
      notify(`${t.error}：${e.message}`);
    }
  };
  const batch = (action: string) =>
    act(() => api("/admin/accounts/batch", {
      method: "POST",
      body: JSON.stringify({ account_ids: [...selected], action }),
    }), action);

  if (loading || error || !data)
    return <StateBox loading={loading} error={error} t={t} onRetry={reload} />;
  const accounts = data.accounts;
  return (
    <div className="space-y-5">
      <div className="grid grid-cols-2 gap-4 max-lg:grid-cols-1">
        <div className={cardCls}>
          <h3 className="mb-3 font-semibold text-white">{t.importAccount}</h3>
          <input className={`${inputCls} mb-2`} value={label} onChange={(e) => setLabel(e.target.value)} placeholder="标签" />
          <textarea className={`${inputCls} min-h-20`} value={cookieText} onChange={(e) => setCookieText(e.target.value)}
            placeholder="hatch_sess=...; other=..." />
          <button className={`${btnCls} mt-3`} disabled={!cookieText.trim()}
            onClick={() => act(async () => {
              await api("/admin/accounts", { method: "POST",
                body: JSON.stringify({ label, cookies: parseCookies(cookieText) }) });
              setLabel(""); setCookieText("");
            }, t.importAccount)}>
            {t.importAccount}
          </button>
        </div>
        <div className={cardCls}>
          <h3 className="mb-3 font-semibold text-white">{t.batchImport}</h3>
          <textarea className={`${inputCls} min-h-28`} value={importText} onChange={(e) => setImportText(e.target.value)}
            placeholder={"标签1 | hatch_sess=...\n标签2 | hatch_sess=..."} />
          <button className={`${btnCls} mt-3`} disabled={!importText.trim()}
            onClick={() => act(async () => {
              const r = await api<any>("/admin/accounts/import", { method: "POST",
                body: JSON.stringify({ text: importText }) });
              setImportText("");
              return { message: `added ${r.added.length}, errors ${r.errors.length}` };
            }, t.batchImport)}>
            {t.batchImport}
          </button>
        </div>
      </div>

      <div className={cardCls}>
        <div className="mb-4 flex flex-wrap gap-2">
          <button className={ghostCls} onClick={reload}>{t.refresh}</button>
          <button className={ghostCls} disabled={!selected.size} onClick={() => batch("enable")}>{t.batchEnable}</button>
          <button className={ghostCls} disabled={!selected.size} onClick={() => batch("disable")}>{t.batchDisable}</button>
          <button className={ghostCls} disabled={!selected.size} onClick={() => batch("test")}>{t.batchTest}</button>
          <button className={ghostCls} disabled={!selected.size}
            onClick={() => window.confirm(t.batchDelete + "?") && batch("delete")}>{t.batchDelete}</button>
        </div>
        {accounts.length === 0 ? (
          <StateBox empty t={t} />
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-left text-sm">
              <thead className="text-slate-400">
                <tr>
                  <th className="py-2"></th><th>标签</th><th>{t.session}</th><th>{t.quota}</th>
                  <th>{t.proxy}</th><th>{t.status}</th><th>操作</th>
                </tr>
              </thead>
              <tbody>
                {accounts.map((a: any) => (
                  <tr key={a.id} className="border-t border-line/60">
                    <td className="py-3">
                      <input type="checkbox" checked={selected.has(a.id)}
                        onChange={(e) => {
                          const next = new Set(selected);
                          e.target.checked ? next.add(a.id) : next.delete(a.id);
                          setSelected(next);
                        }} />
                    </td>
                    <td className="text-white">{a.label}<div className="text-xs text-slate-500">{a.id}</div></td>
                    <td>{a.essential_ok ? "✓ hatch_sess" : "✗ 缺核心 Cookie"}
                      <div className="text-xs text-slate-500">{a.cookie_names.join(", ")}</div></td>
                    <td>{a.quota ? `${a.quota.plan || "-"} · ${a.quota.weekly_used_pct ?? "-"}%` : "未查询"}</td>
                    <td>{a.proxy ? `${a.proxy.server} (${a.proxy.status})` : "直连"}</td>
                    <td>{statusBadge(a.ok === null ? "unknown" : a.ok ? "ok" : "error")}
                      <span className="ml-2 text-xs text-slate-400">{a.enabled ? t.enabled : t.disabled}</span></td>
                    <td>
                      <div className="flex flex-wrap gap-1">
                        <button className={ghostCls} onClick={() =>
                          act(() => api(`/admin/accounts/${a.id}/test`, { method: "POST" }), t.test)}>{t.test}</button>
                        <button className={ghostCls} onClick={() => setEditing({ ...a })}>{t.edit}</button>
                        <button className={ghostCls} onClick={() => setProxyEdit({
                          id: a.id, server: a.proxy?.server || "", username: a.proxy?.username || "", password: "",
                        })}>{t.proxy}</button>
                        <button className={ghostCls} onClick={() =>
                          act(() => api(`/admin/accounts/${a.id}`, { method: "PATCH",
                            body: JSON.stringify({ enabled: !a.enabled }) }), t.save)}>
                          {a.enabled ? t.disabled : t.enabled}
                        </button>
                        <button className={ghostCls} onClick={() =>
                          window.confirm(t.delete + "?") &&
                          act(() => api(`/admin/accounts/${a.id}`, { method: "DELETE" }), t.delete)}>
                          {t.delete}
                        </button>
                      </div>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>

      {editing && (
        <div className={cardCls}>
          <h3 className="mb-3 font-semibold text-white">{t.edit}：{editing.id}</h3>
          <input className={`${inputCls} mb-2`} value={editing.label}
            onChange={(e) => setEditing({ ...editing, label: e.target.value })} />
          <input className={`${inputCls} mb-3`} value={editing.note || ""}
            onChange={(e) => setEditing({ ...editing, note: e.target.value })} placeholder="备注" />
          <div className="flex gap-2">
            <button className={btnCls} onClick={() => act(async () => {
              await api(`/admin/accounts/${editing.id}`, { method: "PATCH",
                body: JSON.stringify({ label: editing.label, note: editing.note }) });
              setEditing(null);
            }, t.save)}>{t.save}</button>
            <button className={ghostCls} onClick={() => setEditing(null)}>{t.cancel}</button>
          </div>
        </div>
      )}
      {proxyEdit && (
        <div className={cardCls}>
          <h3 className="mb-3 font-semibold text-white">{t.proxy}：{proxyEdit.id}</h3>
          <input className={`${inputCls} mb-2`} value={proxyEdit.server}
            onChange={(e) => setProxyEdit({ ...proxyEdit, server: e.target.value })}
            placeholder="socks5://127.0.0.1:1080（留空=直连）" />
          <input className={`${inputCls} mb-2`} value={proxyEdit.username}
            onChange={(e) => setProxyEdit({ ...proxyEdit, username: e.target.value })} placeholder="用户名" />
          <input className={`${inputCls} mb-3`} type="password" value={proxyEdit.password}
            onChange={(e) => setProxyEdit({ ...proxyEdit, password: e.target.value })}
            placeholder="密码（留空保留旧密码，加密保存）" />
          <div className="flex gap-2">
            <button className={btnCls} onClick={() => act(async () => {
              await api(`/admin/accounts/${proxyEdit.id}/proxy`, { method: "PUT",
                body: JSON.stringify(proxyEdit) });
              setProxyEdit(null);
            }, t.save)}>{t.save}</button>
            <button className={ghostCls} onClick={() =>
              act(() => api(`/admin/accounts/${proxyEdit.id}/proxy/test`, { method: "POST" }), t.test)}>
              {t.test}代理
            </button>
            <button className={ghostCls} onClick={() => setProxyEdit(null)}>{t.cancel}</button>
          </div>
        </div>
      )}
    </div>
  );
}

function Scheduler({ t, notify }: any) {
  const { data, loading, error, reload } = useFetch<any>("/admin/scheduler");
  const [form, setForm] = useState<any>(null);
  useEffect(() => { if (data) setForm(data); }, [data]);
  if (loading || error || !form)
    return <StateBox loading={loading} error={error} t={t} onRetry={reload} />;
  const save = async (patch: any) => {
    try {
      const r = await api<any>("/admin/scheduler", { method: "PUT", body: JSON.stringify(patch) });
      setForm(r);
      notify(t.save);
    } catch (e: any) { notify(`${t.error}：${e.message}`); }
  };
  return (
    <div className={`${cardCls} max-w-2xl space-y-4`}>
      <p className="rounded-xl border border-amber-500/30 bg-amber-500/10 px-4 py-3 text-sm text-amber-200">{data.message}</p>
      <div className="grid grid-cols-2 gap-4">
        <label className="text-sm text-slate-400">{t.concurrency}
          <input type="number" className={`${inputCls} mt-1`} value={form.max_concurrency}
            onChange={(e) => setForm({ ...form, max_concurrency: Number(e.target.value) })} />
        </label>
        <label className="text-sm text-slate-400">{t.queueTimeout}
          <input type="number" className={`${inputCls} mt-1`} value={form.queue_timeout_s}
            onChange={(e) => setForm({ ...form, queue_timeout_s: Number(e.target.value) })} />
        </label>
      </div>
      <p className="text-sm text-slate-300">queued: {data.queued} · running: {data.running} · {data.paused ? t.paused : t.serviceOk}</p>
      <div className="flex gap-2">
        <button className={btnCls} onClick={() => save({
          max_concurrency: form.max_concurrency, queue_timeout_s: form.queue_timeout_s,
        })}>{t.save}</button>
        <button className={ghostCls} onClick={() => save({ paused: !data.paused })}>
          {data.paused ? t.resume : t.pause}
        </button>
        <button className={ghostCls} onClick={reload}>{t.refresh}</button>
      </div>
    </div>
  );
}

function Tasks({ t, notify }: any) {
  const [status, setStatus] = useState("");
  const [kind, setKind] = useState("");
  const path = `/admin/tasks/detailed?limit=100${status ? `&status=${status}` : ""}${kind ? `&kind=${kind}` : ""}`;
  const { data, loading, error, reload } = useFetch<any>(path);
  const [detail, setDetail] = useState<any>(null);
  useEffect(() => {
    const timer = setInterval(reload, 5000);
    return () => clearInterval(timer);
  }, [reload]);
  const act = async (fn: () => Promise<any>, msg: string) => {
    try { await fn(); notify(msg); reload(); }
    catch (e: any) { notify(`${t.error}：${e.message}`); }
  };
  return (
    <div className={cardCls}>
      <div className="mb-4 flex flex-wrap gap-2">
        <select className="rounded-lg border border-line bg-ink px-3 py-2 text-sm" value={status}
          onChange={(e) => setStatus(e.target.value)}>
          <option value="">{t.all}{t.status}</option>
          {["queued", "running", "succeeded", "failed", "cancelled"].map((s) =>
            <option key={s} value={s}>{s}</option>)}
        </select>
        <select className="rounded-lg border border-line bg-ink px-3 py-2 text-sm" value={kind}
          onChange={(e) => setKind(e.target.value)}>
          <option value="">{t.all}{t.type}</option>
          {["chat", "image", "video"].map((s) => <option key={s} value={s}>{s}</option>)}
        </select>
        <button className={ghostCls} onClick={reload}>{t.refresh}</button>
      </div>
      {loading || error || !data ? (
        <StateBox loading={loading} error={error} t={t} onRetry={reload} />
      ) : data.tasks.length === 0 ? (
        <StateBox empty t={t} />
      ) : (
        <div className="overflow-x-auto">
          <table className="w-full text-left text-sm">
            <thead className="text-slate-400"><tr>
              <th className="py-2">{t.type}</th><th>{t.status}</th><th>{t.progress}</th>
              <th>{t.account}</th><th>{t.startedAt}</th><th>{t.finishedAt}</th>
              <th>{t.failure}</th><th>{t.attempts}</th><th>操作</th>
            </tr></thead>
            <tbody>
              {data.tasks.map((task: any) => (
                <tr key={task.id} className="border-t border-line/60">
                  <td className="py-3 text-white">{task.kind}
                    <div className="max-w-48 truncate text-xs text-slate-500">{task.prompt}</div></td>
                  <td>{statusBadge(task.status)}</td>
                  <td>
                    <div className="h-2 w-24 rounded bg-slate-700">
                      <div className="h-2 rounded bg-accent" style={{ width: `${task.progress}%` }} />
                    </div>
                    <span className="text-xs text-slate-400">{task.progress}%</span>
                  </td>
                  <td>{task.account_label || task.account_id || "-"}</td>
                  <td className="text-xs">{task.started_at || task.created_at || "-"}</td>
                  <td className="text-xs">{task.finished_at || "-"}</td>
                  <td className="max-w-48 truncate text-red-300">{task.error || "-"}</td>
                  <td>{task.attempt}</td>
                  <td><div className="flex flex-wrap gap-1">
                    <button className={ghostCls} onClick={async () =>
                      setDetail(await api(`/admin/tasks/${task.id}`))}>{t.preview}</button>
                    <button className={ghostCls} onClick={() =>
                      act(() => api(`/admin/tasks/${task.id}/retry`, { method: "POST" }), t.retryTask)}>{t.retryTask}</button>
                    <button className={ghostCls} onClick={() =>
                      act(() => api(`/admin/tasks/${task.id}/cancel`, { method: "POST" }), t.cancelTask)}>{t.cancelTask}</button>
                    <button className={ghostCls} onClick={() =>
                      window.confirm(t.delete + "?") &&
                      act(() => api(`/admin/tasks/${task.id}`, { method: "DELETE" }), t.delete)}>{t.delete}</button>
                  </div></td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      {detail && (
        <div className="mt-5 rounded-xl border border-line bg-ink p-4">
          <div className="mb-2 flex justify-between">
            <h3 className="font-semibold text-white">{detail.id}</h3>
            <button className={ghostCls} onClick={() => setDetail(null)}>{t.cancel}</button>
          </div>
          <pre className="max-h-80 overflow-auto whitespace-pre-wrap text-xs text-slate-300">
            {JSON.stringify(detail, null, 2)}
          </pre>
        </div>
      )}
    </div>
  );
}

function Media({ t, notify }: any) {
  const [kind, setKind] = useState("");
  const [date, setDate] = useState("");
  const [taskId, setTaskId] = useState("");
  const path = `/admin/media/filtered?limit=200${kind ? `&kind=${kind}` : ""}${date ? `&date=${date}` : ""}${taskId ? `&task_id=${encodeURIComponent(taskId)}` : ""}`;
  const { data, loading, error, reload } = useFetch<any>(path);
  const [preview, setPreview] = useState<{ url: string; kind: string; name: string } | null>(null);
  const [thumbs, setThumbs] = useState<Record<string, string>>({});
  useEffect(() => {
    if (!data?.media) return;
    let cancelled = false;
    (async () => {
      for (const m of data.media) {
        if (m.kind !== "image" && m.kind !== "video") continue;
        try {
          const blob = await apiBlob(`/v1/media/${encodeURIComponent(m.filename)}/thumbnail`);
          if (!cancelled) setThumbs((prev) => ({ ...prev, [m.id]: URL.createObjectURL(blob) }));
        } catch { /* 缩略图失败保留图标占位 */ }
      }
    })();
    return () => { cancelled = true; };
  }, [data]);

  const openPreview = async (m: any) => {
    const blob = await apiBlob(`/admin/media/file/${encodeURIComponent(m.filename)}`);
    setPreview({ url: URL.createObjectURL(blob), kind: m.kind, name: m.filename });
  };
  const download = async (m: any) => {
    const blob = await apiBlob(`/admin/media/file/${encodeURIComponent(m.filename)}?download=true`);
    const a = document.createElement("a");
    a.href = URL.createObjectURL(blob);
    a.download = m.filename;
    a.click();
    URL.revokeObjectURL(a.href);
  };
  const remove = async (m: any) => {
    if (!window.confirm(`${t.delete} ${m.filename}?`)) return;
    await api(`/admin/media/${m.id}`, { method: "DELETE" });
    notify(t.delete);
    reload();
  };
  return (
    <div className={cardCls}>
      <div className="mb-4 flex flex-wrap items-center gap-2">
        <select className="rounded-lg border border-line bg-ink px-3 py-2 text-sm" value={kind}
          onChange={(e) => setKind(e.target.value)}>
          <option value="">{t.all}</option>
          <option value="image">image</option>
          <option value="video">video</option>
          <option value="audio">audio</option>
          <option value="file">file</option>
        </select>
        <label className="text-sm text-slate-400">{t.dateFilter}
          <input type="date" className="ml-2 rounded-lg border border-line bg-ink px-3 py-2 text-sm"
            value={date} onChange={(e) => setDate(e.target.value)} />
        </label>
        <input className="rounded-lg border border-line bg-ink px-3 py-2 text-sm" value={taskId}
          onChange={(e) => setTaskId(e.target.value)} placeholder="task_id" />
        <button className={ghostCls} onClick={reload}>{t.refresh}</button>
      </div>
      {loading || error || !data ? (
        <StateBox loading={loading} error={error} t={t} onRetry={reload} />
      ) : data.media.length === 0 ? (
        <StateBox empty t={t} />
      ) : (
        <div className="grid grid-cols-4 gap-4 max-xl:grid-cols-3 max-md:grid-cols-2 max-sm:grid-cols-1">
          {data.media.map((m: any) => (
            <div key={m.id} className="rounded-xl border border-line bg-ink p-3">
              <div className="flex h-32 items-center justify-center overflow-hidden rounded-lg bg-panel2 text-4xl">
                {thumbs[m.id]
                  ? <img src={thumbs[m.id]} alt={m.filename} className="h-full w-full object-cover" />
                  : m.kind === "video" ? "🎬" : m.kind === "audio" ? "🎵" : "🖼"}
              </div>
              <div className="mt-2 truncate text-sm text-white">{m.filename}</div>
              <div className="text-xs text-slate-500">
                {m.kind} · {(m.size_bytes / 1024).toFixed(1)} KB · {m.created_at?.slice(0, 10)}
              </div>
              <div className="mt-2 flex gap-1">
                <button className={ghostCls} onClick={() => openPreview(m)}>{t.preview}</button>
                <button className={ghostCls} onClick={() => download(m)}>{t.download}</button>
                <button className={ghostCls} onClick={() => remove(m)}>{t.delete}</button>
              </div>
            </div>
          ))}
        </div>
      )}
      {preview && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/80 p-6"
          onClick={() => setPreview(null)}>
          <div className="max-h-full max-w-4xl" onClick={(e) => e.stopPropagation()}>
            <div className="mb-2 flex justify-between text-white">
              <span>{preview.name}</span>
              <button className={ghostCls} onClick={() => setPreview(null)}>{t.cancel}</button>
            </div>
            {preview.kind === "video" ? (
              <video src={preview.url} controls autoPlay className="max-h-[80vh] w-full rounded-xl" />
            ) : preview.kind === "audio" ? (
              <audio src={preview.url} controls autoPlay className="w-full" />
            ) : (
              <img src={preview.url} alt={preview.name} className="max-h-[80vh] rounded-xl" />
            )}
          </div>
        </div>
      )}
    </div>
  );
}

function ApiKeys({ t, notify }: any) {
  const { data, loading, error, reload } = useFetch<any>("/admin/api-keys");
  const [name, setName] = useState("");
  const [scopes, setScopes] = useState("api,tasks");
  const [created, setCreated] = useState("");
  const usage = useFetch<any>("/admin/usage?limit=20");
  const models = useFetch<any>("/admin/models");
  const reqLogs = useFetch<any>("/admin/request-logs?limit=20");
  const create = async () => {
    const r = await api<any>("/admin/api-keys", { method: "POST",
      body: JSON.stringify({ name, scopes: scopes.split(",").map((s) => s.trim()).filter(Boolean) }) });
    setCreated(r.api_key);
    notify(t.createKey);
    reload();
  };
  return (
    <div className="space-y-5">
      <div className={`${cardCls} max-w-2xl`}>
        <h3 className="mb-3 font-semibold text-white">{t.createKey}</h3>
        <input className={`${inputCls} mb-2`} value={name} onChange={(e) => setName(e.target.value)} placeholder="名称" />
        <input className={`${inputCls} mb-3`} value={scopes} onChange={(e) => setScopes(e.target.value)}
          placeholder="scopes: api,tasks,media（admin 为管理权限）" />
        <button className={btnCls} onClick={create}>{t.createKey}</button>
        {created && (
          <div className="mt-4 rounded-xl border border-green-500/30 bg-green-500/10 p-3">
            <p className="text-sm text-green-300">{t.keyOnce}</p>
            <code className="mt-1 block break-all text-sm text-white">{created}</code>
            <button className={`${ghostCls} mt-2`} onClick={() => navigator.clipboard.writeText(created)}>
              复制
            </button>
          </div>
        )}
      </div>
      <div className={cardCls}>
        {loading || error || !data ? (
          <StateBox loading={loading} error={error} t={t} onRetry={reload} />
        ) : data.api_keys.length === 0 ? (
          <StateBox empty t={t} />
        ) : (
          <table className="w-full text-left text-sm">
            <thead className="text-slate-400"><tr>
              <th className="py-2">名称</th><th>前缀</th><th>Scopes</th><th>{t.status}</th><th>操作</th>
            </tr></thead>
            <tbody>
              {data.api_keys.map((k: any) => (
                <tr key={k.id} className="border-t border-line/60">
                  <td className="py-3 text-white">{k.name}</td>
                  <td><code>{k.key_prefix}…</code></td>
                  <td>{k.scopes.join(", ")}</td>
                  <td>{statusBadge(k.enabled ? "ok" : "error")}</td>
                  <td>
                    <span className="flex gap-1">
                      <button className={ghostCls} onClick={async () => {
                        await api(`/admin/api-keys/${k.id}`, { method: "PATCH",
                          body: JSON.stringify({ enabled: !k.enabled }) });
                        notify(k.enabled ? t.disabled : t.enabled);
                        reload();
                      }}>{k.enabled ? t.disabled : t.enabled}</button>
                      <button className={ghostCls} onClick={async () => {
                        const scopes = window.prompt("scopes（逗号分隔）", k.scopes.join(","));
                        if (scopes === null) return;
                        await api(`/admin/api-keys/${k.id}`, { method: "PATCH",
                          body: JSON.stringify({ scopes: scopes.split(",").map((s: string) => s.trim()).filter(Boolean) }) });
                        notify(t.save);
                        reload();
                      }}>权限</button>
                      <button className={ghostCls} onClick={async () => {
                        if (!window.confirm(t.delete + "?")) return;
                        await api(`/admin/api-keys/${k.id}/permanent`, { method: "DELETE" });
                        notify(t.delete);
                        reload();
                      }}>{t.delete}</button>
                    </span>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </div>
      <div className={cardCls}>
        <h3 className="mb-3 font-semibold text-white">模型配置</h3>
        {models.data?.models?.map((m: any) => (
          <div key={m.id} className="flex items-center justify-between border-b border-line/50 py-2 text-sm">
            <span className="text-slate-200">{m.id} · {m.display_name} · {m.capability}
              <span className="ml-2 text-xs text-slate-500">{m.aliases.join(", ")}</span></span>
            <button className={ghostCls} onClick={async () => {
              await api(`/admin/models/${m.id}`, { method: "PATCH",
                body: JSON.stringify({ enabled: !m.enabled }) });
              notify(t.save);
              models.reload();
            }}>{m.enabled ? t.disabled : t.enabled}</button>
          </div>
        )) || <p className="text-slate-500">{t.empty}</p>}
      </div>
      <div className="grid grid-cols-2 gap-4 max-lg:grid-cols-1">
        <div className={cardCls}>
          <h3 className="mb-3 font-semibold text-white">调用记录</h3>
          {usage.data?.usage?.length ? usage.data.usage.map((u: any) => (
            <div key={u.id} className="border-b border-line/50 py-2 text-sm text-slate-300">
              {u.kind} · {u.model_id || "-"} · {u.created_at?.slice(0, 19).replace("T", " ")}
            </div>
          )) : <p className="text-slate-500">{t.empty}</p>}
        </div>
        <div className={cardCls}>
          <h3 className="mb-3 font-semibold text-white">请求日志</h3>
          {reqLogs.data?.logs?.length ? reqLogs.data.logs.map((l: any) => (
            <div key={l.id} className="border-b border-line/50 py-2 font-mono text-xs text-slate-300">{l.message}</div>
          )) : <p className="text-slate-500">{t.empty}</p>}
        </div>
      </div>
    </div>
  );
}

function ApiTest({ t, notify }: any) {
  const [method, setMethod] = useState("GET");
  const [path, setPath] = useState("/v1/models");
  const [authType, setAuthType] = useState("bearer");
  const [authKey, setAuthKey] = useState("");
  const [jsonText, setJsonText] = useState('{\n  "model": "muse-spark",\n  "messages": [{"role": "user", "content": "你好"}],\n  "stream": true\n}');
  const [file, setFile] = useState<File | null>(null);
  const [output, setOutput] = useState("");
  const [meta, setMeta] = useState("");
  const [busy, setBusy] = useState(false);

  const presets: [string, string, string][] = [
    ["GET /healthz", "GET", "/healthz"],
    ["GET /v1/models", "GET", "/v1/models"],
    ["POST /v1/chat/completions", "POST", "/v1/chat/completions"],
    ["POST /v1/responses", "POST", "/v1/responses"],
    ["POST /v1/messages", "POST", "/v1/messages"],
    ["POST /v1/images/generations", "POST", "/v1/images/generations"],
    ["POST /v1/images/edits", "POST", "/v1/images/edits"],
    ["POST /v1/videos", "POST", "/v1/videos"],
    ["GET /admin/dashboard", "GET", "/admin/dashboard"],
  ];

  const run = async () => {
    setBusy(true);
    setOutput("");
    setMeta("");
    const started = performance.now();
    try {
      const headers: Record<string, string> = {};
      const key = authKey.trim() || sessionStorage.getItem("musebridge_admin_key") || "";
      if (authType === "bearer" && key) headers.Authorization = `Bearer ${key}`;
      if (authType === "x-api-key" && key) headers["x-api-key"] = key;
      let body: BodyInit | undefined;
      if (method !== "GET" && method !== "DELETE") {
        if (file) {
          const form = new FormData();
          form.append("image", file);
          try {
            const parsed = JSON.parse(jsonText || "{}");
            Object.entries(parsed).forEach(([k, v]) => form.append(k, String(v)));
          } catch { /* JSON 可空 */ }
          body = form;
        } else {
          headers["Content-Type"] = "application/json";
          body = jsonText;
          JSON.parse(jsonText || "{}"); // 先校验 JSON，错误直接提示
        }
      }
      const resp = await fetch(path, { method, headers, body });
      const elapsed = Math.round(performance.now() - started);
      setMeta(`HTTP ${resp.status} ${resp.statusText} · ${elapsed}ms · ${resp.headers.get("content-type") || ""}`);
      if (resp.body && (resp.headers.get("content-type") || "").includes("text/event-stream")) {
        const reader = resp.body.getReader();
        const decoder = new TextDecoder();
        let text = "";
        for (;;) {
          const { done, value } = await reader.read();
          if (done) break;
          text += decoder.decode(value, { stream: true });
          setOutput(text); // SSE 实时显示
        }
      } else {
        const text = await resp.text();
        try { setOutput(JSON.stringify(JSON.parse(text), null, 2)); }
        catch { setOutput(text); }
      }
      notify(t.runTest);
    } catch (e: any) {
      setMeta(`${t.error}`);
      setOutput(e.message || String(e));
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className={`${cardCls} max-w-4xl space-y-4`}>
      <p className="rounded-xl border border-amber-500/30 bg-amber-500/10 px-4 py-3 text-sm text-amber-200">{t.enginePending}</p>
      <div className="flex flex-wrap gap-2">
        {presets.map(([label, m, p]) => (
          <button key={label} className={ghostCls} onClick={() => { setMethod(m); setPath(p); }}>{label}</button>
        ))}
      </div>
      <div className="flex flex-wrap gap-2">
        <select className="rounded-lg border border-line bg-ink px-3 py-2 text-sm" value={method}
          onChange={(e) => setMethod(e.target.value)}>
          {["GET", "POST", "PATCH", "DELETE"].map((m) => <option key={m}>{m}</option>)}
        </select>
        <input className="min-w-64 flex-1 rounded-lg border border-line bg-ink px-3 py-2 text-sm"
          value={path} onChange={(e) => setPath(e.target.value)} />
        <select className="rounded-lg border border-line bg-ink px-3 py-2 text-sm" value={authType}
          onChange={(e) => setAuthType(e.target.value)}>
          <option value="bearer">Authorization Bearer</option>
          <option value="x-api-key">x-api-key</option>
          <option value="none">无鉴权</option>
        </select>
        <input className="min-w-48 flex-1 rounded-lg border border-line bg-ink px-3 py-2 text-sm"
          type="password" value={authKey} onChange={(e) => setAuthKey(e.target.value)}
          placeholder="Key（留空用管理密钥）" />
      </div>
      <label className="block text-sm text-slate-400">JSON 参数
        <textarea className={`${inputCls} mt-1 min-h-32 font-mono`} value={jsonText}
          onChange={(e) => setJsonText(e.target.value)} />
      </label>
      <label className="block text-sm text-slate-400">文件上传（multipart，字段 image）
        <input type="file" className="mt-1 block text-sm text-slate-300"
          onChange={(e) => setFile(e.target.files?.[0] || null)} />
      </label>
      <button className={btnCls} disabled={busy} onClick={run}>{t.runTest}</button>
      {meta && <p className="text-sm font-medium text-slate-200">{meta}</p>}
      {output && (
        <pre className="max-h-96 overflow-auto whitespace-pre-wrap rounded-xl bg-ink p-4 text-xs text-slate-200">{output}</pre>
      )}
    </div>
  );
}

function BrowserPage({ t, notify }: any) {
  const profiles = useFetch<any>("/admin/browser/profiles");
  const [detected, setDetected] = useState<any>(null);
  const [name, setName] = useState("");
  const act = async (fn: () => Promise<any>, msg: string) => {
    try { const r = await fn(); notify(msg); profiles.reload(); return r; }
    catch (e: any) { notify(`${t.error}：${e.message}`); }
  };
  return (
    <div className="space-y-5">
      <div className={cardCls}>
        <div className="flex flex-wrap gap-2">
          <button className={btnCls} onClick={async () =>
            setDetected(await api("/admin/browser/detect"))}>{t.detectBrowser}</button>
          <input className="rounded-lg border border-line bg-ink px-3 py-2 text-sm" value={name}
            onChange={(e) => setName(e.target.value)} placeholder="Profile 名称" />
          <button className={ghostCls} onClick={() => act(async () => {
            await api("/admin/browser/profiles", { method: "POST",
              body: JSON.stringify({ name }) });
            setName("");
          }, t.createProfile)}>{t.createProfile}</button>
        </div>
        {detected && (
          <div className="mt-4 text-sm text-slate-300">
            {detected.found.length === 0
              ? "未检测到 Chromium/Chrome/Edge（Windows 真机将检测 Program Files 路径）"
              : detected.found.map((b: any) => (
                  <div key={b.path} className="py-1">✓ {b.name}：<code>{b.path}</code></div>
                ))}
          </div>
        )}
      </div>
      <div className={cardCls}>
        {profiles.loading || profiles.error || !profiles.data ? (
          <StateBox loading={profiles.loading} error={profiles.error} t={t} onRetry={profiles.reload} />
        ) : profiles.data.profiles.length === 0 ? (
          <StateBox empty t={t} />
        ) : (
          profiles.data.profiles.map((p: any) => (
            <div key={p.id} className="flex items-center justify-between border-b border-line/50 py-3 text-sm">
              <div>
                <div className="text-white">{p.name}</div>
                <div className="text-xs text-slate-500">{p.path}</div>
              </div>
              <button className={ghostCls} onClick={() =>
                window.confirm(t.delete + "?") &&
                act(() => api(`/admin/browser/profiles/${p.id}`, { method: "DELETE" }), t.delete)}>
                {t.delete}
              </button>
            </div>
          ))
        )}
      </div>
    </div>
  );
}

function Logs({ t, notify }: any) {
  const [level, setLevel] = useState("");
  const path = `/admin/logs?limit=200${level ? `&level=${level}` : ""}`;
  const { data, loading, error, reload } = useFetch<any>(path);
  return (
    <div className={cardCls}>
      <div className="mb-4 flex gap-2">
        <select className="rounded-lg border border-line bg-ink px-3 py-2 text-sm" value={level}
          onChange={(e) => setLevel(e.target.value)}>
          <option value="">{t.all}</option>
          {["INFO", "WARN", "ERROR"].map((l) => <option key={l} value={l}>{l}</option>)}
        </select>
        <button className={ghostCls} onClick={reload}>{t.refresh}</button>
        <button className={ghostCls} onClick={async () => {
          const r = await api<any>("/admin/logs/clear?keep=200", { method: "POST" });
          notify(`${t.clearLogs}: ${r.deleted}`);
          reload();
        }}>{t.clearLogs}</button>
      </div>
      {loading || error || !data ? (
        <StateBox loading={loading} error={error} t={t} onRetry={reload} />
      ) : data.logs.length === 0 ? (
        <StateBox empty t={t} />
      ) : (
        <div className="max-h-[65vh] overflow-y-auto font-mono text-xs">
          {data.logs.map((log: any) => (
            <div key={log.id} className="border-b border-line/40 py-2 text-slate-300">
              <span className={log.level === "ERROR" ? "text-red-400" : log.level === "WARN" ? "text-amber-300" : "text-slate-500"}>
                [{log.level}]
              </span>{" "}
              <span className="text-slate-500">{log.created_at}</span> {log.message}
            </div>
          ))}
        </div>
      )}
    </div>
  );
}

function SettingsPage({ t, notify, lang, switchLang }: any) {
  const settings = useFetch<any>("/admin/settings");
  const status = useFetch<any>("/admin/status");
  const backups = useFetch<any>("/admin/backups");
  const [form, setForm] = useState<Record<string, string>>({});
  const [integrity, setIntegrity] = useState<any>(null);
  const [update, setUpdate] = useState<any>(null);
  useEffect(() => { if (settings.data) setForm(settings.data.settings); }, [settings.data]);
  const saveKey = async (key: string) => {
    await api(`/admin/settings/${key}`, { method: "PUT",
      body: JSON.stringify({ value: form[key] ?? "" }) });
    notify(`${t.save} ${key}`);
    settings.reload();
  };
  return (
    <div className="space-y-5">
      <div className={`${cardCls} max-w-2xl space-y-4`}>
        <h3 className="font-semibold text-white">{t.settings}</h3>
        <label className="block text-sm text-slate-400">{t.language}
          <select className={`${inputCls} mt-1`} value={lang}
            onChange={(e) => switchLang(e.target.value)}>
            <option value="zh">简体中文</option>
            <option value="en">English</option>
          </select>
        </label>
        {settings.loading || settings.error ? (
          <StateBox loading={settings.loading} error={settings.error} t={t} onRetry={settings.reload} />
        ) : (
          Object.keys(form).map((key) => (
            <div key={key} className="flex items-end gap-2">
              <label className="flex-1 text-sm text-slate-400">{key}
                <input className={`${inputCls} mt-1`} value={form[key]}
                  onChange={(e) => setForm({ ...form, [key]: e.target.value })} />
              </label>
              <button className={ghostCls} onClick={() => saveKey(key)}>{t.save}</button>
            </div>
          ))
        )}
        {status.data && (
          <div className="rounded-xl bg-ink p-4 text-sm text-slate-300">
            <div>version: {status.data.version} · revision: {status.data.revision}</div>
            <div>host: {status.data.host}:{status.data.port} · secret: {status.data.secret_protection}</div>
            <div>integrity: {status.data.integrity.ok ? "ok" : "ERROR"}</div>
          </div>
        )}
      </div>
      <div className={`${cardCls} max-w-2xl`}>
        <h3 className="mb-3 font-semibold text-white">软件更新</h3>
        <button className={btnCls} onClick={async () =>
          setUpdate(await api("/admin/update/check"))}>检查更新</button>
        {update && (
          <div className="mt-3 text-sm text-slate-300 space-y-1">
            <div>当前版本 {update.current_version} · 最新版本 {update.version || "-"}</div>
            {update.error && <div className="text-red-400">{update.error}</div>}
            {update.has_update ? (
              <div>有新版本，可从托盘菜单「检查更新」一键下载安装，或
                <a className="text-accent underline ml-1" href={update.installer_url || update.release_url}
                   target="_blank" rel="noreferrer">下载安装包</a></div>
            ) : !update.error && <div>已是最新版本</div>}
          </div>
        )}
      </div>
      <div className={`${cardCls} max-w-2xl`}>
        <h3 className="mb-3 font-semibold text-white">{t.backup} / {t.restore}</h3>
        <div className="flex gap-2">
          <button className={btnCls} onClick={async () => {
            const r = await api<any>("/admin/backup", { method: "POST" });
            notify(`${t.backup}: ${r.filename}`);
            backups.reload();
          }}>{t.backup}</button>
          <button className={ghostCls} onClick={async () =>
            setIntegrity(await api("/admin/integrity"))}>{t.integrity}</button>
        </div>
        {integrity && (
          <pre className="mt-3 max-h-48 overflow-auto whitespace-pre-wrap rounded-xl bg-ink p-3 text-xs text-slate-300">
            {JSON.stringify(integrity, null, 2)}
          </pre>
        )}
        <div className="mt-4 space-y-2">
          {backups.data?.backups?.length ? backups.data.backups.map((b: any) => (
            <div key={b.id} className="flex items-center justify-between text-sm">
              <span className="truncate text-slate-300">{b.filename} · {(b.size_bytes / 1024).toFixed(1)} KB</span>
              <button className={ghostCls} onClick={async () => {
                if (!window.confirm(`${t.restore} ${b.filename}?`)) return;
                await api("/admin/restore", { method: "POST",
                  body: JSON.stringify({ filename: b.filename }) });
                notify(t.restore);
              }}>{t.restore}</button>
            </div>
          )) : <p className="text-slate-500">{t.empty}</p>}
        </div>
      </div>
    </div>
  );
}
