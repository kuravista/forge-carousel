-- Carousel Forge — Database schema
CREATE DATABASE carousel_forge;
\c carousel_forge;

CREATE TABLE jobs (
    id SERIAL PRIMARY KEY,
    topic TEXT NOT NULL,
    provider TEXT NOT NULL DEFAULT 'gemini',
    config JSONB,
    caption TEXT,
    visual_style TEXT,
    color_palette JSONB DEFAULT '[]',
    slide_count INT DEFAULT 5,
    slides JSONB DEFAULT '[]'::jsonb,
    status TEXT NOT NULL DEFAULT 'pending',
    error TEXT,
    attempt INT DEFAULT 0,
    webhook_url TEXT,
    webhook_sent BOOLEAN DEFAULT false,
    created_at TIMESTAMPTZ DEFAULT NOW(),
    completed_at TIMESTAMPTZ,
    started_at TIMESTAMPTZ
);

CREATE INDEX idx_jobs_status ON jobs(status);
CREATE INDEX idx_jobs_created ON jobs(created_at DESC);

GRANT ALL ON ALL TABLES IN SCHEMA public TO cryptospike;
GRANT ALL ON ALL SEQUENCES IN SCHEMA public TO cryptospike;
