import { lazy, Suspense, useState, useEffect, useLayoutEffect, useRef } from "react";
import { InkProvider } from "@/lib/ink/react";
import { Button } from "@/components/ui/button";
import { DictionarySettings } from "@/features/settings/DictionarySettings";
import { StudySettings } from "@/features/settings/StudySettings";
import { MetadataServices } from "@/features/settings/MetadataServices";
import { UsageSettings } from "@/features/settings/UsageSettings";
import { AppearancePreferences, LanguageSettings, PlaybackPreferences, Preference, SettingsSection } from "@/features/settings/Preferences";
import { GlobalSearch, useSearchShortcut } from "@/features/search/GlobalSearch";
import { legacyUrl } from "@/lib/api";
import { readPref } from "@/lib/preferences";

const HomePage = lazy(() => import("@/features/home/HomePage").then(module => ({ default: module.HomePage })));
const ListeningLibrary = lazy(() => import("@/features/listening/ListeningLibrary").then(module => ({ default: module.ListeningLibrary })));
const ReadingLibrary = lazy(() => import("@/features/reading/ReadingLibrary").then(module => ({ default: module.ReadingLibrary })));
const WordbookPage = lazy(() => import("@/features/wordbook/WordbookPage").then(module => ({ default: module.WordbookPage })));
const VocabularyPage = lazy(() => import("@/features/vocabulary/VocabularyPage").then(module => ({ default: module.VocabularyPage })));
const SentencesPage = lazy(() => import("@/features/sentences/SentencesPage").then(module => ({ default: module.SentencesPage })));
const MistakesPage = lazy(() => import("@/features/mistakes/MistakesPage").then(module => ({ default: module.MistakesPage })));
const GoalsPage = lazy(() => import("@/features/goals/GoalsPage").then(module => ({ default: module.GoalsPage })));
const ReviewPage = lazy(() => import("@/features/review/ReviewPage").then(module => ({ default: module.ReviewPage })));
const KnowledgePage = lazy(() => import("@/features/knowledge/KnowledgePage").then(module => ({ default: module.KnowledgePage })));
const ArticleReaderPage = lazy(() => import("@/features/reader/ArticleReaderPage").then(module => ({ default: module.ArticleReaderPage })));
const PlayerPage = lazy(() => import("@/features/player/PlayerPage").then(module => ({ default: module.PlayerPage })));
const SpeakingPage = lazy(() => import("@/features/speaking/SpeakingPage").then(module => ({ default: module.SpeakingPage })));
const WritingPage = lazy(() => import("@/features/writing/WritingPage").then(module => ({ default: module.WritingPage })));
const DataSettings = lazy(() => import("@/features/settings/DataSettings").then(module => ({ default: module.DataSettings })));
const SpeechSettings = lazy(() => import("@/features/settings/SpeechSettings").then(module => ({ default: module.SpeechSettings })));
const TranslationSettings = lazy(() => import("@/features/settings/TranslationSettings").then(module => ({ default: module.TranslationSettings })));

type Group = "appearance" | "playback" | "study" | "services" | "data";
type Page = "home" | "listening" | "reading" | "reader" | "player" | "wordbook" | "vocab" | "sentences" | "mistakes" | "goals" | "review" | "knowledge" | "speaking" | "writing" | "settings";
interface Route { page: Page; group: Group; articleId?: string; anchor?: number; videoId?: string; time?: number; dictate?: string }
const groups: [Group, string][] = [["appearance", "外观与阅读"], ["playback", "播放"], ["study", "学习"], ["services", "模型与服务"], ["data", "数据与词典"]];
const pages: Page[] = ["home", "listening", "reading", "wordbook", "vocab", "sentences", "mistakes", "goals", "review", "knowledge", "speaking", "writing", "settings"];
const navGroups: { title?: string; links: [string, string][] }[] = [
  { links: [["首页", "#/home"], ["视频精听", "#/listening"], ["文章精读", "#/reading"], ["今日复习", "#/review"]] },
  { title: "词汇", links: [["词书", "#/wordbook"], ["生词本", "#/vocab"], ["收藏句子", "#/sentences"], ["错句本", "#/mistakes"]] },
  { title: "训练", links: [["语音知识", "#/knowledge"], ["口语练习", "#/speaking"], ["写作与翻译", "#/writing"], ["我的目标", "#/goals"]] },
];

function readRoute(): Route {
  const [path, query] = location.hash.replace(/^#\/?/, "").split("?");
  const [first, second] = path.split("/");
  if (first === "dictionary") return { page: "settings", group: "data" };
  if (first === "settings") return { page: "settings", group: groups.find(([group]) => group === second)?.[0] ?? "appearance" };
  if (first === "player" && second) {
    try {
      const params = new URLSearchParams(query);
      const raw = params.get("t");
      const time = raw?.trim() ? Number(raw) : NaN;
      return { page: "player", group: "appearance", videoId: decodeURIComponent(second),
        time: Number.isFinite(time) && time >= 0 ? time : undefined, dictate: params.get("dictate") || undefined };
    } catch { return { page: "listening", group: "appearance" }; }
  }
  if (first === "reader" && second) {
    try {
      const raw = query ? new URLSearchParams(query).get("s") : null;
      const value = raw?.trim() ? Number(raw) : NaN;
      const anchor = Number.isInteger(value) && value >= 0 ? value : undefined;
      return { page: "reader", group: "appearance", articleId: decodeURIComponent(second), anchor };
    } catch {
      return { page: "reading", group: "appearance" };
    }
  }
  return { page: pages.includes(first as Page) ? first as Page : "home", group: "appearance" };
}

function PageContent({ page, articleId, anchor, videoId, time, dictate }: Route) {
  if (page === "home") return <HomePage />;
  if (page === "listening") return <ListeningLibrary />;
  if (page === "reading") return <ReadingLibrary />;
  if (page === "reader" && articleId) return <ArticleReaderPage key={articleId} articleId={articleId} initialSentence={anchor} />;
  if (page === "player" && videoId) return <PlayerPage key={videoId} videoId={videoId} time={time} dictate={dictate} />;
  if (page === "wordbook") return <WordbookPage />;
  if (page === "vocab") return <VocabularyPage />;
  if (page === "sentences") return <SentencesPage />;
  if (page === "mistakes") return <MistakesPage />;
  if (page === "goals") return <GoalsPage />;
  if (page === "review") return <ReviewPage />;
  if (page === "speaking") return <SpeakingPage />;
  if (page === "writing") return <WritingPage />;
  return <KnowledgePage />;
}

export function App() {
  useSearchShortcut();
  const [appearance, setAppearance] = useState(() => readPref("appearance"));
  const [colorScheme, setColorScheme] = useState(() => readPref("colorScheme"));
  const [systemDark, setSystemDark] = useState(() => window.matchMedia("(prefers-color-scheme: dark)").matches);
  const [current, setCurrent] = useState(readRoute);
  const previousRoute = useRef(current);
  useEffect(() => {
    const change = () => {
      const next = readRoute();
      if (next.page !== "settings" || previousRoute.current.page !== "settings") window.scrollTo(0, 0);
      previousRoute.current = next;
      setCurrent(next);
    };
    window.addEventListener("hashchange", change);
    return () => window.removeEventListener("hashchange", change);
  }, []);
  useEffect(() => {
    const media = window.matchMedia("(prefers-color-scheme: dark)");
    const sync = () => { setAppearance(readPref("appearance")); setColorScheme(readPref("colorScheme")); setSystemDark(media.matches); };
    window.addEventListener("echoloop-preference", sync);
    window.addEventListener("storage", sync);
    window.addEventListener("pageshow", sync);
    media.addEventListener("change", sync);
    return () => { window.removeEventListener("echoloop-preference", sync); window.removeEventListener("storage", sync); window.removeEventListener("pageshow", sync); media.removeEventListener("change", sync); };
  }, []);
  useLayoutEffect(() => {
    const dark = appearance === "dark" || (appearance === "system" && systemDark);
    document.documentElement.dataset.echoTheme = dark ? "dark" : "light";
    document.documentElement.dataset.echoPalette = colorScheme;
    document.documentElement.classList.toggle("dark", dark);
  }, [appearance, colorScheme, systemDark]);

  return <InkProvider density="calm">
    <div className="notebook-shell">
      <aside className="notebook-sidebar" lang="zh-CN">
        <a className="brand" href="#/home">EchoLoop</a>
        <p className="text-xs text-muted-foreground">学习笔记本 · 新版预览</p>
        <GlobalSearch />
        <nav className="mt-6 flex flex-col gap-1" aria-label="主要导航">
          {navGroups.map((group, index) => <div className="nav-group" key={group.title || index}>{group.title && <p className="nav-group-title">{group.title}</p>}{group.links.map(([label, href]) => {
            const active = href === `#/${current.page === "reader" ? "reading" : current.page === "player" ? "listening" : current.page}`;
            return <a key={href} className={"nav-link " + (active ? "active" : "")} href={href} aria-current={active ? "page" : undefined}>{label}</a>;
          })}</div>)}
        <a className={"nav-link " + (current.page === "settings" ? "active" : "")} href="#/settings" aria-current={current.page === "settings" ? "page" : undefined}>设置</a>
        </nav>
        <p className="mt-8 text-xs leading-relaxed text-muted-foreground">未迁移的模块继续使用原界面。<a className="underline" href={legacyUrl("/")}>返回原版首页</a></p>
      </aside>
      <main className="notebook-main">
        <Suspense fallback={<p role="status" className="page-loading">正在加载…</p>}>
          {current.page !== "settings" ? <PageContent {...current} /> : <>
            <header className="mb-5 flex flex-wrap items-center justify-between gap-4">
              <div><p className="font-hand text-lg text-muted-foreground">偏好设置</p><h1 className="text-3xl font-semibold tracking-tight">设置</h1></div>
              <Button asChild variant="outline" size="sm"><a href={legacyUrl("/settings")}>原版完整设置</a></Button>
            </header>
            <nav className="settings-tabs mb-6" aria-label="设置分类">{groups.map(([group, label]) => <a key={group} href={"#/settings/" + group} className={current.group === group ? "active" : ""} aria-current={current.group === group ? "page" : undefined}>{label}</a>)}</nav>
            <div className="space-y-4" key={current.group}>
              {current.group === "appearance" ? <><LanguageSettings /><AppearancePreferences /></> : current.group === "playback" ? <PlaybackPreferences /> : current.group === "services" ? <><TranslationSettings /><SpeechSettings /><UsageSettings /><MetadataServices /></> : current.group === "study" ? <StudySettings /> : <>
                <SettingsSection title="下载"><Preference name="quality" label="视频默认下载画质" hint="高画质可能增加本地存储和下载时间。" /></SettingsSection>
                <section id="dictionary" aria-label="词典设置"><DictionarySettings /></section>
                <DataSettings />
              </>}
            </div>
          </>}
        </Suspense>
      </main>
    </div>
  </InkProvider>;
}
