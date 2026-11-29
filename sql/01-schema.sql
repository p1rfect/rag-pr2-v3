CREATE EXTENSION IF NOT EXISTS vector;

CREATE TABLE chunks (
    id text PRIMARY KEY,
    source_file text NOT NULL,
    title text NOT NULL,
    version integer NOT NULL,
    sha256 text NOT NULL,
    locator text NOT NULL,
    audience text NOT NULL CHECK (audience IN ('staff', 'finance')),
    body text NOT NULL,
    embedding vector(384) NOT NULL,
    lexemes tsvector GENERATED ALWAYS AS (to_tsvector('russian', body)) STORED
);
CREATE INDEX chunks_hnsw ON chunks USING hnsw (embedding vector_cosine_ops);
CREATE INDEX chunks_fts ON chunks USING gin (lexemes);

CREATE TABLE demo_questions (
    id integer PRIMARY KEY,
    question text NOT NULL,
    expected text NOT NULL,
    embedding vector(384) NOT NULL
);

-- The caller supplies the employee's group from the trusted identity service.
CREATE FUNCTION search_chunks(q text, v vector, employee_group text, mode text DEFAULT 'hybrid')
RETURNS TABLE (chunk_id text, source_file text, locator text, body text, score numeric)
LANGUAGE sql STABLE AS $$
    WITH dense_candidates AS (
        SELECT c.id, c.embedding <=> v AS distance
        FROM chunks AS c
        WHERE c.audience IN ('staff', employee_group) AND mode IN ('dense', 'hybrid')
        ORDER BY c.embedding <=> v LIMIT 20
    ), dense AS (
        SELECT id, row_number() OVER (ORDER BY distance, id) AS pos FROM dense_candidates
    ), lexical_candidates AS (
        SELECT c.id, ts_rank_cd(c.lexemes, websearch_to_tsquery('russian', q)) AS relevance
        FROM chunks AS c
        WHERE c.audience IN ('staff', employee_group) AND mode IN ('lexical', 'hybrid')
          AND c.lexemes @@ websearch_to_tsquery('russian', q)
        ORDER BY relevance DESC, c.id LIMIT 20
    ), lexical AS (
        SELECT id, row_number() OVER (ORDER BY relevance DESC, id) AS pos FROM lexical_candidates
    ), ranks AS (
        SELECT * FROM dense UNION ALL SELECT * FROM lexical
    ), fused AS (
        SELECT id, sum(1.0 / (60 + pos)) AS score FROM ranks GROUP BY id
    )
    SELECT c.id, c.source_file, c.locator, c.body, f.score
    FROM fused AS f JOIN chunks AS c ON c.id = f.id
    ORDER BY f.score DESC, c.id LIMIT 5;
$$;
