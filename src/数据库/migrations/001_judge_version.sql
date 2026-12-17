-- 给 risk_snapshots 加判定版本：同一案例的多次判定可以并存，只追加不删除。
-- 由 tests/e2e/case_e2e.py 在每次运行前幂等执行。
ALTER TABLE public.risk_snapshots
    ADD COLUMN IF NOT EXISTS judge_version text NOT NULL DEFAULT 'kernel_v1';

CREATE INDEX IF NOT EXISTS risk_snapshots_version_idx
    ON public.risk_snapshots (case_id, seq, judge_version, snapshot_id DESC);
