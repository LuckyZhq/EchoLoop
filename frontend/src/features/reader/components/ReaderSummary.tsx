import { useCallback, useEffect, useState } from "react";
import { Dialog, DialogClose, DialogContent, DialogDescription, DialogFooter, DialogTitle } from "@/components/ui/dialog";
import { Button } from "@/components/ui/button";
import { api } from "@/lib/api";

interface Word {
  en?: string;
  zh?: string;
  phonetic?: string;
  sentenceIndex?: number;
}

interface Summary {
  saved_words?: Word[];
  saved_word_count?: number;
  saved_sentence_count?: number;
  recommended_words?: Word[];
}

export function ReaderSummary({
  open,
  articleId,
  completed,
  completing,
  onClose,
  onComplete,
  onJump,
  onSaveWord,
}: {
  open: boolean;
  articleId: string;
  completed: boolean;
  completing: boolean;
  onClose: () => void;
  onComplete: () => Promise<void>;
  onJump: (index: number) => void;
  onSaveWord?: (word: Word) => Promise<void>;
}) {
  const [data, setData] = useState<Summary | null>(null);
  const [error, setError] = useState("");
  const [saving, setSaving] = useState("");
  const load = useCallback(async (cancelled?: () => boolean) => {
    setData(null);
    setError("");
    try {
      const value = await api<Summary>(`/api/reading/${encodeURIComponent(articleId)}/summary`);
      if (!cancelled?.()) setData(value);
    } catch (reason) {
      if (!cancelled?.()) setError(reason instanceof Error ? reason.message : String(reason));
    }
  }, [articleId]);
  useEffect(() => {
    if (!open) return;
    let stopped = false;
    void load(() => stopped);
    return () => { stopped = true; };
  }, [open, load]);
  const save = async (word: Word) => {
    if (!word.en || !onSaveWord || saving) return;
    setSaving(word.en);
    setError("");
    try {
      await onSaveWord(word);
      await load();
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : String(reason));
    } finally {
      setSaving("");
    }
  };
  return <Dialog open={open} onOpenChange={value => { if (!value) onClose(); }}>
    <DialogContent>
      <DialogTitle>读后小结</DialogTitle>
      <DialogDescription>这一篇留下的词句和下一批值得看的词。</DialogDescription>
      {error ? <p role="alert">{error}</p> : !data ? <p role="status">正在整理…</p> : <div className="reader-summary">
        <div className="reader-summary-stats">
          <div><strong>{data.saved_word_count || 0}</strong><span>收藏单词</span></div>
          <div><strong>{data.saved_sentence_count || 0}</strong><span>收藏句子</span></div>
          <div><strong>{data.recommended_words?.length || 0}</strong><span>待学推荐</span></div>
        </div>
        <section><h3>本篇收藏</h3>{data.saved_words?.length ? <ul>{data.saved_words.map((word, index) => <li key={index}><button type="button" onClick={() => word.sentenceIndex !== undefined && onJump(word.sentenceIndex)}><strong>{word.en}</strong>{word.phonetic && <span>/{word.phonetic}/</span>}{word.zh && <p>{word.zh}</p>}</button></li>)}</ul> : <p>还没有收藏单词。</p>}</section>
        <section><h3>接下来值得学</h3>{data.recommended_words?.length ? <ul>{data.recommended_words.map((word, index) => <li key={index}><button type="button" onClick={() => word.sentenceIndex !== undefined && onJump(word.sentenceIndex)}><strong>{word.en}</strong>{word.zh && <span>{word.zh}</span>}</button>{onSaveWord && <Button size="xs" variant="outline" disabled={!word.en || saving === word.en} onClick={() => void save(word)}>{saving === word.en ? "收藏中…" : "收藏"}</Button>}</li>)}</ul> : <p>这篇的重点词都已经在你的词书里了。</p>}</section>
      </div>}
      <DialogFooter>
        <Button size="sm" disabled={completed || completing} onClick={() => void onComplete()}>{completed ? "已标记已读" : completing ? "保存中…" : "标记已读"}</Button>
        <DialogClose asChild><Button size="sm" variant="outline" asChild><a href="#/review">去今日复习</a></Button></DialogClose>
        <DialogClose asChild><Button size="sm" variant="outline" asChild><a href={`#/vocab?article=${encodeURIComponent(articleId)}`}>查看本篇生词</a></Button></DialogClose>
        <DialogClose asChild><Button size="sm" variant="outline">关闭</Button></DialogClose>
      </DialogFooter>
    </DialogContent>
  </Dialog>;
}
