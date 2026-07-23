import copy
import io
import json
import math
import random
from dataclasses import asdict, dataclass, field
from datetime import date, timedelta
from typing import Dict, List, Optional, Tuple

import pandas as pd
import streamlit as st


st.set_page_config(
    page_title="KBO 시즌 시뮬레이터",
    page_icon="⚾",
    layout="wide",
)

KBO_TEAMS = [
    "KIA 타이거즈",
    "삼성 라이온즈",
    "LG 트윈스",
    "두산 베어스",
    "KT 위즈",
    "SSG 랜더스",
    "롯데 자이언츠",
    "한화 이글스",
    "NC 다이노스",
    "키움 히어로즈",
]

# 2026 실제 개막 2연전 대진
OPENING_MATCHUPS = [
    ("KT 위즈", "LG 트윈스"),
    ("키움 히어로즈", "한화 이글스"),
    ("KIA 타이거즈", "SSG 랜더스"),
    ("롯데 자이언츠", "삼성 라이온즈"),
    ("두산 베어스", "NC 다이노스"),
]

DEFAULT_TEAM_RATINGS = {
    team: {"offense": 50, "pitching": 50, "defense": 50}
    for team in KBO_TEAMS
}


@dataclass
class TeamRecord:
    team: str
    wins: int = 0
    losses: int = 0
    draws: int = 0
    runs_for: int = 0
    runs_against: int = 0

    @property
    def games(self) -> int:
        return self.wins + self.losses + self.draws

    @property
    def winning_percentage(self) -> float:
        decisions = self.wins + self.losses
        return self.wins / decisions if decisions else 0.0


@dataclass
class ScheduledGame:
    game_id: int
    game_date: str
    away: str
    home: str
    venue: str = ""
    played: bool = False
    away_score: Optional[int] = None
    home_score: Optional[int] = None
    user_game: bool = False


@dataclass
class SeasonState:
    selected_team: str
    schedule: List[ScheduledGame]
    records: Dict[str, TeamRecord]
    ratings: Dict[str, Dict[str, int]]
    current_user_game_index: int = 0
    completed_dates: List[str] = field(default_factory=list)
    last_round_results: List[dict] = field(default_factory=list)
    season_finished: bool = False


VENUES = {
    "LG 트윈스": "잠실",
    "두산 베어스": "잠실",
    "KT 위즈": "수원",
    "SSG 랜더스": "문학",
    "KIA 타이거즈": "광주",
    "삼성 라이온즈": "대구",
    "롯데 자이언츠": "사직",
    "한화 이글스": "대전",
    "NC 다이노스": "창원",
    "키움 히어로즈": "고척",
}


def generate_round_robin_pairs(teams: List[str]) -> List[List[Tuple[str, str]]]:
    """10팀 단일 라운드로빈: 9라운드 × 라운드당 5경기."""
    rotation = teams[:]
    rounds = []

    for round_index in range(len(teams) - 1):
        pairs = []
        for i in range(len(teams) // 2):
            left = rotation[i]
            right = rotation[-(i + 1)]

            # 홈/원정을 교대로 섞습니다.
            if (round_index + i) % 2 == 0:
                away, home = left, right
            else:
                away, home = right, left

            pairs.append((away, home))

        rounds.append(pairs)
        rotation = [rotation[0], rotation[-1], *rotation[1:-1]]

    return rounds


def generate_fallback_schedule_2026() -> pd.DataFrame:
    """
    공식 CSV가 없을 때 사용하는 720경기 대체 일정입니다.
    개막일/개막 대진은 2026 실제 정보를 반영하지만,
    이후 일정은 게임 진행용 라운드로빈 방식으로 생성됩니다.
    """
    rows = []
    game_id = 1

    # 실제 개막 2연전
    for day_offset in (0, 1):
        game_date = date(2026, 3, 28) + timedelta(days=day_offset)
        for away, home in OPENING_MATCHUPS:
            rows.append(
                {
                    "game_id": game_id,
                    "date": game_date.isoformat(),
                    "away": away,
                    "home": home,
                    "venue": VENUES[home],
                }
            )
            game_id += 1

    # 팀당 상대별 16경기 = 총 720경기.
    # 개막 2연전 10경기를 제외한 나머지를 생성합니다.
    pair_count = {
        tuple(sorted((away, home))): 2
        for away, home in OPENING_MATCHUPS
    }

    rounds = generate_round_robin_pairs(KBO_TEAMS)
    current_date = date(2026, 3, 31)
    round_pointer = 0

    while game_id <= 720:
        # 월요일은 이동일로 건너뜁니다.
        if current_date.weekday() == 0:
            current_date += timedelta(days=1)
            continue

        today_pairs = rounds[round_pointer % len(rounds)]
        added_today = 0

        for base_away, base_home in today_pairs:
            if game_id > 720:
                break

            key = tuple(sorted((base_away, base_home)))
            played_between = pair_count.get(key, 0)

            if played_between >= 16:
                continue

            # 맞대결 횟수에 따라 홈/원정 균형 조정
            if played_between % 2 == 0:
                away, home = base_away, base_home
            else:
                away, home = base_home, base_away

            rows.append(
                {
                    "game_id": game_id,
                    "date": current_date.isoformat(),
                    "away": away,
                    "home": home,
                    "venue": VENUES[home],
                }
            )
            pair_count[key] = played_between + 1
            game_id += 1
            added_today += 1

        round_pointer += 1
        current_date += timedelta(days=1)

        if added_today == 0 and all(v >= 16 for v in pair_count.values()):
            break

    return pd.DataFrame(rows).sort_values(["date", "game_id"]).reset_index(drop=True)


def validate_schedule(df: pd.DataFrame) -> pd.DataFrame:
    required = {"date", "away", "home"}
    missing = required - set(df.columns)
    if missing:
        raise ValueError(
            "일정 CSV에 필요한 열이 없습니다: " + ", ".join(sorted(missing))
        )

    result = df.copy()
    result["date"] = pd.to_datetime(result["date"]).dt.date.astype(str)

    unknown = (
        set(result["away"].dropna())
        | set(result["home"].dropna())
    ) - set(KBO_TEAMS)
    if unknown:
        raise ValueError(
            "팀 이름이 KBO 10개 구단 이름과 일치하지 않습니다: "
            + ", ".join(sorted(unknown))
        )

    if "game_id" not in result.columns:
        result.insert(0, "game_id", range(1, len(result) + 1))

    if "venue" not in result.columns:
        result["venue"] = result["home"].map(VENUES).fillna("")

    result = result[
        ["game_id", "date", "away", "home", "venue"]
    ].sort_values(["date", "game_id"])

    return result.reset_index(drop=True)


def dataframe_to_games(
    df: pd.DataFrame,
    selected_team: str,
) -> List[ScheduledGame]:
    games = []
    for _, row in df.iterrows():
        games.append(
            ScheduledGame(
                game_id=int(row["game_id"]),
                game_date=str(row["date"]),
                away=str(row["away"]),
                home=str(row["home"]),
                venue=str(row.get("venue", "")),
                user_game=selected_team in (row["away"], row["home"]),
            )
        )
    return games


def new_season(
    selected_team: str,
    schedule_df: pd.DataFrame,
) -> SeasonState:
    return SeasonState(
        selected_team=selected_team,
        schedule=dataframe_to_games(schedule_df, selected_team),
        records={
            team: TeamRecord(team=team)
            for team in KBO_TEAMS
        },
        ratings=copy.deepcopy(DEFAULT_TEAM_RATINGS),
    )


def next_user_game(season: SeasonState) -> Optional[ScheduledGame]:
    for game in season.schedule:
        if game.user_game and not game.played:
            return game
    return None


def poisson_sample(lam: float, rng: random.Random) -> int:
    """외부 라이브러리 없이 포아송 난수를 생성합니다."""
    limit = math.exp(-lam)
    product = 1.0
    count = 0

    while product > limit:
        count += 1
        product *= rng.random()

    return count - 1


def expected_runs(
    offense: int,
    opponent_pitching: int,
    opponent_defense: int,
    home_advantage: float,
) -> float:
    edge = (
        (offense - opponent_pitching) * 0.035
        + (50 - opponent_defense) * 0.012
    )
    return max(2.2, min(7.5, 4.55 + edge + home_advantage))


def simulate_score(
    away: str,
    home: str,
    ratings: Dict[str, Dict[str, int]],
    seed: int,
) -> Tuple[int, int]:
    rng = random.Random(seed)

    away_rating = ratings[away]
    home_rating = ratings[home]

    away_lambda = expected_runs(
        away_rating["offense"],
        home_rating["pitching"],
        home_rating["defense"],
        0.0,
    )
    home_lambda = expected_runs(
        home_rating["offense"],
        away_rating["pitching"],
        away_rating["defense"],
        0.18,
    )

    away_score = poisson_sample(away_lambda, rng)
    home_score = poisson_sample(home_lambda, rng)

    # 12회까지 동점이면 무승부. 약 70%는 연장에서 승부가 난 것으로 처리.
    if away_score == home_score and rng.random() < 0.70:
        if rng.random() < 0.48:
            away_score += 1
        else:
            home_score += 1

    return away_score, home_score


def apply_result(
    season: SeasonState,
    game: ScheduledGame,
    away_score: int,
    home_score: int,
) -> None:
    if game.played:
        return

    game.played = True
    game.away_score = away_score
    game.home_score = home_score

    away_record = season.records[game.away]
    home_record = season.records[game.home]

    away_record.runs_for += away_score
    away_record.runs_against += home_score
    home_record.runs_for += home_score
    home_record.runs_against += away_score

    if away_score > home_score:
        away_record.wins += 1
        home_record.losses += 1
    elif home_score > away_score:
        home_record.wins += 1
        away_record.losses += 1
    else:
        away_record.draws += 1
        home_record.draws += 1


def simulate_date_after_user_game(
    season: SeasonState,
    user_game: ScheduledGame,
    user_score: Tuple[int, int],
) -> List[dict]:
    """
    사용자의 한 경기를 처리하고, 같은 날짜에 편성된 나머지 경기를
    모두 자동 시뮬레이션합니다.
    """
    target_date = user_game.game_date
    results = []

    apply_result(
        season,
        user_game,
        user_score[0],
        user_score[1],
    )

    results.append(
        {
            "날짜": target_date,
            "원정": user_game.away,
            "원정점수": user_score[0],
            "홈점수": user_score[1],
            "홈": user_game.home,
            "구분": "플레이어 경기",
        }
    )

    same_date_games = [
        game
        for game in season.schedule
        if game.game_date == target_date and not game.played
    ]

    for game in same_date_games:
        away_score, home_score = simulate_score(
            game.away,
            game.home,
            season.ratings,
            seed=game.game_id * 1009 + len(season.completed_dates),
        )
        apply_result(season, game, away_score, home_score)

        results.append(
            {
                "날짜": target_date,
                "원정": game.away,
                "원정점수": away_score,
                "홈점수": home_score,
                "홈": game.home,
                "구분": "자동 시뮬레이션",
            }
        )

    season.completed_dates.append(target_date)
    season.last_round_results = results
    season.current_user_game_index += 1

    if next_user_game(season) is None:
        season.season_finished = True

    return results


def standings_dataframe(season: SeasonState) -> pd.DataFrame:
    records = list(season.records.values())
    records.sort(
        key=lambda record: (
            record.winning_percentage,
            record.wins,
            record.runs_for - record.runs_against,
        ),
        reverse=True,
    )

    leader_pct = records[0].winning_percentage if records else 0.0
    rows = []

    for rank, record in enumerate(records, start=1):
        if record.wins + record.losses:
            games_behind = (
                (
                    records[0].wins - record.wins
                    + record.losses - records[0].losses
                )
                / 2
            )
        else:
            games_behind = 0.0

        rows.append(
            {
                "순위": rank,
                "팀": record.team,
                "경기": record.games,
                "승": record.wins,
                "패": record.losses,
                "무": record.draws,
                "승률": f"{record.winning_percentage:.3f}",
                "게임차": "-" if rank == 1 else f"{games_behind:.1f}",
                "득점": record.runs_for,
                "실점": record.runs_against,
            }
        )

    return pd.DataFrame(rows)


def team_schedule_dataframe(
    season: SeasonState,
    limit: int = 12,
) -> pd.DataFrame:
    team_games = [
        game
        for game in season.schedule
        if season.selected_team in (game.away, game.home)
    ]

    next_unplayed_position = next(
        (
            index
            for index, game in enumerate(team_games)
            if not game.played
        ),
        len(team_games),
    )

    start = max(0, next_unplayed_position - 3)
    selected = team_games[start:start + limit]

    rows = []
    for game in selected:
        opponent = (
            game.home
            if game.away == season.selected_team
            else game.away
        )
        location = "원정" if game.away == season.selected_team else "홈"

        if game.played:
            selected_score = (
                game.away_score
                if game.away == season.selected_team
                else game.home_score
            )
            opponent_score = (
                game.home_score
                if game.away == season.selected_team
                else game.away_score
            )

            if selected_score > opponent_score:
                result = f"승 {selected_score}:{opponent_score}"
            elif selected_score < opponent_score:
                result = f"패 {selected_score}:{opponent_score}"
            else:
                result = f"무 {selected_score}:{opponent_score}"
        else:
            result = "예정"

        rows.append(
            {
                "날짜": game.game_date,
                "구분": location,
                "상대": opponent,
                "구장": game.venue,
                "결과": result,
            }
        )

    return pd.DataFrame(rows)


def season_to_json(season: SeasonState) -> str:
    return json.dumps(
        asdict(season),
        ensure_ascii=False,
        indent=2,
    )


def season_from_json(text: str) -> SeasonState:
    raw = json.loads(text)

    schedule = [
        ScheduledGame(**game)
        for game in raw["schedule"]
    ]
    records = {
        team: TeamRecord(**record)
        for team, record in raw["records"].items()
    }

    return SeasonState(
        selected_team=raw["selected_team"],
        schedule=schedule,
        records=records,
        ratings=raw["ratings"],
        current_user_game_index=raw.get(
            "current_user_game_index", 0
        ),
        completed_dates=raw.get("completed_dates", []),
        last_round_results=raw.get("last_round_results", []),
        season_finished=raw.get("season_finished", False),
    )


def score_selector(label: str, default: int, key: str) -> int:
    return st.number_input(
        label,
        min_value=0,
        max_value=30,
        value=default,
        step=1,
        key=key,
    )


# ============================================================
# 화면
# ============================================================
st.title("⚾ KBO 시즌 시뮬레이터")
st.caption(
    "한 팀을 선택해 일정 순서대로 시즌을 진행합니다. "
    "내 경기가 끝나면 같은 날짜의 나머지 경기들이 자동으로 진행됩니다."
)

if "schedule_df" not in st.session_state:
    st.session_state.schedule_df = generate_fallback_schedule_2026()

if "season" not in st.session_state:
    st.session_state.season = None

with st.sidebar:
    st.header("시즌 설정")

    uploaded_schedule = st.file_uploader(
        "공식 일정 CSV 불러오기",
        type=["csv"],
        help="열 이름: date, away, home, venue(선택), game_id(선택)",
    )

    if uploaded_schedule is not None:
        try:
            uploaded_df = pd.read_csv(uploaded_schedule)
            st.session_state.schedule_df = validate_schedule(uploaded_df)
            st.success(
                f"일정 {len(st.session_state.schedule_df)}경기를 불러왔습니다."
            )
        except Exception as exc:
            st.error(f"일정 파일 오류: {exc}")

    selected_team = st.selectbox(
        "플레이할 팀",
        KBO_TEAMS,
        index=3,
    )

    if st.button("새 시즌 시작", use_container_width=True):
        st.session_state.season = new_season(
            selected_team,
            validate_schedule(st.session_state.schedule_df),
        )
        st.rerun()

    st.divider()
    st.subheader("저장·불러오기")

    season = st.session_state.season
    if season is not None:
        st.download_button(
            "시즌 저장 파일 다운로드",
            data=season_to_json(season),
            file_name=(
                f"{season.selected_team.replace(' ', '_')}_season.json"
            ),
            mime="application/json",
            use_container_width=True,
        )

    uploaded_save = st.file_uploader(
        "시즌 저장 파일 불러오기",
        type=["json"],
        key="save_loader",
    )

    if uploaded_save is not None:
        try:
            loaded_text = uploaded_save.read().decode("utf-8")
            st.session_state.season = season_from_json(loaded_text)
            st.success("저장된 시즌을 불러왔습니다.")
        except Exception as exc:
            st.error(f"저장 파일 오류: {exc}")

if st.session_state.season is None:
    st.subheader("시작 방법")
    st.write(
        "왼쪽에서 팀을 고른 뒤 **새 시즌 시작**을 누르세요. "
        "공식 일정 CSV를 올리지 않으면 개막 대진을 반영한 "
        "게임용 대체 일정으로 시작합니다."
    )

    preview = st.session_state.schedule_df.head(10)
    st.dataframe(preview, hide_index=True, use_container_width=True)
    st.stop()

season: SeasonState = st.session_state.season
next_game = next_user_game(season)

header_col1, header_col2, header_col3 = st.columns(3)
record = season.records[season.selected_team]

header_col1.metric("내 팀", season.selected_team)
header_col2.metric(
    "시즌 전적",
    f"{record.wins}승 {record.losses}패 {record.draws}무",
)
header_col3.metric(
    "승률",
    f"{record.winning_percentage:.3f}",
)

main_tab, standings_tab, schedule_tab, ratings_tab = st.tabs(
    ["경기 진행", "순위표", "내 팀 일정", "팀 능력치"]
)

with main_tab:
    if season.season_finished or next_game is None:
        st.success("정규시즌 일정을 모두 마쳤습니다.")
        st.dataframe(
            standings_dataframe(season),
            hide_index=True,
            use_container_width=True,
        )
    else:
        st.subheader(
            f"다음 경기 · {next_game.game_date}"
        )

        away_col, center_col, home_col = st.columns([2, 1, 2])

        with away_col:
            st.markdown(f"### {next_game.away}")
            st.caption("원정팀")

        with center_col:
            st.markdown("### VS")
            st.caption(next_game.venue)

        with home_col:
            st.markdown(f"### {next_game.home}")
            st.caption("홈팀")

        st.info(
            "현재 버전에서는 경기 결과를 자동 시뮬레이션하거나, "
            "원하는 점수를 직접 입력할 수 있습니다."
        )

        mode = st.radio(
            "내 경기 진행 방식",
            ["자동 시뮬레이션", "점수 직접 입력"],
            horizontal=True,
        )

        user_score = None

        if mode == "자동 시뮬레이션":
            preview_score = simulate_score(
                next_game.away,
                next_game.home,
                season.ratings,
                seed=next_game.game_id * 7919
                + season.current_user_game_index,
            )

            if st.button(
                "내 경기 진행 + 다른 4경기 자동 진행",
                type="primary",
                use_container_width=True,
            ):
                simulate_date_after_user_game(
                    season,
                    next_game,
                    preview_score,
                )
                st.rerun()

        else:
            score_col1, score_col2 = st.columns(2)
            with score_col1:
                away_score = score_selector(
                    f"{next_game.away} 점수",
                    4,
                    f"away_score_{next_game.game_id}",
                )
            with score_col2:
                home_score = score_selector(
                    f"{next_game.home} 점수",
                    3,
                    f"home_score_{next_game.game_id}",
                )

            if st.button(
                "결과 확정 + 다른 경기 자동 진행",
                type="primary",
                use_container_width=True,
            ):
                simulate_date_after_user_game(
                    season,
                    next_game,
                    (away_score, home_score),
                )
                st.rerun()

    if season.last_round_results:
        st.divider()
        st.subheader("직전 경기일 전체 결과")
        st.dataframe(
            pd.DataFrame(season.last_round_results),
            hide_index=True,
            use_container_width=True,
        )

with standings_tab:
    st.subheader("KBO 순위")
    st.dataframe(
        standings_dataframe(season),
        hide_index=True,
        use_container_width=True,
    )
    st.caption(
        "승률은 무승부를 제외한 승÷(승+패)로 계산합니다."
    )

with schedule_tab:
    st.subheader(f"{season.selected_team} 최근·다음 일정")
    st.dataframe(
        team_schedule_dataframe(season),
        hide_index=True,
        use_container_width=True,
    )

with ratings_tab:
    st.subheader("팀 능력치")
    st.write(
        "현재는 모든 팀이 50으로 동일합니다. "
        "나중에 실제 선수 성적을 합산해 팀 공격·투수·수비 능력치로 바꿀 수 있습니다."
    )

    rating_rows = []
    for team in KBO_TEAMS:
        rating = season.ratings[team]
        rating_rows.append(
            {
                "팀": team,
                "공격": rating["offense"],
                "투수": rating["pitching"],
                "수비": rating["defense"],
            }
        )

    st.dataframe(
        pd.DataFrame(rating_rows),
        hide_index=True,
        use_container_width=True,
    )
