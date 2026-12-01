"""Structured teaching data for the /knowledge page.

Weak-form entries draw on the predictor's inventory and provide teaching examples.
"""
from __future__ import annotations

from .predictor import WEAK

CATEGORIES = [
    {"id": "linking", "title_zh": "词间连读", "title_en": "Boundary Linking"},
    {"id": "reduction", "title_zh": "弱读与省音", "title_en": "Reduction & Elision"},
    {"id": "td", "title_zh": "t/d 音变", "title_en": "t/d Processes"},
    {"id": "assimilation", "title_zh": "同化现象", "title_en": "Assimilation"},
    {"id": "prosody", "title_zh": "缩读与韵律", "title_en": "Contractions & Prosody"},
]

ALIASES = {
    "linking": "cv_linking",
    "monophthongization": "vowel_reduction",
    "word_elision": "elision_syllable",
}


def _rule(rule_id, category, title_zh, title_en, summary_zh, practice, register,
          accent_note, preview_text, preview_ipa, strategy_zh, triggers, exceptions,
          articulation_zh, listening_zh, demo_accent, demo_style, examples):
    return {
        "id": rule_id, "category": category, "title_zh": title_zh, "title_en": title_en,
        "summary_zh": summary_zh, "practice": practice, "register": register,
        "accent_note": accent_note, "preview_text": preview_text, "preview_ipa": preview_ipa,
        "strategy_zh": strategy_zh, "triggers": triggers, "exceptions": exceptions,
        "articulation_zh": articulation_zh, "listening_zh": listening_zh,
        "demo_accent": demo_accent, "demo_style": demo_style, "examples": examples,
    }


_RULES = [
    _rule("cv_linking", "linking", "辅元连读", "Consonant-to-Vowel Linking",
          "前词尾辅音直接滑向后词开头的元音，两词之间不留停顿。",
          "produce", "通用", "all", "turn it off", "tɜːn‿ɪt‿ɒf",
          "最基础、最高频的连读现象，几乎所有自然语速的英语都会这样连，建议从一开始就模仿，否则听感会显得生硬、断词感强。",
          ["前词以辅音结尾，后词以元音开头", "两词之间没有强制停顿"],
          ["遇到强调重音或逗号停顿时不连读，如 'Stop. It's done.'"],
          "把尾辅音的发音动作保留住，不要提前收尾，直接带着滑向下一个元音，就像两词写成了一个词。",
          "容易把 turn it 听成类似 turni 的一个词，抓住重音位置和语境词义来分词。",
          "en-US", "natural",
          [{"text": "Turn it off.", "zh": "把它关掉。", "note": "turn 的 n 直接连读到 it 的元音。"},
           {"text": "Pick it up.", "zh": "把它捡起来。", "note": "pick 的 k 连读到 it。"},
           {"text": "Check it out.", "zh": "看看这个。", "note": "check 的 k 连读到 it。"}]),

    _rule("linking_r", "linking", "连接 r", "Linking R",
          "英式口音词尾不发的 r，在后接元音开头的词时会重新出现并带向下一词。",
          "produce", "英式连读", "en-GB", "far away", "fɑːr‿əˈweɪ",
          "只在英式发音体系里出现，建议先确认自己学的是英式口音再模仿；美式口音词尾 r 本身就发音，不需要这条规则。",
          ["英式发音，词尾以 r/re 结尾", "后词以元音开头"],
          ["美式发音中词尾 r 本身发音，不适用该规则", "后词以辅音开头时 r 仍然不发音"],
          "词尾原本不发音的 r 在元音前被'复活'，用一个轻的 /r/ 过渡到下一个词的元音上。",
          "在英式材料里听到本该消失的 r 又出现了，不要以为是美式发音。",
          "en-GB", "natural",
          [{"text": "Far away from here.", "zh": "离这里很远。", "note": "far 的 r 在 away 前重新出现。"},
           {"text": "My sister is here.", "zh": "我姐姐在这里。", "note": "sister 的 r 连读到 is。"}]),

    _rule("shared_consonant", "linking", "辅音叠合", "Shared Consonant",
          "相邻两词的相同辅音合并成一次清楚的发音，而不是重复发两次。",
          "produce", "通用", "all", "big game", "bɪɡ‿ɡeɪm",
          "建议模仿，否则会把两个相同辅音分开念两次，显得生硬且不自然。",
          ["前词词尾与后词词首是同一个辅音"], [],
          "只做一次完整的辅音发音动作，保持略长一点，不要断开重复发两次。",
          "听起来像是只有一个辅音在两词之间，容易漏听其中一个词的首音。",
          "en-US", "natural",
          [{"text": "Big game tonight.", "zh": "今晚有场大比赛。", "note": "big 和 game 的 g 合并成一次。"},
           {"text": "Stop please.", "zh": "请停下。", "note": "stop 和 please 的 p 合并。"}]),

    _rule("glide_j", "linking", "增音 y 滑音", "Glide Insertion /j/",
          "前词以高前元音（如 i、ee）结尾，后词以元音开头时，中间会自然加入一个很轻的 /j/ 过渡。",
          "produce", "自然语流", "all", "she is", "ʃiː‿jɪz",
          "这是元音相邻时的自然生理过渡，建议模仿，否则两个元音会硬接在一起，听感生硬。",
          ["前词词尾是高前元音 i/iː/ɪ/eɪ/aɪ", "后词词首是元音"], [],
          "在两个元音之间加一个几乎听不见的 /j/，舌面先贴近硬腭再松开过渡到后面的元音。",
          "容易漏听这个很轻的过渡音，但它能帮你判断两个词之间确实连起来了。",
          "en-US", "natural",
          [{"text": "She is busy.", "zh": "她很忙。", "note": "she 和 is 之间加入 /j/ 过渡。"},
           {"text": "I agree.", "zh": "我同意。", "note": "I 和 agree 之间的 /j/ 过渡。"}]),

    _rule("glide_w", "linking", "增音 w 滑音", "Glide Insertion /w/",
          "前词以高后元音（如 u、oo）结尾，后词以元音开头时，中间自然加入一个很轻的 /w/ 过渡。",
          "produce", "自然语流", "all", "go away", "ɡoʊ‿wəˈweɪ",
          "和 glide_j 一样是生理性过渡，建议模仿以获得流畅的连读感。",
          ["前词词尾是高后元音 u/uː/ʊ/oʊ/aʊ", "后词词首是元音"], [],
          "嘴唇先稍微收圆再松开，带出一个很轻的 /w/ 过渡到下一个元音。",
          "这个过渡音很短，重点是听整体的流畅感而不是刻意找这个音。",
          "en-US", "natural",
          [{"text": "Go away.", "zh": "走开。", "note": "go 和 away 之间加入 /w/ 过渡。"},
           {"text": "How is it?", "zh": "怎么样？", "note": "how 和 is 之间的 /w/ 过渡。"}]),

    _rule("vowel_reduction", "reduction", "元音弱化", "Vowel Reduction",
          "非重读的虚词（the/to/a/of 等）把元音放松成模糊的 /ə/，句子因此更轻快、更自然。",
          "produce", "通用", "all", "a cup of tea", "ə‿kʌp‿əv‿tiː",
          "虚词弱化是英语节奏的核心，建议主动模仿；实词的非重读音节也可能弱化，但要保留实词的重读音节。",
          ["虚词处于非重读位置", "没有被特别强调"],
          ["虚词被强调或单独使用时读原形，如回答 'What do you want?' 时说 'To!' 要读 /tuː/"],
          "把元音放松、放到口腔中央，不需要刻意延长或清晰发音，一带而过即可。",
          "初学者容易把每个词都按词典音念满，导致听起来'一字一顿'；注意虚词在句中会变得很轻很模糊。",
          "en-US", "natural",
          [{"text": "I want a cup of tea.", "zh": "我想要一杯茶。", "note": "a 和 of 都弱化成 /ə/。"},
           {"text": "She works for the company.", "zh": "她在这家公司工作。", "note": "for 和 the 弱化。"}]),

    _rule("t_deletion", "reduction", "辅音丛省音", "Consonant Cluster t/d Deletion",
          "当 /t/ 或 /d/ 夹在其他辅音之间时，常常被直接省略不发。",
          "understand", "快速口语", "all", "next day", "nɛks deɪ",
          "这是听力现象而非模仿目标：主动说话时保留 /t/、/d/ 不会出错，但听的时候要能识别它被省略了。",
          ["/t/ 或 /d/ 前后都是辅音", "语速较快的自然口语"],
          ["正式朗读或刻意清晰表达时通常保留"],
          "听力重点：注意辅音丛整体的节奏，而不是去找一个清晰的 /t/ 或 /d/。",
          "next day 听起来像 nexday，容易漏判词尾的 t；通过上下文和重音位置确认词义。",
          "en-US", "casual",
          [{"text": "Don't worry about it.", "zh": "别担心。", "note": "don't 词尾的 /t/ 夹在 /n/ 与下一词的 /w/ 之间，快速口语中脱落并淡化。"},
           {"text": "A strict teacher.", "zh": "一位严格的老师。", "note": "strict 词尾的 /t/ 位于 /k/ 和下一词的 /t/ 之间，口语中可能省略。"}]),

    _rule("h_dropping", "reduction", "h 弱化", "H-Dropping",
          "弱读的 he/him/his/her/have/has/had 在句中可能把开头的 h 完全省略。",
          "understand", "快速口语", "all", "tell her", "tɛl‿ɚ",
          "只需听懂：这是弱读代词的特点，正式表达时建议保留 h，但听力中要能识别这种省略。",
          ["h 词处于非重读、弱读位置", "前面有辅音可以直接连读"],
          ["句首或强调位置的 he/her/his 保留 h，如 'He did it.'"],
          "听力要点：注意前一个词的辅音是否直接连到后面的元音上，而不是去找 h 这个音。",
          "tell her 听起来接近 tell-er，容易漏掉 her 这个词，要靠语境判断宾语。",
          "en-US", "natural",
          [{"text": "Tell her I called.", "zh": "告诉她我打过电话。", "note": "her 的 h 弱化消失。"},
           {"text": "I gave him the book.", "zh": "我把书给他了。", "note": "him 的 h 弱化消失。"}]),

    _rule("function_elision", "reduction", "虚词辅音省略", "Function Word Consonant Elision",
          "of、have 等虚词弱读时，除了元音弱化，有时还会再省掉一个辅音。",
          "understand", "快速口语", "all", "kind of", "kaɪnd‿ə",
          "只需听懂：这类省略叠加在弱读之上，发生在非常快的口语中，优先练习听辨而非模仿。",
          ["虚词已经弱读", "语速很快的自然口语"], ["正式语体中仍保留完整辅音"],
          "听力要点：把这类虚词当作一个整体音块来听，而不是拆分成单独的音素。",
          "kind of 听起来像 kinda，of 的 /v/ 完全消失，要靠搭配习惯去识别。",
          "en-US", "casual",
          [{"text": "It's kind of weird.", "zh": "这有点怪。", "note": "kind of 的 of 辅音被省略。"},
           {"text": "Sort of like that.", "zh": "差不多那样。", "note": "sort of 的 of 辅音被省略。"}]),

    _rule("elision_syllable", "reduction", "音节省略", "Syllable Elision",
          "语速较快时，非重读的弱音节会在整个单词中直接消失。",
          "understand", "快速口语", "all", "probably", "ˈprɑːb(ə)li",
          "只需听懂：这是单词内部的省略，建议发音时仍读完整形式，但听力中要能辨认缩短后的版本。",
          ["多音节词中的非重读音节", "语速较快"], ["朗读、正式表达时保留完整音节"],
          "听力要点：记住常见词缩短后的'整体轮廓'，比如 probably 常被压缩成两个音节。",
          "probably 听起来像 prob'ly，family 听起来像 fam'ly，要靠词形猜测而非逐音节对应。",
          "en-US", "casual",
          [{"text": "It's probably fine.", "zh": "应该没问题。", "note": "probably 省略中间音节。"},
           {"text": "My family is here.", "zh": "我家人在这里。", "note": "family 常被压缩发音。"}]),

    _rule("flapping", "td", "美式闪音", "Flapping / Tap T",
          "元音之间的 /t/ 或 /d/ 舌尖轻弹一下，听感近似轻快的 /d/。",
          "produce", "美式自然语流", "en-US", "about it", "ə'baʊd‿ɪt",
          "闪音在美式英语中很常见，可练习让舌尖轻触齿龈；清晰发出 /t/ 或 /d/ 也可以理解，实际读法因口音和语境而异。",
          ["/t/ 或 /d/ 两边都是元音", "后面的元音非重读", "美式发音"],
          ["词首的 /t/ 不闪音化，如 'top'", "重读元音前的 /t/ 通常不闪音化"],
          "舌尖快速轻触上齿龈后马上离开，不要像英式那样完整爆破，听起来接近短促的 /d/。",
          "flapping 后的 /t/ 和 /d/ 听感几乎一样，要靠单词本身和上下文区分，而不是靠音色。",
          "en-US", "natural",
          [{"text": "Don't worry about it.", "zh": "别担心。", "note": "about 词尾的 t 夹在两个元音之间闪音化。"},
           {"text": "I got it.", "zh": "我明白了/我拿到了。", "note": "got 的 t 闪音化连读到 it。"},
           {"text": "What a lot of water.", "zh": "好多水。", "note": "lot 和 water 中的 t 都闪音化。"}]),

    _rule("t_unreleased", "td", "失去爆破", "Unreleased Stop",
          "词尾的塞音（p/b/t/d/k/g）在后面接辅音或句末停顿时，只做出口型但不爆破出声。",
          "produce", "自然语流", "all", "good night", "ɡʊd̚ naɪt",
          "建议模仿：这能让句子听起来更紧凑自然，不这样做会显得每个词都'爆破'收尾，听感生硬且带口音感。",
          ["塞音位于词尾", "后接辅音，或处于句末/停顿前"],
          ["后面紧跟元音时通常正常爆破或连读，不适用"],
          "舌头/嘴唇到达塞音位置后保持闭塞住，不要释放气流，直接进入下一个音或停顿。",
          "听起来像词尾的音被'吞掉'了，但其实是通过前面元音的突然收尾和短暂停顿来判断那个塞音还在。",
          "en-US", "natural",
          [{"text": "Can I get some coffee?", "zh": "我能来点咖啡吗？", "note": "get 词尾的 /t/ 后接 some 开头的 /s/，失去爆破。"},
           {"text": "Check the list.", "zh": "检查一下清单。", "note": "check 词尾的 /k/ 后接 the 开头的 /ð/，失去爆破。"}]),

    _rule("glottalization", "td", "喉塞音", "Glottalization",
          "/t/ 在鼻音或非重读 /ən/ 前，会在喉部做一个短暂的停顿（喉塞音）代替清晰的 /t/。",
          "understand", "口语变体", "all", "button", "ˈbʌʔn̩",
          "只需听懂：喉塞音是口语变体中很常见的现象，但对中国学习者来说模仿难度较高，优先确保能听懂即可。",
          ["/t/ 后面紧跟鼻音 n 或非重读的 ən"], ["重读音节中的 /t/ 不适用"],
          "听力要点：注意元音突然中断后紧跟一个鼻音，中间有个短暂的'卡顿感'，那就是喉塞音代替了 /t/。",
          "button 听起来像 bu'n，中间几乎没有清晰的 t 音，要靠词形和语境识别。",
          "en-US", "natural",
          [{"text": "Press the button.", "zh": "按这个按钮。", "note": "button 中的 t 变成喉塞音。"},
           {"text": "That's not important.", "zh": "那不重要。", "note": "important 中的 t 变成喉塞音。"}]),

    _rule("nt_reduction", "td", "nt 弱化", "NT Reduction",
          "/n/ 和 /t/ 连在一起时，/t/ 常常被弱化甚至几乎消失，只留下鼻音的痕迹。",
          "understand", "快速口语", "en-US", "twenty", "ˈtwɛni",
          "只需听懂：这是美式口语中很典型的现象，建议发音时仍保留 /t/，但听力要能识别这种弱化。",
          ["/n/ 后紧跟 /t/", "非重读位置"], ["重读或清晰朗读时 /t/ 仍然清楚保留"],
          "听力要点：twenty 听起来接近 twenny，要把 /nt/ 当成一个整体的鼻音模块来听。",
          "容易把 twenty 听成 twenny，或把 international 听漏中间的 t，靠词形积累经验。",
          "en-US", "casual",
          [{"text": "I'm twenty years old.", "zh": "我二十岁。", "note": "twenty 中的 nt 弱化。"},
           {"text": "It's an international flight.", "zh": "这是国际航班。", "note": "international 中的 nt 弱化。"}]),

    _rule("palatalization", "assimilation", "腭化合音", "Palatalization",
          "/t,d,s,z/ 后面紧跟 /j/（如 you）时，两个音合并成 /tʃ,dʒ,ʃ,ʒ/。",
          "produce", "自然语流", "all", "did you", "ˈdɪdʒə",
          "建议模仿：did you、could you 这类搭配极其高频，不腭化会显得生硬、不自然，是中国学习者最值得优先练习的连读现象之一。",
          ["词尾是 /t,d,s,z/", "后词是以 /j/ 开头的词（you/your/yet 等）"],
          ["刻意强调分开说每个词时不发生，如邮件正式朗读"],
          "把 /t/ 或 /d/ 和后面的 /j/ 直接合成一个新的音（像 ch 或 j），不要分开发两个音。",
          "did you 听起来像 didja，want you 听起来像 wantcha，要把它们当成固定搭配的发音来记。",
          "en-US", "natural",
          [{"text": "Did you see that?", "zh": "你看到了吗？", "note": "did you 合成 didja。"},
           {"text": "Could you help me?", "zh": "你能帮我吗？", "note": "could you 合成 couldja。"}]),

    _rule("place_assimilation", "assimilation", "部位同化", "Place Assimilation",
          "词尾的 /n,t,d/ 在后接双唇音(b/p/m)或软腭音(k/g)时，会提前适应其发音部位。",
          "understand", "快速口语", "all", "ten boys", "tɛm bɔɪz",
          "只需听懂：这是连读中的细微同化，发音时保留原音不会出错，但听力中要能识别这种变化。",
          ["词尾是 n/t/d", "后词词首是双唇音或软腭音"], ["后词词首不是双唇/软腭音时不适用"],
          "听力要点：注意词尾鼻音/塞音的发音部位会悄悄向后词靠近，比如 n 在 b 前听起来像 m。",
          "ten boys 听起来像 tem boys，要靠上下文判断原本的词形。",
          "en-US", "natural",
          [{"text": "Ten boys are playing.", "zh": "十个男孩在玩。", "note": "ten 的 n 同化成 m。"},
           {"text": "That cat is cute.", "zh": "那只猫很可爱。", "note": "that 的 t 向 cat 的 k 靠近。"}]),

    _rule("th_stopping", "assimilation", "th 塞化", "TH-Stopping",
          "/θ/ 或 /ð/ 在某些口音或快速口语中偶尔被替换成 t/d。",
          "understand", "地域口音", "all", "this thing", "dɪs tɪŋ",
          "只需听懂：这是地域性变体，中国学习者的发音目标仍应是标准的 th 摩擦音，但要能在听力中识别这种替代。",
          ["特定口音背景或非常随意的口语"], ["标准发音中 th 仍读摩擦音，不建议模仿替代"],
          "听力要点：把被替换的 t/d 音和上下文中的 th 词形对照，不要被误导为完全不同的单词。",
          "this 偶尔听起来像 dis，要靠整体语境判断，而不是逐音匹配。",
          "en-US", "casual",
          [{"text": "This thing is heavy.", "zh": "这东西很重。", "note": "this 的 th 偶尔塞化为 d。"},
           {"text": "I think so.", "zh": "我觉得是这样。", "note": "think 的 th 偶尔塞化为 t。"}]),

    _rule("contraction_lex", "prosody", "习惯性缩读", "Lexicalized Contractions",
          "gonna、wanna、gotta 等是高频口语短语的固定缩读形式，已经被当作独立的口语词汇。",
          "understand", "随语体变化", "all", "going to", "ˈɡənə",
          "只需听懂：这些缩读在非正式口语和影视剧中极其常见，但正式书面或口语表达中应使用完整形式 going to/want to。",
          ["非正式口语语体", "going to 后不接名词（见下方例外）"],
          ["gonna 不能用于 'going to the store' 这种后接地点名词的结构，只能替代将来时态助动词用法"],
          "听力要点：把 gonna、wanna 当作独立词汇记住发音，而不要尝试拆解回 going to / want to 的每个音。",
          "gonna 和 wanna 的发音已经高度固定，直接按整体音块识别即可，不需要逐词分析。",
          "en-US", "casual",
          [{"text": "I'm going to call you later.", "zh": "我稍后给你打电话。", "note": "going to 在自然语流中缩读为 gonna。"},
           {"text": "Do you want to go?", "zh": "你想去吗？", "note": "want to 在自然语流中缩读为 wanna。"}]),

    _rule("prosody_rhythm", "prosody", "重音节奏", "Stress-Timed Rhythm",
          "英语节奏常突出重读音节，非重读音节往往较短；重音之间的间隔并不严格相等。",
          "produce", "通用", "all", "I'd like a coffee", "aɪd laɪk ə ˈkɒfi",
          "通过跟读练习突出重读词、轻读虚词，保持自然节奏，不必刻意让间隔完全相等。",
          ["句子中有多个虚词夹在实词重音之间"], [],
          "听力要点：把注意力放在重读的实词上，虚词会被自动压缩挤在重读音节之间，不必逐词对齐。",
          "留意重读词形成的节奏，以及其间较轻的虚词；实际间隔会随语境变化。",
          "en-US", "natural",
          [{"text": "I'd like a cup of coffee.", "zh": "我想要一杯咖啡。", "note": "虚词被压缩在重读词之间。"}]),

    _rule("prosody_chunking", "prosody", "意群分块", "Sense-Group Chunking",
          "自然口语按意义把句子切分成若干'意群'，每个意群内部连读紧密，意群之间才有停顿或语调起伏。",
          "produce", "通用", "all", "when I got home / I called her", "wɛn aɪ ɡɑt hoʊm | aɪ kɔld hɚ",
          "跟读时按意义组织意群，在合适的边界略作停顿或改变语调，避免逐词断句。",
          ["长句或包含从句、插入语的句子"], [],
          "听力要点：先找句子中的意群边界（通常对应语法结构的分界），再在意群内部关注连读与弱读。",
          "把长句按意群拆开听，而不是试图一次性捕捉所有单词，会大幅降低听力难度。",
          "en-US", "natural",
          [{"text": "When I got home, I called her.", "zh": "我到家后就给她打了电话。", "note": "句子分成两个意群，中间有停顿。"}]),

    _rule("prosody_intonation", "prosody", "语调升降", "Intonation Patterns",
          "陈述句通常尾调下降，一般疑问句尾调上升，语调的变化本身携带语法和情感信息。",
          "produce", "通用", "all", "Are you coming?", "ɑːr juː ˈkʌmɪŋ ↗",
          "跟读时练习句尾升降，结合语境表达疑问、确定或未完结；实际语调随意图变化。",
          ["句末语调的升降"], ["反问句、列举语气等会打破常规升降模式"],
          "听力要点：关注句尾最后一两个重读音节的音高变化方向，上升通常表示疑问或未完结，下降表示确定或完结。",
          "同样的词序，仅凭句尾语调上扬就能判断这是一个问句而非陈述句。",
          "en-US", "natural",
          [{"text": "Are you coming?", "zh": "你要来吗？", "note": "句尾语调上升，表示疑问。"},
           {"text": "I'm coming.", "zh": "我要来了。", "note": "句尾语调下降，表示陈述。"}]),
]

_WEAK_POS_ZH = {
    "a": "冠词", "an": "冠词", "and": "连词", "but": "连词", "or": "连词", "of": "介词",
    "to": "介词/不定式", "for": "介词", "from": "介词", "at": "介词", "as": "介词/连词",
    "than": "连词", "that": "连词/代词", "can": "情态动词", "could": "情态动词",
    "would": "情态动词", "should": "情态动词", "have": "助动词", "has": "助动词",
    "had": "助动词", "was": "be动词", "were": "be动词", "do": "助动词", "does": "助动词",
    "are": "be动词", "some": "限定词", "you": "代词", "him": "代词", "her": "代词",
    "his": "代词", "them": "代词", "there": "副词", "is": "be动词", "it": "代词",
}
# Strong forms and examples are explicit: capitals mark emphasis.
_WEAK_EXAMPLES = {
    "the": ("ðiː", "Close the door.", "关上门。", "This is THE place to eat.", "这里才是吃饭的好地方。"),
    "a": ("eɪ", "I need a book.", "我需要一本书。", "I said A book, not two.", "我说的是一本书，不是两本。"),
    "an": ("æn", "I ate an apple.", "我吃了一个苹果。", "I said AN apple, not two.", "我说的是一个苹果，不是两个。"),
    "and": ("ænd", "Tea and coffee.", "茶和咖啡。", "I said tea AND coffee.", "我说的是茶和咖啡都要。"),
    "but": ("bʌt", "It's small but useful.", "它虽小但有用。", "I want to go, BUT I can't.", "我想去，但我去不了。"),
    "or": ("ɔːr", "Tea or coffee?", "茶还是咖啡？", "Is that AND or OR?", "那是‘与’还是‘或’？"),
    "of": ("ʌv", "A cup of tea.", "一杯茶。", "Who are you thinking of?", "你在想谁？"),
    "to": ("tuː", "I want to go.", "我想去。", "Who are you talking to?", "你在和谁说话？"),
    "for": ("fɔːr", "It's for you.", "这是给你的。", "What is this for?", "这是干什么用的？"),
    "from": ("frʌm", "I'm from London.", "我来自伦敦。", "Where are you from?", "你从哪里来？"),
    "at": ("æt", "Meet me at noon.", "中午见。", "What are you looking at?", "你在看什么？"),
    "as": ("æz", "She works as a nurse.", "她做护士。", "What did you describe it as?", "你把它描述成了什么？"),
    "than": ("ðæn", "She's taller than me.", "她比我高。", "I said taller THAN, not as tall as.", "我说的是比……高，不是一样高。"),
    "that": ("ðæt", "I think that he's right.", "我认为他是对的。", "I want THAT one.", "我要那个。"),
    "can": ("kæn", "I can swim.", "我会游泳。", "Yes, I CAN.", "是的，我会。"),
    "could": ("kʊd", "Could you help me?", "你能帮我吗？", "I COULD, but I won't.", "我能，但我不愿意。"),
    "would": ("wʊd", "I would like tea.", "我想喝茶。", "I WOULD if I could.", "如果能的话我会的。"),
    "should": ("ʃʊd", "You should go.", "你应该走了。", "Yes, you SHOULD.", "是的，你应该。"),
    "have": ("hæv", "I have seen it.", "我看过它。", "Yes, I HAVE.", "是的，我看过。"),
    "has": ("hæz", "She has arrived.", "她已经到了。", "Yes, she HAS.", "是的，她到了。"),
    "had": ("hæd", "I had already left.", "我当时已经离开了。", "I HAD left before noon.", "中午之前我的确离开了。"),
    "was": ("wʌz", "She was there.", "她当时在那里。", "Yes, she WAS.", "是的，她在。"),
    "were": ("wɝː", "They were happy.", "他们当时很开心。", "Yes, they WERE.", "是的，他们很开心。"),
    "do": ("duː", "Do you know her?", "你认识她吗？", "Yes, I DO.", "是的，我认识。"),
    "does": ("dʌz", "Does she know?", "她知道吗？", "Yes, she DOES.", "是的，她知道。"),
    "are": ("ɑːr", "They are ready.", "他们准备好了。", "Yes, they ARE.", "是的，他们准备好了。"),
    "some": ("sʌm", "I need some water.", "我需要一些水。", "I want SOME, not all.", "我要一些，不是全部。"),
    "you": ("juː", "Can you help?", "你能帮忙吗？", "I meant YOU.", "我说的是你。"),
    "him": ("hɪm", "Give him a hand.", "帮他一把。", "I meant HIM.", "我说的是他。"),
    "her": ("hɝː", "Tell her the news.", "把消息告诉她。", "I meant HER.", "我说的是她。"),
    "his": ("hɪz", "I saw his car.", "我看见了他的车。", "It's HIS, not mine.", "那是他的，不是我的。"),
    "them": ("ðɛm", "Give them the keys.", "把钥匙给他们。", "I meant THEM.", "我说的是他们。"),
    "there": ("ðɛr", "There is a problem.", "有个问题。", "Put it THERE.", "把它放在那里。"),
    "is": ("ɪz", "She is ready.", "她准备好了。", "Yes, she IS.", "是的，她准备好了。"),
    "it": ("ɪt", "It's on the table.", "它在桌上。", "I meant IT, not that.", "我说的是它，不是那个。"),
}


def _weak_forms() -> list[dict]:
    items = []
    for word, weak_ipa in {"the": "ðə / ði", **WEAK}.items():
        strong_ipa, weak_en, weak_zh, strong_en, strong_zh = _WEAK_EXAMPLES[word]
        items.append({
            "word": word, "pos_zh": _WEAK_POS_ZH.get(word, "冠词" if word == "the" else "虚词"),
            "strong_ipa": strong_ipa, "weak_ipa": weak_ipa,
            "weak_example": weak_en, "weak_example_zh": weak_zh,
            "strong_example": strong_en, "strong_example_zh": strong_zh,
            "note": "非重读时轻读；重读或单独使用时读完整形式。",
        })
    return items


_CONTRACTIONS_RAW = [
    ("going to", "gonna", "ˈɡənə", "understand", "随语体变化", "I'm gonna call you.", "我要给你打电话。",
     "后面不能直接接地点名词，如不能说 'I'm gonna the store.'"),
    ("want to", "wanna", "ˈwɑnə", "understand", "非正式口语", "Do you wanna go?", "你想去吗？", "正式语体仍用 want to。"),
    ("got to", "gotta", "ˈɡɑtə", "understand", "非正式口语", "I gotta go now.", "我现在得走了。", "表示必须，不用于 have got to 以外的 got。"),
    ("have to", "hafta", "ˈhæftə", "understand", "非正式口语", "I hafta finish this.", "我得完成这个。", "仅用于助动词 have to，不用于实义动词 have。"),
    ("kind of", "kinda", "ˈkaɪndə", "understand", "非正式口语", "It's kinda weird.", "这有点奇怪。", "仅用于程度副词用法，不用于 'a kind of fruit' 中的名词短语。"),
    ("sort of", "sorta", "ˈsɔːrtə", "understand", "非正式口语", "It's sorta like that.", "差不多那样。", "同 kind of，仅限程度副词用法。"),
    ("out of", "outta", "ˈaʊtə", "understand", "非正式口语", "Get outta here.", "快离开这里。", "不用于正式书面表达。"),
    ("lot of", "lotta", "ˈlɑːtə", "understand", "非正式口语", "There's a lotta people.", "有很多人。", "常与 a 连用，a lot of -> a lotta。"),
    ("don't know", "dunno", "dəˈnoʊ", "understand", "非正式口语", "I dunno what to say.", "我不知道说什么。", "仅用于第一人称口语化表达。"),
    ("let me", "lemme", "ˈlɛmi", "understand", "非正式口语", "Lemme see that.", "让我看看。", "不用于正式请求场合。"),
    ("give me", "gimme", "ˈɡɪmi", "understand", "非正式口语", "Gimme a minute.", "给我一分钟。", "不用于正式书面请求。"),
    ("could you", "couldja", "ˈkʊdʒə", "understand", "非正式口语", "Couldja help me?", "你能帮我吗？", "书写中极少见，主要出现在口语转写。"),
    ("did you", "didja", "ˈdɪdʒə", "understand", "非正式口语", "Didja see that?", "你看到了吗？", "同上，仅口语。"),
    ("what are you", "whatcha", "ˈwʌtʃə", "understand", "非正式口语", "Whatcha doing?", "你在干什么？", "主要用于非常随意的打招呼语境。"),
    ("what do you", "whaddya", "ˈwʌdjə", "understand", "非正式口语", "Whaddya think?", "你怎么看？", "书写体中很少见，主要是口语转写。"),
]

_IPA_SYMBOLS_RAW = [
    ("ɾ", "美式闪音 t/d", "闪音", "舌尖轻弹一下，像很快的 d", "about it", "ə'baʊɾɪt", "flapping"),
    ("ʔ", "喉塞音", "喉塞音", "喉部短暂卡顿代替清晰的 t", "button", "ˈbʌʔn̩", "glottalization"),
    ("t̚", "不爆破的 t", "失去爆破", "舌头到位但不释放气流", "get some", "ɡɛt̚ səm", "t_unreleased"),
    ("ə", "模糊音", "中性元音", "口腔放松、居中的轻音", "about", "əˈbaʊt", "vowel_reduction"),
    ("ɚ", "带 r 音色的模糊音", "美式弱化 er", "模糊音带上卷舌色彩", "teacher", "ˈtiːtʃɚ", "vowel_reduction"),
    ("ɝ", "带 r 音色的重读音", "美式 er 重读", "卷舌加中性元音的重读版本", "bird", "bɝd", "vowel_reduction"),
    ("n̩", "成音节鼻音", "自成音节的 n", "不加元音，鼻音本身构成一个音节", "button", "ˈbʌʔn̩", "glottalization"),
    ("tʃ", "合音 ch", "腭化合音", "t 和 y 合成的音", "what you", "wʌtʃuː", "palatalization"),
    ("dʒ", "合音 j", "腭化合音", "d 和 y 合成的音", "did you", "ˈdɪdʒə", "palatalization"),
    ("ʃ", "sh 音", "摩擦音", "舌面抬高、气流摩擦出的音", "she", "ʃiː", "palatalization"),
    ("ʒ", "zh 音", "摩擦音", "ʃ 的浊音版本", "measure", "ˈmɛʒɚ", "palatalization"),
    ("θ", "清 th", "齿间摩擦音", "舌尖轻触上齿背，气流摩擦而出", "think", "θɪŋk", "th_stopping"),
    ("ð", "浊 th", "齿间摩擦音", "θ 的浊音版本", "this", "ðɪs", "th_stopping"),
    ("ŋ", "后鼻音", "软腭鼻音", "舌根抵住软腭发出的鼻音", "sing", "sɪŋ", "place_assimilation"),
]

_SANDBOX_PRESETS = [
    "What are you doing?",
    "Can I get some coffee?",
    "Don't worry about it.",
    "Could you repeat that?",
    "How much is it?",
    "Far away from here.",
]


def get_knowledge_payload() -> dict:
    """Assemble the full structured payload for the /knowledge teaching page."""
    weak_forms = _weak_forms()
    contractions = [
        {"full": full, "reduced": reduced, "ipa": ipa, "practice": practice, "register": register,
         "example": example, "example_zh": example_zh, "blocker": blocker}
        for full, reduced, ipa, practice, register, example, example_zh, blocker in _CONTRACTIONS_RAW
    ]
    ipa_symbols = [
        {"symbol": symbol, "learner": learner, "name_zh": name_zh, "cue_zh": cue_zh,
         "example_word": example_word, "example_ipa": example_ipa, "rule_id": rule_id}
        for symbol, learner, name_zh, cue_zh, example_word, example_ipa, rule_id in _IPA_SYMBOLS_RAW
    ]
    return {
        "categories": CATEGORIES,
        "rules": _RULES,
        "aliases": ALIASES,
        "cheatsheets": {
            "weak_forms": weak_forms,
            "contractions": contractions,
            "ipa_symbols": ipa_symbols,
        },
        "sandbox_presets": _SANDBOX_PRESETS,
    }
