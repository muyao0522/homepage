-- 每条预测引用实际使用的风险快照。同一快照可保留多次预测。
CREATE TABLE IF NOT EXISTS public.outcome_predictions (
    prediction_id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    snapshot_id bigint NOT NULL REFERENCES public.risk_snapshots (snapshot_id),
    pred_outcome text NOT NULL
        CHECK (pred_outcome IN ('赢单', '丢单', '停滞', '暂停', '延期')),
    prob_win numeric NOT NULL CHECK (prob_win BETWEEN 0 AND 1),
    -- 保存判断依据、模型来源等可选字段。
    details jsonb NOT NULL DEFAULT '{}'::jsonb
        CHECK (jsonb_typeof(details) = 'object'),
    created_at timestamptz NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS outcome_predictions_snapshot_idx
    ON public.outcome_predictions (snapshot_id, prediction_id DESC);
