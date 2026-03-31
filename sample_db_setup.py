import json
import sqlite3

DB_PATH = "sample.sqlite"

conn = sqlite3.connect(DB_PATH)
cur = conn.cursor()

cur.executescript(
    """
    DROP TABLE IF EXISTS developers;
    DROP TABLE IF EXISTS tasks;
    DROP TABLE IF EXISTS dependencies;
    DROP TABLE IF EXISTS task_history;

    CREATE TABLE developers (
        developer_id INTEGER PRIMARY KEY,
        skills_vector TEXT,
        experience_years REAL,
        quality_score REAL,
        delay_ratio REAL,
        commit_count INTEGER,
        avg_hours_per_day REAL
    );

    CREATE TABLE tasks (
        task_id INTEGER PRIMARY KEY,
        required_skills TEXT,
        estimated_hours REAL
    );

    CREATE TABLE dependencies (
        parent_task_id INTEGER,
        child_task_id INTEGER
    );

    CREATE TABLE task_history (
        task_id INTEGER,
        actual_hours REAL
    );
    """
)

developers = [
    (1, ["python", "sql", "api"], 4.0, 0.86, 0.12, 240, 6.5),
    (2, ["react", "js", "css"], 2.5, 0.78, 0.18, 150, 6.0),
    (3, ["python", "ml", "numpy"], 5.5, 0.90, 0.08, 300, 7.0),
]

for d in developers:
    cur.execute(
        "INSERT INTO developers VALUES (?, ?, ?, ?, ?, ?, ?)",
        (d[0], json.dumps(d[1]), d[2], d[3], d[4], d[5], d[6]),
    )

tasks = [
    (101, ["python", "sql"], 20.0),
    (102, ["react", "css"], 14.0),
    (103, ["python", "ml"], 30.0),
    (104, ["api"], 10.0),
]

for t in tasks:
    cur.execute("INSERT INTO tasks VALUES (?, ?, ?)", (t[0], json.dumps(t[1]), t[2]))

deps = [
    (101, 103),  # 101 -> 103
    (102, 104),  # 102 -> 104
]
cur.executemany("INSERT INTO dependencies VALUES (?, ?)", deps)

history = [
    (101, 18.0),
    (101, 22.0),
    (101, 20.5),
    (101, 19.5),
    (103, 33.0),
    (103, 29.0),
    (103, 31.0),
    (103, 30.0),
]
cur.executemany("INSERT INTO task_history VALUES (?, ?)", history)

conn.commit()
conn.close()
print(f"Created {DB_PATH}")
