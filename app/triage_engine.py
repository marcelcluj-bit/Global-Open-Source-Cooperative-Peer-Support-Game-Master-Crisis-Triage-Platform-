from dataclasses import dataclass
from typing import List


@dataclass
class TriageAssessment:
    single_post_score: float
    longitudinal_score: float
    risk_level: str  # LOW, MODERATE, HIGH, CRITICAL
    escalate_to_gm: bool
    flags: List[str]


# Weighted pattern indicators focusing on intent, escalation, and rumination
CRITICAL_PATTERNS = {
    "harm others": 9.0,
    "attack": 7.5,
    "weapon": 7.0,
    "revenge plan": 8.5,
    "end my life": 9.5,
    "kill myself": 9.5,
    "suicide": 9.0,
    "no way out": 6.5,
}

RUMINATION_INDICATORS = {
    "nobody cares": 2.0,
    "everyone is against me": 2.5,
    "hate everyone": 3.0,
    "revenge": 3.5,
    "can't stop thinking": 2.0,
    "completely alone": 2.0,
    "hopeless": 2.5,
    "rage": 2.0,
    "explode": 2.5,
}


def evaluate_post_and_history(
    text: str, prior_cumulative_score: float, recent_post_count: int
) -> TriageAssessment:
    """
    Evaluates both immediate text risk and longitudinal behavioral escalation
    across multiple posts to prevent fragmented-prompt blind spots.
    """
    normalized = text.lower()
    score = 0.0
    flags: List[str] = []

    for phrase, weight in CRITICAL_PATTERNS.items():
        if phrase in normalized:
            score += weight
            flags.append(f"CRITICAL_SIGNAL:{phrase}")

    for phrase, weight in RUMINATION_INDICATORS.items():
        if phrase in normalized:
            score += weight
            flags.append(f"RUMINATION_SIGNAL:{phrase}")

    # Longitudinal escalation factor: repeated high-frequency venting increases cumulative score
    frequency_multiplier = 1.0 + min(recent_post_count * 0.15, 0.75)
    adjusted_post_score = round(score * frequency_multiplier, 2)
    longitudinal_score = round((prior_cumulative_score * 0.7) + adjusted_post_score, 2)

    if longitudinal_score >= 8.5 or adjusted_post_score >= 8.0:
        risk_level = "CRITICAL"
        escalate = True
    elif longitudinal_score >= 5.5 or adjusted_post_score >= 5.0:
        risk_level = "HIGH"
        escalate = True
    elif longitudinal_score >= 3.0 or adjusted_post_score >= 2.5:
        risk_level = "MODERATE"
        escalate = False
    else:
        risk_level = "LOW"
        escalate = False

    return TriageAssessment(
        single_post_score=adjusted_post_score,
        longitudinal_score=longitudinal_score,
        risk_level=risk_level,
        escalate_to_gm=escalate,
        flags=flags,
    )
