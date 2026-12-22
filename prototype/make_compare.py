"""Throwaway: pick 30 sentences and shuffle the three models' answers for blind judging."""
import json, random, sys
from pathlib import Path
D = Path(__file__).resolve().parent / "compare" / (sys.argv[1] if len(sys.argv) > 1 else "round-1")
src = json.loads((D / "sentences.json").read_text())
models = {m: json.loads((D / f"{m}.json").read_text()) for m in ("opus", "sonnet", "haiku")}
rnd = random.Random(20261222)
items = []
for i in sorted(rnd.sample(range(90), 30)):
    order = list(models)
    rnd.shuffle(order)
    items.append({"id": i + 1, "ja": src[i], "before": src[i - 1] if i else "",
                  "answers": [{"model": m, **{k: models[m][i][k] for k in ("translation", "notes")}} for m in order]})
(D / "blind.json").write_text(json.dumps(items, ensure_ascii=False))
