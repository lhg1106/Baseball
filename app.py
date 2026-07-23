import random
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple

import pandas as pd
import streamlit as st


# ============================================================
# 1. 기본 설정
# ============================================================
st.set_page_config(
    page_title="KBO 경기 시뮬레이터",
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

# 실제 성적을 넣기 전 사용하는 중립 능력치입니다.
# 모든 팀이 같은 조건에서 시작합니다.
DEFAULT_BATTER_RATING = {
    "contact": 50,      # 콘택트
    "power": 50,        # 장타력
    "discipline": 50,   # 선구안
    "speed": 50,        # 주력
}

DEFAULT_PITCHER_RATING = {
    "stuff": 50,        # 구위
    "control": 50,      # 제구
    "stamina": 80,      # 체력
}


# ============================================================
# 2. 데이터 클래스
# ============================================================
@dataclass
class Batter:
    name: str
    team: str
    contact: int = 50
    power: int = 50
    discipline: int = 50
    speed: int = 50

    plate_appearances: int = 0
    at_bats: int = 0
    hits: int = 0
    doubles: int = 0
    triples: int = 0
    home_runs: int = 0
    walks: int = 0
    strikeouts: int = 0
    runs: int = 0
    rbi: int = 0

    @property
    def average(self) -> float:
        return self.hits / self.at_bats if self.at_bats else 0.0


@dataclass
class Pitcher:
    name: str
    team: str
    stuff: int = 50
    control: int = 50
    stamina: int = 80

    batters_faced: int = 0
    outs_recorded: int = 0
    hits_allowed: int = 0
    walks_allowed: int = 0
    strikeouts: int = 0
    runs_allowed: int = 0

    @property
    def innings_pitched(self) -> str:
        return f"{self.outs_recorded // 3}.{self.outs_recorded % 3}"


@dataclass
class Team:
    name: str
    lineup: List[Batter]
    pitcher: Pitcher
    batting_index: int = 0
    score: int = 0
    inning_runs: List[int] = field(default_factory=list)


@dataclass
class GameState:
    away: Team
    home: Team
    inning: int = 1
    half: str = "초"
    outs: int = 0
    bases: List[Optional[Batter]] = field(
        default_factory=lambda: [None, None, None]
    )
    game_over: bool = False
    log: List[str] = field(default_factory=list)


# ============================================================
# 3. 팀 생성 및 향후 실제 데이터 연동
# ============================================================
def create_placeholder_team(team_name: str) -> Team:
    """
    현재는 임시 선수로 팀을 생성합니다.
    향후 players.csv를 읽는 함수로 교체할 수 있습니다.
    """
    lineup = [
        Batter(
            name=f"{team_name.split()[0]} 타자 {i}",
            team=team_name,
            **DEFAULT_BATTER_RATING,
        )
        for i in range(1, 10)
    ]

    pitcher = Pitcher(
        name=f"{team_name.split()[0]} 선발투수",
        team=team_name,
        **DEFAULT_PITCHER_RATING,
    )

    return Team(name=team_name, lineup=lineup, pitcher=pitcher)


def load_teams_from_csv(csv_file: str = "players.csv") -> Dict[str, Team]:
    """
    향후 실제 성적 연동용 함수입니다.

    players.csv 예시 열:
    team,name,role,batting_order,contact,power,discipline,speed,stuff,control,stamina

    파일이 존재하지 않으면 임시 선수 데이터를 반환합니다.
    """
    try:
        df = pd.read_csv(csv_file)
    except FileNotFoundError:
        return {name: create_placeholder_team(name) for name in KBO_TEAMS}

    teams: Dict[str, Team] = {}

    for team_name in KBO_TEAMS:
        team_df = df[df["team"] == team_name]

        batter_df = (
            team_df[team_df["role"] == "batter"]
            .sort_values("batting_order")
            .head(9)
        )

        pitcher_df = team_df[team_df["role"] == "pitcher"].head(1)

        if len(batter_df) < 9 or pitcher_df.empty:
            teams[team_name] = create_placeholder_team(team_name)
            continue

        lineup = []
        for _, row in batter_df.iterrows():
            lineup.append(
                Batter(
                    name=str(row["name"]),
                    team=team_name,
                    contact=int(row.get("contact", 50)),
                    power=int(row.get("power", 50)),
                    discipline=int(row.get("discipline", 50)),
                    speed=int(row.get("speed", 50)),
                )
            )

        p = pitcher_df.iloc[0]
        pitcher = Pitcher(
            name=str(p["name"]),
            team=team_name,
            stuff=int(p.get("stuff", 50)),
            control=int(p.get("control", 50)),
            stamina=int(p.get("stamina", 80)),
        )

        teams[team_name] = Team(
            name=team_name,
            lineup=lineup,
            pitcher=pitcher,
        )

    return teams


# ============================================================
# 4. 타석 결과 확률
# ============================================================
RESULT_LABELS = {
    "BB": "볼넷",
    "SO": "삼진",
    "OUT": "범타",
    "1B": "안타",
    "2B": "2루타",
    "3B": "3루타",
    "HR": "홈런",
}


def clamp(value: float, low: float, high: float) -> float:
    return max(low, min(value, high))


def calculate_event_weights(
    batter: Batter,
    pitcher: Pitcher,
) -> Dict[str, float]:
    """
    임시 능력치 기반 확률 모델입니다.

    실제 성적 연동 시:
    - contact: 타율, 삼진율
    - power: ISO, 장타율, 홈런율
    - discipline: 볼넷율, 출루율
    - speed: 3루타율, 주루 지표
    - stuff: 탈삼진율, 피안타율
    - control: 볼넷 허용률
    등에 맞춰 계산식을 수정할 수 있습니다.
    """
    contact_edge = (batter.contact - pitcher.stuff) / 100
    power_edge = (batter.power - pitcher.stuff) / 100
    discipline_edge = (batter.discipline - pitcher.control) / 100

    weights = {
        "BB": clamp(0.080 + 0.055 * discipline_edge, 0.035, 0.160),
        "SO": clamp(0.190 - 0.090 * contact_edge, 0.080, 0.320),
        "1B": clamp(0.155 + 0.080 * contact_edge, 0.080, 0.240),
        "2B": clamp(0.047 + 0.030 * power_edge, 0.018, 0.090),
        "3B": clamp(0.005 + (batter.speed - 50) * 0.00008, 0.001, 0.015),
        "HR": clamp(0.030 + 0.035 * power_edge, 0.008, 0.085),
    }

    weights["OUT"] = max(0.20, 1.0 - sum(weights.values()))
    return weights


def choose_plate_appearance_result(
    batter: Batter,
    pitcher: Pitcher,
) -> str:
    weights = calculate_event_weights(batter, pitcher)
    events = list(weights.keys())
    probabilities = list(weights.values())
    return random.choices(events, weights=probabilities, k=1)[0]


# ============================================================
# 5. 주자 진루와 득점 처리
# ============================================================
def score_runner(
    game: GameState,
    batting_team: Team,
    runner: Batter,
    batter: Batter,
) -> None:
    batting_team.score += 1
    batting_team.inning_runs[-1] += 1
    runner.runs += 1
    batter.rbi += 1
    batting_team.pitcher  # 타입 힌트용 참조


def advance_on_walk(
    game: GameState,
    batting_team: Team,
    batter: Batter,
) -> int:
    scored = 0
    first, second, third = game.bases

    if first is not None and second is not None and third is not None:
        score_runner(game, batting_team, third, batter)
        scored += 1

    if first is not None and second is not None:
        game.bases[2] = second
    elif third is None:
        game.bases[2] = third

    if first is not None:
        game.bases[1] = first

    game.bases[0] = batter
    return scored


def advance_runners(
    game: GameState,
    batting_team: Team,
    batter: Batter,
    bases_gained: int,
) -> int:
    scored = 0
    old_bases = game.bases[:]
    game.bases = [None, None, None]

    # 기존 주자를 3루 주자부터 처리합니다.
    for base_index in range(2, -1, -1):
        runner = old_bases[base_index]
        if runner is None:
            continue

        destination = base_index + bases_gained

        # 단타에서는 주력에 따라 2루 주자의 홈 쇄도,
        # 1루 주자의 3루 진루가 가능하도록 간단히 구현합니다.
        if bases_gained == 1:
            if base_index == 1 and random.random() < 0.55 + runner.speed / 500:
                destination = 3
            elif base_index == 0 and random.random() < 0.25 + runner.speed / 500:
                destination = 2

        if destination >= 3:
            score_runner(game, batting_team, runner, batter)
            scored += 1
        else:
            game.bases[destination] = runner

    if bases_gained >= 4:
        score_runner(game, batting_team, batter, batter)
        scored += 1
    else:
        game.bases[bases_gained - 1] = batter

    return scored


# ============================================================
# 6. 경기 진행
# ============================================================
def current_teams(game: GameState) -> Tuple[Team, Team]:
    if game.half == "초":
        return game.away, game.home
    return game.home, game.away


def ensure_inning_column(team: Team, inning: int) -> None:
    while len(team.inning_runs) < inning:
        team.inning_runs.append(0)


def record_log(game: GameState, message: str) -> None:
    game.log.append(message)
    if len(game.log) > 200:
        game.log = game.log[-200:]


def play_plate_appearance(game: GameState) -> None:
    if game.game_over:
        return

    batting_team, fielding_team = current_teams(game)
    ensure_inning_column(batting_team, game.inning)
    ensure_inning_column(fielding_team, game.inning)

    batter = batting_team.lineup[batting_team.batting_index]
    pitcher = fielding_team.pitcher

    batting_team.batting_index = (
        batting_team.batting_index + 1
    ) % len(batting_team.lineup)

    result = choose_plate_appearance_result(batter, pitcher)

    batter.plate_appearances += 1
    pitcher.batters_faced += 1

    scored = 0

    if result == "BB":
        batter.walks += 1
        pitcher.walks_allowed += 1
        scored = advance_on_walk(game, batting_team, batter)

    elif result == "SO":
        batter.at_bats += 1
        batter.strikeouts += 1
        pitcher.strikeouts += 1
        pitcher.outs_recorded += 1
        game.outs += 1

    elif result == "OUT":
        batter.at_bats += 1

        # 1루 주자가 있고 2아웃 미만이면 낮은 확률로 병살
        if (
            game.bases[0] is not None
            and game.outs < 2
            and random.random() < 0.12
        ):
            game.bases[0] = None
            game.outs += 2
            pitcher.outs_recorded += 2
            result_text = "병살타"
        else:
            game.outs += 1
            pitcher.outs_recorded += 1
            result_text = "범타"

        record_log(
            game,
            f"{game.inning}회{game.half} | {batter.name}: {result_text}",
        )
        check_walkoff_or_change_inning(game)
        return

    else:
        batter.at_bats += 1
        batter.hits += 1
        pitcher.hits_allowed += 1

        bases_gained = {
            "1B": 1,
            "2B": 2,
            "3B": 3,
            "HR": 4,
        }[result]

        if result == "2B":
            batter.doubles += 1
        elif result == "3B":
            batter.triples += 1
        elif result == "HR":
            batter.home_runs += 1

        scored = advance_runners(
            game,
            batting_team,
            batter,
            bases_gained,
        )

    if scored:
        pitcher.runs_allowed += scored

    record_log(
        game,
        (
            f"{game.inning}회{game.half} | {batter.name}: "
            f"{RESULT_LABELS[result]}"
            + (f" · {scored}득점" if scored else "")
        ),
    )

    check_walkoff_or_change_inning(game)


def check_walkoff_or_change_inning(game: GameState) -> None:
    # 9회말 이후 홈팀이 앞서면 즉시 끝내기
    if (
        game.inning >= 9
        and game.half == "말"
        and game.home.score > game.away.score
    ):
        game.game_over = True
        record_log(game, "경기 종료: 홈팀 끝내기 승리")
        return

    if game.outs < 3:
        return

    game.outs = 0
    game.bases = [None, None, None]

    if game.half == "초":
        # 9회초 종료 시 이미 홈팀이 앞서면 9회말 생략
        if game.inning >= 9 and game.home.score > game.away.score:
            game.game_over = True
            record_log(game, "경기 종료: 홈팀 승리")
            return

        game.half = "말"
    else:
        # 9회말 이후 동점이 아니면 종료, 동점이면 연장
        if game.inning >= 9 and game.home.score != game.away.score:
            game.game_over = True
            record_log(game, "경기 종료")
            return

        game.inning += 1
        game.half = "초"

        # 무한 연장 방지: 12회 종료 시 무승부
        if game.inning > 12:
            game.game_over = True
            record_log(game, "12회 종료: 무승부")


def play_half_inning(game: GameState) -> None:
    start_inning = game.inning
    start_half = game.half

    safety = 0
    while (
        not game.game_over
        and game.inning == start_inning
        and game.half == start_half
        and safety < 100
    ):
        play_plate_appearance(game)
        safety += 1


def play_full_game(game: GameState) -> None:
    safety = 0
    while not game.game_over and safety < 1000:
        play_plate_appearance(game)
        safety += 1


# ============================================================
# 7. 화면 표시
# ============================================================
def bases_text(bases: List[Optional[Batter]]) -> str:
    labels = []
    if bases[0] is not None:
        labels.append("1루")
    if bases[1] is not None:
        labels.append("2루")
    if bases[2] is not None:
        labels.append("3루")
    return " · ".join(labels) if labels else "주자 없음"


def scoreboard_dataframe(game: GameState) -> pd.DataFrame:
    max_innings = max(
        game.inning,
        len(game.away.inning_runs),
        len(game.home.inning_runs),
        9,
    )

    columns = [str(i) for i in range(1, max_innings + 1)]

    away_runs = game.away.inning_runs + [""] * (
        max_innings - len(game.away.inning_runs)
    )
    home_runs = game.home.inning_runs + [""] * (
        max_innings - len(game.home.inning_runs)
    )

    data = {
        "팀": [game.away.name, game.home.name],
        **{
            inning: [away_runs[i], home_runs[i]]
            for i, inning in enumerate(columns)
        },
        "R": [game.away.score, game.home.score],
    }

    return pd.DataFrame(data)


def lineup_dataframe(team: Team) -> pd.DataFrame:
    return pd.DataFrame(
        [
            {
                "타순": index,
                "선수": batter.name,
                "타수": batter.at_bats,
                "안타": batter.hits,
                "2루타": batter.doubles,
                "3루타": batter.triples,
                "홈런": batter.home_runs,
                "볼넷": batter.walks,
                "삼진": batter.strikeouts,
                "타점": batter.rbi,
                "타율": f"{batter.average:.3f}",
            }
            for index, batter in enumerate(team.lineup, start=1)
        ]
    )


def reset_game(away_name: str, home_name: str) -> None:
    teams = load_teams_from_csv()
    st.session_state.game = GameState(
        away=teams[away_name],
        home=teams[home_name],
    )


st.title("⚾ KBO 경기 시뮬레이터")
st.caption(
    "현재는 10개 구단에 동일한 임시 능력치를 적용한 프로토타입입니다. "
    "향후 실제 성적 기반 선수 데이터로 교체할 수 있습니다."
)

with st.sidebar:
    st.header("경기 설정")

    away_name = st.selectbox(
        "원정팀",
        KBO_TEAMS,
        index=3,
    )

    available_home_teams = [
        team for team in KBO_TEAMS if team != away_name
    ]

    home_name = st.selectbox(
        "홈팀",
        available_home_teams,
        index=0,
    )

    if st.button("새 경기 시작", use_container_width=True):
        reset_game(away_name, home_name)
        st.rerun()

    st.divider()
    st.subheader("데이터 연동")
    st.write(
        "`players.csv`를 프로젝트 폴더에 추가하면 "
        "선수명과 능력치를 불러옵니다."
    )

if "game" not in st.session_state:
    reset_game(away_name, home_name)

game: GameState = st.session_state.game

st.subheader(f"{game.away.name} vs {game.home.name}")
st.dataframe(
    scoreboard_dataframe(game),
    hide_index=True,
    use_container_width=True,
)

status_col1, status_col2, status_col3, status_col4 = st.columns(4)
status_col1.metric("이닝", f"{game.inning}회 {game.half}")
status_col2.metric("아웃", game.outs)
status_col3.metric("주자", bases_text(game.bases))
status_col4.metric(
    "점수",
    f"{game.away.score} : {game.home.score}",
)

batting_team, fielding_team = current_teams(game)
current_batter = batting_team.lineup[batting_team.batting_index]

st.info(
    f"타자: **{current_batter.name}**　|　"
    f"투수: **{fielding_team.pitcher.name}**"
)

button_col1, button_col2, button_col3 = st.columns(3)

with button_col1:
    if st.button(
        "한 타석 진행",
        disabled=game.game_over,
        use_container_width=True,
    ):
        play_plate_appearance(game)
        st.rerun()

with button_col2:
    if st.button(
        "반 이닝 진행",
        disabled=game.game_over,
        use_container_width=True,
    ):
        play_half_inning(game)
        st.rerun()

with button_col3:
    if st.button(
        "경기 끝까지 진행",
        disabled=game.game_over,
        use_container_width=True,
    ):
        play_full_game(game)
        st.rerun()

if game.game_over:
    if game.away.score > game.home.score:
        st.success(
            f"경기 종료 — {game.away.name} "
            f"{game.away.score}:{game.home.score} 승리"
        )
    elif game.home.score > game.away.score:
        st.success(
            f"경기 종료 — {game.home.name} "
            f"{game.home.score}:{game.away.score} 승리"
        )
    else:
        st.warning(
            f"경기 종료 — {game.away.score}:{game.home.score} 무승부"
        )

tab1, tab2, tab3 = st.tabs(
    ["중계 기록", "원정팀 기록", "홈팀 기록"]
)

with tab1:
    if game.log:
        for message in reversed(game.log[-30:]):
            st.write(message)
    else:
        st.write("경기를 시작하면 타석 결과가 표시됩니다.")

with tab2:
    st.dataframe(
        lineup_dataframe(game.away),
        hide_index=True,
        use_container_width=True,
    )
    st.write(
        f"선발투수: {game.away.pitcher.name} | "
        f"{game.away.pitcher.innings_pitched}이닝 | "
        f"{game.away.pitcher.strikeouts}K | "
        f"{game.away.pitcher.runs_allowed}실점"
    )

with tab3:
    st.dataframe(
        lineup_dataframe(game.home),
        hide_index=True,
        use_container_width=True,
    )
    st.write(
        f"선발투수: {game.home.pitcher.name} | "
        f"{game.home.pitcher.innings_pitched}이닝 | "
        f"{game.home.pitcher.strikeouts}K | "
        f"{game.home.pitcher.runs_allowed}실점"
    )
