"""Short Chinese teaching notes for the connected-speech labels used by the UI."""

_ITEMS = {
    "vowel_reduction": ("元音弱化", "produce", "通用", "非重读音节把元音放松成 /ə/，句子会更轻快。"),
    "monophthongization": ("双元音单化", "understand", "地域口音", "听出双元音变短即可，模仿前先确认口音。"),
    "elision_syllable": ("音节省略", "understand", "快速口语", "语速快时弱音节会消失，先练习听辨。"),
    "word_elision": ("整词吞音", "understand", "快速口语", "有些虚词会被吞得很轻，先从上下文辨认。"),
    "flapping": ("美式闪音", "produce", "美式自然语流", "元音之间的 /t/ 或 /d/ 轻碰一下，像很快的 d。"),
    "t_deletion": ("辅音丛省音", "understand", "快速口语", "辅音挤在一起时 /t/ 或 /d/ 可能省掉，先听懂即可。"),
    "t_unreleased": ("失去爆破", "produce", "自然语流", "舌头到位后不再爆破；保持闭塞，不要多加一个音节。"),
    "glottalization": ("喉塞音", "understand", "口语变体", "/t/ 在喉部短暂停住，听见断点即可。"),
    "th_stopping": ("th 塞化", "understand", "地域口音", "/θ/ 或 /ð/ 偶尔变成 t/d，学习者仍以标准 th 为目标。"),
    "palatalization": ("腭化合音", "produce", "自然语流", "/t,d/ 接 /j/ 时合成 /tʃ,dʒ/，如 did you。"),
    "linking": ("跨词连读", "produce", "通用", "前词尾音顺势带到后词开头，不要在词缝处停顿。"),
    "h_dropping": ("h 弱化", "understand", "快速口语", "弱读 he/him/have 的 h 可能消失；先听懂，正式表达保留 h。"),
    "contraction_lex": ("习惯性缩读", "understand", "随语体变化", "gonna、wanna 等是口语缩约，正式表达仍用完整形式。"),
    "place_assimilation": ("部位同化", "understand", "快速口语", "舌尖音会提前适应下一个辅音的发音部位，如 ten boys。"),
    "nt_reduction": ("nt 弱化", "understand", "快速口语", "/nt/ 连在一起时 /t/ 常弱化，先识别词形与语义。"),
    "function_elision": ("虚词辅音省略", "understand", "快速口语", "of、have 等弱读时可能再少一个辅音，优先练习听辨。"),
    "glide_j": ("增音 y 滑音", "produce", "自然语流", "前词以高前元音结尾时，可用轻微 /j/ 过渡到后面的元音。"),
    "glide_w": ("增音 w 滑音", "produce", "自然语流", "前词以高后元音结尾时，可用轻微 /w/ 连接后面的元音。"),
    "linking_r": ("连接 r", "produce", "英式连读", "英式词尾 r 在后接元音时重新出现并带向下一词。"),
    "cv_linking": ("辅元连读", "produce", "通用", "词尾辅音直接滑向下一词的元音，不要插入停顿。"),
    "shared_consonant": ("辅音叠合", "produce", "通用", "相邻词相同辅音合并成一次清楚的发音。"),
}


def pedagogy() -> dict[str, dict[str, str]]:
    return {key: {"label_zh": label, "practice": practice, "register": register, "tip_zh": tip}
            for key, (label, practice, register, tip) in _ITEMS.items()}
