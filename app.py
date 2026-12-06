from __future__ import annotations

import sqlite3
from pathlib import Path

import pandas as pd
import streamlit as st

BASE_DIR = Path(__file__).resolve().parent
DATA_DIR = BASE_DIR / "data"
DEFAULT_INPUT = DATA_DIR / "scr.csv"
DB_PATH = BASE_DIR / "stat2030.db"
REQUIRED_COLUMNS = ["sid", "name", "dept", "mid", "fin", "absent", "hw"]
DB_COLUMNS = REQUIRED_COLUMNS + ["att", "total", "rank", "grade"]


def load_input_file(path: str | Path) -> pd.DataFrame:
    """Load CSV or Excel data while preserving student IDs such as 00123."""
    source = Path(path)
    suffix = source.suffix.lower()
    if suffix in {".xlsx", ".xlsm", ".xls"}:
        frame = pd.read_excel(source, dtype={"sid": "string"})
    elif suffix in {".csv", ".txt"}:
        frame = pd.read_csv(source, dtype={"sid": "string"}, encoding="utf-8-sig")
    else:
        raise ValueError("지원하지 않는 파일 형식입니다. CSV 또는 Excel 파일을 사용하세요.")

    frame.columns = [str(column).strip().lower() for column in frame.columns]
    missing = [column for column in REQUIRED_COLUMNS if column not in frame.columns]
    if missing:
        raise ValueError(f"필수 컬럼이 없습니다: {', '.join(missing)}")
    frame = frame[REQUIRED_COLUMNS].copy()
    frame["sid"] = frame["sid"].astype("string").str.strip()
    frame["name"] = frame["name"].astype("string").str.strip()
    frame["dept"] = frame["dept"].fillna("").astype(str).str.strip()
    for column in ["mid", "fin", "absent", "hw"]:
        frame[column] = pd.to_numeric(frame[column], errors="raise")
    if frame[REQUIRED_COLUMNS].isna().any().any():
        raise ValueError("필수 데이터에 빈 값이 있습니다.")
    if frame["sid"].duplicated().any():
        raise ValueError("학번(sid)은 중복될 수 없습니다.")
    if not frame["mid"].between(0, 40).all() or not frame["fin"].between(0, 40).all():
        raise ValueError("mid와 fin 점수는 각각 0~40 범위여야 합니다.")
    if not frame["hw"].between(0, 10).all():
        raise ValueError("hw 점수는 0~10 범위여야 합니다.")
    if (frame["absent"] < 0).any():
        raise ValueError("결석 횟수(absent)는 음수일 수 없습니다.")
    if not (frame["absent"] % 1 == 0).all():
        raise ValueError("결석 횟수(absent)는 정수여야 합니다.")
    frame["absent"] = frame["absent"].astype(int)
    return frame


def calculate_grades(frame: pd.DataFrame) -> pd.DataFrame:
    """Calculate attendance, total, competition rank and capped percentile grades."""
    result = frame.copy()
    result["att"] = result["absent"].map(
        lambda count: 10 if count <= 1 else 8 if count <= 3 else 6 if count <= 5 else 0
    )
    result["total"] = result["mid"] + result["fin"] + result["att"] + result["hw"]
    result["rank"] = result["total"].rank(method="min", ascending=False).astype(int)
    result["grade"] = "F"
    if result.empty:
        return result

    # Use stable score ordering and ordinal cutoffs, so ties never exceed grade caps.
    ordered = result.sort_values("total", ascending=False, kind="stable").index
    size = len(result)
    for place, index in enumerate(ordered, start=1):
        percentile = place / size
        if percentile <= 0.30:
            result.at[index, "grade"] = "A"
        elif percentile <= 0.70:
            result.at[index, "grade"] = "B"
        elif percentile <= 0.95:
            result.at[index, "grade"] = "C"
        else:
            result.at[index, "grade"] = "F"
    forced_fail = (result["att"] == 0) | (result["hw"] == 0)
    result.loc[forced_fail, "grade"] = "F"
    return result


def initialize_database(db_path: str | Path = DB_PATH) -> None:
    """Create the SQLite database and grades table, even when no source file exists."""
    with sqlite3.connect(db_path) as connection:
        connection.execute(
            """CREATE TABLE IF NOT EXISTS grades (
                sid TEXT PRIMARY KEY,
                name TEXT NOT NULL,
                dept TEXT NOT NULL,
                mid REAL NOT NULL,
                fin REAL NOT NULL,
                absent INTEGER NOT NULL,
                hw REAL NOT NULL,
                att INTEGER NOT NULL,
                total REAL NOT NULL,
                rank INTEGER NOT NULL,
                grade TEXT NOT NULL CHECK (grade IN ('A', 'B', 'C', 'F'))
            )"""
        )
        connection.commit()


def save_grades(frame: pd.DataFrame, db_path: str | Path = DB_PATH) -> None:
    initialize_database(db_path)
    with sqlite3.connect(db_path) as connection:
        frame[DB_COLUMNS].to_sql("grades", connection, if_exists="replace", index=False)


def load_grades(db_path: str | Path = DB_PATH) -> pd.DataFrame:
    initialize_database(db_path)
    with sqlite3.connect(db_path) as connection:
        return pd.read_sql_query("SELECT * FROM grades", connection)


def initialize_from_file(input_path: str | Path = DEFAULT_INPUT, db_path: str | Path = DB_PATH) -> None:
    """Create schema and import the source once if the grades table is empty."""
    initialize_database(db_path)
    with sqlite3.connect(db_path) as connection:
        count = connection.execute("SELECT COUNT(*) FROM grades").fetchone()[0]
    source = Path(input_path)
    if count == 0 and source.is_file():
        save_grades(calculate_grades(load_input_file(source)), db_path)


def encouragement(grade: str) -> str:
    return {
        "A": "훌륭한 성과예요! 꾸준히 노력한 결과를 마음껏 칭찬하고, 다음 목표에도 자신 있게 도전해 보세요.",
        "B": "좋은 결과를 만들었어요. 지금의 페이스를 이어가면 더 큰 성장도 충분히 가능해요!",
        "C": "한 학기 동안 수고 많았어요. 이번 결과를 바탕으로 다음에는 한 걸음 더 나아가 봅시다.",
        "F": "결과가 아쉽더라도 여러분의 가능성이 사라지는 건 아니에요. 잠시 쉬어 가며 다시 도전해 봐요. 응원할게요!",
    }[grade]


def show_app() -> None:
    st.set_page_config(page_title="성적 조회", page_icon="📘", layout="wide")
    st.title("📘 성적 조회 시스템")
    initialize_from_file()
    grades = load_grades()

    if not grades.empty:
        left, right = st.columns(2)
        with left:
            st.subheader("등급별 학생 수")
            grade_counts = grades["grade"].value_counts().reindex(["A", "B", "C", "F"], fill_value=0)
            st.bar_chart(grade_counts.rename_axis("등급").to_frame("학생 수"))
        with right:
            st.subheader("총점 분포")
            histogram = pd.cut(grades["total"], bins=10, include_lowest=True).value_counts().sort_index()
            histogram.index = histogram.index.astype(str)
            st.bar_chart(histogram.rename_axis("총점 구간").to_frame("학생 수"))
    else:
        st.info("조회할 성적 데이터가 없습니다. data/scr.csv에 데이터를 넣고 앱을 다시 실행하세요.")

    if "lookup_result" not in st.session_state:
        st.subheader("학생 성적 조회")
        with st.form("student_lookup"):
            sid = st.text_input("학번", key="sid_input")
            name = st.text_input("이름", key="name_input")
            submitted = st.form_submit_button("조회")
        if submitted:
            if not sid.strip() or not name.strip():
                st.error("학번과 이름을 모두 입력해 주세요.")
            else:
                matches = grades[(grades["sid"].astype(str).str.strip() == sid.strip()) & (grades["name"].astype(str).str.strip() == name.strip())]
                if matches.empty:
                    st.error("입력한 학번과 이름에 해당하는 학생을 찾을 수 없습니다.")
                else:
                    st.session_state["lookup_result"] = matches.iloc[0].to_dict()
                    st.rerun()
    else:
        student = st.session_state["lookup_result"]
        st.subheader("조회 결과")
        labels = [
            ("학번", "sid"), ("이름", "name"), ("중간", "mid"), ("기말", "fin"),
            ("출석", "att"), ("과제", "hw"), ("총점", "total"), ("순위", "rank"), ("등급", "grade"),
        ]
        cols = st.columns(3)
        for index, (label, key) in enumerate(labels):
            value = student[key]
            if key in {"mid", "fin", "hw", "total"}:
                value = f"{float(value):g}"
            cols[index % 3].metric(label, value)
        st.success(encouragement(str(student["grade"])))
        if st.button("조회 완료", type="primary"):
            st.session_state.pop("lookup_result", None)
            st.session_state.pop("sid_input", None)
            st.session_state.pop("name_input", None)
            st.rerun()


if __name__ == "__main__":
    show_app()
