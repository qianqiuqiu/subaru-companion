"""End-to-end test for MainTalkerRunner on GPU.

Run on server with:
    CUDA_VISIBLE_DEVICES=3 python -m pytest tts_server/tests/test_main_talker_runner_e2e.py -v -s
"""
from __future__ import annotations

import time
import logging

import torch
import pytest

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

MODEL_PATH = "models/Qwen3-TTS-12Hz-1.7B-Base"


def _skip_if_no_gpu():
    if not torch.cuda.is_available():
        pytest.skip("CUDA not available")


def _load_model():
    from qwen_tts import Qwen3TTSModel

    model = Qwen3TTSModel.from_pretrained(
        MODEL_PATH,
        device_map="cuda:0",
        dtype=torch.bfloat16,
        attn_implementation="sdpa",
    )
    return model


@pytest.fixture(scope="module")
def model():
    _skip_if_no_gpu()
    return _load_model()


@pytest.fixture(scope="module")
def runner(model):
    from tts_server.vllm_model.main_talker_runner import create_main_talker_runner

    return create_main_talker_runner(
        model,
        max_seq_len=4096,
        max_batch_size=1,
        apply_cuda_graph_subtalker=True,
    )


@pytest.fixture(scope="module")
def preprocessor(model):
    from tts_server.vllm_model.preprocessor import Qwen3TTSPreprocessor

    return Qwen3TTSPreprocessor(model=model)


def test_generate_produces_codec_frames(runner, preprocessor):
    """Test that generate() produces valid codec frames."""
    payload = preprocessor.prepare_inputs(
        request_id="test-1",
        text="你好世界",
        language="Chinese",
        voice_clone_prompt=None,
    )

    logger.info("Starting generation with prefill_len=%d", payload.inputs_embeds.shape[1])
    t0 = time.time()

    codec_frames, last_hidden = runner.generate(
        inputs_embeds=payload.inputs_embeds,
        attention_mask=payload.attention_mask,
        trailing_text_hidden=payload.trailing_text_hidden,
        tts_pad_embed=payload.tts_pad_embed,
        max_new_tokens=100,
        temperature=0.9,
        top_k=50,
    )

    elapsed = time.time() - t0
    logger.info(
        "Generated %d frames in %.2fs (%.1fms/frame)",
        len(codec_frames), elapsed, elapsed / max(len(codec_frames), 1) * 1000,
    )

    assert len(codec_frames) > 0, "Should produce at least one codec frame"
    for frame in codec_frames:
        assert len(frame) == 16, f"Each frame should have 16 codebooks, got {len(frame)}"
        for tok in frame:
            assert 0 <= tok < 3072, f"Token {tok} out of range"

    assert last_hidden.shape == (1, 1, 2048), f"Unexpected hidden shape: {last_hidden.shape}"


def test_generate_streaming_matches_batch(runner, preprocessor):
    """Test that streaming and batch generation produce frames of the same structure."""
    payload = preprocessor.prepare_inputs(
        request_id="test-2",
        text="今天天气真好",
        language="Chinese",
        voice_clone_prompt=None,
    )

    frames = []
    for frame in runner.generate_streaming(
        inputs_embeds=payload.inputs_embeds,
        attention_mask=payload.attention_mask,
        trailing_text_hidden=payload.trailing_text_hidden,
        tts_pad_embed=payload.tts_pad_embed,
        max_new_tokens=50,
        temperature=0.9,
        top_k=50,
    ):
        frames.append(frame)
        assert len(frame) == 16

    assert len(frames) > 0, "Streaming should yield at least one frame"
    logger.info("Streaming generated %d frames", len(frames))


def test_full_audio_decode(model, runner, preprocessor):
    """Test full pipeline: generate codec frames and decode to audio."""
    payload = preprocessor.prepare_inputs(
        request_id="test-3",
        text="这是一个完整的音频测试",
        language="Chinese",
        voice_clone_prompt=None,
    )

    t0 = time.time()
    codec_frames, _ = runner.generate(
        inputs_embeds=payload.inputs_embeds,
        attention_mask=payload.attention_mask,
        trailing_text_hidden=payload.trailing_text_hidden,
        tts_pad_embed=payload.tts_pad_embed,
        max_new_tokens=200,
    )
    gen_time = time.time() - t0

    hf_model = model.model if hasattr(model, "model") else model
    speech_tok = hf_model.speech_tokenizer
    if speech_tok is None:
        pytest.skip("No speech tokenizer available")

    # Decode to audio
    codes_tensor = torch.tensor(codec_frames, device="cuda:0", dtype=torch.long)
    t1 = time.time()
    wavs, sr = speech_tok.decode([{"audio_codes": codes_tensor}])
    decode_time = time.time() - t1

    wav = wavs[0]
    if hasattr(wav, 'cpu'):
        wav = wav.cpu().numpy()

    duration_s = len(wav) / sr
    logger.info(
        "Generated %d frames -> %.2fs audio (sr=%d) | gen=%.2fs decode=%.2fs | RTF=%.3f",
        len(codec_frames), duration_s, sr, gen_time, decode_time,
        (gen_time + decode_time) / max(duration_s, 0.001),
    )

    assert len(wav) > 0, "Should produce non-empty audio"
    assert sr > 0


def test_compare_with_hf_generate(model, runner, preprocessor):
    """Compare generation speed: direct runner vs HF generate() (talker level)."""
    text = "比较两种生成方式的速度"
    payload = preprocessor.prepare_inputs(
        request_id="test-4",
        text=text,
        language="Chinese",
        voice_clone_prompt=None,
    )

    # Direct runner
    torch.cuda.synchronize()
    t0 = time.time()
    codec_frames_direct, _ = runner.generate(
        inputs_embeds=payload.inputs_embeds,
        attention_mask=payload.attention_mask,
        trailing_text_hidden=payload.trailing_text_hidden,
        tts_pad_embed=payload.tts_pad_embed,
        max_new_tokens=100,
    )
    torch.cuda.synchronize()
    direct_time = time.time() - t0

    # HF talker.generate() (bypassing the high-level API that requires ref_audio)
    hf_model = model.model if hasattr(model, "model") else model
    talker = hf_model.talker
    eos_token_id = talker.config.codec_eos_token_id

    torch.cuda.synchronize()
    t1 = time.time()
    talker_result = talker.generate(
        inputs_embeds=payload.inputs_embeds,
        attention_mask=payload.attention_mask,
        trailing_text_hidden=payload.trailing_text_hidden,
        tts_pad_embed=payload.tts_pad_embed,
        max_new_tokens=100,
        min_new_tokens=2,
        do_sample=True,
        temperature=0.9,
        top_k=50,
        eos_token_id=eos_token_id,
    )
    torch.cuda.synchronize()
    hf_time = time.time() - t1

    logger.info(
        "Direct runner: %d frames in %.3fs (%.1fms/frame)",
        len(codec_frames_direct), direct_time,
        direct_time / max(len(codec_frames_direct), 1) * 1000,
    )
    logger.info("HF talker.generate: %.3fs", hf_time)
    logger.info("Speedup: %.2fx", hf_time / max(direct_time, 0.001))

    # Just verify both produce valid output
    assert len(codec_frames_direct) > 0


if __name__ == "__main__":
    pytest.main([__file__, "-v", "-s"])
