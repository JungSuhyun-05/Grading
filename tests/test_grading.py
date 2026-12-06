import pandas as pd

from app import calculate_grades, load_input_file


def test_attendance_score_boundaries_and_forced_failures():
    frame = pd.DataFrame(
        {
            "sid": ["1", "2", "3", "4", "5", "6"],
            "name": ["가", "나", "다", "라", "마", "바"],
            "dept": ["x"] * 6,
            "mid": [40] * 6,
            "fin": [40] * 6,
            "absent": [1, 2, 3, 4, 5, 6],
            "hw": [10, 10, 10, 10, 10, 10],
        }
    )
    result = calculate_grades(frame)
    assert result["att"].tolist() == [10, 8, 8, 6, 6, 0]
    assert result.iloc[-1]["grade"] == "F"
    assert result.iloc[-1]["total"] == 90


def test_grade_cutoffs_enforce_cumulative_percentile_caps():
    n = 100
    frame = pd.DataFrame(
        {
            "sid": [f"{i:03}" for i in range(n)],
            "name": [f"학생{i}" for i in range(n)],
            "dept": ["x"] * n,
            "mid": list(reversed(range(n))),
            "fin": [0] * n,
            "absent": [0] * n,
            "hw": [10] * n,
        }
    )
    result = calculate_grades(frame)
    counts = result["grade"].value_counts()
    assert counts.get("A", 0) <= 30
    assert counts.get("A", 0) + counts.get("B", 0) <= 70
    assert counts.get("A", 0) + counts.get("B", 0) + counts.get("C", 0) <= 95
    assert result.sort_values("total", ascending=False)["rank"].tolist() == list(range(1, n + 1))


def test_csv_and_excel_loader_preserves_student_identifier(tmp_path):
    csv_path = tmp_path / "students.csv"
    csv_path.write_text(
        "sid,name,dept,mid,fin,absent,hw\n001,홍길동,정보,30,35,1,8\n",
        encoding="utf-8-sig",
    )
    loaded = load_input_file(csv_path)
    assert loaded.loc[0, "sid"] == "001"
    assert loaded.loc[0, "name"] == "홍길동"
