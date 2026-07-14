"""Integer forward pass for DMGFormer (the single source of truth).

This module executes the *quantized* transformer using only the integer
operations that the C code performs: int8 weights, int16 activations,
int32 accumulators, power-of-two requantization via arithmetic right
shifts, and an exp lookup table for softmax.

Python and C run identical arithmetic, so their outputs match bit-for-bit.
The C files in native/ and gb/ mirror this file exactly.
"""


def rshift_round(x, s):
    """Rounding arithmetic right shift; s may be negative (=> left shift).

    Matches the C helper of the same name. Python's >> floors negatives,
    which equals an arithmetic shift of (x + rounding_bias)."""
    if s <= 0:
        return x << (-s)
    return (x + (1 << (s - 1))) >> s


def clamp(x, lo, hi):
    if x < lo:
        return lo
    if x > hi:
        return hi
    return x


def clamp16(x):
    return clamp(x, -32768, 32767)


def cdiv(a, b):
    """Integer division truncated toward zero, matching C's '/' operator.
    (Python's // floors, which differs for negative numerators.)"""
    q = abs(a) // abs(b)
    return q if (a < 0) == (b < 0) else -q


class QuantModel:
    def __init__(self, q):
        self.q = q
        d = q["dims"]
        self.CTX = d["CTX"]
        self.DIM = d["DIM"]
        self.FFN = d["FFN_DIM"]
        self.VOCAB = d["VOCAB"]
        self.fracs = q["fracs"]
        self.tok = q["emb"]["tok"]
        self.pos = q["emb"]["pos"]
        self.L = q["layers"][0]
        self.head = q["head"]
        self.att = q["attn"]
        contract = self.att.get("contract", {})
        self.attention_score_scale = contract.get("score_delta_scale", {
            "multiplier": 1,
            "right_shift": self.att["dshift"],
            "clamp_min": 0,
            "clamp_max": self.att["lut_n"] - 1,
        })
        self.attention_softmax = {
            "lut_size": contract.get("lut_size", self.att["lut_n"]),
            "probability_scale": contract.get("probability_scale", 255),
            "probability_sum_bits": contract.get("probability_sum_bits", 16),
            "division": contract.get("division", "truncate_toward_zero"),
            "zero_sum_denominator": contract.get("zero_sum_denominator", 1),
        }

    # ---- primitive: y = W @ x + b, requantized to the output frac ----
    def linear(self, W, b, shift, x, n_out, n_in):
        y = [0] * n_out
        for o in range(n_out):
            acc = b[o]  # bias pre-scaled to the accumulator frac (in_frac + fw)
            row = W[o * n_in:(o + 1) * n_in]
            for i in range(n_in):
                acc += row[i] * x[i]
            y[o] = clamp16(rshift_round(acc, shift))
        return y

    def forward(self, tokens, trace=None):
        """Run the model over `tokens` (list of ids, len <= CTX).
        Returns logits (list[int]) for the LAST position."""
        T = len(tokens)
        DIM, FFN, VOCAB = self.DIM, self.FFN, self.VOCAB

        # --- embeddings: x[t][d] int16 at afrac ---
        x = [[clamp16(self.tok[tokens[t]][d] + self.pos[t][d]) for d in range(DIM)]
             for t in range(T)]
        if trace is not None:
            trace["embed"] = [row[:] for row in x]

        L = self.L
        # --- Q, K, V ---
        q = [self.linear(L["wq"]["w"], L["wq"]["b"], L["wq"]["shift"], x[t], DIM, DIM) for t in range(T)]
        k = [self.linear(L["wk"]["w"], L["wk"]["b"], L["wk"]["shift"], x[t], DIM, DIM) for t in range(T)]
        v = [self.linear(L["wv"]["w"], L["wv"]["b"], L["wv"]["shift"], x[t], DIM, DIM) for t in range(T)]
        if trace is not None:
            trace["query"] = [row[:] for row in q]
            trace["key"] = [row[:] for row in k]
            trace["value"] = [row[:] for row in v]

        # --- attention scores (int32, causal) ---
        score_scale = self.attention_score_scale
        if score_scale["multiplier"] != 1:
            raise ValueError("portable reference currently supports attention multiplier=1")
        dshift = score_scale["right_shift"]
        lut = self.att["lut"]
        lut_n = self.att["lut_n"]
        scores = [[0] * T for _ in range(T)]
        probs = [[0] * T for _ in range(T)]
        attn_out = [[0] * DIM for _ in range(T)]
        for i in range(T):
            # scores for j <= i
            rowmax = None
            for j in range(i + 1):
                acc = 0
                for dd in range(DIM):
                    acc += q[i][dd] * k[j][dd]
                scores[i][j] = acc
                if rowmax is None or acc > rowmax:
                    rowmax = acc
            # exp via LUT
            psum = 0
            for j in range(i + 1):
                d = rowmax - scores[i][j]  # >= 0
                idx = rshift_round(d, dshift)
                if idx < score_scale["clamp_min"]:
                    idx = score_scale["clamp_min"]
                if idx > score_scale["clamp_max"]:
                    idx = score_scale["clamp_max"]
                p = lut[idx]
                probs[i][j] = p
                psum += p
            if psum == 0:
                psum = self.attention_softmax["zero_sum_denominator"]
            # weighted sum of V, divide by psum
            for dd in range(DIM):
                acc = 0
                for j in range(i + 1):
                    acc += probs[i][j] * v[j][dd]
                attn_out[i][dd] = clamp16(cdiv(acc, psum))
        if trace is not None:
            trace["scores"] = scores
            trace["probs"] = probs
            trace["attention_output"] = [row[:] for row in attn_out]

        # --- output projection + residual ---
        for t in range(T):
            o = self.linear(L["wo"]["w"], L["wo"]["b"], L["wo"]["shift"], attn_out[t], DIM, DIM)
            for d in range(DIM):
                x[t][d] = clamp16(x[t][d] + o[d])
        if trace is not None:
            trace["post_attention"] = [row[:] for row in x]

        # --- FFN + residual (ReLU) ---
        ffn_activations = []
        ffn_outputs = []
        for t in range(T):
            h = self.linear(L["w1"]["w"], L["w1"]["b"], L["w1"]["shift"], x[t], FFN, DIM)
            for j in range(FFN):
                if h[j] < 0:
                    h[j] = 0
            o = self.linear(L["w2"]["w"], L["w2"]["b"], L["w2"]["shift"], h, DIM, FFN)
            ffn_activations.append(h[:])
            ffn_outputs.append(o[:])
            for d in range(DIM):
                x[t][d] = clamp16(x[t][d] + o[d])
        if trace is not None:
            trace["ffn_activation"] = ffn_activations
            trace["ffn_output"] = ffn_outputs
            trace["hidden"] = [row[:] for row in x]

        # --- LM head on last position ---
        last = x[T - 1]
        logits = self.linear(self.head["w"], self.head["b"], self.head["shift"], last, VOCAB, DIM)
        if trace is not None:
            trace["logits"] = logits
        return logits

    def next_token(self, tokens, trace=None):
        logits = self.forward(tokens, trace=trace)
        best = 0
        for i in range(1, len(logits)):
            if logits[i] > logits[best]:
                best = i
        return best, logits

    def generate(self, prompt_ids, steps, eos_id=None):
        toks = list(prompt_ids)
        out = list(prompt_ids)
        for _ in range(steps):
            ctx = toks[-self.CTX:]
            nid, _ = self.next_token(ctx)
            out.append(nid)
            toks.append(nid)
            if eos_id is not None and nid == eos_id:
                break
        return out

    def display_scores(self, logits):
        """Scale raw logits to small positive display scores (matches C)."""
        shift = self.att.get("logit_shift", 0)
        return [rshift_round(l, shift) for l in logits]
