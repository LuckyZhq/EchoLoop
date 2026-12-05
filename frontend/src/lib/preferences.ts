// Same keys, values, and defaults as the legacy common.js; no new storage format.
export const choices = {
  appearance: [["system","跟随系统"],["light","浅色"],["dark","深色"]],
  colorScheme: [["ink","素墨金"],["slate","靛青蓝"],["emerald","松石绿"],["amber","暖琥珀"],["plum","暮紫灰"]],
  readingFont: [["serif","经典衬线"],["sans","现代无衬线"],["book","书卷衬线"],["mono","等宽清晰"]],
  eyeCarePalette: [["parchment","暖米纸"],["sage","豆沙绿"],["sepia","复古羊皮"],["gray","柔灰纸"]],
  nowColor: [["green","淡绿"],["yellow","淡黄"],["blue","淡蓝"]],
  speed: ["0.6","0.75","0.9","1","1.25","1.5"].map(v=>[v,v+"×"]),
  quality: [["480","480p"],["720","720p"],["1080","1080p"],["1440","1440p"],["2160","2160p"],["best","最高可用"]],
  voice: [["us","美式 · 四六级"],["uk","英式 · 雅思"],["uk-male","英式男声 · 雅思"],["au","澳式"]],
  ttsEngine: [["neural","神经语音"],["system","系统语音"]],
  csAccent: [["en-US","美式发音 (en-US)"],["en-GB","英式发音 (en-GB)"]],
  csStyle: [["careful","慢速精读 (careful)"],["natural","自然中速 (natural)"],["casual","快速口语 (casual)"]],
  csDisplay: [["learner","教学易读音标 (learner)"],["ipa","严格国际音标 (IPA)"]],
} satisfies Record<string,string[][]>;
export const defaults = {
  appearance:"system",colorScheme:"ink",readingFont:"serif",eyeCarePalette:"parchment",nowColor:"green",speed:"1",quality:"720",voice:"us",ttsEngine:"neural",
  textSize:"1",zh:"1",marks:"1",follow:"1",gloss:"1",karaoke:"1",autoPause:"0",loop:"0",pageTurnAnim:"1",csAccent:"en-US",csStyle:"natural",csDisplay:"learner",
};
export type PrefKey = keyof typeof defaults;
export function readPref(key: PrefKey): string {
  let v: string | null = null;
  try { v=localStorage.getItem(key); } catch { /* private mode */ }
  if (key==="textSize") { const n=parseFloat(v??""); return Number.isFinite(n)?String(Math.min(1.8,Math.max(.8,Math.round(n*100)/100))):defaults[key]; }
  if (key in choices) return choices[key as keyof typeof choices].some(([value])=>value===v)?v!:defaults[key];
  return v==="1"||v==="0"?v:defaults[key];
}
export function writePref(key: PrefKey,value:string) { localStorage.setItem(key,value); }
