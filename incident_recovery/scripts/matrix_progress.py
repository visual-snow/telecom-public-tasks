"""Sample-level progress across a matrix log directory.

Inspect writes one .eval per model holding every epoch, and log.results stays
None until a whole model finishes, so neither counting files nor reading the
header tells you how many episodes are actually done. Sample summaries do.
"""

import glob
import sys

from inspect_ai.log import read_eval_log, read_eval_log_sample_summaries

log_dir = sys.argv[1] if len(sys.argv) > 1 else "logs/matrix-react"
# Expected episodes for the whole matrix. Derived from the logs the denominator
# would grow as each model starts, so a run at 3 of 18 reads "3/6" and looks
# nearly finished.
expected = int(sys.argv[2]) if len(sys.argv) > 2 else 18
done = models = 0
errored = []
for path in sorted(glob.glob(f"{log_dir}/*.eval")):
    header = read_eval_log(path, header_only=True)
    models += 1
    try:
        summaries = read_eval_log_sample_summaries(path)
    except Exception:
        summaries = []
    done += sum(1 for s in summaries if s.scores)
    if header.status == "error":
        errored.append(header.eval.model.removeprefix("openrouter/"))
print(f"{done}/{expected} episodes scored ({models} model logs)")
if errored:
    print("ERRORED: " + ", ".join(errored))
