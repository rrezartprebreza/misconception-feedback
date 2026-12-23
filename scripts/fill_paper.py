#!/usr/bin/env python3
"""Fill the synthetic-data manuscript from real result files. Writes <name>_filled.docx.
Usage: python3 scripts/fill_paper.py MANUSCRIPT.docx RESULTS_DIR"""
import glob, json, os, sys
import docx
from docx.shared import Inches

src, res = sys.argv[1], sys.argv[2]
MODELS = [("gpt-oss-120b", "gpt-oss-120b"), ("qwen3.8-27b", "qwen3.8-27b"),
          ("gpt-oss-20b", "gpt-oss-20b"), ("qwen2.5-coder", "qwen2.5-coder 7B (local)")]
IDS = ["M01", "M03", "M04", "M08"]
runs = {}
for f in sorted(glob.glob(os.path.join(res, "*.json"))):  # the newest file of a model wins
    r = json.load(open(f))
    for key, name in MODELS:
        if key in r["model"].replace(":", "-"):
            runs[name] = r
missing = [n for _, n in MODELS if n not in runs]
if missing:
    sys.exit("No results yet for: " + ", ".join(missing))
bad = [n for n, r in runs.items() if r["items"] != 160 or r["language"] != "java"]
if bad:
    sys.exit("These results are not from the 160 synthetic Java answers: " + ", ".join(bad))
names = [n for _, n in MODELS]

def flagged(r):
    return sum(1 for x in r["results"] if not x["gold"] and x["predicted"])
f1 = {n: runs[n]["micro"]["f1"] for n in names}
per = {n: {i: runs[n]["perMisconception"].get(i, {}).get("f1", 0.0) for i in IDS} for n in names}
best, worst = max(names, key=f1.get), min(names, key=f1.get)
mean = {i: sum(per[n][i] for n in names) / len(names) for i in IDS}
easy, hard = max(IDS, key=mean.get), min(IDS, key=mean.get)
fa = {n: flagged(runs[n]) for n in names}
summary = (f"Micro F1 ranged from {f1[worst]:.2f} ({worst}) to {f1[best]:.2f} ({best}). "
           f"Averaged over models, F1 was highest for {easy} ({mean[easy]:.2f}) and lowest for {hard} "
           f"({mean[hard]:.2f}). Of 80 correct answers, the models flagged between {min(fa.values())} "
           f"and {max(fa.values())}.")
conclusion = (f"On these constructed answers, {best} had the highest F1 ({f1[best]:.2f}). Accuracy should be "
              "read per model and per misconception, and confirmed on real student answers.")
unread = {}
for key, name in MODELS:
    for f in glob.glob(os.path.join(res, "unparsed-*" + key + "*.txt")) + glob.glob(
            os.path.join(res, "unparsed-" + key.replace("-20b", "_20b") + ".txt")):
        unread[name] = int(open(f).read())
days = {r["createdAt"][:10] for r in runs.values()}
for f in glob.glob(os.path.join(res, "partial-*.jsonl")):
    days |= {json.loads(line)["at"][:10] for line in open(f) if line.strip().endswith("}")}
dates = sorted(days)

d = docx.Document(src)
P = list(d.paragraphs)

def put(prefix, text, lead=None):
    p = next((p for p in P if p.text.startswith(prefix)), None)
    if p is None:
        sys.exit("Paragraph not found: " + prefix)
    for r in list(p.runs):
        r._r.getparent().remove(r._r)
    if lead:
        p.add_run(lead + " ").bold = True
    p.add_run(text)
    return p

def picture(caption_prefix, file, caption):
    p = put(caption_prefix, caption)
    img = d.add_paragraph()
    img.add_run().add_picture(os.path.join(res, file), width=Inches(5.5))
    p._p.addprevious(img._p)

put("Findings.", summary, "Findings.")
put("Conclusions.", conclusion + " Synthetic answers describe model behaviour, not student thinking.", "Conclusions.")
put("Labelling.", "Each answer has the intended label set when it was generated. The labels were not "
    "independently verified by a second rater.", "Labelling.")
m = next(p for p in P if p.text.startswith("Models."))
text = m.text[len("Models. "):].replace("[Run dates.]", "Runs took place on " + ", ".join(dates) + ".")
if runs["gpt-oss-20b"]["model"] == "gpt-oss:20b":
    for old, new in [("Three are served through Groq", "Two are served through Groq"),
                     ("gpt-oss-20b, qwen3.8-27b and gpt-oss-120b. The fourth, qwen2.5-coder 7B, runs",
                      "qwen3.8-27b and gpt-oss-120b. The other two, gpt-oss-20b and qwen2.5-coder 7B, run"),
                     ("openai/gpt-oss-20b, qwen/qwen3.8-27b and openai/gpt-oss-120b on Groq, and qwen2.5-coder:7b on Ollama",
                      "qwen/qwen3.8-27b and openai/gpt-oss-120b on Groq, and gpt-oss:20b and qwen2.5-coder:7b on Ollama")]:
        if old not in text:
            sys.exit("Models paragraph differs from the expected text: " + old)
        text = text.replace(old, new)
put("Models.", text, "Models.")
put("RQ1 and RQ2", f"Table 2 and Figure 2 give the results for each model. {best} had the highest micro F1 "
    f"({f1[best]:.2f}) and {worst} the lowest ({f1[worst]:.2f}).", "RQ1 and RQ2: overall accuracy.")
put("RQ3: by", f"Table 3 and Figure 3 give the results by misconception. Averaged over models, {easy} was detected "
    f"best ({mean[easy]:.2f}) and {hard} worst ({mean[hard]:.2f}).", "RQ3: by misconception.")
put("Error analysis.", "Correct answers flagged, out of 80: " + "; ".join(f"{n}, {fa[n]}" for n in names) +
    ". Missed misconception cases: " + "; ".join(
        f"{n}, {sum(v.get('falseNegatives', 0) for v in runs[n]['perMisconception'].values())}" for n in names) + "." +
    " Unreadable replies were requested again, up to four attempts; answers still unreadable and counted "
    "as no detection: " + "; ".join(f"{n}, {unread.get(n, 0)}" for n in names) + ".",
    "Error analysis.")
picture("Figure 2.", "f1_by_model.png", "Figure 2. Micro F1 of each model.")
picture("Figure 3.", "f1_by_misconception.png", "Figure 3. F1 per misconception.")
i = next(k for k, p in enumerate(P) if p.text.startswith("5. Discussion"))
body = P[i + 1]
for r in list(body.runs):
    r._r.getparent().remove(r._r)
body.add_run(summary)
put("What the numbers", f"The low point was {hard}, which should be examined first. High scores show only that a "
    "model handles clear, constructed cases.", "What the numbers allow.")
small = "qwen2.5-coder 7B (local)"
put("Model size", f"The local 7B model reached F1 {f1[small]:.2f} and flagged {fa[small]} correct answers; the largest "
    f"model reached {f1['gpt-oss-120b']:.2f} and flagged {fa['gpt-oss-120b']}. A local model keeps data on the "
    "institution's computer, which should be weighed against accuracy.", "Model size and the cost of a wrong diagnosis.")
put("[Answer the research", conclusion + " A study with independently written student answers is the necessary next step.")
put("Claude (Anthropic) generated", "Claude (Anthropic) generated the synthetic answers and their intended labels, helped "
    "write analysis scripts, checked references and helped draft and edit this manuscript. The authors are responsible "
    "for all content.")

def cells(table, rows):
    for row, values in zip(table.rows[1:], rows):
        for cell, v in zip(row.cells, values):
            par = cell.paragraphs[0]
            if par.runs:
                par.runs[0].text = v
                for extra in par.runs[1:]:
                    extra.text = ""
            else:
                par.add_run(v)

cells(d.tables[1], [[n, "Java"] + [f"{runs[n]['micro'][k]:.2f}" for k in ("precision", "recall", "f1")] +
                    [f"{fa[n]} of 80"] for n in names])
cells(d.tables[2], [[n] + [f"{per[n][i]:.2f}" for i in IDS] for n in names])
out = src[:-5] + "_filled.docx"
d.save(out)
left = [p.text for p in d.paragraphs if p._p.xpath(".//w:highlight")]
print("Saved", out, "| highlighted paragraphs left:", len(left))
