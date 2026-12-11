import { useCallback, useEffect, useState } from "react";

async function apiJson(path, opts) {
  const res = await fetch(path, {
    headers: { "Content-Type": "application/json" },
    ...opts,
  });
  const data = await res.json();
  if (!res.ok) throw new Error(data.summary || data.detail || res.statusText);
  return data;
}

const MODE_TEXT = { keep: "挂住不灭", pulse: "只露当拍" };
const OPPOSITE = { keep: "pulse", pulse: "keep" };

function vecToken([fp, clr]) {
  if (fp && clr) return "障+清";
  if (clr) return "清除";
  if (fp) return "故障";
  return "干净";
}

function LampWindow({ window, size = 13 }) {
  const win = Array.isArray(window) ? window : [];
  return (
    <span className="lamp-window" aria-label={`可见窗口 ${win.join("")}`}>
      {win.map((v, i) => (
        <span
          key={i}
          className={`lamp ${v === 1 ? "lit" : "off"}`}
          style={{ width: size, height: size }}
          title={`第 ${i + 1} 拍：${v === 1 ? "提示亮" : "提示灭"}`}
        />
      ))}
    </span>
  );
}

function CaseCard({ c }) {
  return (
    <div className={`fault-case ${c.match ? "match" : "mismatch"}`}>
      <div className="fault-case-head">
        <b>{c.title}</b>
        <span className={`tag ${c.match ? "ok" : "bad"}`}>
          {c.match ? "逐拍一致" : "窗口脱节"}
        </span>
        {c.shared_sample && <span className="tag info">共享样本</span>}
      </div>
      <div className="fault-track">
        <span className="track-label">激励拍序</span>
        <span className="vec-seq">
          {c.vectors.map((v, i) => (
            <span key={i} className={`vec-chip vec-${v[1] ? "clr" : v[0] ? "fault" : "clean"}`}>
              {vecToken(v)}
            </span>
          ))}
        </span>
      </div>
      <div className="fault-track">
        <span className="track-label">提示可见窗</span>
        <LampWindow window={c.observed} />
        <span className="win-text">{c.observed.join(" → ")}</span>
      </div>
      <div className="fault-track dim">
        <span className="track-label">黄金期望</span>
        <LampWindow window={c.expected} size={11} />
        <span className="win-text">{c.expected.join(" → ")}</span>
      </div>
    </div>
  );
}

function ModeBlock({ mode, d }) {
  return (
    <section className="mode-block">
      <div className="mode-block-head">
        <h3>
          {MODE_TEXT[mode] || mode}
          <code className="mode-code">{mode}</code>
        </h3>
        <span className={`chip ${d.all_match ? "ok" : "bad"}`}>
          {d.all_match ? "本口径五段时序全对" : "本口径有脱节"}
        </span>
      </div>
      <div className="fault-cases">
        {d.cases.map((c) => (
          <CaseCard key={c.key} c={c} />
        ))}
      </div>
      {!!d.neighbor?.length && (
        <details className="neighbor-details" open={mode === "keep"}>
          <summary>邻路双钩九拍隔离取样（{d.neighbor.length} 步）</summary>
          <table className="neighbor-table">
            <thead>
              <tr>
                <th>拍</th>
                <th>甲激励</th>
                <th>甲钩状态</th>
                <th>乙激励</th>
                <th>乙钩状态</th>
                <th>隔离</th>
              </tr>
            </thead>
            <tbody>
              {d.neighbor.map((r) => (
                <tr key={r.step}>
                  <td>{r.step + 1}</td>
                  <td>{vecToken([r.a.fp, r.a.clr])}</td>
                  <td>
                    <LampWindow window={[r.a.observed]} size={12} />
                    <span className="win-text">{r.a.observed}</span>
                  </td>
                  <td>{vecToken([r.b.fp, r.b.clr])}</td>
                  <td>
                    <LampWindow window={[r.b.observed]} size={12} />
                    <span className="win-text">{r.b.observed}</span>
                  </td>
                  <td>{r.match ? <span className="tag ok">私有不串</span> : <span className="tag bad">串改</span>}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </details>
      )}
    </section>
  );
}

export default function FaultPage() {
  const [data, setData] = useState(null);
  const [err, setErr] = useState("");
  const [busy, setBusy] = useState("");

  const load = useCallback(async () => {
    setErr("");
    try {
      setData(await apiJson("/api/fault"));
    } catch (e) {
      setErr(String(e.message || e));
    }
  }, []);

  useEffect(() => {
    load();
  }, [load]);

  const run = async (mode) => {
    setBusy(mode);
    setErr("");
    try {
      setData(await apiJson("/api/fault", { method: "POST", body: JSON.stringify({ mode }) }));
    } catch (e) {
      setErr(String(e.message || e));
    } finally {
      setBusy("");
    }
  };

  const detail = data?.detail || {};
  const report = detail.report || null;
  const current = detail.current_mode || report?.current_mode || "keep";
  const contrast = report?.contrast || null;
  const modes = report?.modes || {};

  return (
    <section className="panel fault-page">
      <div className="panel-tools fault-actions">
        <button type="button" disabled={!!busy} onClick={() => run(current)}>
          {busy === current ? "复现中…" : `复现当前口径（${MODE_TEXT[current] || current}）`}
        </button>
        <button
          type="button"
          className="alt"
          disabled={!!busy}
          onClick={() => run(OPPOSITE[current] || "pulse")}
        >
          {busy === OPPOSITE[current] ? "切换复现中…" : `调换到对面（${MODE_TEXT[OPPOSITE[current]]}）并复现`}
        </button>
        <button type="button" className="alt" disabled={!!busy} onClick={() => run("both")}>
          {busy === "both" ? "双口径对拍中…" : "双口径对拍 · 核验结论对调"}
        </button>
        <button type="button" disabled={!!busy} onClick={load}>
          刷新报告
        </button>
      </div>

      {err && <p className="err">{err}</p>}
      {data?.ok === true && <span className="chip ok">故障窗口验收通过</span>}
      {data?.ok === false && <span className="chip bad">故障窗口未过</span>}

      <h2>{data?.title || "故障灯窗"}</h2>
      <p className="summary">{data?.summary || "读取中…"}</p>
      <p className="persist-note">
        口径选择落盘在控制面数据卷与 policies/fault_mode.conf：容器/进程冷启动后再查，
        仍按同一套「{MODE_TEXT[current] || current}」口径复现。
      </p>

      {!!data?.lines?.length && (
        <ol className="facts">
          {data.lines.map((line, i) => (
            <li key={i}>{line}</li>
          ))}
        </ol>
      )}

      {contrast?.available && (
        <section className="contrast-box">
          <h3>同一份「触发一次故障后紧跟干净拍」样本 · 两口径截然相反</h3>
          <div className="contrast-cards">
            <div className={`contrast-card ${contrast.keep_at_clean === 1 ? "lit-card" : ""}`}>
              <span className="contrast-mode">挂住不灭 keep</span>
              <LampWindow window={[contrast.keep_at_clean]} size={22} />
              <b>{contrast.keep_at_clean === 1 ? "干净拍仍挂亮" : "已熄灭"}</b>
            </div>
            <div className="contrast-vs">对拍</div>
            <div className={`contrast-card ${contrast.pulse_at_clean === 1 ? "lit-card" : ""}`}>
              <span className="contrast-mode">只露当拍 pulse</span>
              <LampWindow window={[contrast.pulse_at_clean]} size={22} />
              <b>{contrast.pulse_at_clean === 1 ? "仍亮" : "当拍过后即灭"}</b>
            </div>
          </div>
          <table className="flip-table">
            <thead>
              <tr>
                <th>样本组</th>
                <th>观察拍</th>
                <th>挂住不灭结论</th>
                <th>只露当拍结论</th>
                <th>调换后对调</th>
              </tr>
            </thead>
            <tbody>
              {contrast.flip_groups.map((g) => (
                <tr key={g.key}>
                  <td>{g.title}</td>
                  <td>第 {g.observe_cycle + 1} 拍</td>
                  <td>{g.keep_conclusion}</td>
                  <td>{g.pulse_conclusion}</td>
                  <td>
                    <span className={`tag ${g.conclusions_flip ? "ok" : "bad"}`}>
                      {g.conclusions_flip ? "结论对调" : "未对调"}
                    </span>
                  </td>
                </tr>
              ))}
              <tr>
                <td>全程无故障对照</td>
                <td>全程</td>
                <td>保持熄灭</td>
                <td>保持熄灭</td>
                <td>
                  <span className={`tag ${contrast.clean_control_ok ? "ok" : "bad"}`}>
                    {contrast.clean_control_ok ? "对照熄灭" : "对照漏亮"}
                  </span>
                </td>
              </tr>
              <tr>
                <td>邻路双钩 / 双线程旁听</td>
                <td>九拍 + 齐拍取样</td>
                <td colSpan={2}>甲乙私有状态互不串改</td>
                <td>
                  <span className={`tag ${contrast.neighbor_isolated ? "ok" : "bad"}`}>
                    {contrast.neighbor_isolated ? "彼此隔离" : "串改"}
                  </span>
                </td>
              </tr>
            </tbody>
          </table>
        </section>
      )}

      {Object.keys(modes).map((m) => (
        <ModeBlock key={m} mode={m} d={modes[m]} />
      ))}

      {!report && !err && <p className="summary">尚无报告：点上方按钮跑一次四段时序。</p>}

      {data?.table?.headers && (
        <details className="summary-table-details">
          <summary>终局摘要表（{data.table.rows.length} 行）</summary>
          <table>
            <thead>
              <tr>{data.table.headers.map((h) => <th key={h}>{h}</th>)}</tr>
            </thead>
            <tbody>
              {data.table.rows.map((row, i) => (
                <tr key={i}>{row.map((cell, j) => <td key={j}>{cell}</td>)}</tr>
              ))}
            </tbody>
          </table>
        </details>
      )}
    </section>
  );
}
