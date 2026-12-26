"""
Fast sub-talker (code_predictor) inference optimizations.

Two optimizations that together give ~1.44x speedup:

1. Custom generate loop: replaces HuggingFace generate() for the
   code_predictor with a tight manual forward loop. Saves ~14ms/call
   of Python overhead × ~40 calls per utterance.

2. SDPA attention for sub-talker: for very short sequences (2-17 tokens),
   PyTorch native SDPA is faster than Flash Attention 2 because FA2's
   Python wrapper has significant per-call setup cost.
"""
from __future__ import annotations

import torch
import torch.nn.functional as F
from transformers.cache_utils import DynamicCache


def _sample_inplace(logits: torch.Tensor, do_sample: bool,
                    top_k: int, top_p: float, temperature: float) -> torch.Tensor:
    if not do_sample:
        return logits.argmax(dim=-1, keepdim=True)

    logits.div_(temperature)

    if top_k > 0:
        kth = torch.topk(logits, min(top_k, logits.size(-1)), dim=-1).values[..., -1:]
        logits.masked_fill_(logits < kth, float("-inf"))

    if top_p < 1.0:
        sorted_logits, sorted_idx = torch.sort(logits, descending=True)
        cum_probs = torch.cumsum(F.softmax(sorted_logits, dim=-1), dim=-1)
        remove_mask = (cum_probs - F.softmax(sorted_logits, dim=-1)) >= top_p
        sorted_logits.masked_fill_(remove_mask, float("-inf"))
        logits.scatter_(dim=-1, index=sorted_idx, src=sorted_logits)

    return torch.multinomial(F.softmax(logits, dim=-1), num_samples=1)


@torch.inference_mode()
def _fast_generate_impl(cp, inputs_embeds, num_codes,
                        do_sample, top_k, top_p, temperature):
    device = inputs_embeds.device
    proj = cp.small_to_mtp_projection
    model_fwd = cp.model.forward
    lm_heads = cp.lm_head
    embs = cp.model.codec_embedding

    # Prefill
    projected = proj(inputs_embeds)
    past_kv = DynamicCache()
    cache_pos = torch.arange(inputs_embeds.shape[1], device=device)

    out = model_fwd(
        input_ids=None,
        inputs_embeds=projected,
        past_key_values=past_kv,
        use_cache=True,
        cache_position=cache_pos,
    )
    past_kv = out.past_key_values
    seq_len = inputs_embeds.shape[1]

    logits = lm_heads[0](out.last_hidden_state[:, -1, :])
    token = _sample_inplace(logits, do_sample, top_k, top_p, temperature)
    tokens = [token]

    cache_positions = [torch.tensor([seq_len + i], device=device)
                       for i in range(num_codes - 1)]

    for step in range(1, num_codes):
        tok_embed = proj(embs[step - 1](token))
        out = model_fwd(
            input_ids=None,
            inputs_embeds=tok_embed,
            past_key_values=past_kv,
            use_cache=True,
            cache_position=cache_positions[step - 1],
        )
        past_kv = out.past_key_values
        logits = lm_heads[step](out.last_hidden_state[:, -1, :])
        token = _sample_inplace(logits, do_sample, top_k, top_p, temperature)
        tokens.append(token)

    return torch.cat(tokens, dim=-1)


class _FastResult:
    __slots__ = ("sequences",)
    def __init__(self, sequences):
        self.sequences = sequences


def patch_code_predictor(talker) -> None:
    """
    Apply both optimizations to the talker's code_predictor:
    1. Replace generate() with fast custom loop
    2. Switch sub-talker attention from Flash Attention to SDPA
    """
    cp = talker.code_predictor
    cp._original_generate = cp.generate

    # Switch sub-talker attention to SDPA
    for layer in cp.model.layers:
        attn = layer.self_attn
        attn.config._attn_implementation = "sdpa"
        attn._attn_implementation = "sdpa"

    def _fast_generate(*, inputs_embeds, max_new_tokens,
                       do_sample=True, top_k=50, top_p=1.0,
                       temperature=0.9, **_kwargs):
        seqs = _fast_generate_impl(
            cp, inputs_embeds, max_new_tokens,
            do_sample=do_sample, top_k=top_k,
            top_p=top_p, temperature=temperature,
        )
        return _FastResult(seqs)

    cp.generate = _fast_generate
