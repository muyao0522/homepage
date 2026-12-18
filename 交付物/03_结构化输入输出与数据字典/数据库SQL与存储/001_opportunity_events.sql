-- 一行对应 features.jsonl 中的一条商机跟进事件。
CREATE TABLE IF NOT EXISTS opportunity_events (
    case_id text NOT NULL,
    seq integer NOT NULL CHECK (seq >= 1),
    after_visit integer NOT NULL CHECK (after_visit >= 1),
    event_date date NOT NULL,
    stage_before text NOT NULL,
    stage_after text NOT NULL,
    stage_changed boolean NOT NULL,
    changes jsonb NOT NULL CHECK (jsonb_typeof(changes) = 'array'),
    new_facts jsonb NOT NULL CHECK (jsonb_typeof(new_facts) = 'array'),
    cadence jsonb NOT NULL CHECK (jsonb_typeof(cadence) = 'object'),
    -- 两个字段一起定位商机的某次跟进，也供后续风险快照引用。
    PRIMARY KEY (case_id, seq)
);

COMMENT ON COLUMN opportunity_events.event_date IS '对应 feature.schema.json 的 date 字段';
