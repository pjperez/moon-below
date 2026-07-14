/* DMGFormer native reference driver.
 *
 *   ./dmgformer "the cat"
 *   ./dmgformer --steps 8 "the dog"
 *   ./dmgformer --trace "the cat"
 *   ./dmgformer --selftest
 *
 * Uses exactly the same quantized weights and inference code as the Game Boy
 * ROM, so its output is the desktop reference for the golden-vector tests.
 */
#include <stdio.h>
#include <string.h>
#include <stdlib.h>
#include "transformer.h"
#include "vocab.h"
#ifdef DMGFORMER_PROFILE
#include "profile.h"
#endif

static int find_token(const char *w) {
    int i;
    for (i = 0; i < VOCAB_SIZE; i++) {
        if (strcmp(w, vocab[i]) == 0) return i;
    }
    return -1;
}

static uint8_t seq[256];
static int seqn;

#ifdef DMGFORMER_PROFILE
static void print_profile(void) {
    const ProfileData *p = &dmg_profile_data;
    uint32_t per_token = p->generated_tokens ?
        p->cycles[PROFILE_TOTAL] / p->generated_tokens : p->cycles[PROFILE_TOTAL];
    printf("DMGFORMER_PROFILE_V1\n");
    printf("parameters=%lu\n", (unsigned long)p->parameter_count);
    printf("context_length=%u\n", (unsigned)p->max_context);
    printf("generated_tokens=%lu\n", (unsigned long)p->generated_tokens);
    printf("inference_calls=%lu\n", (unsigned long)p->inference_calls);
    printf("total_cycles=%lu\n", (unsigned long)p->cycles[PROFILE_TOTAL]);
    printf("cycles_per_token=%lu\n", (unsigned long)per_token);
    printf("matrix_cycles=%lu\n", (unsigned long)p->cycles[PROFILE_MATRIX]);
    printf("weight_read_cycles=%lu\n", (unsigned long)p->cycles[PROFILE_ROM_READ]);
    printf("bank_switch_cycles=%lu\n", (unsigned long)p->cycles[PROFILE_BANK_SWITCH]);
    printf("mac_cycles=%lu\n", (unsigned long)p->cycles[PROFILE_MAC]);
    printf("attention_cycles=%lu\n", (unsigned long)p->cycles[PROFILE_ATTENTION]);
    printf("mlp_cycles=%lu\n", (unsigned long)p->cycles[PROFILE_MLP]);
    printf("layernorm_cycles=%lu\n", (unsigned long)p->cycles[PROFILE_LAYERNORM]);
    printf("activation_cycles=%lu\n", (unsigned long)p->cycles[PROFILE_ACTIVATION]);
    printf("reader_dispatch_cycles=%lu\n", (unsigned long)p->cycles[PROFILE_READER_DISPATCH]);
    printf("cache_cycles=%lu\n", (unsigned long)p->cycles[PROFILE_CACHE]);
    printf("other_cycles=%lu\n", (unsigned long)p->cycles[PROFILE_OTHER]);
    printf("weight_bytes=%lu\n", (unsigned long)p->weight_bytes);
    printf("bank_switches=%lu\n", (unsigned long)p->bank_switches);
    printf("stream_requests=%lu\n", (unsigned long)p->stream_requests);
    printf("crossing_requests=%lu\n", (unsigned long)p->crossing_requests);
    printf("cache_read_bytes=%lu\n", (unsigned long)p->cache_read_bytes);
    printf("cache_write_bytes=%lu\n", (unsigned long)p->cache_write_bytes);
    printf("mac_operations=%lu\n", (unsigned long)p->mac_operations);
    printf("peak_ram_bytes=%u\n", (unsigned)p->peak_ram_bytes);
}
#endif

static int encode_prompt(const char *text) {
    char buf[256];
    char *tok;
    seqn = 0;
    strncpy(buf, text, sizeof(buf) - 1);
    buf[sizeof(buf) - 1] = '\0';
    tok = strtok(buf, " \t\n");
    while (tok) {
        int id = find_token(tok);
        if (id < 0) {
            fprintf(stderr, "unknown token: '%s'\n", tok);
            return -1;
        }
        seq[seqn++] = (uint8_t)id;
        tok = strtok(NULL, " \t\n");
    }
    return seqn;
}

/* Copy the last CTX tokens of seq into ctx[]; return the count. */
static uint8_t make_ctx(uint8_t *ctx) {
    int start = seqn > CTX ? seqn - CTX : 0;
    int n = seqn - start;
    int i;
    for (i = 0; i < n; i++) ctx[i] = seq[start + i];
    return (uint8_t)n;
}

static void print_top(int k) {
    int used[VOCAB];
    int r, i;
    memset(used, 0, sizeof(used));
    printf("top tokens:\n");
    for (r = 0; r < k; r++) {
        int best = -1;
        for (i = 0; i < VOCAB; i++) {
            if (used[i]) continue;
            if (best < 0 || tf_logit(i) > tf_logit(best)) best = i;
        }
        if (best < 0) break;
        used[best] = 1;
        printf("  %-8s %d\n", vocab[best], tf_score(best));
    }
}

static void do_trace(void) {
    uint8_t ctx[CTX];
    uint8_t n = make_ctx(ctx);
    uint8_t next, i, j;
    next = tf_forward(ctx, n);
    printf("input token ids:");
    for (i = 0; i < n; i++) printf(" %d", ctx[i]);
    printf("\nattention probs (last row):");
    for (j = 0; j < n; j++) printf(" %d", tf_prob(n - 1, j));
    printf("\nlogits:");
    for (i = 0; i < VOCAB; i++) printf(" %d", tf_logit(i));
    printf("\n");
    print_top(4);
    printf("next token: %s\n", vocab[next]);
}

/* A deliberately separate backend shim used by the self-test to prove that
 * inference depends only on WeightReader, not on the default storage object. */
static uint16_t passthrough_open_span(void *context, uint32_t offset,
                                      uint16_t requested, WeightSpan *span) {
    const WeightReader *source = (const WeightReader *)context;
    return source->open_span(source->context, offset, requested, span);
}

static int do_selftest(void) {
    int g, fails = 0;
    const WeightReader *source = model_default_reader();
    WeightReader passthrough;
    passthrough.open_span = passthrough_open_span;
    passthrough.context = (void *)source;
    passthrough.size = source->size;
    for (g = 0; g < N_GOLDEN; g++) {
        uint8_t next = tf_forward_with_model(&model_metadata, &passthrough,
                                             golden_tok[g], golden_len[g]);
        int ok = (next == golden_next[g]);
        printf("golden %d: next=%s expected=%s  %s\n",
               g, vocab[next], vocab[golden_next[g]], ok ? "OK" : "FAIL");
        if (!ok) fails++;
    }
    printf("%s (%d/%d)\n", fails ? "SELFTEST FAILED" : "SELFTEST PASSED",
           N_GOLDEN - fails, N_GOLDEN);
    return fails;
}

int main(int argc, char **argv) {
    int steps = 6, trace = 0, selftest = 0, profiling = 0;
    const char *prompt = "the cat";
    int period_id, eos_id, i, s;

    for (i = 1; i < argc; i++) {
        if (strcmp(argv[i], "--steps") == 0 && i + 1 < argc) {
            steps = atoi(argv[++i]);
        } else if (strcmp(argv[i], "--trace") == 0) {
            trace = 1;
        } else if (strcmp(argv[i], "--selftest") == 0) {
            selftest = 1;
        } else if (strcmp(argv[i], "--profile") == 0) {
            profiling = 1;
        } else {
            prompt = argv[i];
        }
    }

    if (selftest) return do_selftest();

    if (encode_prompt(prompt) < 0) return 1;

    printf("prompt: %s\n", prompt);

    if (profiling) {
#ifdef DMGFORMER_PROFILE
        profile_reset();
#else
        fprintf(stderr, "profiling is disabled; rebuild with PROFILE=1\n");
        return 2;
#endif
    }

    if (trace) {
        do_trace();
        return 0;
    }

    period_id = find_token(".");
    eos_id = find_token("<eos>");

    for (s = 0; s < steps; s++) {
        uint8_t ctx[CTX];
        uint8_t n = make_ctx(ctx);
        uint8_t next = tf_forward(ctx, n);
        seq[seqn++] = next;
#ifdef DMGFORMER_PROFILE
        if (profiling) dmg_profile_data.generated_tokens++;
#endif
        if ((int)next == period_id || (int)next == eos_id) break;
    }

    printf("generated:");
    for (i = 0; i < seqn; i++) printf(" %s", vocab[seq[i]]);
    printf("\n");

#ifdef DMGFORMER_PROFILE
    if (profiling) {
        print_profile();
        return 0;
    }
#endif

    /* top tokens for the prediction right after the prompt */
    {
        uint8_t ctx[CTX];
        uint8_t n;
        seqn = encode_prompt(prompt);
        n = make_ctx(ctx);
        tf_forward(ctx, n);
        print_top(4);
    }
    return 0;
}
