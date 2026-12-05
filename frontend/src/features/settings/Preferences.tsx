import { useEffect, useState, type ReactNode } from "react";
import { Button } from "@/components/ui/button";
import { Card, CardHeader, CardContent } from "@/components/ui/card";
import { api, post } from "@/lib/api";
import { choices, defaults, readPref, writePref, type PrefKey } from "@/lib/preferences";

export function SettingsSection({ title, children, description }: { title: string; children: ReactNode; description?: string }) {
  return <Card className="gap-3 py-4"><CardHeader className="gap-1"><h2 className="text-lg font-semibold">{title}</h2>{description&&<p className="text-sm text-muted-foreground">{description}</p>}</CardHeader><CardContent>{children}</CardContent></Card>;
}
export function Preference({ name, label, hint }: { name: PrefKey; label: string; hint?: string }) {
  const [value,setValue]=useState(()=>readPref(name));
  const [error,setError]=useState("");
  useEffect(()=>{
    const sync=()=>setValue(readPref(name));
    window.addEventListener("storage",sync); window.addEventListener("pageshow",sync);
    return ()=>{window.removeEventListener("storage",sync);window.removeEventListener("pageshow",sync)};
  },[name]);
  function change(next:string) {
    try { writePref(name,next);setValue(next);setError("");window.dispatchEvent(new Event("echoloop-preference")); }
    catch {setError("无法保存偏好，请检查浏览器存储权限。");}
  }
  const opts=choices[name as keyof typeof choices];
  return <div className="preference-row"><label htmlFor={"pref-"+name}><span>{label}</span>{hint&&<small>{hint}</small>}{error&&<small role="alert">{error}</small>}</label>
    {opts?<select className="plain-control" id={"pref-"+name} value={value} onChange={e=>change(e.target.value)}>{opts.map(([v,l])=><option key={v} value={v}>{l}</option>)}</select>
      :name==="textSize"?<div className="flex flex-wrap gap-2 items-center"><input id={"pref-"+name} type="range" min=".8" max="1.8" step=".05" value={value} aria-valuetext={`${Math.round(Number(value)*100)}%`} onChange={e=>change(e.target.value)}/><Button size="xs" variant="outline" aria-label="恢复默认字号" onClick={()=>change(defaults.textSize)}>{Math.round(Number(value)*100)}%</Button></div>
      :<input id={"pref-"+name} className="preference-check" type="checkbox" role="switch" checked={value==="1"} onChange={e=>change(e.target.checked?"1":"0")}/>}
  </div>
}
interface Language { native:string; nativeOptions:Record<string,string>;confirmed:boolean }
export function LanguageSettings() {
  const [lang,setLang]=useState<Language>();
  const [native,setNative]=useState("");
  const [message,setMessage]=useState("");const [busy,setBusy]=useState(false);
  const [error,setError]=useState("");
  useEffect(()=>{
    const c=new AbortController();
    api<Language>("/api/language",{signal:c.signal}).then(l=>{
      if(c.signal.aborted)return;
      setLang(l);setNative(l.native);
    }).catch(e=>{if(!c.signal.aborted)setError(String(e.message))});
    return()=>c.abort();
  },[]);
  async function save(){
    if(!lang||!native||busy)return;
    setBusy(true);setError("");setMessage("");
    try {
      const result=await post<Language>("/api/language",{native});
      const isChinese=(v:string)=>v==="zh-CN"||v==="zh-TW";
      const changed=lang.native!==result.native&&!(isChinese(lang.native)&&isChinese(result.native));
      setLang(result);setNative(result.native);
      setMessage(changed?"已保存。已有译文仍为旧语言，请在相应播放器或文章中重新翻译。":"已保存。");
      window.dispatchEvent(new Event("echoloop-language"));
    } catch(e) {setError(e instanceof Error?e.message:String(e));}
    finally {setBusy(false);}
  }
  return <SettingsSection title="翻译语言" description="新版界面固定使用简体中文；这里只设置学习内容的译文语言。">
    {error&&<p role="alert" className="text-sm text-destructive">{error}</p>}
    {!lang?<p className="text-sm text-muted-foreground">{error?"语言配置不可用":"正在读取…"}</p>:<>
      <div className="preference-row"><label htmlFor="native">母语 / 翻译语言</label><select id="native" disabled={busy} className="plain-control" value={native} onChange={e=>setNative(e.target.value)}>{Object.entries(lang.nativeOptions).map(([v,l])=><option key={v} value={v}>{l}</option>)}</select></div>
      <div className="mt-3 flex flex-wrap items-center gap-3"><Button size="sm" disabled={busy} onClick={save}>保存翻译语言</Button><span role="status" className="text-sm text-muted-foreground">{message}</span></div>
    </>}
  </SettingsSection>;
}
const playback = [
 ["zh","显示中文字幕"],["marks","高亮重点词句"],["follow","字幕跟随播放"],["gloss","短语对照释义"],["karaoke","高亮正在读的单词"],["autoPause","逐句暂停"],["loop","单句循环"],
] as const;
export function PlaybackPreferences(){return <SettingsSection title="播放器" description="与旧播放器共享偏好（同一浏览器、同一服务地址）。">
  <Preference name="speed" label="默认播放速度"/>
  {playback.map(([name,label])=><Preference key={name} name={name} label={label}/>)}
  <Preference name="nowColor" label="当前单词高亮颜色"/>
</SettingsSection>}
export function AppearancePreferences(){return <SettingsSection title="外观与阅读" description="主题和配色与原版共享，阅读设置用于阅读器和精听页面。">
  <Preference name="appearance" label="主题"/>
  <Preference name="colorScheme" label="主题配色"/>
  <Preference name="readingFont" label="阅读字体"/>
  <Preference name="eyeCarePalette" label="护眼配色" hint="用于阅读器的护眼模式。"/>
  <Preference name="textSize" label="学习文字大小"/>
  <Preference name="pageTurnAnim" label="阅读翻页动画"/>
</SettingsSection>}
