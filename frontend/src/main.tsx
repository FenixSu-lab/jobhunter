// @ts-nocheck
const React = window.React;
const { useEffect, useMemo, useRef, useState } = React;

const platformName = {
  boss: "BOSS直聘",
  zhilian: "智联招聘",
  liepin: "猎聘"
};
const taskStatusName = {
  queued: "排队中",
  running: "运行中",
  completed: "已完成",
  failed: "失败",
  needs_human: "需人工",
  cancelled: "已取消"
};
const decisionName = {
  auto_apply: "自动投递",
  review: "待审核",
  skip: "跳过"
};
const outcomeOptions = [
  ["unknown", "未更新"],
  ["no_response", "无回复"],
  ["replied", "已回复"],
  ["interview", "面试"],
  ["rejected", "拒绝"],
  ["offer", "Offer"],
  ["withdrawn", "撤回"]
];

async function api(path, options = {}) {
  const response = await fetch(path, {
    headers: options.body instanceof FormData ? {} : { "Content-Type": "application/json" },
    ...options
  });
  if (!response.ok) {
    let detail = `${response.status} ${response.statusText}`;
    try {
      const body = await response.json();
      detail = body.detail || JSON.stringify(body);
    } catch (_) {}
    throw new Error(detail);
  }
  if (response.status === 204) return null;
  return response.json();
}

function Badge({ value }) {
  return <span className={`badge badge-${String(value).replaceAll("_", "-")}`}>{value || "unknown"}</span>;
}

function Metric({ label, value, hint }) {
  return (
    <div className="metric">
      <span>{label}</span>
      <strong>{value ?? 0}</strong>
      {hint && <small>{hint}</small>}
    </div>
  );
}

function Dashboard({ data, versions, accounts }) {
  if (!data) return <Empty>正在载入看板…</Empty>;
  return (
    <div className="stack">
      <section className="hero">
        <div>
          <p className="eyebrow">RESUME-CENTRIC JOB HUNTING</p>
          <h1>让每次投递都有证据</h1>
          <p>简历版本、平台账号和投递策略相互绑定。高分岗位自动投递，边界岗位留给人判断。</p>
        </div>
        <div className="score-orbit"><span>80</span><small>自动投递线</small></div>
      </section>
      <div className="metrics">
        <Metric label="投递记录" value={data.application_total} />
        <Metric label="成功送达" value={data.sent} />
        <Metric label="失败" value={data.failed} />
        <Metric label="待人工处理" value={data.needs_human_tasks} />
      </div>
      <div className="grid-2">
        <Panel title="结果漏斗">
          {Object.keys(data.outcomes || {}).length === 0 && <Empty>还没有结果记录</Empty>}
          {Object.entries(data.outcomes || {}).map(([key, value]) => (
            <div className="bar-row" key={key}>
              <span>{outcomeOptions.find((item) => item[0] === key)?.[1] || key}</span>
              <div className="bar"><i style={{ width: `${Math.min(100, value * 18)}%` }} /></div>
              <b>{value}</b>
            </div>
          ))}
        </Panel>
        <Panel title="渠道分布">
          {Object.keys(data.by_platform || {}).length === 0 && <Empty>还没有平台投递</Empty>}
          {Object.entries(data.by_platform || {}).map(([key, value]) => (
            <div className="bar-row" key={key}>
              <span>{platformName[key] || key}</span>
              <div className="bar"><i style={{ width: `${Math.min(100, value * 18)}%` }} /></div>
              <b>{value}</b>
            </div>
          ))}
        </Panel>
      </div>
      <div className="grid-2">
        <Panel title="按简历版本">
          {Object.entries(data.by_resume_version || {}).map(([key, value]) => {
            const version = versions.find((item) => String(item.id) === key);
            const label = version ? `${version.resumeName} / v${version.version_no}` : key === "unassigned" ? "历史未归属" : `版本 ${key}`;
            return <div className="bar-row" key={key}><span title={label}>{label}</span><div className="bar"><i style={{ width: `${Math.min(100, value * 18)}%` }} /></div><b>{value}</b></div>;
          })}
          {Object.keys(data.by_resume_version || {}).length === 0 && <Empty>还没有版本归因数据</Empty>}
        </Panel>
        <Panel title="按平台账号">
          {Object.entries(data.by_account || {}).map(([key, value]) => {
            const account = accounts.find((item) => String(item.id) === key);
            const label = account?.display_name || (key === "unassigned" ? "历史未归属" : `账号 ${key}`);
            return <div className="bar-row" key={key}><span title={label}>{label}</span><div className="bar"><i style={{ width: `${Math.min(100, value * 18)}%` }} /></div><b>{value}</b></div>;
          })}
          {Object.keys(data.by_account || {}).length === 0 && <Empty>还没有账号归因数据</Empty>}
        </Panel>
      </div>
    </div>
  );
}

function Panel({ title, actions, children, className = "" }) {
  return (
    <section className={`panel ${className}`}>
      <header><h2>{title}</h2>{actions}</header>
      {children}
    </section>
  );
}

function Empty({ children }) {
  return <div className="empty">{children}</div>;
}

function Resumes({ resumes, reload, notify }) {
  const [selectedId, setSelectedId] = useState(resumes[0]?.id || null);
  const selected = resumes.find((item) => item.id === selectedId) || resumes[0];
  const [text, setText] = useState("");
  const [direction, setDirection] = useState("");
  const [name, setName] = useState("");
  const [contentText, setContentText] = useState("{}");
  const [newName, setNewName] = useState("");
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    if (!selectedId && resumes[0]) setSelectedId(resumes[0].id);
  }, [resumes, selectedId]);
  useEffect(() => {
    if (selected) {
      setText(selected.draft_text || "");
      setDirection(selected.direction || "");
      setName(selected.name || "");
      setContentText(JSON.stringify(selected.draft_content || {}, null, 2));
    }
  }, [selected?.id, selected?.updated_at]);

  async function run(fn, message) {
    setBusy(true);
    try {
      const result = await fn();
      await reload();
      notify(message, "success");
      return result;
    } catch (error) {
      notify(error.message, "error");
    } finally {
      setBusy(false);
    }
  }

  async function createResume() {
    if (!newName.trim()) return notify("请输入简历名称", "error");
    await run(async () => {
      const created = await api("/api/resumes", {
        method: "POST",
        body: JSON.stringify({ name: newName.trim(), direction: "", draft_text: "" })
      });
      setSelectedId(created.id);
      setNewName("");
    }, "简历已创建");
  }

  async function saveDraft() {
    try {
      const parsedContent = JSON.parse(contentText);
      await run(
        () => api(`/api/resumes/${selected.id}`, {
          method: "PATCH",
          body: JSON.stringify({
            name,
            direction,
            draft_text: text,
            draft_content: parsedContent
          })
        }),
        "草稿已保存"
      );
    } catch (error) {
      notify(`结构化内容不是有效 JSON：${error.message}`, "error");
    }
  }

  async function publish() {
    await run(
      () => api(`/api/resumes/${selected.id}/publish`, {
        method: "POST",
        body: JSON.stringify({})
      }),
      "已发布不可变版本"
    );
  }

  async function upload(file) {
    if (!file || !selected) return;
    const body = new FormData();
    body.append("file", file);
    const result = await run(
      () => api(`/api/resumes/${selected.id}/upload`, { method: "POST", body }),
      "简历已解析，请核对后发布"
    );
    if (result?.resume) {
      setText(result.resume.draft_text || "");
      setContentText(JSON.stringify(result.resume.draft_content || {}, null, 2));
    }
  }

  if (!resumes.length) {
    return (
      <Panel title="简历版本">
        <div className="inline-form">
          <input value={newName} onChange={(e) => setNewName(e.target.value)} placeholder="新简历名称" />
          <button onClick={createResume}>创建</button>
        </div>
      </Panel>
    );
  }
  return (
    <div className="split-layout">
      <aside className="side-list">
        <div className="side-create">
          <input value={newName} onChange={(e) => setNewName(e.target.value)} placeholder="新简历名称" />
          <button onClick={createResume}>+</button>
        </div>
        {resumes.map((resume) => (
          <button key={resume.id} className={selected?.id === resume.id ? "active" : ""} onClick={() => setSelectedId(resume.id)}>
            <strong>{resume.name}</strong>
            <span>{resume.versions?.length || 0} 个版本</span>
          </button>
        ))}
      </aside>
      <Panel title="简历工作台" actions={<span className="subtle">{selected?.versions?.length || 0} 个已发布版本</span>}>
        <div className="form-grid">
          <label>名称<input value={name} onChange={(e) => setName(e.target.value)} /></label>
          <label>目标方向<input value={direction} onChange={(e) => setDirection(e.target.value)} /></label>
        </div>
        <label className="file-drop">
          <input type="file" accept=".pdf,.docx,.txt,.md" onChange={(e) => upload(e.target.files?.[0])} />
          <strong>上传 PDF / DOCX / 文本</strong>
          <span>原文留在本地，解析后可继续编辑</span>
        </label>
        <label>草稿正文<textarea rows="15" value={text} onChange={(e) => setText(e.target.value)} /></label>
        <details className="structured-editor">
          <summary>结构化字段（JSON）</summary>
          <label>技能、经历、项目、教育等字段
            <textarea className="mono" rows="14" value={contentText} onChange={(e) => setContentText(e.target.value)} />
          </label>
        </details>
        <div className="actions">
          <button className="secondary" disabled={busy} onClick={saveDraft}>保存草稿</button>
          <button disabled={busy || !text.trim()} onClick={publish}>发布新版本</button>
        </div>
        <h3>版本历史</h3>
        <div className="timeline">
          {selected?.versions?.map((version) => (
            <div key={version.id}>
              <span>v{version.version_no}</span>
              <strong>{version.source_file_name || "在线编辑"}</strong>
              <small>{new Date(version.created_at).toLocaleString()}</small>
            </div>
          ))}
          {!selected?.versions?.length && <Empty>尚未发布版本。任务只能使用已发布版本。</Empty>}
        </div>
      </Panel>
    </div>
  );
}

function Strategies({ strategies, resumes, reload, notify }) {
  const [selectedId, setSelectedId] = useState(strategies[0]?.id || null);
  const selected = strategies.find((item) => item.id === selectedId) || strategies[0];
  const [name, setName] = useState("");
  const [resumeId, setResumeId] = useState("");
  const [configText, setConfigText] = useState("{}");

  useEffect(() => {
    if (!selectedId && strategies[0]) setSelectedId(strategies[0].id);
  }, [strategies, selectedId]);
  useEffect(() => {
    if (selected) {
      setName(selected.name);
      setResumeId(selected.resume_id || "");
      setConfigText(JSON.stringify(selected.config, null, 2));
    }
  }, [selected?.id]);

  async function save() {
    try {
      const config = JSON.parse(configText);
      await api(`/api/strategies/${selected.id}`, {
        method: "PATCH",
        body: JSON.stringify({
          name,
          resume_id: resumeId ? Number(resumeId) : null,
          config
        })
      });
      await reload();
      notify("策略已保存；运行中的任务不受影响", "success");
    } catch (error) {
      notify(error.message, "error");
    }
  }

  async function clone() {
    try {
      const created = await api("/api/strategies", {
        method: "POST",
        body: JSON.stringify({
          name: `${selected.name} 副本`,
          resume_id: resumeId ? Number(resumeId) : selected.resume_id,
          config: selected.config
        })
      });
      setSelectedId(created.id);
      await reload();
      notify("策略副本已创建", "success");
    } catch (error) {
      notify(error.message, "error");
    }
  }

  if (!selected) return <Empty>没有可用策略</Empty>;
  const config = selected.config || {};
  return (
    <div className="stack">
      <div className="strategy-tabs">
        {strategies.map((strategy) => (
          <button
            key={strategy.id}
            className={strategy.id === selected.id ? "active" : ""}
            onClick={() => setSelectedId(strategy.id)}
          >
            <strong>{strategy.name}</strong>
            <span>{resumes.find((resume) => resume.id === strategy.resume_id)?.name || "通用策略"}</span>
          </button>
        ))}
      </div>
      <div className="metrics">
        <Metric label="自动投递线" value={config.auto_threshold ?? 80} hint="最终分与语义分同时达到" />
        <Metric label="审核线" value={config.review_threshold ?? 70} />
        <Metric label="证据覆盖" value={`${Math.round((config.evidence_coverage_threshold ?? 0.7) * 100)}%`} />
        <Metric label="单次上限" value={config.max_send ?? 10} />
      </div>
      <Panel title="投递策略" actions={<div className="actions"><button className="secondary" onClick={clone}>复制策略</button><button onClick={save}>保存</button></div>}>
        <label>策略名称<input value={name} onChange={(e) => setName(e.target.value)} /></label>
        <label>归属简历
          <select value={resumeId} onChange={(e) => setResumeId(e.target.value)}>
            <option value="">不限定简历</option>
            {resumes.map((resume) => <option key={resume.id} value={resume.id}>{resume.name}</option>)}
          </select>
        </label>
        <div className="strategy-pills">
          {(config.search_keywords || []).slice(0, 8).map((keyword) => <span key={keyword}>{keyword}</span>)}
        </div>
        <label>完整策略 JSON<textarea className="mono" rows="24" value={configText} onChange={(e) => setConfigText(e.target.value)} /></label>
        <p className="hint">搜索关键词、硬规则、维度权重、每日限额都在这里调整。创建任务时会复制当前快照。</p>
      </Panel>
    </div>
  );
}

function Accounts({ accounts, versions, bindings, reload, notify }) {
  const [platform, setPlatform] = useState("boss");
  const [displayName, setDisplayName] = useState("");
  const [versionId, setVersionId] = useState(versions[0]?.id || "");
  const [accountId, setAccountId] = useState(accounts[0]?.id || "");

  useEffect(() => {
    if (!accountId && accounts[0]) setAccountId(accounts[0].id);
    if (!versionId && versions[0]) setVersionId(versions[0].id);
  }, [accounts, versions, accountId, versionId]);

  async function create() {
    if (!displayName.trim()) return notify("请输入账号名称", "error");
    try {
      await api("/api/accounts", {
        method: "POST",
        body: JSON.stringify({ platform, display_name: displayName.trim() })
      });
      setDisplayName("");
      await reload();
      notify("账号已创建，请启动登录", "success");
    } catch (error) {
      notify(error.message, "error");
    }
  }

  async function login(id) {
    try {
      await api(`/api/accounts/${id}/login`, { method: "POST" });
      await reload();
      notify("已下发登录任务；Worker 将打开 Chrome", "success");
    } catch (error) {
      notify(error.message, "error");
    }
  }

  async function openAccount(id) {
    try {
      const result = await api(`/api/accounts/${id}/open`, { method: "POST" });
      notify(result.message || "账号页面已打开", "success");
    } catch (error) {
      notify(error.message, "error");
    }
  }

  async function bind() {
    try {
      await api("/api/bindings", {
        method: "POST",
        body: JSON.stringify({
          resume_version_id: Number(versionId),
          platform_account_id: Number(accountId)
        })
      });
      await reload();
      notify("简历版本与账号已绑定", "success");
    } catch (error) {
      notify(error.message, "error");
    }
  }

  async function unbind(id) {
    try {
      await api(`/api/bindings/${id}`, { method: "DELETE" });
      await reload();
      notify("绑定已解除", "success");
    } catch (error) {
      notify(error.message, "error");
    }
  }

  function versionLabel(id) {
    const version = versions.find((item) => item.id === id);
    return version ? `简历 #${version.resume_id} / v${version.version_no}` : `版本 ${id}`;
  }
  return (
    <div className="stack">
      <Panel title="平台账号">
        <div className="inline-form">
          <select value={platform} onChange={(e) => setPlatform(e.target.value)}>
            <option value="boss">BOSS直聘</option>
            <option value="zhilian">智联招聘</option>
            <option value="liepin">猎聘</option>
          </select>
          <input value={displayName} onChange={(e) => setDisplayName(e.target.value)} placeholder="账号显示名称" />
          <button onClick={create}>新增账号</button>
        </div>
        <div className="account-grid">
          {accounts.map((account) => (
            <article key={account.id} className="account-card">
              <div><strong>{account.display_name}</strong><Badge value={account.login_status} /></div>
              <p>{platformName[account.platform]}</p>
              <code>{account.profile_dir}</code>
              <div className="actions">
                <button onClick={() => account.login_status === "logged_in" ? openAccount(account.id) : login(account.id)}>
                  {account.login_status === "logged_in" ? "打开账号页面" : "启动人工登录"}
                </button>
                {account.login_status === "logged_in" && (
                  <button className="secondary" onClick={() => login(account.id)}>重新登录</button>
                )}
              </div>
            </article>
          ))}
        </div>
      </Panel>
      <Panel title="简历版本绑定">
        <div className="inline-form wide">
          <select value={versionId} onChange={(e) => setVersionId(e.target.value)}>
            {versions.map((version) => <option key={version.id} value={version.id}>{versionLabel(version.id)}</option>)}
          </select>
          <select value={accountId} onChange={(e) => setAccountId(e.target.value)}>
            {accounts.map((account) => <option key={account.id} value={account.id}>{account.display_name} · {platformName[account.platform]}</option>)}
          </select>
          <button onClick={bind}>建立绑定</button>
        </div>
        <div className="binding-list">
          {bindings.map((binding) => {
            const account = accounts.find((item) => item.id === binding.platform_account_id);
            return <div key={binding.id}><span>{versionLabel(binding.resume_version_id)}</span><b>→</b><span>{account?.display_name || binding.platform_account_id}</span><button className="link danger" onClick={() => unbind(binding.id)}>解除</button></div>;
          })}
        </div>
      </Panel>
    </div>
  );
}

function Tasks({ tasks, accounts, versions, strategies, bindings, detail, setDetail, reload, notify }) {
  const [form, setForm] = useState({
    task_type: "search",
    platform: "boss",
    platform_account_id: "",
    resume_version_id: "",
    strategy_id: strategies[0]?.id || "",
    keywords: "",
    city: "杭州",
    max_send: 10,
    max_fetch: 30,
    dry_run: false,
    direct_company: "",
    direct_title: "",
    job_url: ""
  });

  useEffect(() => {
    const account = accounts.find((item) => item.id === Number(form.platform_account_id));
    if (!account && accounts[0]) {
      setForm((old) => ({
        ...old,
        platform: accounts[0].platform,
        platform_account_id: accounts[0].id
      }));
    }
    if (!form.resume_version_id && versions[0]) {
      setForm((old) => ({ ...old, resume_version_id: versions[0].id }));
    }
  }, [accounts, versions]);

  const eligibleVersions = useMemo(() => {
    const ids = new Set(
      bindings
        .filter((binding) => binding.platform_account_id === Number(form.platform_account_id))
        .map((binding) => binding.resume_version_id)
    );
    return versions.filter((version) => ids.has(version.id));
  }, [bindings, versions, form.platform_account_id]);
  const selectedVersion = versions.find((version) => version.id === Number(form.resume_version_id));
  const eligibleStrategies = useMemo(
    () => strategies.filter((strategy) =>
      !strategy.resume_id || strategy.resume_id === selectedVersion?.resume_id
    ),
    [strategies, selectedVersion?.resume_id]
  );
  useEffect(() => {
    if (!eligibleStrategies.some((strategy) => strategy.id === Number(form.strategy_id))) {
      setForm((old) => ({ ...old, strategy_id: eligibleStrategies[0]?.id || "" }));
    }
  }, [eligibleStrategies, form.strategy_id]);

  function changePlatform(accountValue) {
    const account = accounts.find((item) => item.id === Number(accountValue));
    setForm((old) => ({
      ...old,
      platform_account_id: Number(accountValue),
      platform: account?.platform || old.platform,
      resume_version_id: ""
    }));
  }

  async function createTask() {
    try {
      const payload = {
        ...form,
        platform_account_id: Number(form.platform_account_id),
        resume_version_id: Number(form.resume_version_id),
        strategy_id: Number(form.strategy_id),
        keywords: form.keywords.split(/[,，]/).map((item) => item.trim()).filter(Boolean),
        max_send: Number(form.max_send),
        max_fetch: Number(form.max_fetch)
      };
      const created = await api("/api/tasks", {
        method: "POST",
        body: JSON.stringify(payload)
      });
      await reload();
      await openTask(created.id);
      notify("任务已进入队列", "success");
    } catch (error) {
      notify(error.message, "error");
    }
  }

  async function openTask(id) {
    try {
      setDetail(await api(`/api/tasks/${id}`));
    } catch (error) {
      notify(error.message, "error");
    }
  }
  async function cancel(id) {
    try {
      await api(`/api/tasks/${id}/cancel`, { method: "POST" });
      await reload();
      notify("已请求取消", "success");
    } catch (error) {
      notify(error.message, "error");
    }
  }
  async function repeat(id) {
    try {
      const task = await api(`/api/tasks/${id}/repeat`, { method: "POST" });
      await reload();
      notify(`新任务 #${task.id} 已排队`, "success");
    } catch (error) {
      notify(error.message, "error");
    }
  }
  async function review(candidateId, action) {
    try {
      await api(`/api/candidates/${candidateId}/${action}`, { method: "POST" });
      if (detail) await openTask(detail.id);
      await reload();
      notify(action === "approve" ? "已下发人工投递任务" : "已拒绝候选", "success");
    } catch (error) {
      notify(error.message, "error");
    }
  }

  return (
    <div className="task-layout">
      <Panel title="创建任务">
        <div className="form-grid">
          <label>任务类型
            <select value={form.task_type} onChange={(e) => setForm({ ...form, task_type: e.target.value })}>
              <option value="search">关键词搜索</option>
              <option value="direct">定向岗位</option>
            </select>
          </label>
          <label>平台账号
            <select value={form.platform_account_id} onChange={(e) => changePlatform(e.target.value)}>
              <option value="">请选择</option>
              {accounts.map((account) => <option key={account.id} value={account.id}>{account.display_name} · {platformName[account.platform]}</option>)}
            </select>
          </label>
          <label>简历版本
            <select value={form.resume_version_id} onChange={(e) => setForm({ ...form, resume_version_id: e.target.value })}>
              <option value="">请选择已绑定版本</option>
              {eligibleVersions.map((version) => <option key={version.id} value={version.id}>简历 #{version.resume_id} / v{version.version_no}</option>)}
            </select>
          </label>
          <label>投递策略
            <select value={form.strategy_id} onChange={(e) => setForm({ ...form, strategy_id: e.target.value })}>
              {eligibleStrategies.map((strategy) => <option key={strategy.id} value={strategy.id}>{strategy.name}</option>)}
            </select>
          </label>
        </div>
        {form.task_type === "search" ? (
          <div className="form-grid">
            <label>搜索关键词<input value={form.keywords} onChange={(e) => setForm({ ...form, keywords: e.target.value })} placeholder="留空则使用策略关键词" /></label>
            <label>城市<input value={form.city} onChange={(e) => setForm({ ...form, city: e.target.value })} /></label>
            <label>最多抓取<input type="number" min="1" max="100" value={form.max_fetch} onChange={(e) => setForm({ ...form, max_fetch: e.target.value })} /></label>
          </div>
        ) : (
          <div className="form-grid">
            <label>公司<input value={form.direct_company} onChange={(e) => setForm({ ...form, direct_company: e.target.value })} /></label>
            <label>岗位标题<input value={form.direct_title} onChange={(e) => setForm({ ...form, direct_title: e.target.value })} /></label>
            {form.platform === "boss" && <label>岗位 URL<input value={form.job_url} onChange={(e) => setForm({ ...form, job_url: e.target.value })} /></label>}
            <label>城市<input value={form.city} onChange={(e) => setForm({ ...form, city: e.target.value })} /></label>
          </div>
        )}
        <div className="form-grid compact">
          <label>最多投递<input type="number" min="0" max="90" value={form.max_send} onChange={(e) => setForm({ ...form, max_send: e.target.value })} /></label>
          <label className="check"><input type="checkbox" checked={form.dry_run} onChange={(e) => setForm({ ...form, dry_run: e.target.checked })} /> 仅分析，不真实投递</label>
        </div>
        <button onClick={createTask}>下发任务</button>
        <p className="hint">默认自动投递最终分与语义分均 ≥ 80、证据覆盖 ≥ 70% 且无反证的岗位；70–79 分进入审核。</p>
      </Panel>
      <Panel title="任务队列" actions={<button className="link" onClick={reload}>刷新</button>}>
        <div className="task-list">
          {tasks.map((task) => (
            <article key={task.id} className="task-row">
              <button className="task-main" onClick={() => openTask(task.id)}>
                <span>#{task.id}</span>
                <strong>{task.task_type === "login" ? "账号登录" : task.task_type === "apply_candidate" ? "人工批准投递" : task.input?.keywords?.join(" / ") || task.input?.direct_title || "任务"}</strong>
                <Badge value={task.status} />
                <div className="progress"><i style={{ width: `${task.progress || 0}%` }} /></div>
              </button>
              <div className="task-actions">
                {["queued", "running"].includes(task.status) && <button className="link danger" onClick={() => cancel(task.id)}>取消</button>}
                {["completed", "failed", "needs_human"].includes(task.status) && task.task_type !== "apply_candidate" && <button className="link" onClick={() => repeat(task.id)}>重复</button>}
              </div>
            </article>
          ))}
          {!tasks.length && <Empty>还没有任务</Empty>}
        </div>
      </Panel>
      {detail && <TaskDetail detail={detail} review={review} close={() => setDetail(null)} />}
    </div>
  );
}

function TaskDetail({ detail, review, close }) {
  return (
    <Panel
      className="task-detail"
      title={`任务 #${detail.id} · ${taskStatusName[detail.status] || detail.status}`}
      actions={<button className="link" onClick={close}>关闭</button>}
    >
      <div className="detail-head">
        <div className="progress large"><i style={{ width: `${detail.progress}%` }} /></div>
        <span>{detail.progress}%</span>
      </div>
      <div className="candidate-meta detail-stats">
        <span>投递 {detail.stats?.sent || 0}</span>
        <span>待审核 {detail.stats?.review || 0}</span>
        <span>跳过 {detail.stats?.skip || 0}</span>
        <span>失败 {detail.stats?.failed || 0}</span>
      </div>
      {detail.error && <div className="alert">{detail.error}</div>}
      <div className="candidate-list">
        {detail.candidates?.map((candidate) => (
          <article className="candidate" key={candidate.id}>
            <header>
              <div><h3>{candidate.title}</h3><p>{candidate.company} · {candidate.salary || "薪资未知"} · {candidate.city}</p></div>
              <div className="score-stack"><b>{candidate.final_score}</b><span>最终分</span></div>
            </header>
            <div className="candidate-meta">
              <Badge value={candidate.decision} />
              <span>规则 {candidate.rule_score}</span>
              <span>AI {candidate.semantic_score ?? "—"}</span>
              <span>覆盖 {Math.round(candidate.evidence_coverage * 100)}%</span>
              <span>置信 {candidate.confidence || "—"}</span>
              <Badge value={candidate.application_status} />
            </div>
            <p className="reason">{candidate.decision_reason}</p>
            {candidate.greeting && <blockquote>{candidate.greeting}</blockquote>}
            <details>
              <summary>查看 JD、匹配证据与缺口</summary>
              <h4>匹配证据</h4>
              <ul>{(candidate.evidence?.matched_evidence || []).map((item, index) => <li key={index}>{item}</li>)}</ul>
              <h4>缺口</h4>
              <ul>{[...(candidate.gaps?.gaps || []), ...(candidate.gaps?.blocking_gaps || []), ...(candidate.gaps?.contradictions || [])].map((item, index) => <li key={index}>{item}</li>)}</ul>
              <pre>{candidate.jd_text}</pre>
            </details>
            {candidate.decision === "review" && candidate.approval_status === "pending" && (
              <div className="actions">
                <button className="secondary" onClick={() => review(candidate.id, "reject")}>拒绝</button>
                <button onClick={() => review(candidate.id, "approve")}>批准并投递</button>
              </div>
            )}
          </article>
        ))}
        {!detail.candidates?.length && <Empty>任务尚未产生候选岗位</Empty>}
      </div>
      <details className="event-log">
        <summary>执行日志（{detail.events?.length || 0}）</summary>
        <div className="timeline">
          {(detail.events || []).map((event) => (
            <div key={event.id}>
              <span>{event.level}</span>
              <strong>{event.message}</strong>
              <small>{new Date(event.created_at).toLocaleString()}</small>
            </div>
          ))}
        </div>
      </details>
    </Panel>
  );
}

function Applications({ applications, versions, reload, notify }) {
  const [versionFilter, setVersionFilter] = useState("");
  const [platformFilter, setPlatformFilter] = useState("");
  const filtered = applications.filter((item) => {
    const versionMatch = !versionFilter || String(item.resume_version_id || "legacy") === versionFilter;
    const platformMatch = !platformFilter || item.platform === platformFilter;
    return versionMatch && platformMatch;
  });
  async function update(id, status) {
    try {
      await api(`/api/applications/${id}/outcome`, {
        method: "PATCH",
        body: JSON.stringify({ status, note: "" })
      });
      await reload();
      notify("结果状态已更新", "success");
    } catch (error) {
      notify(error.message, "error");
    }
  }
  return (
    <Panel title="投递与效果">
      <div className="inline-form wide">
        <select value={versionFilter} onChange={(e) => setVersionFilter(e.target.value)}>
          <option value="">全部简历版本</option>
          {versions.map((version) => <option key={version.id} value={version.id}>{version.resumeName} / v{version.version_no}</option>)}
          <option value="legacy">历史未归属</option>
        </select>
        <select value={platformFilter} onChange={(e) => setPlatformFilter(e.target.value)}>
          <option value="">全部平台</option>
          <option value="boss">BOSS直聘</option>
          <option value="zhilian">智联招聘</option>
          <option value="liepin">猎聘</option>
        </select>
      </div>
      <div className="application-table">
        <div className="table-head"><span>岗位</span><span>平台 / 版本</span><span>送达</span><span>结果</span></div>
        {filtered.map((item) => (
          <div className="table-row" key={item.id}>
            <span><strong>{item.title}</strong><small>{item.company} · {item.score} 分</small></span>
            <span>{platformName[item.platform] || item.platform}<small>简历版本 {item.resume_version_id || "历史未归属"}</small></span>
            <span><Badge value={item.status} /><small>{new Date(item.applied_at).toLocaleString()}</small></span>
            <span>
              <select value={item.outcome_status} onChange={(e) => update(item.id, e.target.value)}>
                {outcomeOptions.map(([value, label]) => <option key={value} value={value}>{label}</option>)}
              </select>
            </span>
          </div>
        ))}
        {!filtered.length && <Empty>当前筛选条件下没有投递记录</Empty>}
      </div>
    </Panel>
  );
}

function Interviews({ applications, versions, notify }) {
  const [history, setHistory] = useState([]);
  const [applicationId, setApplicationId] = useState("");
  const [versionId, setVersionId] = useState(versions[0]?.id || "");
  const [mode, setMode] = useState("live");
  const [consent, setConsent] = useState(false);
  const [jobTitle, setJobTitle] = useState("");
  const [company, setCompany] = useState("");
  const [jdText, setJdText] = useState("");

  async function load() {
    try {
      setHistory(await api("/api/interviews"));
    } catch (error) {
      notify(error.message, "error");
    }
  }
  useEffect(() => { load(); }, []);
  useEffect(() => {
    if (!versionId && versions[0]) setVersionId(versions[0].id);
  }, [versions, versionId]);
  useEffect(() => {
    const selected = applications.find((item) => String(item.id) === String(applicationId));
    if (selected) {
      setJobTitle(selected.title || "");
      setCompany(selected.company || "");
      if (selected.resume_version_id) setVersionId(selected.resume_version_id);
    }
  }, [applicationId, applications]);

  async function start() {
    if (mode === "live" && !consent) {
      return notify("真实面试开始前，请确认已告知面试官并获得同意", "error");
    }
    try {
      const session = await api("/api/interviews", {
        method: "POST",
        body: JSON.stringify({
          application_id: applicationId ? Number(applicationId) : null,
          resume_version_id: versionId ? Number(versionId) : null,
          job_title: jobTitle,
          company,
          jd_text: jdText,
          mode,
          consent_confirmed: consent
        })
      });
      await api(`/api/interviews/${session.id}/start`, { method: "POST" });
      const target = `jobhunter://interview/start?session=${encodeURIComponent(session.id)}`;
      window.location.href = target;
      notify("已请求启动桌面面试窗口", "success");
      await load();
    } catch (error) {
      notify(`${error.message}。请确认 Electron 面试客户端已安装。`, "error");
    }
  }

  async function remove(id) {
    if (!window.confirm("删除这场面试的录音、转写和问答记录？")) return;
    try {
      await api(`/api/interviews/${id}`, { method: "DELETE" });
      await load();
      notify("面试记录已删除", "success");
    } catch (error) {
      notify(error.message, "error");
    }
  }

  return (
    <div className="stack">
      <Panel title="开始面试" actions={<button onClick={start}>进入CLI模式</button>}>
        <div className="inline-form wide">
          <select value={applicationId} onChange={(event) => setApplicationId(event.target.value)}>
            <option value="">手动输入岗位</option>
            {applications.map((item) => (
              <option key={item.id} value={item.id}>{item.title} · {item.company}</option>
            ))}
          </select>
          <select value={versionId} onChange={(event) => setVersionId(event.target.value)}>
            {versions.map((version) => <option key={version.id} value={version.id}>{version.resumeName} / v{version.version_no}</option>)}
          </select>
          <select value={mode} onChange={(event) => setMode(event.target.value)}>
            <option value="live">真实面试</option>
            <option value="practice">模拟练习</option>
          </select>
        </div>
        <label>岗位标题<input value={jobTitle} onChange={(event) => setJobTitle(event.target.value)} /></label>
        <label>公司<input value={company} onChange={(event) => setCompany(event.target.value)} /></label>
        <label>岗位 JD（可选）<textarea rows="8" value={jdText} onChange={(event) => setJdText(event.target.value)} /></label>
        <label className="checkbox-row">
          <input type="checkbox" checked={consent} onChange={(event) => setConsent(event.target.checked)} />
          我已告知面试官本次会话将进行录音并使用 AI 辅助，且已获得对方同意
        </label>
        <p className="hint">桌面顶部会持续显示录音状态；暂停按钮会停止上传和本地录制。服务端不保存音频。</p>
      </Panel>
      <Panel title="面试记录" actions={<button className="secondary" onClick={load}>刷新</button>}>
        <div className="application-table">
          <div className="table-head"><span>岗位</span><span>模式 / 状态</span><span>开始时间</span><span>操作</span></div>
          {history.map((item) => (
            <div className="table-row" key={item.id}>
              <span><strong>{item.job_title}</strong><small>{item.company}</small></span>
              <span>{item.mode === "live" ? "真实面试" : "模拟练习"}<small>{item.status}</small></span>
              <span>{new Date(item.started_at || item.created_at).toLocaleString()}</span>
              <span><button className="secondary" onClick={() => remove(item.id)}>删除</button></span>
            </div>
          ))}
          {!history.length && <Empty>还没有面试记录</Empty>}
        </div>
      </Panel>
    </div>
  );
}

function soundLevelLabel(level) {
  if (level > 0.08) return "强";
  if (level > 0.025) return "正常";
  return "弱";
}

function InterviewOverlay({ sessionId }) {
  const [session, setSession] = useState(null);
  const [socketReady, setSocketReady] = useState(false);
  const [recording, setRecording] = useState(false);
  const [paused, setPaused] = useState(false);
  const [expanded, setExpanded] = useState(false);
  const [error, setError] = useState("");
  const [status, setStatus] = useState("准备中");
  const [transcript, setTranscript] = useState([]);
  const [questions, setQuestions] = useState([]);
  const [suggestions, setSuggestions] = useState([]);
  const [chatMessages, setChatMessages] = useState([]);
  const [command, setCommand] = useState("");
  const [levels, setLevels] = useState({ interviewer: 0, candidate: 0 });
  const [channelStatus, setChannelStatus] = useState({ interviewer: "idle", candidate: "idle" });
  const socketRef = useRef(null);
  const streamsRef = useRef([]);
  const nodesRef = useRef([]);
  const contextRef = useRef(null);
  const recordersRef = useRef([]);
  const chunksRef = useRef({ interviewer: [], candidate: [] });
  const commandRef = useRef(null);
  const pausedRef = useRef(false);

  function toggleExpanded() {
    setExpanded((value) => {
      const next = !value;
      window.interviewDesktop?.setExpanded(next);
      return next;
    });
  }

  useEffect(() => {
    api(`/api/interviews/${sessionId}`)
      .then((data) => {
        setSession(data);
        setTranscript(data.transcripts || []);
        setQuestions(data.questions || []);
        setSuggestions(data.suggestions || []);
        setChatMessages(data.chat_messages || []);
      })
      .catch((reason) => setError(reason.message));
  }, [sessionId]);
  useEffect(() => {
    document.body.classList.add("interview-overlay-body");
    const desktop = window.interviewDesktop;
    const removeFocus = desktop?.onFocusCommand(() => commandRef.current?.focus());
    const removeExpanded = desktop?.onToggleExpanded(toggleExpanded);
    return () => {
      document.body.classList.remove("interview-overlay-body");
      removeFocus?.();
      removeExpanded?.();
    };
  }, []);
  useEffect(() => {
    const removePause = window.interviewDesktop?.onTogglePause(() => {
      if (recording) togglePause();
    });
    return () => removePause?.();
  }, [recording, paused]);

  function sendJson(payload) {
    const socket = socketRef.current;
    if (socket && socket.readyState === WebSocket.OPEN) socket.send(JSON.stringify(payload));
  }

  function handleEvent(event) {
    if (!event || !event.type) return;
    if (event.type === "asr.ready") {
      setSocketReady(true);
      setStatus("腾讯云 ASR 转写中");
      setChannelStatus({ interviewer: "connecting", candidate: "connecting" });
    } else if (event.type === "asr.status") {
      const state = event.data?.state;
      const channel = event.data?.channel === "candidate" ? "candidate" : "interviewer";
      setChannelStatus((current) => ({ ...current, [channel]: state || "unknown" }));
      const label = channel === "candidate" ? "我" : "面试官";
      if (state === "reconnecting") setStatus(`${label}通道重连中`);
      else if (state === "connected") setStatus("腾讯云 ASR 转写中");
    } else if (event.type === "transcript.partial" || event.type === "transcript.final") {
      const row = event.data;
      setTranscript((items) => {
        const index = items.findIndex((item) => item.channel === row.channel && item.segment_id === row.segment_id);
        if (index < 0) return [...items, row];
        const next = [...items];
        next[index] = row;
        return next;
      });
    } else if (event.type === "question.created") {
      setQuestions((items) => [...items, event.data]);
    } else if (event.type === "suggestion.created") {
      setSuggestions((items) => [...items, event.data]);
    } else if (event.type === "chat.response") {
      const answer = event.data || {};
      setChatMessages((items) => [...items, { role: "assistant", content: answer.answer_30s || JSON.stringify(answer) }]);
    } else if (event.type === "coach.error" || event.type === "asr.error") {
      setError(event.message || "助手服务异常");
    } else if (event.type === "session.stopped") {
      setStatus("已结束");
    }
  }

  function connectSocket() {
    return new Promise((resolve, reject) => {
      if (socketRef.current && socketRef.current.readyState === WebSocket.OPEN) {
        resolve(socketRef.current);
        return;
      }
      const protocol = window.location.protocol === "https:" ? "wss:" : "ws:";
      const socket = new WebSocket(`${protocol}//${window.location.host}/ws/interviews/${sessionId}`);
      socketRef.current = socket;
      socket.onopen = () => resolve(socket);
      socket.onerror = () => reject(new Error("无法连接本地面试通道"));
      socket.onmessage = (message) => {
        try { handleEvent(JSON.parse(message.data)); } catch (_) {}
      };
      socket.onclose = () => setSocketReady(false);
    });
  }

  async function attachChannel(stream, channel) {
    const context = contextRef.current;
    const source = context.createMediaStreamSource(stream);
    const node = new AudioWorkletNode(context, "interview-pcm-processor", {
      processorOptions: { channel, targetRate: 16000, chunkSamples: 3200 }
    });
    const mute = context.createGain();
    mute.gain.value = 0;
    source.connect(node);
    node.connect(mute);
    mute.connect(context.destination);
    nodesRef.current.push(source, node, mute);
    node.port.onmessage = (event) => {
      if (event.data?.type !== "pcm") return;
      setLevels((current) => ({ ...current, [channel === 0 ? "interviewer" : "candidate"]: event.data.level }));
      if (socketRef.current?.readyState === WebSocket.OPEN && !pausedRef.current) {
        const pcm = new Uint8Array(event.data.pcm.byteLength + 1);
        pcm[0] = channel;
        pcm.set(new Uint8Array(event.data.pcm), 1);
        socketRef.current.send(pcm.buffer);
      }
    };
    const audioOnly = new MediaStream(stream.getAudioTracks());
    if (window.MediaRecorder) {
      const recorder = new MediaRecorder(audioOnly, { mimeType: "audio/webm;codecs=opus" });
      recorder.ondataavailable = (event) => {
        if (event.data.size) chunksRef.current[channel === 0 ? "interviewer" : "candidate"].push(event.data);
      };
      recorder.start(1000);
      recordersRef.current.push(recorder);
    }
  }

  async function startRecording() {
    setError("");
    setStatus("请求设备权限");
    try {
      const socket = await connectSocket();
      const mic = await navigator.mediaDevices.getUserMedia({
        audio: { channelCount: 1, echoCancellation: true, noiseSuppression: true, autoGainControl: true }
      });
      const system = await navigator.mediaDevices.getDisplayMedia({ audio: true, video: true });
      if (!system.getAudioTracks().length) {
        system.getTracks().forEach((track) => track.stop());
        mic.getTracks().forEach((track) => track.stop());
        throw new Error("没有获取到系统音频。请选择共享屏幕/窗口并勾选共享音频");
      }
      streamsRef.current = [mic, system];
      const context = new AudioContext();
      contextRef.current = context;
      await context.audioWorklet.addModule("/interview-audio-worklet.js");
      chunksRef.current = { interviewer: [], candidate: [] };
      await attachChannel(system, 0);
      await attachChannel(mic, 1);
      socket.send(JSON.stringify({
        type: "audio.start",
        session_id: sessionId,
        sample_rate: 16000,
        encoding: "pcm_s16le"
      }));
      await api(`/api/interviews/${sessionId}/start`, { method: "POST" });
      setRecording(true);
      setPaused(false);
      pausedRef.current = false;
      setStatus("录音中");
    } catch (reason) {
      streamsRef.current.forEach((stream) => stream.getTracks().forEach((track) => track.stop()));
      recordersRef.current.forEach((recorder) => { try { recorder.stop(); } catch (_) {} });
      try { await contextRef.current?.close(); } catch (_) {}
      streamsRef.current = [];
      recordersRef.current = [];
      nodesRef.current = [];
      setError(reason.message);
      setStatus("启动失败");
    }
  }

  async function togglePause() {
    if (!recording) return;
    const next = !paused;
    if (next) {
      sendJson({ type: "session.pause" });
      recordersRef.current.forEach((recorder) => recorder.state === "recording" && recorder.pause());
      pausedRef.current = true;
      setStatus("已暂停");
    } else {
      sendJson({ type: "session.resume" });
      recordersRef.current.forEach((recorder) => recorder.state === "paused" && recorder.resume());
      pausedRef.current = false;
      setStatus("录音中");
    }
    setPaused(next);
  }

  async function stopRecording() {
    sendJson({ type: "session.stop" });
    recordersRef.current.forEach((recorder) => recorder.state !== "inactive" && recorder.stop());
    await new Promise((resolve) => window.setTimeout(resolve, 800));
    for (const channel of ["interviewer", "candidate"]) {
      const chunks = chunksRef.current[channel] || [];
      if (!chunks.length) continue;
      const blob = new Blob(chunks, { type: "audio/webm" });
      const form = new FormData();
      form.append("channel", channel);
      form.append("file", blob, `${channel}.webm`);
      try { await api(`/api/interviews/${sessionId}/recordings`, { method: "POST", body: form }); } catch (_) {}
    }
    streamsRef.current.forEach((stream) => stream.getTracks().forEach((track) => track.stop()));
    nodesRef.current.forEach((node) => { try { node.disconnect(); } catch (_) {} });
    nodesRef.current = [];
    recordersRef.current = [];
    setRecording(false);
    setStatus("已结束");
    try { await api(`/api/interviews/${sessionId}/stop`, { method: "POST" }); } catch (_) {}
    socketRef.current?.close();
  }

  async function askModel() {
    const text = command.trim();
    if (!text) return;
    setCommand("");
    setChatMessages((items) => [...items, { role: "user", content: text }]);
    try {
      await connectSocket();
      sendJson({ type: "chat.request", message: text });
    } catch (reason) {
      setError(reason.message);
    }
  }

  const latestQuestion = questions[questions.length - 1];
  const latestSuggestion = suggestions[suggestions.length - 1];
  return (
    <div className={`interview-overlay ${expanded ? "expanded" : ""}`}>
      <div className="interview-topline">
        <span className="recording-dot" style={{ background: recording && !paused ? "#ef4444" : "#64748b" }} />
        <strong>{session?.job_title || "面试助手"}</strong>
        <span>{status}</span>
        <span className="sound">面试官 {soundLevelLabel(levels.interviewer)} · 我 {soundLevelLabel(levels.candidate)}</span>
        <span className="sound">通道：面试官 {channelStatus.interviewer} · 我 {channelStatus.candidate}</span>
        <button className="secondary" onClick={recording ? togglePause : startRecording}>{recording ? (paused ? "继续" : "暂停") : "开始录音"}</button>
        <button className="secondary" onClick={toggleExpanded}>{expanded ? "收起" : "展开"}</button>
        <button className="danger" onClick={stopRecording}>结束</button>
      </div>
      {error && <div className="interview-error">{error}</div>}
      <div className="interview-live-grid">
        <section className="interview-question">
          <small>面试官问题</small>
          <strong>{latestQuestion?.question || "等待识别到完整问题…"}</strong>
          <p>{latestSuggestion?.answer_30s || "答案将在问题完整后生成"}</p>
          {!!latestSuggestion?.evidence?.length && (
            <ul>{latestSuggestion.evidence.map((item, index) => <li key={index}>{item}</li>)}</ul>
          )}
          {!!latestSuggestion?.gaps?.length && <small>风险：{latestSuggestion.gaps.join("；")}</small>}
        </section>
        <section className="interview-transcript">
          <small>实时字幕</small>
          <div>
            {transcript.slice(-18).map((item) => (
              <p key={`${item.channel}-${item.segment_id}`}>
                <b>{item.channel === "interviewer" ? "面试官" : "我"}</b> {item.text}
              </p>
            ))}
            {!transcript.length && <p className="hint">录音开始后显示双轨字幕</p>}
          </div>
        </section>
      </div>
      <div className="interview-command">
        <input ref={commandRef} value={command} onChange={(event) => setCommand(event.target.value)} onKeyDown={(event) => event.key === "Enter" && askModel()} placeholder="Ctrl+Shift+Space：随时问模型…" />
        <button onClick={askModel}>发送</button>
      </div>
      {expanded && <div className="interview-chat">
        {chatMessages.map((item, index) => <p key={index}><b>{item.role === "user" ? "我" : "助手"}</b>{item.content}</p>)}
      </div>}
    </div>
  );
}

function Settings({ notify }) {
  const [status, setStatus] = useState(null);
  const [apiKey, setApiKey] = useState("");
  const [model, setModel] = useState("deepseek-chat");
  const [baseUrl, setBaseUrl] = useState("https://api.deepseek.com");
  const [interviewStatus, setInterviewStatus] = useState(null);
  const [asrAppId, setAsrAppId] = useState("");
  const [asrSecretId, setAsrSecretId] = useState("");
  const [asrSecretKey, setAsrSecretKey] = useState("");
  const [asrEngine, setAsrEngine] = useState("Hy-ASR-3.0-preview");
  const [asrHotwordId, setAsrHotwordId] = useState("");
  const [retentionDays, setRetentionDays] = useState(7);

  async function load() {
    try {
      const data = await api("/api/settings");
      setStatus(data.deepseek);
      setModel(data.deepseek.model || "deepseek-chat");
      setBaseUrl(data.deepseek.base_url || "https://api.deepseek.com");
      setInterviewStatus(data.interview);
      setAsrAppId(data.interview?.app_id || "");
      setAsrEngine(data.interview?.engine || "Hy-ASR-3.0-preview");
      setAsrHotwordId(data.interview?.hotword_id || "");
      setRetentionDays(data.interview?.retention_days ?? 7);
    } catch (error) {
      notify(error.message, "error");
    }
  }

  async function saveInterview(clearSecretKey = false) {
    try {
      const data = await api("/api/settings/interview", {
        method: "PUT",
        body: JSON.stringify({
          app_id: asrAppId,
          secret_id: asrSecretId,
          secret_key: asrSecretKey,
          engine: asrEngine,
          hotword_id: asrHotwordId,
          retention_days: Number(retentionDays),
          clear_secret_key: clearSecretKey
        })
      });
      setInterviewStatus(data.interview);
      setAsrSecretId("");
      setAsrSecretKey("");
      notify(clearSecretKey ? "腾讯云 ASR 密钥已清除" : "腾讯云 ASR 配置已保存", "success");
    } catch (error) {
      notify(error.message, "error");
    }
  }
  useEffect(() => { load(); }, []);

  async function save(clearApiKey = false) {
    try {
      const data = await api("/api/settings/deepseek", {
        method: "PUT",
        body: JSON.stringify({
          api_key: apiKey,
          model,
          base_url: baseUrl,
          clear_api_key: clearApiKey
        })
      });
      setStatus(data.deepseek);
      setApiKey("");
      notify(clearApiKey ? "DeepSeek 密钥已清除" : "DeepSeek 配置已保存", "success");
    } catch (error) {
      notify(error.message, "error");
    }
  }

  return (
    <div className="stack">
      <Panel
        title="DeepSeek 配置"
        actions={<button onClick={() => save(false)}>保存配置</button>}
      >
        <div className="metrics">
          <Metric label="配置状态" value={status?.configured ? "已配置" : "未配置"} />
          <Metric label="模型" value={status?.model || model} />
          <Metric label="调用地址" value={status?.base_url || baseUrl} />
        </div>
        <label>
          API Key
          <input
            type="password"
            autoComplete="off"
            value={apiKey}
            onChange={(event) => setApiKey(event.target.value)}
            placeholder={status?.configured ? "已配置；留空表示不修改" : "请输入 DeepSeek API Key"}
          />
        </label>
        <label>模型<input value={model} onChange={(event) => setModel(event.target.value)} /></label>
        <label>Base URL<input value={baseUrl} onChange={(event) => setBaseUrl(event.target.value)} /></label>
        <p className="hint">密钥只写入本机后端配置文件，不会通过状态接口回显。配置文件：{status?.env_path || ".env"}</p>
        {status?.configured && (
          <div className="actions">
            <button className="secondary" onClick={() => save(true)}>清除 API Key</button>
          </div>
        )}
      </Panel>
      <Panel
        title="腾讯云实时 ASR 2.0"
        actions={<button onClick={() => saveInterview(false)}>保存配置</button>}
      >
        <div className="metrics">
          <Metric label="服务" value="腾讯云 ASR 2.0" />
          <Metric label="状态" value={interviewStatus?.configured ? "已配置" : "未配置"} />
          <Metric label="引擎" value={interviewStatus?.engine || asrEngine} />          <Metric label="本地留存" value={`${interviewStatus?.retention_days ?? retentionDays} 天`} />
        </div>
        <label>
          AppID
          <input
            value={asrAppId}
            onChange={(event) => setAsrAppId(event.target.value)}
            placeholder="腾讯云账号中心 APPID"
          />
        </label>
        <label>
          SecretID
          <input
            autoComplete="off"
            value={asrSecretId}
            onChange={(event) => setAsrSecretId(event.target.value)}
            placeholder={interviewStatus?.secret_id_configured ? "已配置；留空表示不修改" : "API 密钥 SecretID"}
          />
        </label>
        <label>
          SecretKey
          <input
            type="password"
            autoComplete="off"
            value={asrSecretKey}
            onChange={(event) => setAsrSecretKey(event.target.value)}
            placeholder={interviewStatus?.secret_key_configured ? "已配置；留空表示不修改" : "API 密钥 SecretKey"}
          />
        </label>
        <label>
          识别引擎
          <select value={asrEngine} onChange={(event) => setAsrEngine(event.target.value)}>
            <option value="Hy-ASR-3.0-preview">Hy-ASR-3.0-preview（大模型 2.0，5 分钟，推荐）</option>
            <option value="16k_zh_en">16k_zh_en（大模型 1.0，长连接）</option>
          </select>
        </label>
        <label>
          热词表 ID（可选）
          <input
            value={asrHotwordId}
            onChange={(event) => setAsrHotwordId(event.target.value)}
            placeholder="腾讯云控制台创建的热词表 ID"
          />
        </label>
        <label>
          录音与文字留存天数
          <input
            type="number"
            min="0"
            max="30"
            value={retentionDays}
            onChange={(event) => setRetentionDays(event.target.value)}
          />
        </label>
        <p className="hint">
          音频会发送到腾讯云实时 ASR；面试官声音与麦克风分两条 WebSocket，分别标记为“面试官/我”。
          真实面试录音前必须告知对方。密钥只写入本机 .env，不会通过状态接口回显。
        </p>
        {interviewStatus?.secret_key_configured && (
          <div className="actions">
            <button className="secondary" onClick={() => saveInterview(true)}>清除 SecretKey</button>
          </div>
        )}
      </Panel>
    </div>
  );
}

function App() {
  const [tab, setTab] = useState(() => window.location.hash.slice(1) || "dashboard");
  const [dashboard, setDashboard] = useState(null);
  const [resumes, setResumes] = useState([]);
  const [strategies, setStrategies] = useState([]);
  const [accounts, setAccounts] = useState([]);
  const [bindings, setBindings] = useState([]);
  const [tasks, setTasks] = useState([]);
  const [applications, setApplications] = useState([]);
  const [taskDetail, setTaskDetail] = useState(null);
  const [notice, setNotice] = useState(null);

  const notify = (message, type = "info") => {
    setNotice({ message, type });
    window.setTimeout(() => setNotice(null), 4500);
  };

  async function loadAll() {
    try {
      const [dash, resumeData, strategyData, accountData, bindingData, taskData, applicationData] = await Promise.all([
        api("/api/dashboard"),
        api("/api/resumes"),
        api("/api/strategies"),
        api("/api/accounts"),
        api("/api/bindings"),
        api("/api/tasks"),
        api("/api/applications")
      ]);
      setDashboard(dash);
      setResumes(resumeData);
      setStrategies(strategyData);
      setAccounts(accountData);
      setBindings(bindingData);
      setTasks(taskData);
      setApplications(applicationData);
      if (taskDetail) {
        try { setTaskDetail(await api(`/api/tasks/${taskDetail.id}`)); } catch (_) {}
      }
    } catch (error) {
      notify(error.message, "error");
    }
  }

  useEffect(() => { loadAll(); }, []);
  useEffect(() => {
    const onHashChange = () => setTab(window.location.hash.slice(1) || "dashboard");
    window.addEventListener("hashchange", onHashChange);
    return () => window.removeEventListener("hashchange", onHashChange);
  }, []);
  useEffect(() => {
    const timer = window.setInterval(() => {
      if (tasks.some((task) => ["queued", "running"].includes(task.status)) || taskDetail) loadAll();
    }, 2500);
    return () => window.clearInterval(timer);
  }, [tasks, taskDetail?.id]);

  const versions = resumes.flatMap((resume) =>
    (resume.versions || []).map((version) => ({ ...version, resumeName: resume.name }))
  );
  const nav = [
    ["dashboard", "总览"],
    ["resumes", "简历版本"],
    ["strategies", "投递策略"],
    ["accounts", "平台账号"],
    ["interviews", "面试助手"],
    ["tasks", "任务中心"],
    ["applications", "投递效果"],
    ["settings", "系统设置"]
  ];
  function selectTab(key) {
    setTab(key);
    window.location.hash = key;
  }
  return (
    <div className="app-shell">
      <aside className="nav">
        <div className="brand"><i>JH</i><div><strong>JobHunter</strong><small>求职工作台</small></div></div>
        <nav>
          {nav.map(([key, label]) => <button key={key} data-short={label.slice(0, 2)} className={tab === key ? "active" : ""} onClick={() => selectTab(key)}>{label}</button>)}
        </nav>
        <div className="nav-foot"><span className="pulse" />本地单用户模式</div>
      </aside>
      <main>
        <header className="topbar">
          <div><strong>{nav.find(([key]) => key === tab)?.[1]}</strong><span>{new Date().toLocaleDateString("zh-CN")}</span></div>
          <button className="link" onClick={loadAll}>刷新数据</button>
        </header>
        {notice && <div className={`toast ${notice.type}`}>{notice.message}</div>}
        {tab === "dashboard" && <Dashboard data={dashboard} versions={versions} accounts={accounts} />}
        {tab === "resumes" && <Resumes resumes={resumes} reload={loadAll} notify={notify} />}
        {tab === "strategies" && <Strategies strategies={strategies} resumes={resumes} reload={loadAll} notify={notify} />}
        {tab === "accounts" && <Accounts accounts={accounts} versions={versions} bindings={bindings} reload={loadAll} notify={notify} />}
        {tab === "interviews" && <Interviews applications={applications} versions={versions} notify={notify} />}
        {tab === "tasks" && <Tasks tasks={tasks} accounts={accounts} versions={versions} strategies={strategies} bindings={bindings} detail={taskDetail} setDetail={setTaskDetail} reload={loadAll} notify={notify} />}
        {tab === "applications" && <Applications applications={applications} versions={versions} reload={loadAll} notify={notify} />}
        {tab === "settings" && <Settings notify={notify} />}
      </main>
    </div>
  );
}

const query = new URLSearchParams(window.location.search);
const overlaySession = query.get("overlay") === "1" ? query.get("session") : "";
ReactDOM.createRoot(document.getElementById("root")).render(
  overlaySession ? <InterviewOverlay sessionId={overlaySession} /> : <App />
);

