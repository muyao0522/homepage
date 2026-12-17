CREATE TABLE IF NOT EXISTS public.opportunities (
    case_id text PRIMARY KEY,
    display_name text NOT NULL CHECK (char_length(display_name) BETWEEN 1 AND 120),
    customer text NOT NULL DEFAULT '' CHECK (char_length(customer) <= 120),
    created_at timestamptz NOT NULL DEFAULT now()
);
