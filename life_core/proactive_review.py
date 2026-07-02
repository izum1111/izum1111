"""Local review rules for proactive candidates."""

from __future__ import annotations

from typing import Any


class ProactiveReviewer:
    """Conservative local reviewer; LLM review can be added above this later."""

    def review(self, candidate: dict[str, Any]) -> dict[str, Any]:
        local_score = self._as_float(
            (candidate.get("review") or {}).get("local_score")
            if isinstance(candidate.get("review"), dict)
            else 0,
            0,
        )
        privacy = self._as_float(candidate.get("privacy_risk"), 1.0)
        disturbance = self._as_float(candidate.get("disturbance_risk"), 1.0)
        repeat = self._as_float(candidate.get("repeat_risk"), 0.0)
        importance = self._as_float(candidate.get("importance"), 0.0)
        sensitivity = str(candidate.get("sensitivity") or "normal")

        if sensitivity in {"secret", "unsafe"} or privacy >= 0.78:
            decision = "drop"
            reason = "privacy_risk"
        elif local_score < 0.46 and importance < 0.62:
            decision = "drop"
            reason = "low_value"
        elif disturbance >= 0.72 or repeat >= 0.78:
            decision = "defer"
            reason = "disturbance_or_repeat"
        elif local_score >= 0.58 or importance >= 0.7:
            decision = "send"
            reason = "valuable_world_fact"
        else:
            decision = "defer"
            reason = "not_urgent"

        score = max(
            0.0,
            min(
                1.0,
                local_score
                - privacy * 0.18
                - disturbance * 0.1
                - repeat * 0.08
                + importance * 0.15,
            ),
        )
        return {
            "decision": decision,
            "score": round(score, 3),
            "risk": round(max(privacy, disturbance, repeat), 3),
            "reason": reason,
            "rewrite_hint": self._rewrite_hint(candidate, decision),
            "best_time_hint": "",
            "local_score": local_score,
        }

    def _rewrite_hint(self, candidate: dict[str, Any], decision: str) -> str:
        if decision == "drop":
            return "不要发送；候选价值或隐私边界不够稳。"
        if str(candidate.get("sensitivity") or "") == "private":
            return "只保留感受和大意，不要暴露精确私密细节。"
        return "可以短一点，像自然想起的一句话，不要报告系统机制。"

    def _as_float(self, value: Any, default: float) -> float:
        try:
            return float(value)
        except (TypeError, ValueError):
            return default
