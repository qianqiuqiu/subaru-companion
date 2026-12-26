"""Profiling script: compare MainTalkerRunner vs HF talker.generate().

Usage:
    CUDA_VISIBLE_DEVICES=3 python tts_server/tests/profile_main_talker.py
"""
from __future__ import annotations

import time
import logging

import torch
import numpy as np

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(levelname)s: %(message)s")
logger = logging.getLogger("profile")

MODEL_PATH = "models/Qwen3-TTS-12Hz-1.7B-Base"
NUM_WARMUP = 2
NUM_RUNS = 5
MAX_TOKENS = 200


def load_model():
    from qwen_tts import Qwen3TTSModel
    model = Qwen3TTSModel.from_pretrained(
        MODEL_PATH, device_map="cuda:0", dtype=torch.bfloat16, attn_implementation="sdpa",
    )
    return model


def profile_direct_runner(model, text, language, max_tokens):
    from tts_server.vllm_model.preprocessor import Qwen3TTSPreprocessor
    from tts_server.vllm_model.main_talker_runner import create_main_talker_runner

    preprocessor = Qwen3TTSPreprocessor(model=model)
    runner = create_main_talker_runner(
        model, max_seq_len=4096, max_batch_size=1, apply_cuda_graph_subtalker=True,
    )

    timings = []
    frame_counts = []

    for i in range(NUM_WARMUP + NUM_RUNS):
        payload = preprocessor.prepare_inputs(
            request_id=f"prof-direct-{i}", text=text, language=language, voice_clone_prompt=None,
        )
        torch.cuda.synchronize()
        t0 = time.perf_counter()
        codec_frames, _ = runner.generate(
            inputs_embeds=payload.inputs_embeds,
            attention_mask=payload.attention_mask,
            trailing_text_hidden=payload.trailing_text_hidden,
            tts_pad_embed=payload.tts_pad_embed,
            max_new_tokens=max_tokens,
        )
        torch.cuda.synchronize()
        elapsed = time.perf_counter() - t0

        if i >= NUM_WARMUP:
            timings.append(elapsed)
            frame_counts.append(len(codec_frames))
            logger.info("  Direct run %d: %d frames in %.3fs (%.1fms/frame)",
                        i - NUM_WARMUP, len(codec_frames), elapsed,
                        elapsed / max(len(codec_frames), 1) * 1000)

    return timings, frame_counts


def profile_hf_generate(model, text, language, max_tokens):
    from tts_server.vllm_model.preprocessor import Qwen3TTSPreprocessor

    preprocessor = Qwen3TTSPreprocessor(model=model)
    hf_model = model.model if hasattr(model, "model") else model
    talker = hf_model.talker
    eos_token_id = talker.config.codec_eos_token_id

    timings = []
    frame_counts = []

    for i in range(NUM_WARMUP + NUM_RUNS):
        payload = preprocessor.prepare_inputs(
            request_id=f"prof-hf-{i}", text=text, language=language, voice_clone_prompt=None,
        )
        torch.cuda.synchronize()
        t0 = time.perf_counter()
        result = talker.generate(
            inputs_embeds=payload.inputs_embeds,
            attention_mask=payload.attention_mask,
            trailing_text_hidden=payload.trailing_text_hidden,
            tts_pad_embed=payload.tts_pad_embed,
            max_new_tokens=max_tokens,
            min_new_tokens=2,
            do_sample=True,
            temperature=0.9,
            top_k=50,
            repetition_penalty=1.05,
            eos_token_id=eos_token_id,
        )
        torch.cuda.synchronize()
        elapsed = time.perf_counter() - t0

        # Count frames from output
        if hasattr(result, 'sequences'):
            n_frames = result.sequences.shape[1]
        else:
            n_frames = 0

        if i >= NUM_WARMUP:
            timings.append(elapsed)
            frame_counts.append(n_frames)
            logger.info("  HF run %d: %d frames in %.3fs (%.1fms/frame)",
                        i - NUM_WARMUP, n_frames, elapsed,
                        elapsed / max(n_frames, 1) * 1000)

    return timings, frame_counts


def main():
    logger.info("Loading model from %s...", MODEL_PATH)
    model = load_model()
    logger.info("Model loaded")

    text = "这是一段用于性能测试的中文文本，包含足够多的字符以生成较长的音频片段。"
    language = "Chinese"

    logger.info("\n=== Profiling Direct Runner (SDPA + manual KV cache) ===")
    direct_times, direct_frames = profile_direct_runner(model, text, language, MAX_TOKENS)

    # Need to reload model because the sub-talker was patched by CUDA graph
    logger.info("\nReloading model for HF comparison...")
    del model
    torch.cuda.empty_cache()
    model = load_model()

    logger.info("\n=== Profiling HF talker.generate() ===")
    hf_times, hf_frames = profile_hf_generate(model, text, language, MAX_TOKENS)

    # Compute RTF (assuming 12Hz codec = each frame is 1/12 second of audio)
    CODEC_RATE = 12.0  # Hz
    logger.info("\n" + "=" * 60)
    logger.info("RESULTS (averaged over %d runs)", NUM_RUNS)
    logger.info("=" * 60)

    avg_direct = np.mean(direct_times)
    avg_direct_frames = np.mean(direct_frames)
    audio_dur_direct = avg_direct_frames / CODEC_RATE
    rtf_direct = avg_direct / audio_dur_direct if audio_dur_direct > 0 else float('inf')
    logger.info(
        "Direct Runner:  %.3fs avg, %.0f frames avg, %.1fms/frame, RTF=%.3f",
        avg_direct, avg_direct_frames,
        avg_direct / max(avg_direct_frames, 1) * 1000, rtf_direct,
    )

    avg_hf = np.mean(hf_times)
    avg_hf_frames = np.mean(hf_frames)
    audio_dur_hf = avg_hf_frames / CODEC_RATE
    rtf_hf = avg_hf / audio_dur_hf if audio_dur_hf > 0 else float('inf')
    logger.info(
        "HF Generate:    %.3fs avg, %.0f frames avg, %.1fms/frame, RTF=%.3f",
        avg_hf, avg_hf_frames,
        avg_hf / max(avg_hf_frames, 1) * 1000, rtf_hf,
    )

    if avg_hf > 0 and avg_direct > 0:
        speedup = avg_hf / avg_direct
        logger.info("Speedup: %.2fx", speedup)
    logger.info("=" * 60)


if __name__ == "__main__":
    main()
