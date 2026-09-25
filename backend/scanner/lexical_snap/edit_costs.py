"""Context-free character edit costs for the noisy-channel word snap.

`cost(a -> b)` = -log P(b observed | a intended). Frequent ASR confusions get
a low cost, so `talen -> talente` (trailing "te" deletion is common) scores
better than `talen -> balen` (t->b is rare).

v1 ships with UNIFORM costs (== plain Levenshtein). learn_costs.py fits the
real table from (asr_hypothesis, ground_truth) pairs and writes edit_costs.json;
if that file is present it is loaded here.
"""
import json
import math
import os
from functools import lru_cache

# uniform fallback
_SUB = 1.0
_INDEL = 1.0
_MATCH = 0.0


class EditCosts:
    def __init__(self, table: dict | None = None):
        # table schema: {"sub": {"a\tb": cost}, "ins": {"b": cost}, "del": {"a": cost},
        #                "sub_default": float, "ins_default": float, "del_default": float}
        self.table = table or {}
        self.sub = self.table.get("sub", {})
        self.ins = self.table.get("ins", {})
        self.dele = self.table.get("del", {})
        self.sub_default = self.table.get("sub_default", _SUB)
        self.ins_default = self.table.get("ins_default", _INDEL)
        self.del_default = self.table.get("del_default", _INDEL)
        self.learned = bool(table)

    @classmethod
    def load(cls, path: str | None) -> "EditCosts":
        if path and os.path.exists(path):
            with open(path, encoding="utf-8") as f:
                return cls(json.load(f))
        return cls(None)

    def cost_sub(self, a: str, b: str) -> float:
        if a == b:
            return _MATCH
        return self.sub.get(f"{a}\t{b}", self.sub_default)

    def cost_ins(self, b: str) -> float:
        return self.ins.get(b, self.ins_default)

    def cost_del(self, a: str) -> float:
        return self.dele.get(a, self.del_default)

    def distance(self, s: str, t: str) -> float:
        """Weighted Levenshtein distance s -> t."""
        n, m = len(s), len(t)
        if n == 0:
            return sum(self.cost_ins(c) for c in t)
        if m == 0:
            return sum(self.cost_del(c) for c in s)
        prev = [0.0] * (m + 1)
        for j in range(1, m + 1):
            prev[j] = prev[j - 1] + self.cost_ins(t[j - 1])
        for i in range(1, n + 1):
            cur = [prev[0] + self.cost_del(s[i - 1])]
            for j in range(1, m + 1):
                cur.append(min(
                    prev[j] + self.cost_del(s[i - 1]),
                    cur[j - 1] + self.cost_ins(t[j - 1]),
                    prev[j - 1] + self.cost_sub(s[i - 1], t[j - 1]),
                ))
            prev = cur
        return prev[m]

    def normalized_similarity(self, s: str, t: str) -> float:
        """1.0 == identical, →0 as they diverge. Normalised by the max possible cost."""
        d = self.distance(s, t)
        worst = max(
            sum(self.cost_del(c) for c in s) + sum(self.cost_ins(c) for c in t),
            1e-9,
        )
        return max(0.0, 1.0 - d / worst)


def counts_to_table(match, sub, ins, dele, smoothing=0.5) -> dict:
    """Turn alignment counts into a -log P cost table. Used by learn_costs.py."""
    alphabet = set()
    for a in list(match) + [k[0] for k in sub] + list(dele):
        alphabet.add(a)
    for k in sub:
        alphabet.add(k[1])
    for b in ins:
        alphabet.add(b)
    V = max(len(alphabet), 1)

    sub_t, ins_t, del_t = {}, {}, {}
    for a in alphabet:
        total_a = match.get(a, 0) + dele.get(a, 0) + sum(sub.get((a, b), 0) for b in alphabet)
        denom = total_a + smoothing * (V + 1)
        for b in alphabet:
            if a == b:
                continue
            p = (sub.get((a, b), 0) + smoothing) / denom
            sub_t[f"{a}\t{b}"] = round(-math.log(p), 4)
        pdel = (dele.get(a, 0) + smoothing) / denom
        del_t[a] = round(-math.log(pdel), 4)

    total_ins = sum(ins.values()) + smoothing * V
    for b in alphabet:
        p = (ins.get(b, 0) + smoothing) / total_ins
        ins_t[b] = round(-math.log(p), 4)

    all_sub = [v for v in sub_t.values()]
    return {
        "sub": sub_t,
        "ins": ins_t,
        "del": del_t,
        "sub_default": round(max(all_sub) if all_sub else _SUB, 4),
        "ins_default": round(max(ins_t.values()) if ins_t else _INDEL, 4),
        "del_default": round(max(del_t.values()) if del_t else _INDEL, 4),
    }
