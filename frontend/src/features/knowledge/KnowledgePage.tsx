import { useEffect, useState, type ReactNode } from "react";
import { Button } from "@/components/ui/button";
import { Notice, PageHeader } from "@/components/ui/page";
import { api, post } from "@/lib/api";
import { speak } from "@/lib/legacy";
import {
  ConnectedLine,
  resolvedRule,
  type Category,
  type Contraction,
  type CSData,
  type IpaSymbol,
  type Payload,
  type Rule,
  type WeakForm,
} from "./ConnectedLine";

type Tab = "catalog" | "sandbox" | "cheatsheet";
type CheatTab = "weak_forms" | "contractions" | "ipa_symbols";
type SpeechOptions = { accent: string; style: string; display: string };

const TABS: [Tab, string][] = [["catalog", "规则图谱"], ["sandbox", "实时拆解"], ["cheatsheet", "速查手册"]];
const CHEAT_TABS: [CheatTab, string][] = [["weak_forms", "弱读词"], ["contractions", "缩读"], ["ipa_symbols", "音标符号"]];

function readHash() {
  return new URLSearchParams(location.hash.split("?")[1] || "");
}

function writeHash(params: Record<string, string>, replace = false) {
  const query = new URLSearchParams(Object.entries(params).filter(([, value]) => value)).toString();
  const url = "#/knowledge" + (query ? `?${query}` : "");
  history[replace ? "replaceState" : "pushState"](history.state, "", url);
}

function ruleLabel(payload: Payload, key: string) {
  return resolvedRule(payload, key)?.title_zh || key;
}

function collectHitRules(payload: Payload, data: CSData | null) {
  if (!data) return [];
  const specific = (data.links || []).some(link => ["cv_linking", "linking_r", "shared_consonant", "glide_j", "glide_w"].includes(link.type));
  const ids = new Set<string>();
  for (const token of data.tokens || []) {
    for (const phenomenon of token.phenomena || []) {
      if (specific && phenomenon === "linking") continue;
      const rule = resolvedRule(payload, phenomenon);
      if (rule) ids.add(rule.id);
    }
  }
  for (const link of data.links || []) {
    if (specific && link.type === "linking") continue;
    const rule = resolvedRule(payload, link.type);
    if (rule) ids.add(rule.id);
  }
  return [...ids].map(id => payload.rules.find(rule => rule.id === id)).filter((rule): rule is Rule => Boolean(rule));
}

function ConnectedExamples({ texts, options, payload, onRule }: { texts: string[]; options: SpeechOptions; payload: Payload; onRule: (rule: Rule) => void }) {
  const [data, setData] = useState<CSData[] | null>(null);
  const [error, setError] = useState("");
  useEffect(() => {
    let cancelled = false;
    setData(null);
    setError("");
    api<{ results: CSData[] }>("/api/connected-speech/annotate-batch", {
      method: "POST",
      body: JSON.stringify({ sentences: texts, accent: options.accent, style: options.style, display_mode: options.display }),
    }).then(result => {
      if (!cancelled) setData(result.results);
    }).catch((reason: Error) => {
      if (!cancelled) setError(reason.message);
    });
    return () => { cancelled = true; };
  }, [texts.join("\n"), options.accent, options.style, options.display]);
  if (error) return <p role="alert" className="text-sm text-destructive">加载例句失败：{error}</p>;
  if (!data) return <p className="text-sm text-muted-foreground">正在拆解例句…</p>;
  return <>{texts.map((text, index) => <div className="example-line" key={text + index}><ConnectedLine data={data[index]} payload={payload} onRule={onRule} /><Button size="xs" variant="ghost" aria-label={`朗读 ${text}`} onClick={() => void speak(text)}>▶</Button></div>)}</>;
}

function RuleCatalog({ payload, category, practice, setCategory, setPractice, openRule }: {
  payload: Payload;
  category: string;
  practice: string;
  setCategory: (value: string) => void;
  setPractice: (value: string) => void;
  openRule: (rule: Rule) => void;
}) {
  const rules = payload.rules.filter(rule => (!category || rule.category === category) && (!practice || rule.practice === practice));
  return <>
    <div className="knowledge-filters">
      <div className="filter-row"><span>分类</span>{[["", "全部"], ...payload.categories.map(item => [item.id, item.title_zh])].map(([id, label]) => <button type="button" key={id} className={category === id ? "chip active" : "chip"} onClick={() => setCategory(id)}>{label}</button>)}</div>
      <div className="filter-row"><span>学习方式</span>{[["", "全部"], ["produce", "建议模仿"], ["understand", "只需听懂"]].map(([id, label]) => <button type="button" key={id} className={practice === id ? "chip active" : "chip"} onClick={() => setPractice(id)}>{label}</button>)}</div>
    </div>
    <p className="knowledge-count">共 {rules.length} 条规则</p>
    <div className="rule-grid">{rules.map(rule => {
      const categoryName = payload.categories.find(item => item.id === rule.category)?.title_zh || rule.category;
      return <button type="button" className="rule-card" key={rule.id} onClick={() => openRule(rule)}>
        <div className="rule-card-top"><span className="rule-card-cat">{categoryName}</span><span className={"strategy-badge " + rule.practice}>{rule.practice === "produce" ? "建议模仿" : "只需听懂"}</span></div>
        <div className="rule-card-title">{rule.title_zh} <span>{rule.title_en}</span></div>
        <p>{rule.summary_zh}</p>
        <div className="rule-card-preview">{rule.preview_text} · [{rule.preview_ipa}]</div>
      </button>;
    })}</div>
  </>;
}

function RuleDetail({ rule, payload, options, setOptions, close, step, openSandbox, onRule }: {
  rule: Rule;
  payload: Payload;
  options: SpeechOptions;
  setOptions: (value: SpeechOptions) => void;
  close: () => void;
  step: (delta: number) => void;
  openSandbox: (text: string) => void;
  onRule: (rule: Rule) => void;
}) {
  const category = payload.categories.find(item => item.id === rule.category);
  return <article className="rule-detail">
    <div className="rule-detail-nav"><Button variant="ghost" size="sm" onClick={close}>← 返回规则图谱</Button><span>{category?.title_zh} · {rule.register}</span><Button variant="ghost" size="sm" onClick={() => step(-1)}>上一条</Button><Button variant="ghost" size="sm" onClick={() => step(1)}>下一条 →</Button></div>
    <header><h2>{rule.title_zh} <span>{rule.title_en}</span></h2><p>{rule.summary_zh}</p></header>
    <div className="rule-block"><h3>学习策略</h3><p>{rule.strategy_zh}</p></div>
    <div className="rule-block"><h3>触发条件与避坑边界</h3><div className="rule-trigger-exception"><div><strong className="ok">✓ 会发生</strong><ul>{rule.triggers.map(item => <li key={item}>{item}</li>)}</ul></div><div><strong className="no">✗ 避坑例外</strong><ul>{rule.exceptions.length ? rule.exceptions.map(item => <li key={item}>{item}</li>) : <li>暂无特殊例外</li>}</ul></div></div></div>
    <div className="rule-two-col"><div className="rule-block"><h3>发音动作</h3><p>{rule.articulation_zh}</p></div><div className="rule-block"><h3>听辨提示</h3><p>{rule.listening_zh}</p></div></div>
    {rule.accent_note && <p className="rule-accent">{rule.accent_note}</p>}
    <div className="rule-block"><div className="level-sub"><h3>示范例句</h3><div className="inline-controls"><select value={options.display} onChange={event => setOptions({ ...options, display: event.target.value })}><option value="learner">学习者音标</option><option value="ipa">IPA</option></select><select value={options.style} onChange={event => setOptions({ ...options, style: event.target.value })}><option value="natural">自然</option><option value="careful">清晰</option><option value="casual">随意</option></select></div></div>
      <div className="example-list">{rule.examples.map((example, index) => <div className="example-row" key={example.text + index}><div className="example-meta"><b>{example.text}</b><span>{example.zh}</span>{example.note && <small>{example.note}</small>}</div><ConnectedExamples texts={[example.text]} options={{ ...options, accent: rule.demo_accent || options.accent, style: options.style }} payload={payload} onRule={onRule} /><div className="example-actions"><Button size="xs" variant="outline" onClick={() => void speak(example.text, 0.9)}>原速</Button><Button size="xs" variant="ghost" onClick={() => void speak(example.text, 0.68)}>慢速</Button><Button size="xs" variant="ghost" onClick={() => openSandbox(example.text)}>拆解这句</Button></div></div>)}</div>
    </div>
  </article>;
}

function Sandbox({ payload, options, setOptions, onRule }: { payload: Payload; options: SpeechOptions; setOptions: (value: SpeechOptions) => void; onRule: (rule: Rule) => void }) {
  const [text, setText] = useState("");
  const [data, setData] = useState<CSData | null>(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [hitFilter, setHitFilter] = useState<string | null>(null);

  async function analyze(value = text) {
    if (!value.trim()) return;
    setBusy(true);
    setError("");
    try {
      const result = await post<{ results: CSData[] }>("/api/connected-speech/annotate-batch", { sentences: [value], accent: options.accent, style: options.style, display_mode: options.display });
      setData(result.results[0]);
      setHitFilter(null);
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : String(reason));
    } finally {
      setBusy(false);
    }
  }

  useEffect(() => {
    const query = readHash().get("text");
    const initial = query || payload.sandbox_presets[0] || "";
    setText(initial);
    if (initial) void analyze(initial);
  }, []);

  const hits = collectHitRules(payload, data);
  const selectedHit = hits.find(rule => rule.id === hitFilter) || null;
  return <section className="sandbox">
    <div className="sandbox-controls"><textarea value={text} onChange={event => setText(event.target.value)} rows={3} placeholder="输入一句英文，看看会连读、弱读或同化成什么样" /><div className="inline-controls"><select value={options.accent} onChange={event => setOptions({ ...options, accent: event.target.value })}><option value="en-US">美式 en-US</option><option value="en-GB">英式 en-GB</option></select><select value={options.style} onChange={event => setOptions({ ...options, style: event.target.value })}><option value="natural">自然语速</option><option value="careful">清晰慢速</option><option value="casual">快速口语</option></select><select value={options.display} onChange={event => setOptions({ ...options, display: event.target.value })}><option value="learner">学习者音标</option><option value="ipa">IPA</option></select><Button disabled={busy} onClick={() => void analyze()}>拆解</Button></div></div>
    <div className="sandbox-presets">{payload.sandbox_presets.map(preset => <button type="button" className="chip" key={preset} onClick={() => { setText(preset); void analyze(preset); }}>{preset}</button>)}</div>
    {error && <Notice kind="error">{error}</Notice>}
    {data && <div className="sandbox-result"><div className="sandbox-text"><ConnectedLine data={data} payload={payload} onRule={onRule} highlightRuleId={hitFilter} /><Button size="xs" variant="ghost" onClick={() => void speak(data.text)}>▶ 朗读</Button></div>
      <div className="sandbox-links"><span>本句涉及</span>{hits.length ? hits.map(rule => <button type="button" className={hitFilter === rule.id ? "chip active" : "chip"} key={rule.id} onClick={() => setHitFilter(hitFilter === rule.id ? null : rule.id)}>{rule.title_zh}</button>) : <em>没有命中已收录的音变规则</em>}</div>
      {(data.links || []).length > 0 && <div className="sandbox-arcs">{data.links!.map((link, index) => <span key={index}>{link.from_word} → {link.to_word} · {ruleLabel(payload, link.type)}</span>)}</div>}
      {selectedHit && <div className="rule-block sandbox-hit-detail"><h3>{selectedHit.title_zh}</h3><p>{selectedHit.summary_zh}</p><Button variant="outline" size="sm" onClick={() => onRule(selectedHit)}>查看规则详解 →</Button></div>}
    </div>}
  </section>;
}

function highlightTargetWord(sentence: string, targetWord: string, variant: "weak" | "strong" | "accent") {
  const primary = (targetWord || "").split(/[\/·,]/)[0]?.trim() || targetWord;
  if (!primary) return sentence;
  const safe = primary.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
  const matches = [...sentence.matchAll(new RegExp(`\\b${safe}('\\w+)?\\b`, "gi"))];
  if (!matches.length) return sentence;
  const match = variant === "weak" ? matches[0] : matches[matches.length - 1] || matches[0];
  const start = match.index || 0;
  const end = start + match[0].length;
  const className = variant === "strong" ? "cheat-hl-strong" : variant === "weak" ? "cheat-hl-weak" : "cheat-hl-accent";
  return <>{sentence.slice(0, start)}<mark className={className}>{sentence.slice(start, end)}</mark>{sentence.slice(end)}</>;
}

function Cheatsheet({ payload, onRule }: { payload: Payload; onRule: (rule: Rule) => void }) {
  const [tab, setTab] = useState<CheatTab>("weak_forms");
  const [query, setQuery] = useState("");
  const needle = query.trim().toLowerCase();
  const total = payload.cheatsheets[tab].length;
  const matches = (value: string) => value.toLowerCase().includes(needle);
  const weak = payload.cheatsheets.weak_forms.filter(item => !needle || matches([item.word, item.pos_zh, item.weak_example, item.weak_example_zh, item.strong_example, item.strong_example_zh].join(" ")));
  const contractions = payload.cheatsheets.contractions.filter(item => !needle || matches([item.full, item.reduced, item.example, item.example_zh, item.blocker].join(" ")));
  const ipa = payload.cheatsheets.ipa_symbols.filter(item => !needle || matches([item.symbol, item.learner, item.name_zh, item.cue_zh, item.example_word].join(" ")));
  const shown = tab === "weak_forms" ? weak.length : tab === "contractions" ? contractions.length : ipa.length;
  return <section className="cheatsheet">
    <div className="cheat-tabs">{CHEAT_TABS.map(([id, label]) => <button type="button" key={id} className={"chip" + (tab === id ? " active" : "")} onClick={() => setTab(id)}>{label}</button>)}</div>
    <div className="cheat-search"><input type="search" value={query} onChange={event => setQuery(event.target.value)} placeholder="搜索单词、释义、例句或音标" aria-label="速查手册搜索" /><span>{needle ? `匹配 ${shown} / ${total} 项` : `共 ${total} 项`}</span></div>
    {!shown ? <p className="empty-hint">{query ? "没有匹配的条目。" : "暂无内容。"}</p> : null}
    {tab === "weak_forms" && weak.length > 0 && <div className="cheat-table"><div className="cheat-row cheat-head"><span>词条</span><span>弱读</span><span>强读</span><span>弱读例句</span><span>强读例句</span></div>{weak.map(item => <div className="cheat-row" key={item.word}><span><b>{item.word}</b><small>{item.pos_zh}</small></span><span className="ipa">/{item.weak_ipa}/</span><span className="ipa">/{item.strong_ipa}/</span><span className="cheat-ex"><span>{highlightTargetWord(item.weak_example, item.word, "weak")}</span><small>{item.weak_example_zh}</small><Button size="xs" variant="ghost" onClick={() => void speak(item.weak_example)}>▶</Button></span><span className="cheat-ex"><span>{highlightTargetWord(item.strong_example, item.word, "strong")}</span><small>{item.strong_example_zh}</small><Button size="xs" variant="ghost" onClick={() => void speak(item.strong_example)}>▶</Button></span></div>)}</div>}
    {tab === "contractions" && contractions.length > 0 && <div className="cheat-table contractions"><div className="cheat-row cheat-head"><span>完整 → 缩读</span><span>音标</span><span>例句</span><span>禁用场景</span></div>{contractions.map(item => <div className="cheat-row" key={item.full + item.reduced}><span><b>{item.full}</b><small>→ {item.reduced}</small></span><span className="ipa">/{item.ipa}/</span><span className="cheat-ex"><span>{highlightTargetWord(item.example, item.reduced, "accent")}</span><small>{item.example_zh}</small><Button size="xs" variant="ghost" onClick={() => void speak(item.example)}>▶</Button></span><span>{item.blocker}</span></div>)}</div>}
    {tab === "ipa_symbols" && ipa.length > 0 && <div className="ipa-grid">{ipa.map(item => {
      const rule = payload.rules.find(candidate => candidate.id === item.rule_id);
      return <div className="ipa-card" key={item.symbol}><b>{item.symbol}</b><span>{item.learner} · {item.name_zh}</span><small>{item.cue_zh}</small><em>{item.example_word} [{item.example_ipa}]</em><div className="ipa-card-actions"><Button size="xs" variant="ghost" onClick={() => void speak(item.example_word)}>▶ 朗读</Button>{rule && <Button size="xs" variant="ghost" onClick={() => onRule(rule)}>查看规则</Button>}</div></div>;
    })}</div>}
  </section>;
}

export function KnowledgePage() {
  const [payload, setPayload] = useState<Payload | null>(null);
  const [error, setError] = useState("");
  const [tab, setTab] = useState<Tab>("catalog");
  const [currentRule, setCurrentRule] = useState<Rule | null>(null);
  const [category, setCategory] = useState("");
  const [practice, setPractice] = useState("");
  const [options, setOptionsState] = useState<SpeechOptions>(() => ({
    accent: localStorage.getItem("csAccent") || "en-US",
    style: localStorage.getItem("csStyle") || "natural",
    display: localStorage.getItem("csDisplay") || "learner",
  }));

  useEffect(() => {
    api<Payload>("/api/connected-speech/knowledge").then(setPayload).catch((reason: Error) => setError(reason.message));
    if (["csAccent", "csStyle", "csDisplay"].some(key => localStorage.getItem(key) === null)) {
      api<Record<string, string>>("/api/settings").then(settings => {
        setOptionsState(current => ({
          accent: localStorage.getItem("csAccent") || settings.csAccent || current.accent,
          style: localStorage.getItem("csStyle") || settings.csStyle || current.style,
          display: localStorage.getItem("csDisplay") || settings.csDisplay || current.display,
        }));
      }).catch(() => {});
    }
  }, []);

  function setOptions(value: SpeechOptions) {
    setOptionsState(value);
    try {
      localStorage.setItem("csAccent", value.accent);
      localStorage.setItem("csStyle", value.style);
      localStorage.setItem("csDisplay", value.display);
    } catch {
      // Preferences are optional when storage is blocked.
    }
  }

  function openRule(rule: Rule, tabValue: Tab = "catalog") {
    setTab(tabValue);
    setCurrentRule(rule);
    writeHash({ tab: tabValue, rule: rule.id });
  }

  function closeRule() {
    setCurrentRule(null);
    writeHash({ tab });
  }

  function stepRule(delta: number) {
    if (!payload || !currentRule) return;
    const rules = payload.rules.filter(rule => (!category || rule.category === category) && (!practice || rule.practice === practice));
    if (!rules.length) return;
    const index = rules.findIndex(rule => rule.id === currentRule.id);
    const next = rules[(index + delta + rules.length) % rules.length];
    openRule(next);
  }

  function openSandbox(text: string) {
    setCurrentRule(null);
    setTab("sandbox");
    writeHash({ tab: "sandbox", text });
  }

  function selectTab(next: Tab) {
    setTab(next);
    setCurrentRule(null);
    writeHash({ tab: next });
  }

  useEffect(() => {
    if (!payload) return;
    const apply = () => {
      const params = readHash();
      const nextTab = params.get("tab");
      setTab(nextTab === "sandbox" || nextTab === "cheatsheet" ? nextTab : "catalog");
      const rule = resolvedRule(payload, params.get("rule") || undefined);
      setCurrentRule(rule);
    };
    apply();
    window.addEventListener("popstate", apply);
    window.addEventListener("hashchange", apply);
    return () => {
      window.removeEventListener("popstate", apply);
      window.removeEventListener("hashchange", apply);
    };
  }, [payload]);

  return <div className="study-page knowledge-page" data-testid="knowledge-page">
    <PageHeader title="语音知识" description="把语流音变规则拆解成可以听懂、也可以模仿的教学卡片。" actions={<select className="btn" aria-label="默认口音" value={options.accent} onChange={event => setOptions({ ...options, accent: event.target.value })}><option value="en-US">美式 en-US</option><option value="en-GB">英式 en-GB</option></select>} />
    {error && <Notice kind="error" retry={() => location.reload()}>{error}</Notice>}
    {!payload && !error && <p role="status">正在载入语音知识…</p>}
    {payload && <>
      <nav className="knowledge-tabs" role="tablist" aria-label="语音知识">{TABS.map(([id, label]) => <button type="button" role="tab" aria-selected={tab === id} key={id} className={"chip" + (tab === id ? " active" : "")} onClick={() => selectTab(id)}>{label}</button>)}</nav>
      {tab === "catalog" && (currentRule
        ? <RuleDetail rule={currentRule} payload={payload} options={options} setOptions={setOptions} close={closeRule} step={stepRule} openSandbox={openSandbox} onRule={openRule} />
        : <RuleCatalog payload={payload} category={category} practice={practice} setCategory={setCategory} setPractice={setPractice} openRule={rule => openRule(rule)} />)}
      {tab === "sandbox" && <Sandbox payload={payload} options={options} setOptions={setOptions} onRule={rule => openRule(rule)} />}
      {tab === "cheatsheet" && <Cheatsheet payload={payload} onRule={rule => openRule(rule)} />}
    </>}
  </div>;
}
