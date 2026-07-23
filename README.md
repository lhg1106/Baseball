# KBO Streamlit 경기 시뮬레이터

KBO 10개 구단을 선택해 1경기를 시뮬레이션하는 Streamlit 앱입니다.

## 현재 기능

- KBO 10개 구단 선택
- 한 타석, 반 이닝, 경기 전체 진행
- 9이닝 및 최대 12회 연장
- 안타, 장타, 홈런, 볼넷, 삼진, 범타, 병살
- 주자 진루와 득점
- 이닝별 점수판
- 타자 및 투수 경기 기록
- `players.csv`를 통한 향후 실제 능력치 연동 구조

## 실행

```bash
pip install -r requirements.txt
streamlit run app.py
```

## Streamlit Community Cloud 배포

1. GitHub에 새 저장소를 만듭니다.
2. `app.py`, `requirements.txt`, `players.csv`를 업로드합니다.
3. Streamlit Community Cloud에서 저장소와 `app.py`를 선택합니다.
4. Deploy를 누릅니다.

## players.csv 형식

```csv
team,name,role,batting_order,contact,power,discipline,speed,stuff,control,stamina
두산 베어스,타자 이름,batter,1,50,50,50,50,,,
두산 베어스,투수 이름,pitcher,, , , , ,50,50,80
```

타자는 한 팀당 타순 1~9번이 필요하고, 투수는 최소 1명이 필요합니다.
데이터가 부족한 팀은 자동으로 임시 선수 명단을 사용합니다.

## 실제 기록을 능력치로 바꾸는 다음 단계

- 타자 contact: 타율, 삼진율
- 타자 power: ISO, 장타율, 홈런율
- 타자 discipline: 출루율, 볼넷율
- 타자 speed: 도루 성공률, 3루타율
- 투수 stuff: 탈삼진율, 피안타율
- 투수 control: 볼넷 허용률
- 투수 stamina: 경기당 투구 이닝

실제 기록의 범위가 서로 다르므로 백분위 또는 표준점수로 20~80 혹은 0~100 능력치로 변환하는 방식이 적합합니다.
