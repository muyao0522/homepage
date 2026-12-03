-- 同一条跟进事件可对应多次风险诊断，每次保留独立的快照 ID。
CREATE TABLE IF NOT EXISTS public.risk_snapshots (
    snapshot_id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    case_id text NOT NULL,
    seq integer NOT NULL,
    snapshot jsonb NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now(),
    FOREIGN KEY (case_id, seq)
        REFERENCES public.opportunity_events (case_id, seq),
    CHECK (jsonb_typeof(snapshot) = 'object'),
    CHECK ((snapshot->'case_id') IS NOT DISTINCT FROM to_jsonb(case_id)),
    CHECK ((snapshot->'seq') IS NOT DISTINCT FROM to_jsonb(seq)),
    CHECK (jsonb_typeof(snapshot->'context'->'stage') IS NOT DISTINCT FROM 'string'),
    CHECK (jsonb_typeof(snapshot->'risks') IS NOT DISTINCT FROM 'object'),
    CHECK ((snapshot->'risks') ?& ARRAY[
        'budget', 'decision_chain', 'competition', 'timeline', 'relationship'
    ])
);

CREATE INDEX IF NOT EXISTS risk_snapshots_event_idx
    ON public.risk_snapshots (case_id, seq, snapshot_id DESC);
