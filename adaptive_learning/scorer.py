from typing import Any, Dict, Optional


def compute_quality(
    agent_state: Dict[str, Any],
    feedback: Optional[Dict[str, Any]] = None
) -> float:
    """
    Compute quality score for an agent interaction.
    
    Scoring weights:
    - Confidence achieved: 30%
    - Verified sources count: 20%
    - Loops needed penalty: 10%
    - User rating (if provided): 40%
    
    Returns float between 0.0 and 1.0
    """
    confidence = agent_state.get("confidence", 0.0)
    verified_sources = agent_state.get("verified_sources", [])
    loop_count = agent_state.get("loop_count", 0)

    # 1. Confidence score (30% weight)
    # Direct mapping: confidence 0-1 → 0-30 points
    confidence_score = min(1.0, confidence) * 0.30

    # 2. Verified sources score (20% weight)
    # Scale: 0 sources = 0, 3+ = 0.15, 5+ = 0.20
    source_count = len(verified_sources)
    if source_count == 0:
        source_score = 0.0
    elif source_count <= 2:
        source_score = 0.08
    elif source_count <= 4:
        source_score = 0.14
    elif source_count <= 7:
        source_score = 0.18
    else:
        source_score = 0.20

    # 3. Loop penalty (10% weight, inverted)
    # 0-1 loops = full 0.10, 5+ loops = 0.0
    if loop_count <= 1:
        loop_score = 0.10
    elif loop_count <= 2:
        loop_score = 0.08
    elif loop_count <= 3:
        loop_score = 0.06
    elif loop_count <= 4:
        loop_score = 0.03
    else:
        loop_score = 0.0

    # If no user feedback, redistribute weight
    if feedback is None or not feedback:
        # Normalize without user rating component
        # Rescale 60% base to 100%
        base_score = confidence_score + source_score + loop_score
        return min(1.0, base_score / 0.60)

    # 4. User rating (40% weight)
    user_rating = feedback.get("rating", None)
    if user_rating is not None:
        # Rating expected as 1-5 or -1/1 (thumbs)
        if user_rating > 1:
            # 1-5 scale
            rating_normalized = (user_rating - 1) / 4.0
        else:
            # -1 or 1 thumbs
            rating_normalized = (user_rating + 1) / 2.0

        # Bonus for engagement behaviors
        time_bonus = 0.0
        time_on_report = feedback.get("time_on_report", 0)
        if time_on_report > 60:
            time_bonus += 0.02
        if time_on_report > 300:
            time_bonus += 0.02

        if feedback.get("did_copy", False):
            time_bonus += 0.01
        if feedback.get("did_export", False):
            time_bonus += 0.01

        rating_score = (rating_normalized * 0.40) + time_bonus
        total = confidence_score + source_score + loop_score + rating_score
    else:
        total = (confidence_score + source_score + loop_score) / 0.60

    return min(1.0, max(0.0, total))
