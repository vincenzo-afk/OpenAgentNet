"""What the arena knows by hand: categories, evidence levels, sources, benchmarks and tracks.

A *track* is one benchmark as measured by one source with one metric. Scores are only ever ranked or
compared inside a track. To add a benchmark, add its facts to ``data/benchmarks.json`` and a line to one
of the tables below; nothing else has to change.
"""

from __future__ import annotations

import functools
import json
from pathlib import Path
from typing import Any

DATA = Path(__file__).with_name("data")

# How far a result can be trusted, strongest first. They are never treated as the same thing.
TIERS = {
    "independent": ("Independent", "Run by the benchmark's own team or by a third party, not by the maker of the model."),
    "collected": ("Collected", "Published by a named source and copied by Epoch AI. Who ran it varies."),
    "community": ("Community", "Reported in papers or handed in by others. Not checked by us."),
    "official": ("Claimed", "The model maker's own claim. Not checked by anyone else."),
    "estimated": ("Estimated", "Worked out from other results. Not a measurement."),
}

SOURCES: dict[str, dict[str, Any]] = {
    "epoch": {"name": "Epoch AI", "url": "https://epoch.ai/benchmarks", "license": "CC BY 4.0", "days": 3,
              "about": "Benchmarks that Epoch AI runs itself, with public logs."},
    "epoch-collected": {"name": "Epoch AI (collected)", "url": "https://epoch.ai/benchmarks", "license": "CC BY 4.0", "days": 3,
                        "about": "Results of other leaderboards and papers, collected by Epoch AI."},
    "lmarena": {"name": "Arena", "url": "https://arena.ai/leaderboard", "license": "CC BY 4.0", "days": 7,
                "about": "Votes by people who compare two answers without knowing the models."},
    "huggingface": {"name": "Hugging Face", "url": "https://huggingface.co/datasets?benchmark=benchmark:official", "license": None, "days": 3,
                    "about": "Scores that model makers state in their own model pages."},
    "swebench": {"name": "SWE-bench", "url": "https://www.swebench.com", "license": None, "days": 7,
                 "about": "Submissions to the official leaderboard. Those marked as checked were verified by its team."},
    "evalplus": {"name": "EvalPlus", "url": "https://evalplus.github.io/leaderboard.html", "license": "Apache-2.0", "days": 30,
                 "about": "Run by the EvalPlus team."},
    "bigcodebench": {"name": "BigCodeBench", "url": "https://bigcode-bench.github.io", "license": "Apache-2.0", "days": 30,
                     "about": "Run by the BigCodeBench team."},
    "livecodebench": {"name": "LiveCodeBench", "url": "https://livecodebench.github.io/leaderboard.html", "license": "MIT", "days": 30,
                      "about": "Run by the LiveCodeBench team. The average over all its problems."},
    "timm": {"name": "timm", "url": "https://github.com/huggingface/pytorch-image-models/tree/main/results", "license": "Apache-2.0", "days": 30,
             "about": "Image models measured by the author of the timm library, all in the same way."},
    "openvlm": {"name": "OpenVLM", "url": "https://huggingface.co/spaces/opencompass/open_vlm_leaderboard", "license": "Apache-2.0", "days": 30,
                "about": "Vision models run with VLMEvalKit by the OpenCompass team."},
    "bfcl": {"name": "BFCL", "url": "https://gorilla.cs.berkeley.edu/leaderboard.html", "license": "Apache-2.0", "days": 7,
             "about": "Function calling, run by the Gorilla team at UC Berkeley."},
    "mteb": {"name": "MTEB", "url": "https://huggingface.co/spaces/mteb/leaderboard", "license": "CC0 1.0", "days": 7,
             "about": "Embedding results handed in to the MTEB project. Models that say they trained on a test are marked."},
    "openllm": {"name": "Open LLM Leaderboard", "url": "https://huggingface.co/spaces/open-llm-leaderboard/open_llm_leaderboard", "license": None, "days": 90,
                "about": "Open models run by Hugging Face on its own machines. Closed since March 2025."},
    "paperswithcode": {"name": "Papers with Code", "url": "https://huggingface.co/datasets/pwc-archive/files", "license": "CC BY-SA 4.0", "days": 365,
                       "about": "Results as their papers report them. The archive ends in July 2025. Selected tables, one metric each."},
    "llmperf": {"name": "LLM-Perf", "url": "https://huggingface.co/spaces/optimum/llm-perf-leaderboard", "license": None, "days": 90,
                "about": "Open models timed by Hugging Face on several GPUs. The data is from 2024."},
}

# slug | name | family | tracks that decide the ranking | what it is about
_CATEGORIES = """
chat|Chat|Language|arena-text@lmarena|Everyday questions, judged by people.
reasoning|Reasoning|Language|gpqa-diamond@epoch,arc-agi-2@epoch-collected,simplebench@epoch-collected|Working things out step by step.
math|Math|Language|frontiermath-v2@epoch,frontiermath-tier-4-v2@epoch,otis-mock-aime@epoch|From competition problems to research.
science|Science|Language|gpqa-diamond@epoch,critpt-v2@epoch-collected|Physics, chemistry, biology and more.
language|Language|Language||General knowledge and understanding of text.
factuality|Facts|Language|simpleqa-verified@epoch|Stating facts correctly.
instruction|Instructions|Language|arena-instruction@lmarena|Doing exactly what was asked.
writing|Writing|Language|arena-writing@lmarena|Stories and other creative text.
long-context|Context|Language|cl-bench@epoch-collected,cl-bench-life@epoch-collected|Working with long or messy material.
translation|Translation|Language||Between human languages.
summarization|Summaries|Language||Making long text short.
coding|Coding|Code|arena-coding@lmarena,weirdml@epoch-collected|Writing code.
software-engineering|Engineering|Code|deepswe@epoch-collected,frontiercode@epoch-collected,cursorbench@epoch-collected|Changing real software projects.
web|Web|Code|arena-webdev@lmarena|Building web pages.
sql|SQL|Code||Turning questions into database queries.
agents|Agents|Agents|apex-agents@epoch-collected,terminal-bench@epoch-collected,vending-bench-2@epoch-collected|Finishing long tasks alone.
tool-use|Tools|Agents|bfcl@bfcl|Calling functions correctly.
computer-use|Computers|Agents|osworld-2@epoch-collected|Using a computer like a person.
search|Search|Agents|arena-search@lmarena|Finding things on the web.
security|Security|Agents|exploitbench@epoch-collected|Finding and using weaknesses.
games|Games|Agents|chess-puzzles@epoch,mystery-game-puzzles@epoch|Playing to win.
event-forecasting|Forecasts|Agents|forecastbench@epoch-collected|Predicting events in the world.
vision|Vision|Vision|arena-vision@lmarena|Understanding pictures.
documents|Documents|Vision|arena-documents@lmarena|Reading scans, forms, charts and tables.
image-classification|Images|Vision|imagenet@timm,imagenet-real@timm,imagenet-v2@timm|Naming what a photo shows.
detection|Detection|Vision||Finding objects.
segmentation|Segmentation|Vision||Outlining objects.
depth|Depth|Vision||Estimating distance from a photo.
restoration|Restoration|Vision||Sharper, larger and cleaner pictures.
3d|3D|Vision||Shapes and points in space.
design|Design|Vision|cad-eval@epoch-collected|Parts and drawings for making things.
image-generation|Pictures|Create|arena-image@lmarena|Making pictures from words.
image-editing|Editing|Create|arena-image-edit@lmarena|Changing pictures from words.
video-generation|Video|Create|arena-video@lmarena|Making videos from words or pictures.
video-editing|Cuts|Create|arena-video-edit@lmarena|Changing videos from words.
video-understanding|Clips|Vision||Understanding videos.
video-summarization|Highlights|Vision||Picking what matters in a video.
speech-recognition|Speech|Audio||Turning speech into text.
text-to-speech|Voices|Audio||Turning text into speech.
speech-enhancement|Noise|Audio||Cleaning up recordings.
speaker|Speakers|Audio||Telling voices apart.
audio|Sounds|Audio||Recognising and making sounds.
music|Music|Audio||Making and taking apart music.
embeddings|Embeddings|Search|nfcorpus@mteb,scifact@mteb,arguana@mteb,fiqa@mteb|Finding text by meaning.
reranking|Reranking|Search|askubuntu@mteb|Putting the best results first.
recommendation|Recommendations|Search||Predicting what people like.
data|Data|Specialised|weirdml-v3@epoch-collected|Working with unfamiliar data.
time-series|Series|Specialised||Predicting numbers over time.
graphs|Graphs|Specialised||Networks and how things connect.
medicine|Medicine|Specialised||Exams and medical pictures. Not a sign that a model is safe for care.
biology|Biology|Specialised||Molecules and living things.
driving|Driving|Specialised||Understanding the road.
geospatial|Maps|Specialised||Pictures from the air.
robotics|Robots|Specialised||Acting in the physical world.
weather|Weather|Specialised||Predicting the weather.
protein|Proteins|Specialised||Shapes and functions of proteins.
"""
CATEGORIES: dict[str, dict[str, Any]] = {}
for _line in _CATEGORIES.strip().splitlines():
    _s, _n, _f, _c, _a = _line.split("|")
    CATEGORIES[_s] = {"slug": _s, "name": _n, "family": _f, "core": [c for c in _c.split(",") if c], "about": _a}

# Epoch AI's files: file | benchmark | score column | unit | low | high | standard error | cost | mixed (from several papers)
# Units: f = a fraction shown as per cent, p = per cent, anything else is kept as it is ("<" first: lower is better).
_E = "Best score (across scorers)"
_EPOCH_RUN = {
    "gpqa_diamond": "gpqa-diamond", "math_level_5": "math-level-5", "otis_mock_aime_2024_2025": "otis-mock-aime",
    "frontiermath": "frontiermath", "frontiermath_tier_4": "frontiermath-tier-4", "frontiermath_tiers_1_3_v2": "frontiermath-v2",
    "frontiermath_tier_4_v2": "frontiermath-tier-4-v2", "frontiermath_erdos": "frontiermath-erdos",
    "swe_bench_verified": "swe-bench-verified", "simpleqa_verified": "simpleqa-verified", "chess_puzzles": "chess-puzzles",
    "ebr_bench": "ebr-bench", "mystery_game_puzzles": "mystery-game-puzzles", "mirrorcode": "mirrorcode",
    "furniture_assembly": "furniture-assembly", "spireclimb": "spireclimb", "precision_chess": "precision-chess"}
_EPOCH_COLLECTED = """
adversarial_nli|anli|Score|f|||||mixed
aider_polyglot|aider-polyglot|Percent correct|p||||Cost|
ale_bench|ale-bench|Performance|points||||Cost|
algotune|algotune|Score|times faster|||||
apex_agents|apex-agents|Pass@1 score|f|||||
arc_agi_2|arc-agi-2|Score|f||||Cost per task|
arc_agi|arc-agi|Score|f||||Cost per task|
arc_ai2|arc-ai2|Challenge score|f|||||mixed
balrog|balrog|Average progress|f|||Average Standard error||
bbh|bbh|Average|f|||||mixed
blueprint_bench_2|blueprint-bench-2|Score|points|||||
bool_q|boolq|Score|f|||||mixed
btf3|btf-3|Pooled score|<Brier score|Pooled 95% CI low|Pooled 95% CI high|||
cad_eval|cad-eval|Overall pass (%)|f|||||
cl_bench|cl-bench|Overall|f|||||
cl_bench_life|cl-bench-life|Overall|f|||||
critpt|critpt|Accuracy|f||||Cost|
critpt_v2|critpt-v2|Accuracy|f||||Cost|
cursorbench|cursorbench|Score|f||||Cost per task|
cybench|cybench|Unguided % Solved|f|||||mixed
deepresearchbench|deepresearch-bench|Average score|f|||||
deepswe|deepswe|Pass@1|f|||*95% CI half-width|Mean cost (USD)|
dtbench|dtbench|Accuracy|f|||||
enigma_eval|enigma-eval|Accuracy|f|CI Lower Bound|CI Upper Bound|||
exploitbench|exploitbench|Mean capability|f|||||
fictionlivebench|fiction-livebench|16k token score|f|||||
forecastbench|forecastbench|Overall score|points|Overall 95% CI low|Overall 95% CI high|||
frontiercode|frontiercode|Main score|f|||||
frontierswe|frontierswe|Score|f||||Average cost (USD)|
gbaeval|gbaeval|Overall score|f|||||
gdp_pdf|gdp-pdf|GDP.pdf score|f|||||
gdpval|gdpval|Win Rate (%)|f|||||
geobench|geobench|ACW Country %|f|||||
gsm8k|gsm8k|EM|f|||||mixed
gso|gso-bench|Score OPT@1|f|||||
hella_swag|hellaswag|Overall accuracy|f|||||mixed
hle|hle|Accuracy|f|||Accuracy Standard Error||
lambada|lambada|Score|f|||||mixed
lech_mazur_writing|lech-mazur-writing|Mean score|points|||||
live_bench|livebench|Global average|p|||||
lmca|lmca|Score|p|||*Score 95% CI (±)||
mazebench|mazebench|Score|f||||Cost|
metr_time_horizons|metr-horizon|Time horizon|minutes|CI_low|CI_high|||
mindcube|mindcube|Overall score|f|||||
mmlu|mmlu|EM|f|||||mixed
open_book_qa|openbookqa|Accuracy|f|||||mixed
os_world|osworld|Score|p|||||
osworld_2|osworld-2|Binary accuracy|f||||Estimated cost (USD)|
piqa|piqa|Score|f|||||mixed
rli|remote-labor-index|Score|f|||||
science_qa|scienceqa|Score|f|||||mixed
simplebench|simplebench|Score (AVG@5)|f|||||
spatialviz_bench|spatialviz-bench|Overall score|f|||||
superglue|superglue|Score|f|||||mixed
surface_evolver_bench|surface-evolver-bench|Mean score|f||||Total cost (USD)|
terminalbench|terminal-bench|Accuracy mean|f|||Accuracy SE||
the_agent_company|the-agent-company|% Resolved|f||||Average costs|
trivia_qa|triviaqa|EM|f|||||mixed
vending_bench_2|vending-bench-2|Score|US$|||||
video_mme|video-mme|Overall (no subtitles)|f|||||
vpct|vpct|Correct|f|||||
weirdml|weirdml|Accuracy|f|||Accuracy SE|Cost per run|
weirdml_v3|weirdml-v3|Score|f|Score 95% CI low|Score 95% CI high||Cost per run|
wino_grande|winogrande|Accuracy|f|||||mixed
"""
EPOCH_FILES: dict[str, dict[str, Any]] = {}
TRACKS: dict[str, dict[str, Any]] = {}


def _track(benchmark: str, source: str, metric: str, unit: str, tier: str, better: str = "high", note: str = "", ranked: bool = True) -> str:
    """``ranked`` is false where the results were not made in one way, so that their order says little."""
    key = f"{benchmark}@{source}"
    TRACKS[key] = {"id": key, "benchmark": benchmark, "source": source, "metric": metric, "unit": unit, "tier": tier,
                   "better": better, "note": note, "ranked": ranked}
    return key


for _file, _b in _EPOCH_RUN.items():
    EPOCH_FILES[_file] = {"track": _track(_b, "epoch", "Accuracy" if _b not in ("ebr-bench", "spireclimb", "mirrorcode", "precision-chess") else "Score", "%", "independent"),
                          "score": _E, "unit": "f", "lo": "", "hi": "", "se": "stderr", "cost": ""}
for _line in _EPOCH_COLLECTED.strip().splitlines():
    _file, _b, _score, _u, _lo, _hi, _se, _cost, _mixed = _line.split("|")
    EPOCH_FILES[_file + "_external"] = {
        "track": _track(_b, "epoch-collected", _score.replace(" (%)", "").replace(" %", ""), "%" if _u in "fp" else _u.lstrip("<"), "collected",
                        "low" if _u[0] == "<" else "high",
                        "Taken from several papers that tested in different ways, so the order says little." if _mixed else "", not _mixed),
        "score": _score, "unit": _u.lstrip("<"), "lo": _lo, "hi": _hi, "se": _se, "cost": _cost}
_track("epoch-capabilities-index", "epoch", "Index", "points", "estimated", note="Worked out from other benchmarks.")

# benchmark | configuration | category
ARENA = [x.split("|") for x in """
arena-text|text|overall
arena-coding|text|coding
arena-math|text|math
arena-writing|text|creative_writing
arena-hard|text|hard_prompts
arena-instruction|text|instruction_following
arena-vision|vision|overall
arena-search|search|overall
arena-documents|document|overall
arena-webdev|webdev|overall
arena-image|text_to_image|overall
arena-image-edit|image_edit|overall
arena-video|text_to_video|overall
arena-image-video|image_to_video|overall
arena-video-edit|video_edit|overall
""".split()]
for _b, *_ in ARENA:
    _track(_b, "lmarena", "Rating", "points", "independent", note="A rating from votes. A gap of 100 points means the higher one wins about 64% of the time.")

# benchmark | dataset | metric
CLAIMS = [x.split("|") for x in """
gpqa-diamond|Idavidrein/gpqa|Accuracy
hle|cais/hle|Accuracy
mmlu-pro|TIGER-Lab/MMLU-Pro|Accuracy
gsm8k|openai/gsm8k|Accuracy
aime-2026|MathArena/aime_2026|Accuracy
swe-bench-verified|SWE-bench/SWE-bench_Verified|Resolved
swe-bench-pro|ScaleAI/SWE-bench_Pro|Resolved
swe-bench-multilingual|SWE-bench/SWE-bench_Multilingual|Resolved
ifbench|allenai/IFBench_test|Accuracy
mmmu-pro|MMMU/MMMU_Pro|Accuracy
olmocr-bench|allenai/olmOCR-bench|Score
screenspot-pro|likaixin/ScreenSpot-Pro|Accuracy
open-asr|hf-audio/open-asr-leaderboard|<Word_error_rate
apex-agents|mercor/apex-agents|Score
deepswe|datacurve/deep-swe|Resolved
""".split()]
for _b, _d, _m in CLAIMS:
    _track(_b, "huggingface", _m.lstrip("<").replace("_", " "), "%", "official", "low" if _m[0] == "<" else "high",
           "What makers say about their own models. Nobody else checked it, and they tested in different ways.", False)

SWEBENCH = {"Verified": "swe-bench-verified", "Test": "swe-bench", "Lite": "swe-bench-lite", "Multilingual": "swe-bench-multilingual",
            "Multimodal": "swe-bench-multimodal"}
for _b in SWEBENCH.values():
    _track(_b, "swebench", "Resolved", "%", "community",
           note="Agents built around a model. Only entries that name exactly one model are listed. The agent matters as much as the model.")
EVALPLUS = {"humaneval": "humaneval", "humaneval+": "humaneval-plus", "mbpp": "mbpp", "mbpp+": "mbpp-plus"}
for _b in EVALPLUS.values():
    _track(_b, "evalplus", "pass@1", "%", "independent")
for _b in ("bigcodebench-complete", "bigcodebench-instruct"):
    _track(_b, "bigcodebench", "pass@1", "%", "independent")
_track("livecodebench", "livecodebench", "pass@1", "%", "independent", note="Older models only. The average over all problems of the leaderboard's file.")
_track("bfcl", "bfcl", "Overall accuracy", "%", "independent")
IMAGENET = {"imagenet": "imagenet", "imagenet-real": "imagenet-real", "imagenetv2-matched-frequency": "imagenet-v2", "imagenet-a": "imagenet-a",
            "imagenet-r": "imagenet-r", "sketch": "imagenet-sketch"}
for _b in IMAGENET.values():
    _track(_b, "timm", "Top-1 accuracy", "%", "independent")
VLM = {"MMMU_VAL": "mmmu", "MathVista": "mathvista", "AI2D": "ai2d", "TextVQA_VAL": "textvqa", "OCRBench": "ocrbench", "ChartQA_TEST": "chartqa",
       "POPE": "pope", "MMStar": "mmstar", "HallusionBench": "hallusionbench", "MMBench_TEST_EN_V11": "mmbench", "RealWorldQA": "realworldqa",
       "BLINK": "blink"}
for _b in VLM.values():
    _track(_b, "openvlm", "Score", "points" if _b == "ocrbench" else "%", "independent")
MTEB = {"NFCorpus": ("nfcorpus", "nDCG@10"), "SciFact": ("scifact", "nDCG@10"), "ArguAna": ("arguana", "nDCG@10"), "FiQA2018": ("fiqa", "nDCG@10"),
        "STSBenchmark": ("sts-benchmark", "Spearman correlation"), "AskUbuntuDupQuestions": ("askubuntu", "MAP")}
for _b, _m in MTEB.values():
    _track(_b, "mteb", _m, "%", "community", note="Scores from 0 to 1 are shown as per cent. Models that trained on this test are marked and not ranked.")
OPENLLM = {"IFEval": "ifeval", "BBH": "bbh", "MATH Lvl 5": "math-level-5", "GPQA": "gpqa-diamond", "MUSR": "musr", "MMLU-PRO": "mmlu-pro"}
for _b in OPENLLM.values():
    _track(_b, "openllm", "Accuracy", "%", "independent", note="Open models up to March 2025, all run in the same way.")
PAPERS = {x.split("|")[0]: x.split("|")[1:] for x in """
coco-detection|box mAP|%
coco-realtime|box AP|%
nuscenes|NDS|score
dota|mAP|%
mvtec-ad|Detection AUROC|%
ade20k|mean IoU|%
cityscapes|mean IoU|%
coco-instance|mask AP|%
davis-2017|J&F|%
kvasir-seg|mean Dice|score
nyu-depth|<Relative error|error
kitti-depth|<Relative error|error
imagenet-256|<FID|distance
coco-text-to-image|<FID|distance
set14-x4|PSNR|dB
gopro|PSNR|dB
sidd|PSNR|dB
ucf101-video|<FVD|distance
kinetics-400|Top-1 accuracy|%
ssv2|Top-1 accuracy|%
tvsum|F1|%
librispeech-clean|<Word error rate|%
librispeech-other|<Word error rate|%
voxceleb|<Equal error rate|%
audioset|mAP|score
esc-50|Top-1 accuracy|%
audiocaps|<FAD|distance
musiccaps|<FAD|distance
musdb18|SDR|dB
voicebank-demand|PESQ|score
wmt14-en-de|BLEU|points
wmt14-en-fr|BLEU|points
cnn-dailymail|ROUGE-1|points
movielens-1m|<RMSE|error
etth1|<MSE|error
cora|Accuracy|%
fb15k-237|MRR|score
ogbg-molhiv|ROC-AUC|score
bbbp|ROC-AUC|%
medqa|Accuracy|%
pubmedqa|Accuracy|%
argoverse|<brier-minFDE|error
atari-breakout|Game score|points
modelnet40|Overall accuracy|%
levir-cd|F1|%
bird-sql|Execution accuracy|%
spider-sql|Execution accuracy|%
""".strip().splitlines()}
for _b, (_m, _u) in PAPERS.items():
    _track(_b, "paperswithcode", _m.lstrip("<"), _u, "community", "low" if _m[0] == "<" else "high",
           "As the papers report it, up to July 2025. Papers may train and test in different ways.")

# The parts of a test whose source publishes a score for each of them, all in per cent: track | column=label, ...
PARTS: dict[str, dict[str, str]] = {t: dict(p.split("=") for p in cols.split(";")) for t, cols in (x.split("|") for x in """
bfcl@bfcl|Non-Live Simple AST=Simple;Non-Live Multiple AST=Multiple;Non-Live Parallel AST=Parallel;Non-Live Parallel Multiple AST=Parallel multiple;Live Acc=Real requests;Multi Turn Acc=Conversation;Web Search Acc=Web search;Memory Acc=Memory;Relevance Detection=Relevance;Irrelevance Detection=Irrelevance
livebench@epoch-collected|Reasoning average=Reasoning;Coding average=Coding;Mathematics average=Math;Data analysis average=Data;Language average=Language;IF Average=Instructions
balrog@epoch-collected|BabyAI progress=BabyAI;Crafter progress=Crafter;TextWorld progress=TextWorld;BabaIsAI progress=Baba Is AI;MiniHack progress=MiniHack;NetHack progress=NetHack
cl-bench@epoch-collected|Domain knowledge reasoning score=Knowledge;Rule system application score=Rules;Procedural task execution score=Procedures;Empirical discovery & simulation score=Discovery
cl-bench-life@epoch-collected|Communication & social interactions score=Conversations;Fragmented information & revisions score=Fragments;Behavioral records & activity trails score=Records
frontierswe@epoch-collected|Implementation=Implementation;Performance=Performance;Research=Research
gbaeval@epoch-collected|Replay score=Replay;Procedural score=Procedural;Audio score=Audio
spatialviz-bench@epoch-collected|Mental Rotation score=Rotation;Mental Folding score=Folding;Visual Penetration score=Penetration;Mental Animation score=Animation
mindcube@epoch-collected|Rotation score=Rotation;Among score=Among;Around score=Around
video-mme@epoch-collected|Short videos (no subtitles)=Short;Medium videos (no subtitles)=Medium;Long videos (no subtitles)=Long
mmmu@openvlm|Art & Design=Art;Business=Business;Science=Science;Health & Medicine=Medicine;Humanities & Social Science=Humanities;Tech & Engineering=Engineering
mathvista@openvlm|ALG=Algebra;ARI=Arithmetic;GEO=Geometry;LOG=Logic;NUM=Numbers;SCI=Science;STA=Statistics
mmstar@openvlm|coarse perception=Overview;fine-grained perception=Details;instance reasoning=Objects;logical reasoning=Logic;math=Math;science & technology=Science
mmbench@openvlm|AR=Attributes;CP=Overview;FP-C=Several objects;FP-S=One object;LR=Logic;RR=Relations
blink@openvlm|Art_Style=Art style;Counting=Counting;Forensic_Detection=Forensics;Functional_Correspondence=Function;IQ_Test=IQ test;Jigsaw=Jigsaw;Multi-view_Reasoning=Viewpoints;Object_Localization=Location;Relative_Depth=Depth;Relative_Reflectance=Reflectance;Semantic_Correspondence=Meaning;Spatial_Relation=Space;Visual_Correspondence=Matching;Visual_Similarity=Similarity
""".strip().splitlines())}

# What people reached, only where the paper of the test says so in its summary: benchmark | per cent | paper
HUMANS: dict[str, dict[str, Any]] = {b: {"score": float(s), "url": f"https://arxiv.org/abs/{u}"} for b, s, u in (x.split("|") for x in """
hellaswag|95|1905.07830
winogrande|94|1907.10641
piqa|95|1911.11641
boolq|90|1905.10044
openbookqa|92|1809.02789
triviaqa|80|1705.03551
osworld|72.36|2404.07972
blink|95.7|2404.12390
""".strip().splitlines())}
CHANGED = {"epoch": "2026-12-25T18:00", "epoch-collected": "2026-12-25T18:00", "bfcl": "2026-12-25T18:00", "openvlm": "2026-12-25T18:00"}  # a reader that learned something new reads again

# Makers whose Hugging Face account and own model names are the same thing, so that "Qwen/Qwen3-8B" and "Qwen3-8B" are one model.
KNOWN_ORGS = {x.lower(): m for x, m in (p.split("=") for p in """
openai=OpenAI|anthropic=Anthropic|google=Google|meta-llama=Meta|facebook=Meta|meta-models=Meta|mistralai=Mistral AI|Qwen=Alibaba|deepseek-ai=DeepSeek|microsoft=Microsoft
|nvidia=NVIDIA|zai-org=Z.ai|THUDM=Z.ai|moonshotai=Moonshot AI|MiniMaxAI=MiniMax|CohereForAI=Cohere|CohereLabs=Cohere|allenai=Ai2|tiiuae=TII|01-ai=01.AI
|baichuan-inc=Baichuan|internlm=Shanghai AI Lab|OpenGVLab=Shanghai AI Lab|ibm-granite=IBM|xai-org=xAI|tencent=Tencent|baidu=Baidu|bigcode=BigCode|HuggingFaceTB=Hugging Face
|HuggingFaceH4=Hugging Face|HuggingFaceM4=Hugging Face|databricks=Databricks|ai21labs=AI21 Labs|upstage=Upstage|stabilityai=Stability AI|openbmb=OpenBMB|liuhaotian=LLaVA|lmsys=LMSYS
|mosaicml=MosaicML|EleutherAI=EleutherAI|bigscience=BigScience|Salesforce=Salesforce|LGAI-EXAONE=LG AI Research|stepfun-ai=StepFun|XiaomiMiMo=Xiaomi|inclusionAI=Ant Group
|BAAI=BAAI|intfloat=intfloat|jinaai=Jina AI|sentence-transformers=Sentence Transformers|mixedbread-ai=Mixedbread|nomic-ai=Nomic AI|Snowflake=Snowflake|voyageai=Voyage AI|apple=Apple
|LiquidAI=Liquid AI|arcee-ai=Arcee AI|thinkingmachines=Thinking Machines|timm=timm|black-forest-labs=Black Forest Labs|NousResearch=Nous Research|codellama=Meta|WizardLMTeam=WizardLM
""".replace("\n", "").split("|"))}


@functools.cache
def benchmarks() -> dict[str, dict[str, Any]]:
    """The hand-checked facts of every benchmark. What is not known is null."""
    return {b["slug"]: b for b in json.loads((DATA / "benchmarks.json").read_text(encoding="utf-8"))}
