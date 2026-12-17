-- 策略报告关联本次预测，通过预测记录追溯输入的风险快照。
CREATE TABLE IF NOT EXISTS public.strategy_reports (
    strategy_id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    prediction_id bigint NOT NULL REFERENCES public.outcome_predictions (prediction_id),
    report jsonb NOT NULL CHECK (jsonb_typeof(report) = 'object'),
    created_at timestamptz NOT NULL DEFAULT now(),
    CHECK (jsonb_typeof(report->'strategies') IS NOT DISTINCT FROM 'array')
);

CREATE INDEX IF NOT EXISTS strategy_reports_prediction_idx
    ON public.strategy_reports (prediction_id, strategy_id DESC);
