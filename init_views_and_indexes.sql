-- =============================================================================
-- INF 202 — BoardGames DB Studio
-- Non-destructive Views & Secondary Indexes for webapp/data/BoardGames_Verified.db
-- Preserves all 6 normalized tables and raw_data completely untouched.
-- =============================================================================

-- 1. Views (Rubric requirement: reusable SQL abstractions)
CREATE VIEW IF NOT EXISTS v_game_profiles AS
SELECT
    g.game_id,
    g.name,
    g.year_published,
    g.min_players,
    g.max_players,
    g.play_time,
    g.min_age,
    m.users_rated,
    m.rating_average,
    m.bgg_rank,
    m.complexity_average,
    m.owned_users,
    (
        SELECT GROUP_CONCAT(d.domain_name, ', ')
        FROM game_domains gd
        JOIN domains d ON d.domain_id = gd.domain_id
        WHERE gd.game_id = g.game_id
    ) AS domains_list,
    (
        SELECT GROUP_CONCAT(mech.mechanic_name, ', ')
        FROM game_mechanics gm
        JOIN mechanics mech ON mech.mechanic_id = gm.mechanic_id
        WHERE gm.game_id = g.game_id
    ) AS mechanics_list
FROM games g
JOIN game_metrics m ON m.game_id = g.game_id;

CREATE VIEW IF NOT EXISTS v_domain_summary AS
SELECT
    d.domain_id,
    d.domain_name,
    COUNT(gd.game_id) AS game_count,
    ROUND(AVG(m.rating_average), 3) AS avg_rating,
    ROUND(AVG(m.complexity_average), 3) AS avg_complexity,
    SUM(m.users_rated) AS total_votes,
    ROUND(AVG(m.owned_users), 1) AS avg_owned
FROM domains d
LEFT JOIN game_domains gd ON gd.domain_id = d.domain_id
LEFT JOIN game_metrics m ON m.game_id = gd.game_id
GROUP BY d.domain_id, d.domain_name;

-- 2. Secondary Indexes (Speed up correlated subqueries, joins, filters & sorting)
CREATE INDEX IF NOT EXISTS idx_game_domains_domain_id ON game_domains(domain_id, game_id);
CREATE INDEX IF NOT EXISTS idx_game_mechanics_mechanic_id ON game_mechanics(mechanic_id, game_id);
CREATE INDEX IF NOT EXISTS idx_game_metrics_bgg_rank ON game_metrics(bgg_rank);
CREATE INDEX IF NOT EXISTS idx_game_metrics_rating ON game_metrics(rating_average DESC);
CREATE INDEX IF NOT EXISTS idx_game_metrics_owned ON game_metrics(owned_users DESC);
CREATE INDEX IF NOT EXISTS idx_games_name ON games(name COLLATE NOCASE);
CREATE INDEX IF NOT EXISTS idx_games_year_playtime ON games(year_published, play_time);
