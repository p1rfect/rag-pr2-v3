-- Show the best supporting passage for each evaluation question.
SELECT q.id, q.question, hit.source_file, hit.locator, hit.body
FROM demo_questions AS q
CROSS JOIN LATERAL (
    SELECT * FROM search_chunks(q.question, q.embedding, 'staff') LIMIT 1
) AS hit ORDER BY q.id;

-- Each question has exactly one gold passage; an empty result counts as a miss.
WITH positions AS (
    SELECT m.mode, q.id, min(s.ordinality) FILTER (WHERE s.chunk_id = q.expected) AS pos
    FROM (VALUES ('lexical'), ('dense'), ('hybrid')) AS m(mode)
    CROSS JOIN demo_questions AS q
    LEFT JOIN LATERAL search_chunks(q.question, q.embedding, 'staff', m.mode)
        WITH ORDINALITY AS s ON true
    GROUP BY m.mode, q.id
)
SELECT mode, count(*) AS questions,
       round(avg(CASE WHEN pos <= 3 THEN 1.0 ELSE 0 END), 3) AS recall_at_3,
       round(avg(coalesce(1.0 / pos, 0)), 3) AS mrr_at_5
FROM positions GROUP BY mode ORDER BY mode;

-- The same question is visible to both groups; the restricted row is visible only to finance.
WITH private_chunk AS (SELECT body, embedding FROM chunks WHERE audience = 'finance')
SELECT role_name, EXISTS (
    SELECT 1 FROM private_chunk AS p,
    LATERAL search_chunks(p.body, p.embedding, role_name) AS h
    WHERE h.source_file = 'finance.docx'
) AS sees_finance_instruction
FROM (VALUES ('staff'), ('finance')) AS roles(role_name);
