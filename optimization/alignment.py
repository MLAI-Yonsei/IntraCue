import math
import re
import statistics
from collections import Counter


def words(s):
    stop = set('a an the i he she for this that or and are from with patient patients what that have had has about been using these their while also which they could some problem based given relevant information model case task symptoms consider considering specific identify reasoning question answer calculate calculated please use determine how would who only its through into were presenting presents history medical health status should hospital admitted admission when any following first before values needed result years year old male female'.split())
    return {w for w in re.findall('[a-z]{3,}|\\d+(?:\\.\\d+)?', s.lower()) if w not in stop}


def idf(refs):
    cnt = Counter((w for s in refs for w in s))
    return {k: math.log((len(refs) + 1) / (v + 1)) ** 2 for k, v in cnt.items()}


def match(x, y, w):

    def norm(z):
        return math.sqrt(sum((w.get(t, 1) for t in sorted(z))))
    return sum((w.get(t, 1) for t in sorted(x & y))) / max(1e-06, norm(x) * norm(y))


def compare(rows, outs):
    inp = [words(r['input']) for r in rows]
    ref = [x | words(r['raw_output']) for x, r in zip(inp, rows)]
    wi, wr = (idf(inp), idf(ref))
    data = []
    for j, out in enumerate(outs):
        x = words(out)
        scores = [0.65 * match(x, a, wi) + 0.35 * match(x, b, wr) for a, b in zip(inp, ref)]
        other = scores[:j] + scores[j + 1:]
        data.append(dict(correct=rows[j]['correct'], top1=int(scores[j] > max(other)), margin=scores[j] - statistics.mean(other), anchors=sorted(x & ref[j]), own=scores[j]))
    return data
