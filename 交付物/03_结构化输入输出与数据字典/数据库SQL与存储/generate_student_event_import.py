"""把学生测试集的跟进事件转成可在 pgAdmin 执行的 SQL。"""

import json
from pathlib import Path

from jsonschema import Draft202012Validator, FormatChecker, ValidationError


ROOT = Path(__file__).resolve().parents[1]
TEST_DIR = ROOT / "02_学生测试集"
OUTPUT = ROOT / "outputs" / "import_student_events.sql"


def load_events():
    schema = json.loads((ROOT / "schema" / "feature.schema.json").read_text(encoding="utf-8"))
    validator = Draft202012Validator(schema, format_checker=FormatChecker())
    files = sorted(TEST_DIR.glob("*/features.jsonl"))
    if not files:
        raise ValueError(f"找不到学生测试集事件文件：{TEST_DIR}")

    events = []
    keys = set()
    for file in files:
        with file.open(encoding="utf-8-sig") as stream:
            for line_number, line in enumerate(stream, 1):
                if not line.strip():
                    continue
                try:
                    event = json.loads(line)
                    validator.validate(event)
                except (ValueError, ValidationError) as error:
                    raise ValueError(f"{file}:{line_number}：{error}") from error
                key = (event["case_id"], event["seq"])
                if key in keys:
                    raise ValueError(f"{file}:{line_number}：重复事件 {key}")
                keys.add(key)
                events.append(event)

    if not events:
        raise ValueError("学生测试集没有可导入的事件")
    return events


def build_sql(events):
    payload = json.dumps(events, ensure_ascii=False, allow_nan=False)
    delimiter = "$events$"
    while delimiter in payload:
        delimiter = delimiter[:-1] + "_$"

    return f"""-- 先在 sales_agent_dev 执行 001_opportunity_events.sql。
WITH inserted AS (
    INSERT INTO public.opportunity_events (
        case_id, seq, after_visit, event_date, stage_before, stage_after,
        stage_changed, changes, new_facts, cadence
    )
    SELECT case_id, seq, after_visit, "date", stage_before, stage_after,
           stage_changed, changes, new_facts, cadence
    FROM jsonb_to_recordset({delimiter}
{payload}
{delimiter}::jsonb) AS event (
        case_id text, seq integer, after_visit integer, "date" date,
        stage_before text, stage_after text, stage_changed boolean,
        changes jsonb, new_facts jsonb, cadence jsonb
    )
    ON CONFLICT (case_id, seq) DO NOTHING
    RETURNING case_id
)
SELECT {len(events)} AS source_rows, count(*) AS inserted_rows,
       {len(events)} - count(*) AS skipped_rows
FROM inserted;
"""


if __name__ == "__main__":
    events = load_events()
    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT.write_text(build_sql(events), encoding="utf-8")
    print(f"已生成 {len(events)} 条事件的导入 SQL：{OUTPUT}")
