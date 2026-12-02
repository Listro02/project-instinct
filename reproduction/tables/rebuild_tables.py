"""논문 표 VI–XII를 별첨의 입력 자료에서 생성한다."""

import argparse
from collections import Counter, defaultdict
import csv
from decimal import ROUND_HALF_UP, Decimal
import json
from pathlib import Path
from statistics import median


POLICIES = {
    "original": "원본 규칙 기반",
    "bc": "모방학습",
    "bc_rl": "모방 후 강화학습",
}
OUTCOMES = ("win", "loss", "tie")


def require(condition, message):
    if not condition:
        raise ValueError(message)


def display(value, places):
    rounded = Decimal(value).quantize(Decimal(1).scaleb(-places), rounding=ROUND_HALF_UP)
    return format(rounded, "f").replace("-", "−")


def outcome_text(counts):
    return "·".join(str(counts[outcome]) for outcome in OUTCOMES)


def wilson_interval(wins, battles):
    z = Decimal("1.959963984540054")
    rate = Decimal(wins) / battles
    denominator = 1 + z**2 / battles
    center = (rate + z**2 / (2 * battles)) / denominator
    half_width = z * (rate * (1 - rate) / battles + z**2 / (4 * battles**2)).sqrt() / denominator
    return center - half_width, center + half_width


def training_tables(epochs, development):
    require([row["epoch"] for row in epochs] == list(range(1, 7)), "BC epochs 1–6 are required")
    require([row["cycle"] for row in development] == list(range(6)), "RL development cycles 0–5 are required")
    imitation = [["Epoch", "학습 손실", "검증 손실", "교사 선택 일치율"]]
    for row in epochs:
        imitation.append([
            row["epoch"],
            display(row["train_cross_entropy"], 6),
            display(row["development_cross_entropy"], 6),
            display(100 * Decimal(row["teacher_agreement_rate"]), 2) + "%",
        ])

    reinforcement = [["검증 시점", "승", "패", "무", "평균 전투 결과 점수"]]
    for row in development:
        wins, losses, ties = (row[key] for key in ("wins", "losses", "ties"))
        total = wins + losses + ties
        require(total == 12 and min(wins, losses, ties) >= 0, "Each RL development cycle requires 12 results")
        cycle = row["cycle"]
        label = f"주기 {cycle} 종료" if cycle else "강화학습 시작 전"
        reinforcement.append([label, wins, losses, ties, display(Decimal(wins - losses) / total, 4)])
    return imitation, reinforcement


def battle_tables(rows, team_order):
    require(len(team_order) == len(set(team_order)) == 4, "Four unique final teams are required")
    matchups = [(p1, p2) for p1 in team_order for p2 in team_order if p1 != p2]
    expected_keys = {(policy, p1, p2, repeat) for policy in POLICIES for p1, p2 in matchups for repeat in (1, 2, 3)}
    keys = [(row["policy"], row["p1_team"], row["p2_team"], row["repeat"]) for row in rows]
    require(len(keys) == len(expected_keys) and set(keys) == expected_keys, "Final battle schedule is incomplete or duplicated")

    by_policy = defaultdict(list)
    by_matchup = defaultdict(Counter)
    for row in rows:
        outcome = row["outcome"]
        require(outcome in OUTCOMES, f"Unknown outcome: {outcome}")
        by_policy[row["policy"]].append(row)
        by_matchup[(row["policy"], row["p1_team"], row["p2_team"])][outcome] += 1

    scores = [["정책", "승·패·무", "승률", "95% Wilson 신뢰구간", "평균 전투 결과 점수"]]
    roster_scores = [["평가 정책 팀 → 상대 팀", *POLICIES.values()]]
    memory = [["정책", "Worker 최대 RSS (MiB)", "측정 시점의 최소 시스템 가용 메모리 (GiB)"]]

    for policy, label in POLICIES.items():
        battles = by_policy[policy]
        total = len(battles)
        counts = Counter(row["outcome"] for row in battles)
        low, high = wilson_interval(counts["win"], total)
        scores.append([
            label,
            outcome_text(counts),
            display(100 * Decimal(counts["win"]) / total, 2) + "%",
            f"{display(100 * low, 2)}∼{display(100 * high, 2)}%",
            display(Decimal(counts["win"] - counts["loss"]) / total, 4),
        ])
        peak_rss = max(row["process_peak_rss_bytes"] for row in battles)
        min_available = min(row["available_system_bytes"] for row in battles)
        memory.append([label, display(Decimal(peak_rss) / 2**20, 1), display(Decimal(min_available) / 2**30, 3)])

    for p1, p2 in matchups:
        roster_scores.append([f"{p1} → {p2}", *(outcome_text(by_matchup[(policy, p1, p2)]) for policy in POLICIES)])
    return scores, roster_scores, memory


def latency_table(rows):
    sessions = Counter(row["session"] for row in rows)
    require(sessions == {"within_budget": 161, "extension": 127}, "Unexpected latency session counts")
    states = {row["state_id"] for row in rows}
    expected_calls = {("preparation", 0), ("measurement", 0), ("measurement", 1), ("measurement", 2)}
    keys = [(row["policy"], row["state_id"], row["kind"], row["repeat"]) for row in rows]
    expected_keys = {(policy, state, kind, repeat) for policy in POLICIES for state in states for kind, repeat in expected_calls}
    require(len(states) == 24 and len(keys) == len(expected_keys) and set(keys) == expected_keys,
            "Latency calls are incomplete or duplicated")

    by_policy = {policy: defaultdict(list) for policy in POLICIES}
    for row in rows:
        if row["kind"] == "measurement":
            by_policy[row["policy"]][row["state_id"]].append(Decimal(row["decision_ns"]))

    table = [["정책", "대표 판단 지연 (ms)", "95백분위수 (ms)", "최댓값 (ms)"]]
    for policy, label in POLICIES.items():
        observations = by_policy[policy].values()
        typical = median([median(values) for values in observations])
        pooled = sorted(value for values in observations for value in values)
        index = Decimal("0.95") * (len(pooled) - 1)
        lower = int(index)
        p95 = pooled[lower] + (pooled[lower + 1] - pooled[lower]) * (index - lower)
        table.append([label, *(display(value / 10**6, 4) for value in (typical, p95, pooled[-1]))])
    return table, sessions


def timing_table(seconds, session_counts, battle_count):
    stages = [
        ("teacher_collection", "교사 자료 수집·동결", "자료 수집·감사·분할 저장·동결"),
        ("bc", "모방학습", "가중치 갱신·개발 검증·저장 등"),
        ("rl", "강화학습", "경험 수집·PPO 갱신·검증 전투·저장 등"),
        ("final_within_budget", "최종 평가의 예산 정책 중단 구간",
         f"준비·실패 및 복구·최종 {battle_count}전·지연 호출 {session_counts['within_budget']}회 등"),
        ("final_extension", "별도 연장 계측 구간", f"나머지 지연 호출 {session_counts['extension']}회 등의 계측 구간"),
    ]
    table = [["단계", "기록 시간 (초)", "포함 범위"]]
    for key, label, scope in stages:
        value = Decimal(seconds[key]).quantize(Decimal("0.001"), rounding=ROUND_HALF_UP)
        table.append([label, f"{value:,.3f}", scope])
    return table


def rebuild(inputs):
    require(inputs["schema_version"] == 1, "Unsupported input schema")
    vi, vii = training_tables(inputs["bc_history"], inputs["rl_development"])
    viii, ix, xi = battle_tables(inputs["combat"], inputs["team_order"])
    x, sessions = latency_table(inputs["latency"])
    xii = timing_table(inputs["stage_times_seconds"], sessions, len(inputs["combat"]))
    return {"vi": vi, "vii": vii, "viii": viii, "ix": ix, "x": x, "xi": xi, "xii": xii}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, default=Path(__file__).with_name("inputs.json"), help="집계 입력 JSON")
    parser.add_argument("--output-dir", type=Path, required=True, help="표 CSV를 저장할 폴더")
    args = parser.parse_args()

    with args.input.open(encoding="utf-8") as source:
        tables = rebuild(json.load(source))
    args.output_dir.mkdir(parents=True, exist_ok=True)
    for number, rows in tables.items():
        path = args.output_dir / f"table-{number}.csv"
        with path.open("w", encoding="utf-8-sig", newline="") as output:
            csv.writer(output, lineterminator="\n").writerows(rows)
        print(path)


if __name__ == "__main__":
    main()
