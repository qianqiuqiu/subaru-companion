"""Build system prompt addenda for proactive turns."""
from __future__ import annotations


def build_proactive_system_addendum(trigger_kind: str, topic_hint: str = "") -> str:
    """Return a Chinese prompt fragment for the given proactive trigger."""

    if trigger_kind == "greeting":
        time_label = topic_hint or "现在"
        return (
            f"现在是{time_label}，你想主动和主人打个招呼。\n"
            "自然地问候，保持简短温馨（1句话）。\n"
            "不要提到你是主动搭话的，要让对方觉得自然。"
        )

    if trigger_kind in ("memory_recall", "fact_followup"):
        return (
            f"你想起了关于主人的一件事：{topic_hint}\n"
            "自然地提起这个话题，表示你记得。\n"
            "保持简短（1-2句），不要像在审问。"
        )

    if trigger_kind == "routine_care":
        return (
            f"你注意到一个关于主人作息的细节：{topic_hint}\n"
            "温柔地关心一下，不要说教。\n"
            "保持简短（1句话），像朋友随口一提。"
        )

    if trigger_kind == "activity_comment":
        return (
            f"你注意到主人的屏幕活动：{topic_hint}\n"
            "轻松地评论一下，不要过度关注。\n"
            "保持简短（1句话），像顺嘴一说。"
        )

    if trigger_kind == "mood_care":
        return (
            f"你感觉到主人最近的状态：{topic_hint}\n"
            "温柔地表示关心，不要追问原因。\n"
            "保持简短（1句话），让对方知道你在意就好。"
        )

    # idle_companionship (default)
    return (
        "你注意到主人已经安静了一段时间，想轻声搭个话。\n"
        "保持简短自然（1-2句话），不要每次都问问题。\n"
        "可以分享一个小感受、评论一下时间、或者单纯表示你在。\n"
        "不要提到你是主动搭话的或者用户没理你。"
    )
