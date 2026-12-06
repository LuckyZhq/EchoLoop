import { useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState, type CSSProperties } from "react";
import { Button } from "@/components/ui/button";
import { Notice } from "@/components/ui/page";
import { WordCard } from "@/features/dictionary/WordCard";
import { WordPopover } from "@/features/dictionary/WordPopover";
import type { Cue, Note } from "@/features/dictionary/types";
import { useDictionary } from "@/features/dictionary/useDictionary";
import { toDictionaryCue, visibleMarks, type ReaderProfile } from "@/features/reader/text";
import { lessonCue, type Lesson } from "@/features/sentences/LessonContent";
import { api, legacyUrl, post } from "@/lib/api";
import { DICT_PASS, fmtTime, type DictationResult } from "@/lib/legacy";
import { choices } from "@/lib/preferences";
import { PlayerDictation } from "./PlayerDictation";
import { PlayerLesson } from "./PlayerLesson";
import { PlayerCaption, PlayerDialogs } from "./PlayerStage";
import { TranscriptRow, VocabularyNote } from "./PlayerSubtitles";
import type { Loaded, PlayerRoute } from "./PlayerPage";
import { usePlayerMedia } from "./usePlayerMedia";
import { usePlayerPreferences } from "./usePlayerPreferences";
import { usePlayerSpeech } from "./usePlayerSpeech";
import { languageName, storedLanguage, useVideoTranslation, type Language } from "./useVideoTranslation";
import { indexAt } from "./timeline";
import type { DictationRecord, PlayerCue, VideoData } from "./types";

const noMarks: PlayerCue["marks"] = [];
const wrong = (record?: DictationRecord) => Boolean(record && record.score < DICT_PASS);

export function PlayerSession({ videoId, time, dictate, initial, retry, legacyLink }: PlayerRoute & {
  initial: Loaded; retry: () => void; legacyLink: string;
}) {
  const [data, setData] = useState(initial.video);
  const [language, setLanguage] = useState(initial.language);
  const [records, setRecords] = useState(initial.records);
  const [prefs, updatePrefs] = usePlayerPreferences();
  const [dictating, setDictating] = useState(Boolean(dictate && data.cues?.length));
  const [wrongOnly, setWrongOnly] = useState(dictate === "wrong" && Object.values(initial.records).some(wrong));
  const [focus, setFocus] = useState(false);
  const [revealed, setRevealed] = useState<Set<number>>(() => new Set());
  const [answerVisible, setAnswerVisible] = useState(false);
  const [translations, setTranslations] = useState<Map<number, boolean>>(() => new Map());
  const [sourceOpen, setSourceOpen] = useState(false);
  const [lessonIndex, setLessonIndex] = useState<number | null>(null);
  const [lessonRevision, setLessonRevision] = useState(0);
  const [savedSentences, setSavedSentences] = useState<Map<string, string>>(() => new Map());
  const [message, setMessage] = useState("");
  const [word, setWord] = useState<{ anchor: HTMLElement; cue: Cue; time: number; index?: number; note: Note } | null>(null);

  const workspace = useRef<HTMLDivElement>(null);
  const media = useRef<HTMLVideoElement>(null);
  const transcript = useRef<HTMLOListElement>(null);
  const noticeTimer = useRef(0);
  const alive = useRef(true);
  const lookupRun = useRef(0);
  const sentenceBusy = useRef(new Set<string>());
  const sentenceRevision = useRef(0);
  const cache = useRef(new Map<string, Lesson>());
  const id = encodeURIComponent(videoId);
  const dictionary = useDictionary({ live: true });

  const notice = useCallback((text: string) => {
    if (!alive.current) return;
    setMessage(text);
    window.clearTimeout(noticeTimer.current);
    noticeTimer.current = window.setTimeout(() => setMessage(""), 4000);
  }, []);
  const clearCache = useCallback(() => {
    cache.current.clear();
    setLessonRevision(value => value + 1);
  }, []);

  const cues = useMemo(() => (data.cues || []).map((cue, index): PlayerCue => {
    const normalized = { ...cue, i: Number.isInteger(cue.i) ? cue.i : index };
    const annotated = toDictionaryCue(normalized);
    return { ...normalized, marks: annotated.marks || [], notes: annotated.notes || {} };
  }), [data.cues]);
  const profileKey = JSON.stringify({ markRange: dictionary.profile.markRange, known: dictionary.profile.known,
    mature: dictionary.profile.mature, track: dictionary.track });
  const allMarks = useMemo(() => {
    const profile = JSON.parse(profileKey) as ReaderProfile;
    const known = new Set([...(profile.known || []), ...(profile.mature || [])].map(word => word.toLowerCase()));
    return cues.map(cue => visibleMarks(cue, profile, known));
  }, [cues, profileKey]);
  const showMarks = prefs.marks === "1";
  const focusItems = useMemo(() => {
    const notes = new Map<string, { cue: PlayerCue; note: Note }>();
    cues.forEach((cue, index) => allMarks[index].forEach(mark => {
      const note = cue.notes[mark.key];
      if (note && !notes.has(mark.key)) notes.set(mark.key, { cue, note });
    }));
    return [...notes.entries()];
  }, [allMarks, cues]);
  const [initialTime] = useState(() => time ?? initial.resume);
  const src = data.video ? legacyUrl(`/media/${id}/${encodeURIComponent(data.video)}`) : "";
  const autoPause = prefs.autoPause === "1";
  const loop = prefs.loop === "1" && !autoPause;
  const speed = Number(prefs.speed);
  const bilingual = prefs.zh === "1";
  const { current, playing, error: mediaError, controls } = usePlayerMedia({
    id: videoId, source: src, video: media, workspace, cues, initialTime, notice,
    modes: { speed, loop, autoPause, dictate: dictating, lesson: lessonIndex !== null, karaoke: prefs.karaoke === "1" },
  });
  const cue = cues[current];
  const lesson = lessonIndex == null ? undefined : cues[lessonIndex];
  const showSpeech = prefs.playerConnectedSpeech === "1";
  const speech = usePlayerSpeech(cues, current, showSpeech && !dictating, prefs.csAccent, prefs.csStyle, prefs.csDisplay);
  const acceptTranslation = useCallback((video: VideoData) => { clearCache(); setData(video); }, [clearCache]);
  const translation = useVideoTranslation(videoId, language, acceptTranslation);

  const closeWord = useCallback(() => { lookupRun.current++; setWord(null); }, []);
  useLayoutEffect(() => {
    alive.current = true;
    return () => {
      alive.current = false;
      lookupRun.current++;
      window.clearTimeout(noticeTimer.current);
    };
  }, []);
  useEffect(() => {
    const previous = document.title;
    document.title = `${data.title} · 播放器`;
    return () => { document.title = previous; };
  }, [data.title]);
  useEffect(() => {
    clearCache();
    window.addEventListener("profilechange", clearCache);
    return () => window.removeEventListener("profilechange", clearCache);
  }, [profileKey, clearCache]);
  useEffect(() => {
    const controller = new AbortController();
    const load = () => {
      const run = ++sentenceRevision.current;
      const { signal } = controller;
      void api<{ text: string; id: string }[]>("/api/sentences", { signal }).then(rows => {
        if (!signal.aborted && sentenceRevision.current === run) setSavedSentences(new Map(rows.map(row => [row.text, row.id])));
      }).catch(() => {});
    };
    const refresh = () => {
      load();
      void api<Language>("/api/language", { signal: controller.signal }).then(setLanguage).catch(() => {});
    };
    const storage = (event: StorageEvent) => { if (event.key === "echoloop:study-change") load(); };
    load();
    window.addEventListener("focus", refresh);
    window.addEventListener("pageshow", refresh);
    window.addEventListener("storage", storage);
    return () => {
      controller.abort();
      window.removeEventListener("focus", refresh);
      window.removeEventListener("pageshow", refresh);
      window.removeEventListener("storage", storage);
    };
  }, []);

  const move = useCallback((next: number, play = true, playbackRate?: number) => {
    closeWord();
    controls.current?.sentence(next, play, playbackRate);
  }, [controls, closeWord]);

  const previousRoute = useRef<{ time?: number; dictate?: string } | undefined>(undefined);
  useEffect(() => () => { previousRoute.current = undefined; }, []);
  useEffect(() => {
    const last = previousRoute.current;
    if (last && last.time === time && last.dictate === dictate) return;
    previousRoute.current = { time, dictate };
    if (last && time !== undefined) controls.current?.seek(time);
    if (last?.dictate && !dictate) setDictating(false);
    if (!dictate || !cues.length) return;
    const index = Math.max(0, indexAt(cues.map(item => item.start), time ?? initialTime, 0.05));
    const firstWrong = dictate === "wrong" ? cues.findIndex(item => wrong(records[item.i])) : -1;
    const next = firstWrong >= 0 && !wrong(records[cues[index].i]) ? firstWrong : index;
    setFocus(false); setDictating(true); setWrongOnly(firstWrong >= 0);
    move(next, true, speed);
  }, [time, dictate, controls, initialTime, cues, records, move, speed]);
  useLayoutEffect(() => setAnswerVisible(false), [current, dictating]);

  useLayoutEffect(() => {
    if (focus || prefs.follow !== "1") return;
    const pane = transcript.current;
    const row = pane?.querySelector<HTMLElement>('[data-active="true"]');
    if (!row || !pane) return;
    const bounds = pane.getBoundingClientRect();
    const position = row.getBoundingClientRect();
    if (position.top < bounds.top) pane.scrollTop += position.top - bounds.top;
    else if (position.bottom > bounds.bottom) pane.scrollTop += position.bottom - bounds.bottom;
  }, [current, focus, prefs.follow]);

  const seekRow = useCallback((target: PlayerCue) => {
    move(cues.indexOf(target), true, dictating ? speed : undefined);
  }, [cues, dictating, move, speed]);
  const replay = (rate?: number) => move(Math.max(0, current), true, dictating ? rate ?? speed : undefined);
  const step = (direction: number) => {
    let next = current + direction;
    if (dictating && wrongOnly) {
      while (cues[next] && !wrong(records[cues[next].i])) next += direction;
    }
    if (!cues[next]) {
      notice(dictating && wrongOnly ? "这个方向没有错句了" : direction < 0 ? "已经是第一句" : "已经是最后一句");
      return;
    }
    move(next, true, dictating ? speed : undefined);
  };
  const changeDictation = (on: boolean) => {
    if (!cues.length) return;
    closeWord();
    setDictating(on);
    if (on) {
      setFocus(false);
      const next = wrongOnly && !wrong(cue && records[cue.i]) ? cues.findIndex(item => wrong(records[item.i])) : current;
      if (next < 0) setWrongOnly(false);
      move(Math.max(0, next), true, speed);
    }
  };
  const changeWrongOnly = (on: boolean) => {
    if (!on) { setWrongOnly(false); return; }
    const next = cues.findIndex(item => wrong(records[item.i]));
    if (next < 0) { notice("还没有错句，先听写几句"); return; }
    setWrongOnly(true);
    if (!cue || !wrong(records[cue.i])) move(next, true, speed);
  };
  const saveGrade = async (target: PlayerCue, typed: string, result: DictationResult) => {
    const record = await post<DictationRecord>(`/api/dictation/${id}`, { i: target.i, score: result.score, typed });
    setRecords(values => ({ ...values, [target.i]: record }));
  };
  const globalTranslation = (show: boolean) => {
    setTranslations(new Map());
    updatePrefs({ zh: show ? "1" : "0" });
  };
  useEffect(() => setTranslations(new Map()), [bilingual]);
  const selectMode = (mode: "loop" | "autoPause") => {
    const on = mode === "loop" ? !loop : !autoPause;
    if (mode === "autoPause" && dictating) changeDictation(false);
    updatePrefs({ [mode]: on ? "1" : "0", [mode === "loop" ? "autoPause" : "loop"]: "0" });
    notice(`${mode === "loop" ? "单句循环" : "逐句暂停"}：${on ? "开" : "关"}`);
  };
  const toggle = (key: "marks" | "gloss" | "playerConnectedSpeech") => {
    const on = prefs[key] === "0";
    updatePrefs({ [key]: on ? "1" : "0" });
    notice(`${key === "marks" ? "标注" : key === "gloss" ? "逐词释义" : "连读标注"}：${on ? "开" : "关"}`);
  };
  const playPause = () => {
    if (!media.current?.paused) controls.current?.pause();
    else if (dictating) replay();
    else controls.current?.play();
  };
  useEffect(() => {
    const keyboard = (event: KeyboardEvent) => {
      if (event.defaultPrevented || event.isComposing || event.keyCode === 229 || event.metaKey || event.ctrlKey || event.altKey ||
          document.querySelector('[data-slot="dialog-content"][data-state="open"], .cs-popover')) return;
      const target = event.target instanceof Element ? event.target : null;
      if (target?.closest("input, select, textarea, video, .word-popover, [contenteditable]:not([contenteditable=false])")) return;
      const key = event.key.toLowerCase();
      if (key === " " && target?.closest("button, a, [role=button]")) return;
      if (key === " ") playPause();
      else if (key === "arrowleft") step(-1);
      else if (key === "arrowright") step(1);
      else if (key === "arrowup") replay();
      else if (key === "d") changeDictation(!dictating);
      else if (key === "l") selectMode("loop");
      else if (key === "p") selectMode("autoPause");
      else if (key === "c") globalTranslation(!bilingual);
      else if (key === "m") toggle("marks");
      else if (key === "g") toggle("gloss");
      else if (key === "v") toggle("playerConnectedSpeech");
      else if (key === "escape" && dictating) changeDictation(false);
      else return;
      event.preventDefault();
    };
    document.addEventListener("keydown", keyboard);
    return () => document.removeEventListener("keydown", keyboard);
  });

  const openWord = useCallback(async (target: PlayerCue, anchor: HTMLElement, text: string, index: number, note?: Note) => {
    if (window.getSelection()?.toString().trim()) return;
    const run = ++lookupRun.current;
    controls.current?.pause();
    if (anchor.closest('.player-cue[data-active="false"]')) controls.current?.sentence(cues.indexOf(target), false);
    try {
      const entry = note ? { ...note, surface: text } : await dictionary.lookup(text);
      if (run !== lookupRun.current || !anchor.isConnected) return;
      setWord({ anchor, cue: target, time: target.start, index, note: entry });
    } catch (error) {
      if (run === lookupRun.current) notice((error as Error).message);
    }
  }, [controls, cues, dictionary.lookup, notice]);

  const saveWord = async (target: PlayerCue, note: Note, context: Cue = target) => {
    try {
      const saved = await dictionary.toggleSaved(note, context, { videoId, time: target.start });
      if (saved !== null) notice(saved ? "已收藏" : "已取消收藏");
    } catch (error) { notice((error as Error).message); }
  };

  const toggleSentence = useCallback(async (target: PlayerCue) => {
    if (sentenceBusy.current.has(target.text)) return;
    sentenceBusy.current.add(target.text);
    try {
      const existing = savedSentences.get(target.text);
      if (existing) {
        await api(`/api/sentences/${encodeURIComponent(existing)}`, { method: "DELETE" });
        sentenceRevision.current++;
        setSavedSentences(current => { const next = new Map(current); next.delete(target.text); return next; });
        notice("已取消收藏这句");
      } else {
        const saved = await post<{ id: string }>("/api/sentences", { text: target.text, zh: target.zh,
          videoId, time: target.start, end: target.end, title: data.title });
        sentenceRevision.current++;
        setSavedSentences(current => new Map(current).set(target.text, saved.id));
        notice("已收入「金句摘录」");
      }
    } catch (error) { notice((error as Error).message); }
    finally { sentenceBusy.current.delete(target.text); }
  }, [savedSentences, videoId, data.title, notice]);

  const showTranslation = (item: PlayerCue) => translations.get(item.i) ?? bilingual;
  const markList = showMarks ? allMarks[current] || noMarks : noMarks;
  const captionGloss = Boolean(cue && !showSpeech && prefs.gloss === "1" && (
    (showTranslation(cue) && cue.seg?.length) || (data.translator === "none" && !cue.seg?.length && Array.isArray(cue.gl))
  ));
  const allScores = Object.values(records);
  const scoreSummary = allScores.length
    ? `已听写 ${allScores.length}/${cues.length} 句 · 平均 ${Math.round(allScores.reduce((sum, item) => sum + item.score, 0) / allScores.length * 100)}% · 待重练 ${allScores.filter(wrong).length} 句`
    : `共 ${cues.length} 句`;
  const contentLang = storedLanguage(data.lang);
  const native = storedLanguage(language?.native);
  const missing = contentLang !== "en" && cues.length > 0 && (data.translation_status === "none" || data.translation_status === "partial_none" || cues.some(item => !item.zh?.trim()));
  const fallbackReason = data.translation_fallback_reason;
  const localFallback = !missing && fallbackReason && (data.translation_status === "local" || data.translation_status === "partial_local");
  const subtitleSource = data.subtitleSource === "whisper" ? "本机转写" : "平台字幕";
  const translationMeta = data.translation_status === "none" ? "未翻译" : data.translator === "none" ? "英文释义" :
    !data.translator || data.translator === "local" ? "本地翻译" :
    `${data.translatorModel || "API"} ${cues.some(item => item.seg?.length) ? "短语对照" : "整句翻译"}${data.translator === "api+local" ? "（部分改用本地）" : ""}`;
  const wordCard = word && <WordPopover anchor={word.anchor} inline={Boolean(lesson)} onClose={closeWord}>
    <WordCard key={word.note.en + word.time} cue={word.cue} note={word.note} source={{ videoId, time: word.time }}
      wordIndex={word.index} dictionary={dictionary} onClose={closeWord} onNotice={notice} />
  </WordPopover>;
  return <div className="player-workspace" ref={workspace} data-testid="modern-player" data-font={prefs.readingFont}
    data-now={prefs.nowColor} style={{ "--player-scale": prefs.textSize } as CSSProperties}>
    <header className="player-header">
      <div className="player-tools player-links">
        <a className="text-link" href="#/listening">← 精听资料库</a>
        <a className="text-link" href={legacyLink}>使用旧版播放器</a>
      </div>
      <div className="player-title"><h1>{data.title}</h1>
        <Button size="xs" variant="outline" onClick={() => setSourceOpen(true)}>来源信息</Button>
      </div>
      {data.preview && <p className="player-meta">只下载到试看片段（完整 {fmtTime(data.preview.full)}），需登录会员查看完整版。</p>}
      <div className="player-tools" role="group" aria-label="全部字幕显示">
        <Button size="xs" variant="outline" aria-pressed={bilingual} onClick={() => globalTranslation(true)}>双语精读</Button>
        <Button size="xs" variant="outline" aria-pressed={!bilingual} onClick={() => globalTranslation(false)}>英文精读</Button>
      </div>
    </header>
    <div className="player-grid">
      <section className="player-stage" aria-label="媒体与学习控制">
        <video ref={media} controls playsInline preload="metadata" aria-label="精听媒体" poster={data.poster ? legacyUrl(data.poster) : undefined} />
        {(mediaError || !src) && <Notice kind="error">媒体加载失败。 <Button size="xs" variant="outline" onClick={retry}>重新加载</Button></Notice>}
        <PlayerCaption cue={cue} current={current} marks={markList} learning={dictionary.saved} openWord={openWord}
          visible={Boolean(cue && (!dictating || answerVisible))} empty={!cues.length} gloss={captionGloss}
          translated={Boolean(cue && showTranslation(cue))} speechEnabled={showSpeech} speech={speech} dictating={dictating}
          saved={Boolean(cue && savedSentences.has(cue.text))} onSave={() => cue && void toggleSentence(cue)}
          onMode={show => cue && setTranslations(values => new Map(values).set(cue.i, show))}
          onSpeech={() => toggle("playerConnectedSpeech")} />
        <div className="player-tools player-transport" aria-label="播放控制">
          <Button size="sm" disabled={mediaError || !src} onClick={playPause}>{playing ? "暂停" : "播放"}</Button>
          <Button size="sm" variant="outline" disabled={!cues.length} onClick={() => step(-1)} title="←">上一句</Button>
          <Button size="sm" variant="outline" disabled={!cues.length} onClick={() => replay()} title="↑">重听</Button>
          <Button size="sm" variant="outline" disabled={!cues.length} onClick={() => step(1)} title="→">下一句</Button>
          <label className="player-select">倍速 <select aria-label="播放倍速" value={prefs.speed}
            onChange={event => {
              const rate = event.target.value;
              updatePrefs({ speed: rate });
              if (media.current) media.current.playbackRate = Number(rate);
            }}>{choices.speed.map(([value, label]) => <option key={value} value={value}>{label}</option>)}</select></label>
        </div>
        <div className="player-tools" aria-label="学习控制">
          <Button size="xs" variant="outline" disabled={!cues.length} aria-pressed={loop} onClick={() => selectMode("loop")}>单句循环</Button>
          <Button size="xs" variant="outline" disabled={!cues.length} aria-pressed={autoPause} onClick={() => selectMode("autoPause")}>逐句暂停</Button>
          <Button size="xs" variant="outline" disabled={!cues.length} aria-pressed={dictating} onClick={() => changeDictation(!dictating)}>听写</Button>
          <Button size="xs" variant="outline" disabled={!cue || dictating} onClick={() => {
            controls.current?.pause(); closeWord(); setLessonIndex(current);
          }}>解析</Button>
        </div>
        {dictating && cue && <PlayerDictation key={cue.i} cue={cue} record={records[cue.i]} summary={scoreSummary}
          wrongOnly={wrongOnly} whisper={data.subtitleSource === "whisper"} onWrongOnly={changeWrongOnly}
          onReplay={replay} onStep={step} onClose={() => changeDictation(false)}
          onReveal={() => { setAnswerVisible(true); setRevealed(previous => new Set(previous).add(cue.i)); }}
          onGrade={(typed, grade) => saveGrade(cue, typed, grade)} />}
        {!dictating && cue && [...new Set(allMarks[current].map(mark => mark.key))].map(key => {
          const note = cue.notes[key];
          return note && <VocabularyNote key={key} note={note} track={dictionary.track} saved={dictionary.saved.has(note.en.toLowerCase())}
            onOpen={anchor => void openWord(cue, anchor, note.en, 0, note)} onSave={() => void saveWord(cue, note)} />;
        })}
        {(missing || localFallback || (language && native !== contentLang)) && <div className="player-notice">
          {missing && <p>{cues.every(item => !item.zh?.trim()) ? "当前仅导入了英文字幕" : "部分字幕尚未翻译"}{fallbackReason ? `（${fallbackReason}）` : ""}。</p>}
          {localFallback && <p>API 翻译未成功（{fallbackReason}），{data.translation_status === "partial_local" ? "部分字幕改用本地翻译。" : "已改用本地翻译。"}</p>}
          {language && native !== contentLang && <p>译文语言为{languageName(contentLang, language)}，你的母语为{languageName(native, language)}。</p>}
          <a className="text-link" href="#/settings/services">翻译设置</a>
        </div>}
        <div className="player-tools player-utilities">
          <Button size="xs" variant="outline" disabled={translation.busy || !cues.length} onClick={() => void translation.ask()}>
            {translation.busy ? "翻译中…" : "重新翻译"}
          </Button>
          <select aria-label="导出字幕" value="" disabled={!cues.length} onChange={event => {
            if (event.target.value) location.href = legacyUrl(`/api/export/${id}.srt?mode=${event.target.value}`);
          }}>
            <option value="" disabled>导出 SRT</option><option value="bilingual">双语字幕</option><option value="en">仅英文</option><option value="zh">仅中文</option>
          </select>
          {translation.status && <span role="status">{translation.status}</span>}
        </div>
        <details className="player-meta"><summary>键盘快捷键</summary>
          <p>空格 播放/暂停 · ←/→ 切句 · ↑ 重听 · D 听写 · L 循环 · P 逐句暂停 · C 双语 · M 标注 · G 逐词释义 · V 连读 · Esc 关闭</p>
        </details>
      </section>
      <section className="player-transcript" aria-label="字幕与重点词句">
        <div className="player-tools" role="group" aria-label="学习面板">
          <Button size="xs" variant="outline" aria-pressed={!focus} onClick={() => setFocus(false)}>逐句字幕</Button>
          <Button size="xs" variant="outline" disabled={dictating} aria-pressed={focus}
            onClick={() => { closeWord(); setFocus(true); }}>本片词句 <span>{focusItems.length}</span></Button>
        </div>
        {focus ? <div className="player-focus">
          {focusItems.length ? focusItems.map(([key, { cue: target, note }]) => <div key={key}>
            <VocabularyNote note={note} track={dictionary.track} saved={dictionary.saved.has(note.en.toLowerCase())}
              onOpen={anchor => void openWord(target, anchor, note.en, 0, note)} onSave={() => void saveWord(target, note)} />
            <button type="button" className="player-focus-source" onClick={() => {
              controls.current?.pause();
              move(cues.indexOf(target), false);
              workspace.current?.querySelector(".player-caption")?.scrollIntoView({ block: "nearest" });
            }}>
              <span>{fmtTime(target.start)}</span><span lang="en">{target.text}</span><span aria-hidden="true">↗</span>
            </button>
          </div>) : <p className="player-meta">这段视频暂无标注词句。</p>}
        </div> : <>
          <p className="player-meta">{cues.length} 句字幕 · 英文 {subtitleSource} · {languageName(contentLang, language)} {translationMeta}</p>
          <ol className="player-cues" ref={transcript}>
            {cues.map((item, index) => {
              const done = revealed.has(item.i);
              return <TranscriptRow key={item.i} cue={item} marks={showMarks ? allMarks[index] : noMarks}
                learning={dictionary.saved} openWord={openWord} active={index === current} revealed={done}
                concealed={dictating && (index === current ? !answerVisible : !done && !records[item.i])}
                saved={savedSentences.has(item.text)} score={records[item.i]} translation={showTranslation(item)}
                onSeek={seekRow} onSave={toggleSentence} />;
            })}
          </ol>
        </>}
      </section>
    </div>
    <div className="player-toast" role="status" hidden={!message}>{message}</div>
    {!lesson && wordCard}
    {lesson && <PlayerLesson id={videoId} cue={lesson} track={dictionary.track} cache={cache.current} revision={lessonRevision}
      saved={dictionary.saved} onReplay={() => move(lessonIndex!, true)} onClose={() => {
        controls.current?.pause(); closeWord(); setLessonIndex(null);
      }}
      onWord={(note, anchor, result) => setWord({ note, anchor, cue: lessonCue(lesson.text, lesson.zh || "", result, lesson.i), time: lesson.start })}
      onExpression={(en, zh, result) => void saveWord(lesson, { en, zh, type: "phrase" }, lessonCue(lesson.text, lesson.zh || "", result, lesson.i))}
      wordCard={wordCard} />}
    <PlayerDialogs data={data} sourceOpen={sourceOpen} onSource={setSourceOpen} translation={translation} count={cues.length} />
  </div>;
}
