#pragma bank 5
/* Cold controller and narration orchestration kept out of fixed Bank 0. */
#include <gb/gb.h>
#include <stdint.h>
#include "adventure.h"
#include "adventure_prefix_cache.h"
#include "generation.h"
#include "gameplay_runtime.h"
#include "model_weights.h"
#include "moon_masks.h"
#include "transformer.h"
#include "ui.h"
#include "vocab.h"

#define MAX_GENERATED 10
#define ADVENTURE_BOOT_SEED 40u

volatile uint16_t adventure_frames;
volatile uint8_t adventure_menu_count;
volatile uint8_t adventure_menu_actions[ADVENTURE_MAX_ACTIONS];
volatile uint8_t adventure_benchmark_state;
volatile uint16_t adventure_token_frames[MAX_GENERATED];
volatile uint16_t adventure_sampling_frames[MAX_GENERATED];
volatile uint16_t adventure_attention_frames[MAX_GENERATED];
volatile uint16_t adventure_render_frames[MAX_GENERATED];
volatile uint8_t adventure_generated[MAX_GENERATED];
volatile uint8_t adventure_generated_length;
volatile uint16_t adventure_sampling_seed = ADVENTURE_BOOT_SEED;
volatile uint16_t adventure_last_seed;
volatile uint8_t adventure_sampling_mode = 1u;
volatile uint8_t adventure_fixed_seed_mode;
volatile uint16_t adventure_fixed_seed = ADVENTURE_BOOT_SEED;

static uint8_t output[MAX_GENERATED];
static uint8_t output_length;
static uint16_t last_total_frames;
static uint8_t prompt_buffer[CTX];
static uint8_t allowed_buffer[VOCAB];
static int16_t projected_key[DIM], projected_value[DIM];
UiProof adventure_proof;
static uint8_t intro_segment;
static uint8_t ending_segment;
static uint8_t proof_from_title;

typedef struct {
    uint8_t actions[ADVENTURE_MAX_ACTIONS];
    uint8_t action_count;
    uint8_t selected_action;
} GameplayRuntimeState;

static GameplayRuntimeState gameplay_runtime;

static void publish_menu(void) {
    uint8_t i;
    adventure_menu_count = gameplay_runtime.action_count;
    for (i = 0u; i < ADVENTURE_MAX_ACTIONS; i++)
        adventure_menu_actions[i] = i < gameplay_runtime.action_count ?
                                    gameplay_runtime.actions[i] : 255u;
}

static void enforce_benchmark_length(uint8_t *allowed, uint8_t length) {
#ifdef DMGFORMER_EIGHT_TOKEN_BENCHMARK
    uint16_t i;
    if (length < 7u) {
        allowed[TOK_DOT] = 0; allowed[TOK_EOS] = 0;
    } else if (length == 7u) {
        for (i = 0; i < VOCAB; i++) allowed[i] = 0;
        allowed[TOK_DOT] = 1;
    }
#else
    (void)allowed; (void)length;
#endif
}

static void prepare_mask(uint8_t *allowed, uint8_t token_index) {
    uint8_t i;
    uint8_t count = 0u;
    moon_apply_semantic_mask(allowed, adventure_prompt, output, output_length);
    enforce_benchmark_length(allowed, output_length);
    if (token_index == 0u) {
        for (i = 0u; i < VOCAB; i++) if (allowed[i]) count++;
        adventure_proof.mask_count = count;
    }
    generation_trace_mask(token_index, allowed, VOCAB);
}

static void capture_attention(void) {
    adventure_proof.attention_length = generation_attention_buckets(
        adventure_proof.attention_buckets, UI_ATTENTION_MAX);
    adventure_proof.attention_checksum = generation_attention_checksum();
}

static uint8_t choose_token(const uint8_t *allowed, uint8_t action,
                            uint16_t *decision_seed, uint8_t token_index) {
    uint8_t k = output_length == 0u ? 2u : 1u;
    uint8_t candidate_tokens[UI_TOP_K];
    int16_t candidate_scores[UI_TOP_K];
    uint8_t candidate_count;
    uint8_t i;
    uint8_t sampled = generation_sample_masked(allowed, decision_seed, k, 1u,
        candidate_tokens, candidate_scores, &candidate_count, token_index);
    uint8_t selected;
    (void)action;
    adventure_sampling_seed = *decision_seed;
#ifdef DMGFORMER_GREEDY
    selected = tf_argmax_masked(allowed);
#else
    selected = adventure_sampling_mode ? sampled : tf_argmax_masked(allowed);
#endif
    adventure_trace_selected[token_index] = selected;
    if (candidate_count > 1u || adventure_proof.candidate_count == 0u) {
        adventure_proof.candidate_count = candidate_count;
        adventure_proof.selected_token = selected;
        for (i = 0; i < candidate_count; i++) {
            adventure_proof.candidate_tokens[i] = candidate_tokens[i];
            adventure_proof.candidate_scores[i] = candidate_scores[i];
        }
    }
    return selected;
}

static void generate_prompt(uint8_t action, uint8_t prompt_length,
                            uint8_t mode, uint8_t segment) {
    uint8_t step;
    uint8_t next;
    uint16_t started;
    uint16_t decision_seed;
    output_length = 0;
    adventure_generated_length = 0;
    last_total_frames = 0;
    if (prompt_length != MOON_PROMPT_TOKENS) return;
    decision_seed = adventure_fixed_seed_mode ? adventure_fixed_seed :
                    adventure_sampling_seed;
    adventure_sampling_seed = decision_seed;
    adventure_last_seed = decision_seed;
    adventure_proof.seed = decision_seed;
    adventure_proof.action = action;
    adventure_proof.candidate_count = 0u;

#ifndef DMGFORMER_NO_RENDER
    ui_generation_started(action, mode, segment);
#endif
#ifdef DMGFORMER_STAGE_MARKERS
    dmg_stage_marker = 18;
#endif
    generation_trace_reset();
    prepare_mask(allowed_buffer, 0u);
    adventure_benchmark_state = 1;
    started = adventure_frames;
    tf_cache_reset();
    for (step = 0; step + 1u < prompt_length; step++) {
        if (!adventure_prefix_kv(step, prompt_buffer[step], projected_key, projected_value)) {
            adventure_benchmark_state = 0xEEu;
            return;
        }
        tf_cache_seed_projected(projected_key, projected_value);
    }
    gameplay_tf_cache_push_masked(prompt_buffer[prompt_length - 1u], allowed_buffer);
    adventure_token_frames[0] = (uint16_t)(adventure_frames - started);
    last_total_frames += adventure_token_frames[0];
#ifdef DMGFORMER_STAGE_MARKERS
    dmg_stage_marker = 19;
#endif
    started = adventure_frames;
    next = choose_token(allowed_buffer, action, &decision_seed, 0u);
    adventure_sampling_frames[0] = (uint16_t)(adventure_frames - started);
    started = adventure_frames;
    capture_attention();
    adventure_attention_frames[0] = (uint16_t)(adventure_frames - started);

    for (step = 0; step < MAX_GENERATED; step++) {
        output[output_length++] = next;
        adventure_generated[step] = next;
        adventure_generated_length = output_length;
#ifdef DMGFORMER_STAGE_MARKERS
        dmg_stage_marker = 20;
#endif
        started = adventure_frames;
#ifndef DMGFORMER_NO_RENDER
        ui_token_selected(next, &adventure_proof);
#endif
        adventure_render_frames[step] = (uint16_t)(adventure_frames - started);
        if (next == TOK_DOT || next == TOK_EOS || step + 1u == MAX_GENERATED) break;

        adventure_benchmark_state = (uint8_t)(step + 2u);
#ifdef DMGFORMER_STAGE_MARKERS
        dmg_stage_marker = 18;
#endif
        prepare_mask(allowed_buffer, (uint8_t)(step + 1u));
        started = adventure_frames;
        gameplay_tf_cache_push_masked(next, allowed_buffer);
        adventure_token_frames[step + 1u] = (uint16_t)(adventure_frames - started);
        last_total_frames += adventure_token_frames[step + 1u];
#ifdef DMGFORMER_STAGE_MARKERS
        dmg_stage_marker = 19;
#endif
        started = adventure_frames;
        next = choose_token(allowed_buffer, action, &decision_seed,
                            (uint8_t)(step + 1u));
        adventure_sampling_frames[step + 1u] =
            (uint16_t)(adventure_frames - started);
        started = adventure_frames;
        capture_attention();
        adventure_attention_frames[step + 1u] =
            (uint16_t)(adventure_frames - started);
    }
    if (mode == UI_NARRATION_GAMEPLAY) {
        gameplay_runtime.action_count = adventure_available_actions(gameplay_runtime.actions);
        gameplay_runtime.selected_action = 0u;
        publish_menu();
    } else if (mode == UI_NARRATION_PROOF) {
        adventure_proof.output_length = output_length;
        for (step = 0u; step < output_length; step++)
            adventure_proof.output_tokens[step] = output[step];
    }
#ifndef DMGFORMER_NO_RENDER
    ui_generation_finished(mode, segment);
#endif
    adventure_benchmark_state = 0x80u;
}

static void generate_for_action(uint8_t action) {
    uint8_t prompt_length = adventure_act(action, prompt_buffer);
    generate_prompt(action, prompt_length, UI_NARRATION_GAMEPLAY, 0u);
    if (adventure_state.bytes[MOON_BYTE_ENDING] != MOON_END_NONE)
        ending_segment = 0u;
}

static void generate_intro(void) {
    uint8_t length = adventure_intro_prompt(intro_segment, prompt_buffer);
    generate_prompt(MOON_ACT_LOOK, length, UI_NARRATION_INTRO, intro_segment);
}

static void generate_ending(void) {
    uint8_t length = adventure_ending_prompt(ending_segment, prompt_buffer);
    generate_prompt(MOON_ACT_TOUCH_BIND, length, UI_NARRATION_ENDING,
                    ending_segment);
}

static void generate_proof(void) {
    uint8_t length = adventure_proof_prompt(adventure_proof.challenge_index,
                                            prompt_buffer);
    generate_prompt(MOON_ACT_LISTEN, length, UI_NARRATION_PROOF,
                    adventure_proof.challenge_index);
}

static void begin_new_adventure(void) {
    adventure_reset();
    output_length = 0u;
    gameplay_runtime.selected_action = 0u;
    adventure_sampling_seed = ADVENTURE_BOOT_SEED;
    gameplay_runtime.action_count = adventure_available_actions(gameplay_runtime.actions);
    publish_menu();
}

static void leave_proof(void) {
    if (proof_from_title) ui_show_title();
    else {
        output_length = 0u;
        ui_start_gameplay(gameplay_runtime.actions, gameplay_runtime.action_count,
                          gameplay_runtime.selected_action);
    }
}

void gameplay_runtime_init(void) BANKED {
    adventure_reset();
    adventure_benchmark_state = 0;
    gameplay_runtime.action_count = adventure_available_actions(gameplay_runtime.actions);
    gameplay_runtime.selected_action = 0u;
    publish_menu();
    ui_init(gameplay_runtime.actions, gameplay_runtime.action_count,
            gameplay_runtime.selected_action, output, output_length);
}

void gameplay_runtime_handle_input(uint8_t keys) BANKED {
    uint8_t old_selection = gameplay_runtime.selected_action;
    if (ui_runtime.state == UI_STATE_TITLE) {
        if (keys & J_START) {
            begin_new_adventure();
            intro_segment = 0u;
            generate_intro();
        } else if (keys & J_SELECT) {
            proof_from_title = 1u;
            adventure_proof.challenge_index = 0u;
            generate_proof();
        }
    } else if (ui_runtime.state == UI_STATE_INTRO_COMPLETE) {
        if (keys & J_A) {
            if (intro_segment < 3u) {
                intro_segment++;
                generate_intro();
            } else {
                output_length = 0u;
                ui_start_gameplay(gameplay_runtime.actions,
                                  gameplay_runtime.action_count,
                                  gameplay_runtime.selected_action);
            }
        }
    } else if (ui_runtime.state == UI_STATE_STATUS) {
        if (keys & (J_SELECT | J_B))
            ui_return_to_gameplay(gameplay_runtime.actions,
                                  gameplay_runtime.action_count,
                                  gameplay_runtime.selected_action,
                                  output, output_length);
    } else if (ui_runtime.state == UI_STATE_PROOF_TECH) {
        if (keys & J_START) ui_show_proof(&adventure_proof);
        else if (keys & J_B) leave_proof();
    } else if (ui_runtime.state == UI_STATE_PROOF_MENU && (keys & J_B)) {
        leave_proof();
    } else if (ui_runtime.state == UI_STATE_PROOF_MENU && (keys & J_START)) {
        ui_show_proof_technical(&adventure_proof);
    } else if (ui_runtime.state == UI_STATE_PROOF_MENU && (keys & J_SELECT)) {
        adventure_proof.challenge_index =
            (uint8_t)((adventure_proof.challenge_index + 1u) & 3u);
        generate_proof();
    } else if (ui_runtime.state == UI_STATE_PROOF_MENU && (keys & J_A)) {
        generate_proof();
    } else if (ui_runtime.state == UI_STATE_PROOF_MENU) {
        /* Proof input is intentionally isolated from gameplay input. */
    } else if (ui_runtime.state == UI_STATE_ENDING_COMPLETE) {
        if (keys & (J_START | J_A)) {
            begin_new_adventure();
            ui_show_title();
        }
    } else if (ui_runtime.state == UI_STATE_ENDING) {
        if (keys & J_A) {
            ending_segment++;
            generate_ending();
        }
    } else if (keys & J_START) {
        proof_from_title = 0u;
        adventure_proof.challenge_index = 0u;
        generate_proof();
    } else if (keys & J_SELECT) {
        ui_show_status();
    } else if (keys & J_LEFT) {
        if (gameplay_runtime.selected_action & 1u)
            gameplay_runtime.selected_action--;
    } else if (keys & J_RIGHT) {
        if (!(gameplay_runtime.selected_action & 1u) &&
            gameplay_runtime.selected_action + 1u < gameplay_runtime.action_count)
            gameplay_runtime.selected_action++;
    } else if (keys & J_UP) {
        if (gameplay_runtime.selected_action >= 2u)
            gameplay_runtime.selected_action -= 2u;
    } else if (keys & J_DOWN) {
        if (gameplay_runtime.selected_action + 2u < gameplay_runtime.action_count)
            gameplay_runtime.selected_action += 2u;
    } else if (keys & J_B) {
        begin_new_adventure();
        ui_show_title();
    } else if (keys & J_A) {
        generate_for_action(gameplay_runtime.actions[
                            gameplay_runtime.selected_action]);
    }
    if ((keys & (J_LEFT | J_RIGHT | J_UP | J_DOWN)) &&
        old_selection != gameplay_runtime.selected_action &&
        adventure_state.bytes[MOON_BYTE_ENDING] == MOON_END_NONE &&
        ui_runtime.state != UI_STATE_PROOF_MENU &&
        ui_runtime.state != UI_STATE_PROOF_TECH &&
        ui_runtime.state != UI_STATE_STATUS &&
        ui_runtime.state != UI_STATE_ENDING)
        ui_move_selection(old_selection, gameplay_runtime.selected_action);
}
