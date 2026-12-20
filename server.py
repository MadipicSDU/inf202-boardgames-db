#!/usr/bin/env python3
"""
INF 202 — BoardGames DB Studio (Full-Stack SQLite Backend)
Pure Python 3 standard library server (zero external dependencies).
Connects live to webapp/data/BoardGames_Final.db with PRAGMA foreign_keys = ON.
"""

from __future__ import annotations

import argparse
import json
import mimetypes
import os
import pathlib
import re
import sqlite3
import threading
import time
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any

BASE_DIR = pathlib.Path(__file__).resolve().parent
DB_PATH = pathlib.Path(os.environ.get("DB_PATH", str(BASE_DIR / "data" / "BoardGames_Final.db")))
PUBLIC_DIR = BASE_DIR / "public"
DB_WRITE_LOCK = threading.Lock()

CORE_TABLES = [
    "raw_data",
    "games",
    "game_metrics",
    "mechanics",
    "game_mechanics",
    "domains",
    "game_domains",
]
SAMPLE_ALLOWLIST = set(CORE_TABLES + ["v_game_profile", "v_label_stats", "v_complexity_band"])

SORT_MAP = {
    "bgg_rank_asc": "COALESCE(m.bgg_rank, 9999999) ASC, g.game_id ASC",
    "rating_desc": "COALESCE(m.rating_average, -1) DESC, COALESCE(m.users_rated, 0) DESC, g.game_id ASC",
    "owned_desc": "COALESCE(m.owned_users, -1) DESC, COALESCE(m.bgg_rank, 9999999) ASC",
    "users_rated_desc": "COALESCE(m.users_rated, -1) DESC, COALESCE(m.bgg_rank, 9999999) ASC",
    "complexity_desc": "COALESCE(m.complexity_average, -1) DESC, COALESCE(m.bgg_rank, 9999999) ASC",
    "year_desc": "COALESCE(g.year_published, -9999) DESC, COALESCE(m.bgg_rank, 9999999) ASC",
    "name_asc": "g.name COLLATE NOCASE ASC, g.game_id ASC",
}

# -----------------------------------------------------------------------------
# Curated SQL & Relational Algebra Lab Catalog (Participant 2 + Joins/Views)
# -----------------------------------------------------------------------------
SQL_LAB_QUERIES: list[dict[str, Any]] = [
    {
        "id": "Q1",
        "category": "Subqueries",
        "title": "Q1 — Nested Non-Correlated Subqueries",
        "owner": "Participant 2",
        "expected_rows": 1852,
        "ra": "σ[rating > avg(R) ∧ owned > avg(O) ∧ complexity > avg(C)](games ⋈ game_metrics)",
        "purpose": "Finds games beating global catalog averages in rating (6.404), ownership (1,408.5), and complexity (2.034). Each inner AVG executes once independently.",
        "sql": """SELECT
    g.game_id,
    g.name,
    g.year_published,
    m.rating_average,
    m.complexity_average,
    m.owned_users,
    m.bgg_rank
FROM games g
JOIN game_metrics m ON g.game_id = m.game_id
WHERE m.rating_average > (SELECT AVG(rating_average) FROM game_metrics)
  AND m.owned_users > (SELECT AVG(owned_users) FROM game_metrics)
  AND m.complexity_average > (SELECT AVG(complexity_average) FROM game_metrics)
ORDER BY m.bgg_rank ASC;""",
    },
    {
        "id": "Q2a",
        "category": "Subqueries",
        "title": "Q2a — Correlated Subquery (= MAX per Domain)",
        "owner": "Participant 2",
        "expected_rows": 9,
        "ra": "π[domain, game_id, name, rating](σ[rating = MAX_d(rating)](domains ⋈ game_domains ⋈ games ⋈ game_metrics))",
        "purpose": "Returns the highest-rated game(s) inside each of the 8 domains (9 rows because Thematic Games has an 8.99 tie). Re-evaluates per domain row.",
        "sql": """SELECT
    d.domain_name,
    g.game_id,
    g.name,
    m.rating_average,
    m.users_rated,
    m.bgg_rank
FROM domains d
JOIN game_domains gd ON d.domain_id = gd.domain_id
JOIN games g ON gd.game_id = g.game_id
JOIN game_metrics m ON g.game_id = m.game_id
WHERE m.rating_average = (
    SELECT MAX(m2.rating_average)
    FROM game_domains gd2
    JOIN game_metrics m2 ON gd2.game_id = m2.game_id
    WHERE gd2.domain_id = d.domain_id
)
ORDER BY m.rating_average DESC, d.domain_name ASC;""",
    },
    {
        "id": "Q2b",
        "category": "Subqueries",
        "title": "Q2b — Correlated Subquery (≥ Domain AVG + 1.5)",
        "owner": "Participant 2",
        "expected_rows": 28,
        "ra": "σ[votes ≥ 5000 ∧ rating ≥ AVG_d(rating) + 1.5](domains ⋈ game_domains ⋈ games ⋈ game_metrics)",
        "purpose": "Identifies widely rated titles (≥ 5,000 votes) outperforming their own domain's mean rating by at least 1.50 points.",
        "sql": """SELECT
    d.domain_name,
    g.game_id,
    g.name,
    m.rating_average,
    ROUND((
        SELECT AVG(m2.rating_average)
        FROM game_domains gd2
        JOIN game_metrics m2 ON gd2.game_id = m2.game_id
        WHERE gd2.domain_id = d.domain_id
    ), 2) AS domain_avg_rating,
    m.users_rated,
    m.bgg_rank
FROM domains d
JOIN game_domains gd ON d.domain_id = gd.domain_id
JOIN games g ON gd.game_id = g.game_id
JOIN game_metrics m ON g.game_id = m.game_id
WHERE m.users_rated >= 5000
  AND m.rating_average >= (
      SELECT AVG(m2.rating_average) + 1.5
      FROM game_domains gd2
      JOIN game_metrics m2 ON gd2.game_id = m2.game_id
      WHERE gd2.domain_id = d.domain_id
  )
ORDER BY (m.rating_average - domain_avg_rating) DESC, m.bgg_rank ASC;""",
    },
    {
        "id": "Q3",
        "category": "EXISTS / IN",
        "title": "Q3 — EXISTS (Solo-Capable Strategy ≥ 8.0)",
        "owner": "Participant 2",
        "expected_rows": 41,
        "ra": "σ[rating ≥ 8.0](G ⋈ M) ⋉ Strategy ⋉ Solo",
        "purpose": "Semi-join using two EXISTS predicates to avoid duplicate rows from M:N tables without needing DISTINCT.",
        "sql": """SELECT
    g.game_id,
    g.name,
    g.year_published,
    m.rating_average,
    m.bgg_rank
FROM games g
JOIN game_metrics m ON g.game_id = m.game_id
WHERE m.rating_average >= 8.0
  AND EXISTS (
      SELECT 1
      FROM game_domains gd
      JOIN domains d ON gd.domain_id = d.domain_id
      WHERE gd.game_id = g.game_id
        AND d.domain_name = 'Strategy Games'
  )
  AND EXISTS (
      SELECT 1
      FROM game_mechanics gm
      JOIN mechanics mech ON gm.mechanic_id = mech.mechanic_id
      WHERE gm.game_id = g.game_id
        AND mech.mechanic_name = 'Solo / Solitaire Game'
  )
ORDER BY m.bgg_rank ASC;""",
    },
    {
        "id": "Q4a",
        "category": "EXISTS / IN",
        "title": "Q4a — NOT EXISTS (Top Games Without Dice Rolling)",
        "owner": "Participant 2",
        "expected_rows": 39,
        "ra": "σ[rating ≥ 8.0 ∧ votes ≥ 5000](G ⋈ M) ▷ DiceRolling",
        "purpose": "Anti-join isolating acclaimed popular games (≥ 8.0, ≥ 5,000 votes) that do not use the 'Dice Rolling' mechanic.",
        "sql": """SELECT
    g.game_id,
    g.name,
    m.rating_average,
    m.users_rated,
    m.bgg_rank
FROM games g
JOIN game_metrics m ON g.game_id = m.game_id
WHERE m.rating_average >= 8.0
  AND m.users_rated >= 5000
  AND NOT EXISTS (
      SELECT 1
      FROM game_mechanics gm
      JOIN mechanics mech ON gm.mechanic_id = mech.mechanic_id
      WHERE gm.game_id = g.game_id
        AND mech.mechanic_name = 'Dice Rolling'
  )
ORDER BY m.bgg_rank ASC;""",
    },
    {
        "id": "Q4b",
        "category": "EXISTS / IN",
        "title": "Q4b — NOT EXISTS (Unclassified Catalog Audit)",
        "owner": "Participant 2",
        "expected_rows": 1,
        "ra": "|games ▷ game_mechanics|, |games ▷ game_domains|",
        "purpose": "Verifies exact optional M:N gaps: 1,582 games have no mechanics and 10,143 games have no domains.",
        "sql": """SELECT
    (SELECT COUNT(*) FROM games g
     WHERE NOT EXISTS (SELECT 1 FROM game_mechanics gm WHERE gm.game_id = g.game_id)) AS games_without_mechanics,
    (SELECT COUNT(*) FROM games g
     WHERE NOT EXISTS (SELECT 1 FROM game_domains gd WHERE gd.game_id = g.game_id)) AS games_without_domains;""",
    },
    {
        "id": "Q5",
        "category": "EXISTS / IN",
        "title": "Q5 — IN (Quick, Top-Rated Family / Party Games)",
        "owner": "Participant 2",
        "expected_rows": 29,
        "ra": "σ[play_time ≤ 30 ∧ rating ≥ 7.5 ∧ domain ∈ {'Family Games','Party Games'}](G ⋈ M)",
        "purpose": "Set membership query returning 29 fast-playing (≤ 30 min), well-rated (≥ 7.5) Family or Party games.",
        "sql": """SELECT
    g.game_id,
    g.name,
    g.play_time,
    m.rating_average,
    m.bgg_rank
FROM games g
JOIN game_metrics m ON g.game_id = m.game_id
WHERE g.play_time <= 30
  AND m.rating_average >= 7.5
  AND g.game_id IN (
      SELECT gd.game_id
      FROM game_domains gd
      JOIN domains d ON gd.domain_id = d.domain_id
      WHERE d.domain_name IN ('Family Games', 'Party Games')
  )
ORDER BY m.bgg_rank ASC;""",
    },
    {
        "id": "Q6",
        "category": "EXISTS / IN",
        "title": "Q6 — NULL-Safe NOT IN (Top-50 Outside War/Thematic)",
        "owner": "Participant 2",
        "expected_rows": 32,
        "ra": "π[game_id,name,rank,rating](σ[rank ≤ 50](G ⋈ M)) − Wargames − Thematic",
        "purpose": "Demonstrates SQLite three-valued logic guard (AND gd.game_id IS NOT NULL) so NOT IN never silently collapses to 0 rows.",
        "sql": """SELECT
    g.game_id,
    g.name,
    m.bgg_rank,
    m.rating_average
FROM games g
JOIN game_metrics m ON g.game_id = m.game_id
WHERE m.bgg_rank <= 50
  AND g.game_id NOT IN (
      SELECT gd.game_id
      FROM game_domains gd
      JOIN domains d ON gd.domain_id = d.domain_id
      WHERE d.domain_name IN ('Wargames', 'Thematic Games')
        AND gd.game_id IS NOT NULL
  )
ORDER BY m.bgg_rank ASC;""",
    },
    {
        "id": "Q7a",
        "category": "Set Operations",
        "title": "Q7a — UNION (Top-20 Rank ∪ Top-20 Owned)",
        "owner": "Participant 2",
        "expected_rows": 37,
        "ra": "π[game_id,name,rank,owned](Top20_Rank) ∪ π[game_id,name,rank,owned](Top20_Owned)",
        "purpose": "Set union deduplicates the 3 games appearing in both Top-20 BGG Rank and Top-20 Owned Users (Terraforming Mars, Scythe, 7 Wonders Duel).",
        "sql": """SELECT g.game_id, g.name, m.bgg_rank, m.owned_users
FROM games g
JOIN game_metrics m ON g.game_id = m.game_id
WHERE m.bgg_rank <= 20
UNION
SELECT g.game_id, g.name, m.bgg_rank, m.owned_users
FROM (
    SELECT g2.game_id, g2.name, m2.bgg_rank, m2.owned_users
    FROM games g2
    JOIN game_metrics m2 ON g2.game_id = m2.game_id
    WHERE m2.owned_users IS NOT NULL
    ORDER BY m2.owned_users DESC
    LIMIT 20
) g
JOIN game_metrics m ON g.game_id = m.game_id
ORDER BY bgg_rank ASC;""",
    },
    {
        "id": "Q7b",
        "category": "Set Operations",
        "title": "Q7b — UNION ALL (Bag Union Preserving 40 Rows)",
        "owner": "Participant 2",
        "expected_rows": 40,
        "ra": "Top20_Rank ⊎ Top20_Owned (bag union, keeps duplicates)",
        "purpose": "Contrasts SQL UNION ALL (40 rows with source labels) against deduplicated UNION (37 rows).",
        "sql": """SELECT 'Top 20 BGG Rank' AS source_list, g.game_id, g.name, m.bgg_rank, m.owned_users
FROM games g
JOIN game_metrics m ON g.game_id = m.game_id
WHERE m.bgg_rank <= 20
UNION ALL
SELECT 'Top 20 Owned Users' AS source_list, g2.game_id, g2.name, m2.bgg_rank, m2.owned_users
FROM (
    SELECT game_id
    FROM game_metrics
    WHERE owned_users IS NOT NULL
    ORDER BY owned_users DESC
    LIMIT 20
) top_owned
JOIN games g2 ON top_owned.game_id = g2.game_id
JOIN game_metrics m2 ON g2.game_id = m2.game_id
ORDER BY bgg_rank ASC, source_list ASC;""",
    },
    {
        "id": "Q8",
        "category": "Set Operations",
        "title": "Q8 — INTERSECT (Strategy ∩ Thematic Hybrids)",
        "owner": "Participant 2",
        "expected_rows": 224,
        "ra": "π[game_id,name,rank,rating](Strategy) ∩ π[game_id,name,rank,rating](Thematic)",
        "purpose": "Returns 224 hybrid board games classified under both Strategy Games and Thematic Games.",
        "sql": """SELECT g.game_id, g.name, m.bgg_rank, m.rating_average
FROM games g
JOIN game_metrics m ON g.game_id = m.game_id
JOIN game_domains gd ON g.game_id = gd.game_id
JOIN domains d ON gd.domain_id = d.domain_id
WHERE d.domain_name = 'Strategy Games'
INTERSECT
SELECT g.game_id, g.name, m.bgg_rank, m.rating_average
FROM games g
JOIN game_metrics m ON g.game_id = m.game_id
JOIN game_domains gd ON g.game_id = gd.game_id
JOIN domains d ON gd.domain_id = d.domain_id
WHERE d.domain_name = 'Thematic Games'
ORDER BY bgg_rank ASC;""",
    },
    {
        "id": "Q9",
        "category": "Set Operations",
        "title": "Q9 — EXCEPT (Strategy − Dice Rolling)",
        "owner": "Participant 2",
        "expected_rows": 1758,
        "ra": "π[game_id,name,rank,rating](Strategy) − π[game_id,name,rank,rating](DiceRolling)",
        "purpose": "Set difference: out of 2,205 Strategy Games, removes the 447 that use Dice Rolling, leaving 1,758 non-dice Strategy titles.",
        "sql": """SELECT g.game_id, g.name, m.bgg_rank, m.rating_average
FROM games g
JOIN game_metrics m ON g.game_id = m.game_id
JOIN game_domains gd ON g.game_id = gd.game_id
JOIN domains d ON gd.domain_id = d.domain_id
WHERE d.domain_name = 'Strategy Games'
EXCEPT
SELECT g.game_id, g.name, m.bgg_rank, m.rating_average
FROM games g
JOIN game_metrics m ON g.game_id = m.game_id
JOIN game_mechanics gm ON g.game_id = gm.game_id
JOIN mechanics mech ON gm.mechanic_id = mech.mechanic_id
WHERE mech.mechanic_name = 'Dice Rolling'
ORDER BY bgg_rank ASC;""",
    },
    {
        "id": "Q10a_min",
        "category": "ANY / ALL",
        "title": "Q10a (MIN) — > ANY Equivalent (Abstract > Top-10 Party)",
        "owner": "Participant 2",
        "expected_rows": 71,
        "ra": "x > ANY(S) ⇔ x > MIN(S)  [S = Top-10 Party Games, min = 7.40]",
        "purpose": "SQLite does not support > ANY syntax directly. Using MIN() returns the exact same 71 Abstract Games rated above Telestrations (7.40).",
        "sql": """SELECT g.game_id, g.name, m.rating_average, m.bgg_rank
FROM games g
JOIN game_metrics m ON g.game_id = m.game_id
JOIN game_domains gd ON g.game_id = gd.game_id
JOIN domains d ON gd.domain_id = d.domain_id
WHERE d.domain_name = 'Abstract Games'
  AND m.rating_average > (
      SELECT MIN(rating_average)
      FROM (
          SELECT m2.rating_average
          FROM game_metrics m2
          JOIN game_domains gd2 ON m2.game_id = gd2.game_id
          JOIN domains d2 ON gd2.domain_id = d2.domain_id
          WHERE d2.domain_name = 'Party Games'
          ORDER BY m2.bgg_rank ASC
          LIMIT 10
      )
  )
ORDER BY m.bgg_rank ASC;""",
    },
    {
        "id": "Q10a_exists",
        "category": "ANY / ALL",
        "title": "Q10a (EXISTS) — > ANY Equivalent via EXISTS",
        "owner": "Participant 2",
        "expected_rows": 71,
        "ra": "x > ANY(S) ⇔ ∃s ∈ S (x > s)",
        "purpose": "Second equivalent formulation for SQLite > ANY; returns identical 71 rows to the MIN() form.",
        "sql": """SELECT g.game_id, g.name, m.rating_average, m.bgg_rank
FROM games g
JOIN game_metrics m ON g.game_id = m.game_id
JOIN game_domains gd ON g.game_id = gd.game_id
JOIN domains d ON gd.domain_id = d.domain_id
WHERE d.domain_name = 'Abstract Games'
  AND EXISTS (
      SELECT 1
      FROM (
          SELECT m2.rating_average
          FROM game_metrics m2
          JOIN game_domains gd2 ON m2.game_id = gd2.game_id
          JOIN domains d2 ON gd2.domain_id = d2.domain_id
          WHERE d2.domain_name = 'Party Games'
          ORDER BY m2.bgg_rank ASC
          LIMIT 10
      ) top_party
      WHERE m.rating_average > top_party.rating_average
  )
ORDER BY m.bgg_rank ASC;""",
    },
    {
        "id": "Q10b_max",
        "category": "ANY / ALL",
        "title": "Q10b (MAX) — > ALL Equivalent (> Every Children's Game)",
        "owner": "Participant 2",
        "expected_rows": 112,
        "ra": "x > ALL(S) ⇔ x > MAX(S)  [S = Children's Games, max = 8.68]",
        "purpose": "SQLite does not support > ALL syntax directly. Using MAX() isolates all 112 games rated strictly above RPGQuest (8.68).",
        "sql": """SELECT g.game_id, g.name, m.rating_average, m.users_rated, m.bgg_rank
FROM games g
JOIN game_metrics m ON g.game_id = m.game_id
WHERE m.rating_average > (
    SELECT MAX(m2.rating_average)
    FROM game_metrics m2
    JOIN game_domains gd2 ON m2.game_id = gd2.game_id
    JOIN domains d2 ON gd2.domain_id = d2.domain_id
    WHERE d2.domain_name = 'Children''s Games'
)
ORDER BY m.bgg_rank ASC;""",
    },
    {
        "id": "Q10b_not_exists",
        "category": "ANY / ALL",
        "title": "Q10b (NOT EXISTS) — > ALL Equivalent via CTE",
        "owner": "Participant 2",
        "expected_rows": 112,
        "ra": "x > ALL(S) ⇔ ¬∃s ∈ S (s ≥ x)",
        "purpose": "Quantifier-negation formulation for SQLite > ALL; returns identical 112 rows to the MAX() form.",
        "sql": """WITH childrens_ratings AS (
    SELECT m2.rating_average
    FROM game_metrics m2
    JOIN game_domains gd2 ON m2.game_id = gd2.game_id
    JOIN domains d2 ON gd2.domain_id = d2.domain_id
    WHERE d2.domain_name = 'Children''s Games'
)
SELECT g.game_id, g.name, m.rating_average, m.users_rated, m.bgg_rank
FROM games g
JOIN game_metrics m ON g.game_id = m.game_id
WHERE NOT EXISTS (
    SELECT 1
    FROM childrens_ratings c
    WHERE c.rating_average >= m.rating_average
)
ORDER BY m.bgg_rank ASC;""",
    },
    {
        "id": "Q11a",
        "category": "ANY / ALL",
        "title": "Q11a — Relational Division (Double NOT EXISTS)",
        "owner": "Participant 2",
        "expected_rows": 6,
        "ra": "π[game_id,mechanic_id](game_mechanics) ÷ π[mechanic_id](σ[mech ∈ S₃](mechanics))",
        "purpose": "Finds games implementing ALL 3 mechanics: Cooperative Game, Deck Construction, and Hand Management.",
        "sql": """SELECT g.game_id, g.name, m.rating_average, m.bgg_rank
FROM games g
JOIN game_metrics m ON g.game_id = m.game_id
WHERE NOT EXISTS (
    SELECT mech.mechanic_id
    FROM mechanics mech
    WHERE mech.mechanic_name IN ('Cooperative Game', 'Deck Construction', 'Hand Management')
      AND NOT EXISTS (
          SELECT 1
          FROM game_mechanics gm
          WHERE gm.game_id = g.game_id
            AND gm.mechanic_id = mech.mechanic_id
      )
)
ORDER BY m.bgg_rank ASC;""",
    },
    {
        "id": "Q11b",
        "category": "ANY / ALL",
        "title": "Q11b — Relational Division (GROUP BY / HAVING)",
        "owner": "Participant 2",
        "expected_rows": 6,
        "ra": "σ[cnt = |S₃|](γ[game_id; COUNT(DISTINCT mechanic_id)→cnt](game_mechanics ⋈ S₃))",
        "purpose": "Aggregate alternative to Double NOT EXISTS for Relational Division; confirms the same 6 games.",
        "sql": """SELECT g.game_id, g.name, m.rating_average, m.bgg_rank
FROM games g
JOIN game_metrics m ON g.game_id = m.game_id
JOIN game_mechanics gm ON g.game_id = gm.game_id
JOIN mechanics mech ON gm.mechanic_id = mech.mechanic_id
WHERE mech.mechanic_name IN ('Cooperative Game', 'Deck Construction', 'Hand Management')
GROUP BY g.game_id, g.name, m.rating_average, m.bgg_rank
HAVING COUNT(DISTINCT mech.mechanic_id) = (
    SELECT COUNT(*)
    FROM mechanics
    WHERE mechanic_name IN ('Cooperative Game', 'Deck Construction', 'Hand Management')
)
ORDER BY m.bgg_rank ASC;""",
    },
    # 8 Relational Algebra Operators (RA1 - RA8)
    {
        "id": "RA1",
        "category": "Relational Algebra",
        "title": "RA1 — Selection (σ): Recent Quick Games",
        "owner": "Participant 2",
        "expected_rows": 221,
        "ra": "σ_(year_published ≥ 2020 ∧ play_time ≤ 30)(games)",
        "purpose": "Horizontal row filtering for games published in 2020+ playable in 30 minutes or less.",
        "sql": """SELECT game_id, name, year_published, min_players, max_players, play_time, min_age
FROM games
WHERE year_published >= 2020
  AND play_time <= 30
ORDER BY year_published DESC, play_time ASC, game_id ASC;""",
    },
    {
        "id": "RA2",
        "category": "Relational Algebra",
        "title": "RA2 — Projection (π): Distinct Min Ages",
        "owner": "Participant 2",
        "expected_rows": 20,
        "ra": "π_(min_age)(σ_(min_age IS NOT NULL)(games))",
        "purpose": "Vertical column extraction with implicit set deduplication (SELECT DISTINCT in SQL).",
        "sql": """SELECT DISTINCT min_age
FROM games
WHERE min_age IS NOT NULL
ORDER BY min_age ASC;""",
    },
    {
        "id": "RA3",
        "category": "Relational Algebra",
        "title": "RA3 — Union (∪): Top-20 Rank ∪ Top-20 Owned IDs",
        "owner": "Participant 2",
        "expected_rows": 37,
        "ra": "π_(game_id)(Top20_Rank) ∪ π_(game_id)(Top20_Owned)",
        "purpose": "Pure set union over union-compatible game_id projections (37 distinct IDs).",
        "sql": """SELECT game_id FROM game_metrics WHERE bgg_rank <= 20
UNION
SELECT game_id FROM (
    SELECT game_id FROM game_metrics WHERE owned_users IS NOT NULL ORDER BY owned_users DESC LIMIT 20
)
ORDER BY game_id ASC;""",
    },
    {
        "id": "RA4",
        "category": "Relational Algebra",
        "title": "RA4 — Intersection (∩): Strategy ∩ Thematic IDs",
        "owner": "Participant 2",
        "expected_rows": 224,
        "ra": "π_(game_id)(Strategy) ∩ π_(game_id)(Thematic)",
        "purpose": "Pure set intersection identifying 224 games belonging to both Strategy and Thematic domains.",
        "sql": """SELECT gd.game_id
FROM game_domains gd
JOIN domains d ON gd.domain_id = d.domain_id
WHERE d.domain_name = 'Strategy Games'
INTERSECT
SELECT gd.game_id
FROM game_domains gd
JOIN domains d ON gd.domain_id = d.domain_id
WHERE d.domain_name = 'Thematic Games'
ORDER BY game_id ASC;""",
    },
    {
        "id": "RA5",
        "category": "Relational Algebra",
        "title": "RA5 — Difference (−): Strategy − Dice Rolling IDs",
        "owner": "Participant 2",
        "expected_rows": 1758,
        "ra": "π_(game_id)(Strategy) − π_(game_id)(DiceRolling)",
        "purpose": "Pure set difference removing Dice Rolling games from Strategy Games.",
        "sql": """SELECT gd.game_id
FROM game_domains gd
JOIN domains d ON gd.domain_id = d.domain_id
WHERE d.domain_name = 'Strategy Games'
EXCEPT
SELECT gm.game_id
FROM game_mechanics gm
JOIN mechanics mech ON gm.mechanic_id = mech.mechanic_id
WHERE mech.mechanic_name = 'Dice Rolling'
ORDER BY game_id ASC;""",
    },
    {
        "id": "RA6",
        "category": "Relational Algebra",
        "title": "RA6 — Cartesian Product (×): Domains × 3 Mechanics",
        "owner": "Participant 2",
        "expected_rows": 24,
        "ra": "domains × σ_(mechanic_name ∈ {'Dice Rolling','Hand Management','Set Collection'})(mechanics)",
        "purpose": "Cross-product pairing all 8 domains with 3 core mechanics (8 × 3 = 24 pairs).",
        "sql": """SELECT
    d.domain_id,
    d.domain_name,
    m.mechanic_id,
    m.mechanic_name
FROM domains d
CROSS JOIN (
    SELECT mechanic_id, mechanic_name
    FROM mechanics
    WHERE mechanic_name IN ('Dice Rolling', 'Hand Management', 'Set Collection')
) m
ORDER BY d.domain_name ASC, m.mechanic_name ASC;""",
    },
    {
        "id": "RA7",
        "category": "Relational Algebra",
        "title": "RA7 — Natural Join (⋈): games ⋈ game_metrics",
        "owner": "Participant 2",
        "expected_rows": 20327,
        "ra": "games ⋈ game_metrics",
        "purpose": "Reconstructs the unified 1:1 game + metrics profile across all 20,327 games on shared PK game_id.",
        "sql": """SELECT
    g.game_id,
    g.name,
    g.year_published,
    m.bgg_rank,
    m.rating_average,
    m.complexity_average,
    m.owned_users
FROM games g
NATURAL JOIN game_metrics m
ORDER BY m.bgg_rank ASC;""",
    },
    {
        "id": "RA8",
        "category": "Relational Algebra",
        "title": "RA8 — Division (÷): Universal Mechanic Match",
        "owner": "Participant 2",
        "expected_rows": 6,
        "ra": "π_(game_id, mechanic_id)(game_mechanics) ÷ π_(mechanic_id)(σ_(mech ∈ S₃)(mechanics))",
        "purpose": "Formal relational division returning the 6 game IDs linked to every mechanic in the 3-mechanic divisor set.",
        "sql": """SELECT g.game_id
FROM games g
WHERE NOT EXISTS (
    SELECT mech.mechanic_id
    FROM mechanics mech
    WHERE mech.mechanic_name IN ('Cooperative Game', 'Deck Construction', 'Hand Management')
      AND NOT EXISTS (
          SELECT 1
          FROM game_mechanics gm
          WHERE gm.game_id = g.game_id
            AND gm.mechanic_id = mech.mechanic_id
      )
)
ORDER BY g.game_id ASC;""",
    },
    # Joins & Views showcase
    {
        "id": "JOIN_INNER",
        "category": "Joins & Views",
        "title": "INNER JOIN — Multi-Table Top-25 Strategy Games",
        "owner": "Team / P1 Join Spec",
        "expected_rows": 25,
        "ra": "π[rank,name,year,rating,owned](σ[domain='Strategy Games'](games ⋈ game_metrics ⋈ game_domains ⋈ domains))",
        "purpose": "Demonstrates 4-table INNER JOIN across metadata, metrics, bridge, and domain lookup tables.",
        "sql": """SELECT
    m.bgg_rank,
    g.game_id,
    g.name,
    g.year_published,
    m.rating_average,
    m.complexity_average,
    m.owned_users,
    d.domain_name
FROM games g
INNER JOIN game_metrics m ON g.game_id = m.game_id
INNER JOIN game_domains gd ON g.game_id = gd.game_id
INNER JOIN domains d ON gd.domain_id = d.domain_id
WHERE d.domain_name = 'Strategy Games'
ORDER BY m.bgg_rank ASC
LIMIT 25;""",
    },
    {
        "id": "JOIN_LEFT_UNCLASSIFIED",
        "category": "Joins & Views",
        "title": "LEFT JOIN — Games Missing Domains (Preserved Rows)",
        "owner": "Team / P1 Join Spec",
        "expected_rows": 25,
        "ra": "σ[domain_id IS NULL](games ⟕ game_domains ⟕ domains) ⋈ game_metrics",
        "purpose": "Shows why LEFT JOIN is required to retain the 10,143 valid games that lack a domain tag (top 25 by rank).",
        "sql": """SELECT
    m.bgg_rank,
    g.game_id,
    g.name,
    g.year_published,
    m.rating_average,
    d.domain_name
FROM games g
INNER JOIN game_metrics m ON g.game_id = m.game_id
LEFT JOIN game_domains gd ON g.game_id = gd.game_id
LEFT JOIN domains d ON gd.domain_id = d.domain_id
WHERE gd.domain_id IS NULL
ORDER BY m.bgg_rank ASC
LIMIT 25;""",
    },
    {
        "id": "VIEW_PROFILES",
        "category": "Joins & Views",
        "title": "VIEW — v_game_profile (Top-20 Unified View)",
        "owner": "Views & Indexes",
        "expected_rows": 20,
        "ra": "π[rank,name,rating,domains,mechanics](v_game_profile)",
        "purpose": "Queries the persistent SQLite view combining games, game_metrics, and non-multiplying domain/mechanic summaries.",
        "sql": """SELECT
    bgg_rank,
    game_id,
    name,
    year_published,
    rating_average,
    complexity_average,
    domains,
    mechanics
FROM v_game_profile
ORDER BY bgg_rank ASC
LIMIT 20;""",
    },
    {
        "id": "VIEW_DOMAINS",
        "category": "Joins & Views",
        "title": "VIEW — v_label_stats (All 8 Domains)",
        "owner": "Views & Indexes",
        "expected_rows": 8,
        "ra": "σ[kind='Domain'](v_label_stats)",
        "purpose": "Queries the persistent aggregated label statistics view filtered to the 8 board game domains.",
        "sql": """SELECT
    label AS domain_name,
    games,
    avg_rating,
    total_votes,
    avg_owners
FROM v_label_stats
WHERE kind = 'Domain'
ORDER BY avg_rating DESC;""",
    },
    {
        "id": "VIEW_COMPLEXITY",
        "category": "Joins & Views",
        "title": "VIEW — v_complexity_band (RQ2 Bands)",
        "owner": "Views & Indexes",
        "expected_rows": 4,
        "ra": "γ[weight_band; count(*), avg(rating), avg(owned)](v_complexity_band)",
        "purpose": "Aggregates the persistent complexity-band view across all 19,901 games with recorded weight.",
        "sql": """SELECT
    weight_band,
    COUNT(*) AS games,
    ROUND(AVG(rating_average), 3) AS avg_rating,
    ROUND(AVG(owned_users), 1) AS avg_owners
FROM v_complexity_band
GROUP BY weight_band
ORDER BY weight_band;""",
    },
]
SQL_LAB_MAP = {q["id"]: q for q in SQL_LAB_QUERIES}

# -----------------------------------------------------------------------------
# Schema, Keys, Attribute Closures & Normalization Metadata (P1 + P2)
# -----------------------------------------------------------------------------
SCHEMA_DOCS: dict[str, dict[str, Any]] = {
    "games": {
        "purpose": "Core static metadata for each distinct board game (one row per valid BGG ID).",
        "normal_forms": "1NF, 2NF, 3NF, BCNF, 4NF",
        "determinants": ["{game_id}"],
        "keys": {
            "Superkey": "game_id; (game_id, name); and 62 other supersets containing game_id",
            "Candidate key": "game_id (name repeats 323 times; (name, year_published) has 6 duplicate pairs)",
            "Primary key": "game_id (INTEGER PRIMARY KEY)",
            "Alternate key": "None (title is not unique in BGG data)",
            "Foreign key": "None (parent entity)",
            "Natural key": "game_id (BGG's own stable external identifier)",
            "Surrogate key": "None",
            "Composite key": "None (single-column PK)",
        },
        "closures": [
            {"set": "{game_id}", "closure": "All 7 attributes (game_id, name, year_published, min_players, max_players, play_time, min_age)", "superkey": True, "role": "Minimal Candidate Key / PK"},
            {"set": "{game_id, name}", "closure": "All 7 attributes", "superkey": True, "role": "Non-minimal Superkey"},
            {"set": "{name}", "closure": "{name} (323 duplicate title groups)", "superkey": False, "role": "Non-key attribute"},
            {"set": "{name, year_published}", "closure": "{name, year_published} (6 duplicate pairs)", "superkey": False, "role": "Disproved pair"},
        ],
    },
    "game_metrics": {
        "purpose": "Single-snapshot community evaluation & ranking metrics (intentional 1:1 vertical partition of games).",
        "normal_forms": "1NF, 2NF, 3NF, BCNF, 4NF",
        "determinants": ["{game_id}", "{bgg_rank}"],
        "keys": {
            "Superkey": "game_id; bgg_rank; and 46 supersets containing either",
            "Candidate key": "game_id; bgg_rank (both DDL-enforced UNIQUE NOT NULL)",
            "Primary key": "game_id (PK / FK → games.game_id)",
            "Alternate key": "bgg_rank (UNIQUE NOT NULL — enforced in DDL via uq_metrics_bgg_rank)",
            "Foreign key": "game_id → games(game_id) (NO ACTION)",
            "Natural key": "game_id, bgg_rank (both from BGG source)",
            "Surrogate key": "None",
            "Composite key": "None (single-column PK)",
        },
        "closures": [
            {"set": "{game_id}", "closure": "All 6 attributes (FD2)", "superkey": True, "role": "Minimal Candidate Key / PK"},
            {"set": "{bgg_rank}", "closure": "All 6 attributes (FD3 → game_id → FD2)", "superkey": True, "role": "Alternate Key (UNIQUE NOT NULL)"},
            {"set": "{rating_average}", "closure": "{rating_average} (621 distinct ratings)", "superkey": False, "role": "Non-key metric"},
        ],
    },
    "mechanics": {
        "purpose": "Reference lookup table of distinct BGG gameplay mechanics (182 labels, including 'Worker Placement, Different Worker Types').",
        "normal_forms": "1NF, 2NF, 3NF, BCNF, 4NF",
        "determinants": ["{mechanic_id}", "{mechanic_name}"],
        "keys": {
            "Superkey": "mechanic_id; mechanic_name; (mechanic_id, mechanic_name)",
            "Candidate key": "mechanic_id; mechanic_name",
            "Primary key": "mechanic_id (INTEGER PRIMARY KEY)",
            "Alternate key": "mechanic_name (UNIQUE NOT NULL)",
            "Foreign key": "None",
            "Natural key": "mechanic_name (canonical label)",
            "Surrogate key": "mechanic_id (generated locally)",
            "Composite key": "None",
        },
        "closures": [
            {"set": "{mechanic_id}", "closure": "{mechanic_id, mechanic_name} (FD5)", "superkey": True, "role": "Surrogate PK"},
            {"set": "{mechanic_name}", "closure": "{mechanic_name, mechanic_id} (FD6)", "superkey": True, "role": "Alternate / Natural Key"},
        ],
    },
    "domains": {
        "purpose": "Reference lookup table of distinct BGG market domains (8 canonical categories).",
        "normal_forms": "1NF, 2NF, 3NF, BCNF, 4NF",
        "determinants": ["{domain_id}", "{domain_name}"],
        "keys": {
            "Superkey": "domain_id; domain_name; (domain_id, domain_name)",
            "Candidate key": "domain_id; domain_name",
            "Primary key": "domain_id (INTEGER PRIMARY KEY)",
            "Alternate key": "domain_name (UNIQUE NOT NULL)",
            "Foreign key": "None",
            "Natural key": "domain_name (canonical label)",
            "Surrogate key": "domain_id (generated locally)",
            "Composite key": "None",
        },
        "closures": [
            {"set": "{domain_id}", "closure": "{domain_id, domain_name} (FD7)", "superkey": True, "role": "Surrogate PK"},
            {"set": "{domain_name}", "closure": "{domain_name, domain_id} (FD8)", "superkey": True, "role": "Alternate / Natural Key"},
        ],
    },
    "game_mechanics": {
        "purpose": "M:N junction table linking games to mechanics (56,748 comma-aware verified pairs).",
        "normal_forms": "1NF, 2NF, 3NF, BCNF, 4NF (all-key)",
        "determinants": ["All-key (only trivial FDs)"],
        "keys": {
            "Superkey": "(game_id, mechanic_id) only",
            "Candidate key": "(game_id, mechanic_id)",
            "Primary key": "(game_id, mechanic_id) composite PK",
            "Alternate key": "None",
            "Foreign key": "game_id → games(game_id); mechanic_id → mechanics(mechanic_id)",
            "Natural key": "None",
            "Surrogate key": "None",
            "Composite key": "(game_id, mechanic_id) prevents duplicate links",
        },
        "closures": [
            {"set": "{game_id}", "closure": "{game_id} only", "superkey": False, "role": "Partial key (FK)"},
            {"set": "{mechanic_id}", "closure": "{mechanic_id} only", "superkey": False, "role": "Partial key (FK)"},
            {"set": "{game_id, mechanic_id}", "closure": "{game_id, mechanic_id}", "superkey": True, "role": "Composite PK"},
        ],
    },
    "game_domains": {
        "purpose": "M:N junction table linking games to market domains (11,689 verified pairs).",
        "normal_forms": "1NF, 2NF, 3NF, BCNF, 4NF (all-key)",
        "determinants": ["All-key (only trivial FDs)"],
        "keys": {
            "Superkey": "(game_id, domain_id) only",
            "Candidate key": "(game_id, domain_id)",
            "Primary key": "(game_id, domain_id) composite PK",
            "Alternate key": "None",
            "Foreign key": "game_id → games(game_id); domain_id → domains(domain_id)",
            "Natural key": "None",
            "Surrogate key": "None",
            "Composite key": "(game_id, domain_id) prevents duplicate links",
        },
        "closures": [
            {"set": "{game_id}", "closure": "{game_id} only", "superkey": False, "role": "Partial key (FK)"},
            {"set": "{domain_id}", "closure": "{domain_id} only", "superkey": False, "role": "Partial key (FK)"},
            {"set": "{game_id, domain_id}", "closure": "{game_id, domain_id}", "superkey": True, "role": "Composite PK"},
        ],
    },
    "raw_data": {
        "purpose": "Preserved unmodified Kaggle CSV staging table (20,343 rows × 14 columns, including 16 rows lacking ID).",
        "normal_forms": "UNF (violates 1NF: multi-valued Mechanics & Domains, comma decimals)",
        "determinants": ["No declared PK (pk = 0)"],
        "keys": {
            "Superkey": "No physical key constraint (staging table)",
            "Candidate key": "ID (missing in 16 rows)",
            "Primary key": "None (preserved raw)",
            "Alternate key": "None",
            "Foreign key": "None",
            "Natural key": "None",
            "Surrogate key": "None",
            "Composite key": "None",
        },
        "closures": [
            {"set": "{ID} (when NOT NULL)", "closure": "Maps to raw unparsed CSV strings only (breaks after 1NF split)", "superkey": False, "role": "UNF staging column"},
        ],
    },
}

NORMALIZATION_STEPS = [
    {
        "stage": "UNF",
        "title": "Unnormalized Form (raw_data)",
        "rows_label": "20,343 rows × 14 cols",
        "issues": "Comma-separated repeating groups in Mechanics (up to 19/game) and Domains (up to 3/game); comma decimals as TEXT ('8,79'); sentinel zeros (185 Year=0, 426 Weight=0); 16 rows with ID IS NULL; no primary key.",
        "action": "Keep raw_data untouched for auditability; filter out 16 null-ID rows (20,327 valid games); cast decimals to REAL; convert sentinel zeros to NULL.",
        "tables": ["raw_data (20,343)"],
    },
    {
        "stage": "1NF",
        "title": "First Normal Form (Flat R_1NF)",
        "rows_label": "63,681 rows (3.13× blow-up)",
        "issues": "Atomic cells achieved, but unfolding Mechanics × Domains causes a Cartesian blow-up (63,681 rows; 764,172 repeated scalar cells vs 243,924 normalized — 68.1% waste). Games without tags (1,582 / 10,143) break composite PK without placeholders.",
        "action": "Identify composite candidate keys CK1=(ID, Mechanic, Domain) and CK2=(BGG Rank, Mechanic, Domain). Note severe partial dependencies of all 10 non-prime attributes on {ID}.",
        "tables": ["R_1NF (63,681 rows — intermediate only)"],
    },
    {
        "stage": "2NF",
        "title": "Second Normal Form (Remove Partial FDs)",
        "rows_label": "20,327 core + 2 tag sets",
        "issues": "All scalar attributes depended partially on {ID} ⊂ CK1. Keeping Mechanic and Domain together induces independent MVDs (ID ↠ Mechanic | Domain).",
        "action": "Project scalar attributes into games_core (20,327). Split independent MVDs into game_mechanics & game_domains. Extract lookup tables mechanics (182) & domains (8) with surrogate IDs. Comma-aware parsing fixes 'Worker Placement, Different Worker Types' (56,748 clean pairs vs 56,762 naive).",
        "tables": ["games_core (20,327)", "mechanics (182)", "domains (8)", "game_mechanics (56,748)", "game_domains (11,689)"],
    },
    {
        "stage": "3NF",
        "title": "Third Normal Form & 1:1 Partition",
        "rows_label": "6 normalized tables",
        "issues": "Checked all 90 non-key scalar attribute pairs: 0 non-key transitive FDs. Chain game_id → bgg_rank → metrics is NOT a 3NF violation because bgg_rank is an empirical candidate key (FD3).",
        "action": "Deliberately partition games_core vertically (1:1) into static metadata (games) and dynamic snapshot scores (game_metrics) for update-volatility separation and future time-series extensibility.",
        "tables": ["games (20,327)", "game_metrics (20,327)", "mechanics (182)", "domains (8)", "game_mechanics (56,748)", "game_domains (11,689)"],
    },
    {
        "stage": "BCNF / 4NF",
        "title": "Boyce-Codd & Fourth Normal Form",
        "rows_label": "100% lossless & dependency-preserving",
        "issues": "Zero remaining non-superkey determinants; zero remaining non-trivial MVDs inside any table.",
        "action": "Every non-trivial FD determinant is a superkey (BCNF). Binary junction tables eliminate ID ↠ Mechanic | Domain (4NF). Heath's Theorem confirms lossless joins via shared PKs (using LEFT JOIN to retain unclassified games).",
        "tables": ["games", "game_metrics", "mechanics", "domains", "game_mechanics", "game_domains"],
    },
]

ANOMALIES = [
    {
        "type": "Insertion Anomaly",
        "flat": "Cannot add a new mechanic or 9th domain without a dummy game row; games missing tags need sentinel 'None'.",
        "bcnf": "Insert 1 row directly into mechanics or domains; insert into games + game_metrics with 0 junction rows.",
    },
    {
        "type": "Update Anomaly",
        "flat": "Updating Gloomhaven's rating touches 38 rows; renaming 'Dice Rolling' touches 6,121 rows (risk of split spellings).",
        "bcnf": "Update 1 row in game_metrics or 1 row in mechanics (instant, zero inconsistency).",
    },
    {
        "type": "Deletion Anomaly",
        "flat": "Deleting Modern Art (ID = 118) permanently erases the single-game mechanic 'Auction: English' from the database.",
        "bcnf": "'Auction: English' stays safely stored in mechanics even after Modern Art is deleted.",
    },
]


# -----------------------------------------------------------------------------
# Database helpers
# -----------------------------------------------------------------------------
def get_conn(readonly: bool = False) -> sqlite3.Connection:
    if readonly:
        conn = sqlite3.connect(f"file:{DB_PATH}?mode=ro", uri=True, timeout=15)
    else:
        conn = sqlite3.connect(str(DB_PATH), timeout=15, isolation_level=None)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    return conn


def rows_to_dicts(rows: list[sqlite3.Row]) -> list[dict[str, Any]]:
    return [dict(r) for r in rows]


def strip_sql_comments(sql: str) -> str:
    # Remove /* ... */ and -- ... while keeping string literals intact
    out: list[str] = []
    i = 0
    n = len(sql)
    in_sq = False
    while i < n:
        ch = sql[i]
        if in_sq:
            out.append(ch)
            if ch == "'" and i + 1 < n and sql[i + 1] == "'":
                out.append("'")
                i += 2
                continue
            if ch == "'":
                in_sq = False
            i += 1
        elif ch == "'":
            in_sq = True
            out.append(ch)
            i += 1
        elif ch == "-" and i + 1 < n and sql[i + 1] == "-":
            while i < n and sql[i] != "\n":
                i += 1
        elif ch == "/" and i + 1 < n and sql[i + 1] == "*":
            i += 2
            while i + 1 < n and not (sql[i] == "*" and sql[i + 1] == "/"):
                i += 1
            i += 2
        else:
            out.append(ch)
            i += 1
    return "".join(out).strip()


def validate_readonly_sql(raw_sql: str) -> tuple[bool, str]:
    cleaned = strip_sql_comments(raw_sql)
    if not cleaned:
        return False, "SQL query is empty."
    if cleaned.endswith(";"):
        cleaned = cleaned[:-1].strip()
    if not cleaned:
        return False, "SQL query is empty."
    # Check for semicolons outside single-quoted string literals
    in_sq = False
    i = 0
    while i < len(cleaned):
        c = cleaned[i]
        if in_sq:
            if c == "'" and i + 1 < len(cleaned) and cleaned[i + 1] == "'":
                i += 2
                continue
            if c == "'":
                in_sq = False
        elif c == "'":
            in_sq = True
        elif c == ";":
            return False, "Only a single read-only SQL statement is allowed."
        i += 1
    first_word = re.match(r"^\s*([A-Za-z]+)", cleaned)
    if not first_word or first_word.group(1).upper() not in ("SELECT", "WITH", "EXPLAIN"):
        return False, "Read-only sandbox allows only SELECT, WITH, or EXPLAIN queries."
    return True, cleaned


def run_readonly_query(sql: str, max_rows: int = 100, timeout_sec: float = 15.0) -> dict[str, Any]:
    conn = get_conn(readonly=True)
    deadline = time.monotonic() + timeout_sec

    def _progress() -> int:
        return 1 if time.monotonic() > deadline else 0

    conn.set_progress_handler(_progress, 10000)
    try:
        t0 = time.perf_counter()
        cur = conn.execute(sql)
        cols = [d[0] for d in (cur.description or [])]
        all_rows = cur.fetchall()
        elapsed_ms = round((time.perf_counter() - t0) * 1000, 2)
        total = len(all_rows)
        shown = [list(r) for r in all_rows[:max_rows]]

        query_plan: list[str] = []
        if not sql.lstrip().upper().startswith("EXPLAIN"):
            try:
                qp_rows = conn.execute(f"EXPLAIN QUERY PLAN {sql}").fetchall()
                query_plan = [str(r["detail"]) for r in qp_rows]
            except sqlite3.Error:
                query_plan = []

        return {
            "columns": cols,
            "rows": shown,
            "total_rows": total,
            "truncated": total > max_rows,
            "elapsed_ms": elapsed_ms,
            "query_plan": query_plan,
            "sql": sql,
        }
    finally:
        conn.set_progress_handler(None, 0)
        conn.close()


def fetch_full_game(conn: sqlite3.Connection, game_id: int) -> dict[str, Any] | None:
    row = conn.execute(
        """
        SELECT
            g.game_id, g.name, g.year_published, g.min_players, g.max_players,
            g.play_time, g.min_age,
            m.users_rated, m.rating_average, m.bgg_rank, m.complexity_average, m.owned_users
        FROM games g
        LEFT JOIN game_metrics m ON m.game_id = g.game_id
        WHERE g.game_id = ?
        """,
        (game_id,),
    ).fetchone()
    if not row:
        return None
    game = dict(row)
    dom_rows = conn.execute(
        """
        SELECT d.domain_id, d.domain_name
        FROM game_domains gd
        JOIN domains d ON d.domain_id = gd.domain_id
        WHERE gd.game_id = ?
        ORDER BY d.domain_name ASC
        """,
        (game_id,),
    ).fetchall()
    mech_rows = conn.execute(
        """
        SELECT mech.mechanic_id, mech.mechanic_name
        FROM game_mechanics gm
        JOIN mechanics mech ON mech.mechanic_id = gm.mechanic_id
        WHERE gm.game_id = ?
        ORDER BY mech.mechanic_name ASC
        """,
        (game_id,),
    ).fetchall()
    game["domains"] = rows_to_dicts(dom_rows)
    game["mechanics"] = rows_to_dicts(mech_rows)
    game["persistence_proof"] = {
        "games_rows": conn.execute("SELECT COUNT(*) FROM games WHERE game_id = ?", (game_id,)).fetchone()[0],
        "game_metrics_rows": conn.execute("SELECT COUNT(*) FROM game_metrics WHERE game_id = ?", (game_id,)).fetchone()[0],
        "game_domains_rows": len(dom_rows),
        "game_mechanics_rows": len(mech_rows),
        "total_games_in_db": conn.execute("SELECT COUNT(*) FROM games").fetchone()[0],
    }
    return game


def parse_opt_int(val: Any, field: str, min_val: int | None = None, max_val: int | None = None) -> int | None:
    if val is None or val == "":
        return None
    try:
        iv = int(val)
    except (ValueError, TypeError):
        raise ValueError(f"Field '{field}' must be an integer.")
    if min_val is not None and iv < min_val:
        raise ValueError(f"Field '{field}' must be >= {min_val}.")
    if max_val is not None and iv > max_val:
        raise ValueError(f"Field '{field}' must be <= {max_val}.")
    return iv


def parse_opt_float(val: Any, field: str, min_val: float | None = None, max_val: float | None = None) -> float | None:
    if val is None or val == "":
        return None
    try:
        fv = float(val)
    except (ValueError, TypeError):
        raise ValueError(f"Field '{field}' must be a number.")
    if min_val is not None and fv < min_val:
        raise ValueError(f"Field '{field}' must be >= {min_val}.")
    if max_val is not None and fv > max_val:
        raise ValueError(f"Field '{field}' must be <= {max_val}.")
    return round(fv, 4)


def parse_id_list(val: Any, field: str) -> list[int]:
    if val is None or val == "":
        return []
    if not isinstance(val, list):
        raise ValueError(f"Field '{field}' must be a list of integer IDs.")
    seen: list[int] = []
    for item in val:
        try:
            iv = int(item)
        except (ValueError, TypeError):
            raise ValueError(f"All items in '{field}' must be integers.")
        if iv not in seen:
            seen.append(iv)
    return seen


def build_research_payload() -> dict[str, Any]:
    conn = get_conn(readonly=True)
    try:
        t0 = time.perf_counter()
        rq1_sql = """WITH labels AS (
    SELECT 'Mechanic' AS kind, m.mechanic_name AS label, gm.game_id
    FROM game_mechanics gm JOIN mechanics m USING(mechanic_id)
    UNION ALL
    SELECT 'Domain', d.domain_name, gd.game_id
    FROM game_domains gd JOIN domains d USING(domain_id)
), stats AS (
    SELECT kind, label, COUNT(*) AS games,
           AVG(rating_average) AS score, SUM(users_rated) AS votes
    FROM labels JOIN game_metrics USING(game_id)
    GROUP BY kind, label HAVING COUNT(*) >= 100
), ranked AS (
    SELECT *,
           DENSE_RANK() OVER(PARTITION BY kind ORDER BY score DESC) AS score_rank,
           DENSE_RANK() OVER(PARTITION BY kind ORDER BY votes DESC) AS volume_rank
    FROM stats
)
SELECT kind, label, games, ROUND(score, 3) AS avg_rating, votes, score_rank, volume_rank
FROM ranked
WHERE score_rank <= 3 OR volume_rank <= 3
ORDER BY kind, score_rank, label;"""
        rq1_rows = rows_to_dicts(conn.execute(rq1_sql).fetchall())
        rq1_domains = rows_to_dicts(
            conn.execute(
                """
                SELECT d.domain_name, COUNT(*) AS games,
                       ROUND(AVG(m.rating_average), 3) AS avg_rating,
                       SUM(m.users_rated) AS votes
                FROM domains d
                JOIN game_domains gd USING(domain_id)
                JOIN game_metrics m USING(game_id)
                GROUP BY d.domain_id, d.domain_name
                ORDER BY avg_rating DESC;
                """
            ).fetchall()
        )
        rq1_ms = round((time.perf_counter() - t0) * 1000, 2)

        t0 = time.perf_counter()
        rq2_sql = """WITH bands AS (
    SELECT CASE
        WHEN complexity_average < 2 THEN '1 to <2'
        WHEN complexity_average < 3 THEN '2 to <3'
        WHEN complexity_average < 4 THEN '3 to <4'
        ELSE '4 to 5'
    END AS weight_band,
    rating_average, owned_users
    FROM games JOIN game_metrics USING(game_id)
    WHERE complexity_average IS NOT NULL
)
SELECT weight_band,
       COUNT(*) AS games,
       ROUND(AVG(rating_average), 3) AS avg_rating,
       ROUND(AVG(rating_average) - (SELECT AVG(rating_average) FROM bands), 3) AS vs_mean,
       COUNT(owned_users) AS known_owners,
       ROUND(AVG(owned_users), 1) AS avg_owners
FROM bands
GROUP BY weight_band
ORDER BY weight_band;"""
        rq2_rows = rows_to_dicts(conn.execute(rq2_sql).fetchall())
        rq2_ms = round((time.perf_counter() - t0) * 1000, 2)

        t0 = time.perf_counter()
        rq3_sql = """WITH decades AS (
    SELECT (year_published / 10) * 10 AS decade, play_time
    FROM games
    WHERE year_published BETWEEN 1950 AND 2019
)
SELECT decade,
       COUNT(*) AS titles,
       COUNT(play_time) AS known_minutes,
       ROUND(AVG(play_time), 1) AS mean_min,
       MIN(play_time) AS min_min,
       MAX(play_time) AS max_min,
       SUM(CASE WHEN play_time > 600 THEN 1 ELSE 0 END) AS over_600,
       ROUND(AVG(CASE WHEN play_time <= 600 THEN play_time END), 1) AS mean_up_to_600
FROM decades
GROUP BY decade
ORDER BY decade;"""
        rq3_rows = rows_to_dicts(conn.execute(rq3_sql).fetchall())
        rq3_ms = round((time.perf_counter() - t0) * 1000, 2)

        t0 = time.perf_counter()
        rq4_sql = """SELECT g.min_players, g.max_players, g.min_age,
       COUNT(*) AS games,
       ROUND(AVG(m.owned_users), 1) AS avg_owners,
       ROUND(AVG(m.users_rated), 1) AS avg_votes
FROM games g
JOIN game_metrics m USING(game_id)
WHERE g.min_players IS NOT NULL
  AND g.max_players IS NOT NULL
  AND g.min_age IS NOT NULL
  AND m.owned_users IS NOT NULL
GROUP BY g.min_players, g.max_players, g.min_age
HAVING COUNT(*) >= 50
ORDER BY AVG(m.owned_users) DESC, games DESC,
         g.min_players, g.max_players, g.min_age
LIMIT 10;"""
        rq4_rows = rows_to_dicts(conn.execute(rq4_sql).fetchall())
        rq4_ms = round((time.perf_counter() - t0) * 1000, 2)

        return {
            "rq1": {
                "title": "RQ1: Which domains and mechanics lead in ratings and votes?",
                "finding": "Strategy Games leads domains in both mean rating (6.958) and vote volume (6,825,380). Among mechanics (≥100 games), End Game Bonuses leads by rating (7.536, 118 games) and Hand Management leads by votes (6,497,274, 4,152 games).",
                "ra": "A = π[game_id,'Mechanic'→kind,mechanic_name→label](game_mechanics ⋈ mechanics); B = π[game_id,'Domain'→kind,domain_name→label](game_domains ⋈ domains); S = γ[kind,label; count(*)→n, avg(rating), sum(votes)]((A ∪ B) ⋈ M); Result = σ[n ≥ 100](S)",
                "sql": rq1_sql,
                "elapsed_ms": rq1_ms,
                "rows": rq1_rows,
                "all_domains": rq1_domains,
            },
            "rq2": {
                "title": "RQ2: How does complexity relate to ratings and ownership?",
                "finding": "Across 19,901 games with recorded complexity, mean rating climbs steadily from 5.987 (lightest) to 7.546 (heaviest, +1.559 pts). Ownership peaks earlier at 3 to <4 (1,966.4 avg owners vs 1,855.6 in 4–5).",
                "ra": "W = σ[complexity_average IS NOT NULL](G ⋈ M); Result = γ[band(weight); count(*), avg(rating), count(owners), avg(owners)](W)",
                "sql": rq2_sql,
                "elapsed_ms": rq2_ms,
                "rows": rq2_rows,
            },
            "rq3": {
                "title": "RQ3: How have game counts and play times changed by decade?",
                "finding": "Catalog titles more than doubled from the 2000s (4,616) to 2010s (10,122), while mean play time barely shifted (81.9 → 79.2 min). In the 1970s, 13 extreme games (>600 min, max 60,000) inflate the mean from 108.9 to 235.9 min.",
                "ra": "D = σ[1950 ≤ year_published ≤ 2019](G); Result = γ[decade(year_published); count(*), count(play_time), avg(play_time), min, max](D)",
                "sql": rq3_sql,
                "elapsed_ms": rq3_ms,
                "rows": rq3_rows,
            },
            "rq4": {
                "title": "RQ4: Which player ranges and minimum ages lead in ownership?",
                "finding": "Among combinations with ≥50 titles (18,949 games analyzed), 1–5 players aged 12+ ranks #1 with 6,286.8 average owners (68 games), followed by 1–5 players aged 14+ (5,157.3, 85 games).",
                "ra": "P = σ[min_p,max_p,min_age,owners IS NOT NULL](G ⋈ M); T = γ[min_p,max_p,min_age; count(*)→n, avg(owners), avg(votes)](P); Result = σ[n ≥ 50](T)",
                "sql": rq4_sql,
                "elapsed_ms": rq4_ms,
                "rows": rq4_rows,
            },
        }
    finally:
        conn.close()


def run_acid_demo(demo_key: str) -> dict[str, Any]:
    with DB_WRITE_LOCK:
        conn = get_conn(readonly=False)
        steps: list[dict[str, Any]] = []
        try:
            baseline = conn.execute("SELECT COUNT(*) FROM games").fetchone()[0]
            if demo_key == "rollback":
                steps.append({
                    "step": "1. Baseline & PRAGMA foreign_keys = ON",
                    "sql": "PRAGMA foreign_keys = ON;\nSELECT COUNT(*) FROM games;",
                    "result": f"games = {baseline:,}",
                    "status": "ok",
                })
                conn.execute("BEGIN TRANSACTION;")
                conn.execute(
                    "INSERT INTO games (game_id, name, year_published, min_players, max_players, play_time, min_age) VALUES (999901, 'Test Transaction Rollback Game', 2026, 2, 4, 60, 12)"
                )
                conn.execute(
                    "INSERT INTO game_metrics (game_id, users_rated, rating_average, bgg_rank, complexity_average, owned_users) VALUES (999901, 50, 7.80, 999901, 2.50, 120)"
                )
                conn.execute(
                    "INSERT INTO game_mechanics (game_id, mechanic_id) SELECT 999901, mechanic_id FROM mechanics WHERE mechanic_name = 'Dice Rolling'"
                )
                inside = conn.execute("SELECT COUNT(*) FROM games").fetchone()[0]
                steps.append({
                    "step": "2. Multi-Table INSERT Inside Active Transaction",
                    "sql": "BEGIN TRANSACTION;\nINSERT INTO games (999901, ...);\nINSERT INTO game_metrics (999901, ...);\nINSERT INTO game_mechanics (999901, 'Dice Rolling');",
                    "result": f"Uncommitted state visible inside TX: games = {inside:,} (+1)",
                    "status": "ok",
                })
                conn.execute("ROLLBACK;")
                after = conn.execute("SELECT COUNT(*) FROM games").fetchone()[0]
                rem_g = conn.execute("SELECT COUNT(*) FROM games WHERE game_id = 999901").fetchone()[0]
                rem_m = conn.execute("SELECT COUNT(*) FROM game_metrics WHERE game_id = 999901").fetchone()[0]
                rem_gm = conn.execute("SELECT COUNT(*) FROM game_mechanics WHERE game_id = 999901").fetchone()[0]
                steps.append({
                    "step": "3. Issue ROLLBACK & Verify Zero Partial State",
                    "sql": "ROLLBACK;\nSELECT COUNT(*) FROM games;\n-- Check 999901 across games, game_metrics, game_mechanics",
                    "result": f"games = {after:,}; remaining 999901 rows: ({rem_g}, {rem_m}, {rem_gm})",
                    "status": "rolled_back",
                })
                fk = conn.execute("PRAGMA foreign_key_check;").fetchall()
                return {
                    "demo": "rollback",
                    "title": "Demo 1: Atomicity via BEGIN ... ROLLBACK",
                    "acid_property": "Atomicity (All-or-Nothing)",
                    "passed": after == baseline and (rem_g, rem_m, rem_gm) == (0, 0, 0) and not fk,
                    "steps": steps,
                    "final_games_count": after,
                    "fk_violations": len(fk),
                }

            elif demo_key == "commit_cleanup":
                steps.append({
                    "step": "1. Baseline Check",
                    "sql": "PRAGMA foreign_keys = ON;\nSELECT COUNT(*) FROM games;",
                    "result": f"games = {baseline:,}",
                    "status": "ok",
                })
                conn.execute("BEGIN TRANSACTION;")
                conn.execute(
                    "INSERT INTO games (game_id, name, year_published, min_players, max_players, play_time, min_age) VALUES (999902, 'Test Atomic Commit Game', 2026, 1, 5, 90, 14)"
                )
                conn.execute(
                    "INSERT INTO game_metrics (game_id, users_rated, rating_average, bgg_rank, complexity_average, owned_users) VALUES (999902, 100, 8.15, 999902, 3.10, 250)"
                )
                conn.execute(
                    "INSERT INTO game_mechanics (game_id, mechanic_id) SELECT 999902, mechanic_id FROM mechanics WHERE mechanic_name = 'Hand Management'"
                )
                conn.execute(
                    "INSERT INTO game_domains (game_id, domain_id) SELECT 999902, domain_id FROM domains WHERE domain_name = 'Strategy Games'"
                )
                conn.execute("COMMIT;")
                # Read back from a fresh connection to prove disk durability
                ro = get_conn(readonly=True)
                after_commit = ro.execute("SELECT COUNT(*) FROM games").fetchone()[0]
                joined = ro.execute(
                    """
                    SELECT g.game_id, g.name, m.rating_average, mech.mechanic_name, d.domain_name
                    FROM games g
                    JOIN game_metrics m ON g.game_id = m.game_id
                    JOIN game_mechanics gm ON g.game_id = gm.game_id
                    JOIN mechanics mech ON gm.mechanic_id = mech.mechanic_id
                    JOIN game_domains gd ON g.game_id = gd.game_id
                    JOIN domains d ON gd.domain_id = d.domain_id
                    WHERE g.game_id = 999902
                    """
                ).fetchone()
                ro.close()
                steps.append({
                    "step": "2. 4-Table Atomic COMMIT & Fresh-Connection Readback",
                    "sql": "BEGIN TRANSACTION;\nINSERT games, game_metrics, game_mechanics, game_domains (999902);\nCOMMIT;",
                    "result": f"Committed & verified on fresh RO connection: games = {after_commit:,}; row = {tuple(joined)}",
                    "status": "committed",
                })
                conn.execute("BEGIN TRANSACTION;")
                conn.execute("DELETE FROM game_domains WHERE game_id = 999902")
                conn.execute("DELETE FROM game_mechanics WHERE game_id = 999902")
                conn.execute("DELETE FROM game_metrics WHERE game_id = 999902")
                conn.execute("DELETE FROM games WHERE game_id = 999902")
                conn.execute("COMMIT;")
                after = conn.execute("SELECT COUNT(*) FROM games").fetchone()[0]
                orphans = (
                    conn.execute("SELECT COUNT(*) FROM game_metrics WHERE game_id = 999902").fetchone()[0],
                    conn.execute("SELECT COUNT(*) FROM game_mechanics WHERE game_id = 999902").fetchone()[0],
                    conn.execute("SELECT COUNT(*) FROM game_domains WHERE game_id = 999902").fetchone()[0],
                )
                steps.append({
                    "step": "3. Child-First Teardown (NO ACTION Foreign Keys)",
                    "sql": "BEGIN TRANSACTION;\nDELETE FROM game_domains WHERE game_id = 999902;\nDELETE FROM game_mechanics WHERE game_id = 999902;\nDELETE FROM game_metrics WHERE game_id = 999902;\nDELETE FROM games WHERE game_id = 999902;\nCOMMIT;",
                    "result": f"Catalog restored: games = {after:,}; orphans = {orphans}",
                    "status": "ok",
                })
                fk = conn.execute("PRAGMA foreign_key_check;").fetchall()
                return {
                    "demo": "commit_cleanup",
                    "title": "Demo 2: Durability (4-Table COMMIT + Child-First Cleanup)",
                    "acid_property": "Durability & Isolation",
                    "passed": after_commit == baseline + 1 and after == baseline and orphans == (0, 0, 0) and not fk,
                    "steps": steps,
                    "final_games_count": after,
                    "fk_violations": len(fk),
                }

            elif demo_key == "savepoint":
                conn.execute("BEGIN TRANSACTION;")
                conn.execute(
                    "INSERT INTO games (game_id, name, year_published, min_players, max_players, play_time, min_age) VALUES (999903, 'Test Savepoint Game', 2026, 2, 2, 45, 10)"
                )
                conn.execute(
                    "INSERT INTO game_metrics (game_id, users_rated, rating_average, bgg_rank, complexity_average, owned_users) VALUES (999903, 40, 7.50, 999903, 2.00, 80)"
                )
                steps.append({
                    "step": "1. Insert Game 999903 (rating = 7.50)",
                    "sql": "BEGIN TRANSACTION;\nINSERT INTO games (999903, ...);\nINSERT INTO game_metrics (999903, rating_average = 7.50);",
                    "result": "Valid row inserted inside transaction (rating_average = 7.50)",
                    "status": "ok",
                })
                conn.execute("SAVEPOINT sp_bad_update;")
                conn.execute("UPDATE game_metrics SET rating_average = 1.05 WHERE game_id = 999903")
                bad_rating = conn.execute("SELECT rating_average FROM game_metrics WHERE game_id = 999903").fetchone()[0]
                steps.append({
                    "step": "2. Create SAVEPOINT & Apply Erroneous Update",
                    "sql": "SAVEPOINT sp_bad_update;\nUPDATE game_metrics SET rating_average = 1.05 WHERE game_id = 999903;",
                    "result": f"Corrupted rating inside TX: {bad_rating}",
                    "status": "error_caught",
                })
                conn.execute("ROLLBACK TO SAVEPOINT sp_bad_update;")
                conn.execute("RELEASE SAVEPOINT sp_bad_update;")
                restored_rating = conn.execute("SELECT rating_average FROM game_metrics WHERE game_id = 999903").fetchone()[0]
                steps.append({
                    "step": "3. Partial Rollback to Savepoint",
                    "sql": "ROLLBACK TO SAVEPOINT sp_bad_update;\nRELEASE SAVEPOINT sp_bad_update;\nSELECT rating_average FROM game_metrics WHERE game_id = 999903;",
                    "result": f"Game 999903 preserved with restored rating_average = {restored_rating}",
                    "status": "ok",
                })
                conn.execute("ROLLBACK;")
                after = conn.execute("SELECT COUNT(*) FROM games").fetchone()[0]
                steps.append({
                    "step": "4. Outer Transaction ROLLBACK",
                    "sql": "ROLLBACK;",
                    "result": f"Test record discarded cleanly: games = {after:,}",
                    "status": "rolled_back",
                })
                fk = conn.execute("PRAGMA foreign_key_check;").fetchall()
                return {
                    "demo": "savepoint",
                    "title": "Demo 3: Partial Rollback with SAVEPOINT",
                    "acid_property": "Atomicity (Nested Savepoints)",
                    "passed": bad_rating == 1.05 and restored_rating == 7.5 and after == baseline and not fk,
                    "steps": steps,
                    "final_games_count": after,
                    "fk_violations": len(fk),
                }

            elif demo_key == "integrity_errors":
                tests = [
                    (
                        "T5: NOT NULL (games.name)",
                        "INSERT INTO games (game_id, name, year_published, min_players, max_players, play_time, min_age) VALUES (999904, NULL, 2026, 2, 4, 60, 12);",
                    ),
                    (
                        "T3: FOREIGN KEY (game_metrics.game_id)",
                        "INSERT INTO game_metrics (game_id, users_rated, rating_average, bgg_rank, complexity_average, owned_users) VALUES (888888, 10, 7.00, 999905, 2.00, 10);",
                    ),
                    (
                        "T7: UNIQUE Alternate Key (bgg_rank = 1)",
                        "UPDATE game_metrics SET bgg_rank = 1 WHERE game_id = 161936;",
                    ),
                    (
                        "T8: CHECK Range (rating_average = 11.5)",
                        "UPDATE game_metrics SET rating_average = 11.5 WHERE game_id = 174430;",
                    ),
                    (
                        "T10: CHECK Player Range (min 6 > max 2)",
                        "UPDATE games SET min_players = 6, max_players = 2 WHERE game_id = 174430;",
                    ),
                ]
                all_caught = True
                for label, sql in tests:
                    try:
                        conn.execute(sql)
                        all_caught = False
                        steps.append({"step": label, "sql": sql, "result": "UNEXPECTED SUCCESS", "status": "fail"})
                    except sqlite3.IntegrityError as exc:
                        steps.append({
                            "step": label,
                            "sql": sql,
                            "result": f"Rejected with IntegrityError: {exc}",
                            "status": "error_caught",
                        })
                after = conn.execute("SELECT COUNT(*) FROM games").fetchone()[0]
                fk = conn.execute("PRAGMA foreign_key_check;").fetchall()
                return {
                    "demo": "integrity_errors",
                    "title": "Demo 4: Consistency — Constraint Enforcement Tests",
                    "acid_property": "Consistency (Valid State Transitions)",
                    "passed": all_caught and after == baseline and not fk,
                    "steps": steps,
                    "final_games_count": after,
                    "fk_violations": len(fk),
                }

            else:
                raise ValueError(f"Unknown demo key: {demo_key}")
        except Exception:
            try:
                conn.execute("ROLLBACK;")
            except sqlite3.Error:
                pass
            raise
        finally:
            conn.close()


# -----------------------------------------------------------------------------
# HTTP Request Handler
# -----------------------------------------------------------------------------
class StudioHandler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, format: str, *args: Any) -> None:
        # Concise request logging
        print(f"[{self.log_date_time_string()}] {self.command} {self.path} -> {args[1] if len(args) > 1 else ''}")

    def _send_cors_headers(self) -> None:
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, PUT, DELETE, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type")

    def send_json(self, payload: Any, status: int = 200) -> None:
        raw = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(raw)))
        self.send_header("Cache-Control", "no-store")
        self._send_cors_headers()
        self.end_headers()
        self.wfile.write(raw)

    def send_error_json(self, message: str, status: int = 400, detail: str | None = None) -> None:
        body: dict[str, Any] = {"error": message}
        if detail:
            body["detail"] = detail
        self.send_json(body, status=status)

    def read_json_body(self) -> dict[str, Any]:
        length = int(self.headers.get("Content-Length", "0"))
        if length <= 0:
            return {}
        if length > 2_000_000:
            raise ValueError("Request body too large.")
        raw = self.rfile.read(length)
        data = json.loads(raw.decode("utf-8"))
        if not isinstance(data, dict):
            raise ValueError("JSON body must be an object.")
        return data

    def do_OPTIONS(self) -> None:
        self.send_response(204)
        self._send_cors_headers()
        self.send_header("Content-Length", "0")
        self.end_headers()

    def do_HEAD(self) -> None:
        path = urllib.parse.urlparse(self.path).path
        if path in ("/", "/index.html"):
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", "0")
            self._send_cors_headers()
            self.end_headers()
            return
        if path == "/api/health":
            self.send_response(200)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", "0")
            self._send_cors_headers()
            self.end_headers()
            return
        self.send_response(404)
        self.send_header("Content-Length", "0")
        self._send_cors_headers()
        self.end_headers()

    def serve_static(self, rel_path: str) -> None:
        if rel_path in ("", "/"):
            rel_path = "index.html"
        else:
            rel_path = rel_path.lstrip("/")
        target = (PUBLIC_DIR / rel_path).resolve()
        if not str(target).startswith(str(PUBLIC_DIR.resolve())) or not target.is_file():
            self.send_error_json("Not found", 404)
            return
        mime, _ = mimetypes.guess_type(str(target))
        if target.suffix == ".js":
            mime = "application/javascript; charset=utf-8"
        elif target.suffix == ".css":
            mime = "text/css; charset=utf-8"
        elif target.suffix == ".html":
            mime = "text/html; charset=utf-8"
        elif not mime:
            mime = "application/octet-stream"
        data = target.read_bytes()
        self.send_response(200)
        self.send_header("Content-Type", mime)
        self.send_header("Content-Length", str(len(data)))
        self._send_cors_headers()
        self.end_headers()
        self.wfile.write(data)

    # -------------------------------------------------------------------------
    # GET Routes
    # -------------------------------------------------------------------------
    def do_GET(self) -> None:
        parsed = urllib.parse.urlparse(self.path)
        path = parsed.path
        qs = urllib.parse.parse_qs(parsed.query)

        try:
            if path == "/api/health":
                conn = get_conn(readonly=True)
                try:
                    fk_on = conn.execute("PRAGMA foreign_keys;").fetchone()[0]
                    integrity = conn.execute("PRAGMA integrity_check;").fetchone()[0]
                    fk_violations = len(conn.execute("PRAGMA foreign_key_check;").fetchall())
                    games_cnt = conn.execute("SELECT COUNT(*) FROM games").fetchone()[0]
                    raw_cnt = conn.execute("SELECT COUNT(*) FROM raw_data").fetchone()[0]
                finally:
                    conn.close()
                self.send_json({
                    "status": "ok",
                    "database": "BoardGames_Final.db",
                    "foreign_keys_enabled": fk_on,
                    "integrity_check": integrity,
                    "fk_violations": fk_violations,
                    "games_count": games_cnt,
                    "raw_rows": raw_cnt,
                    "db_size_bytes": DB_PATH.stat().st_size,
                })
                return

            if path == "/api/stats":
                conn = get_conn(readonly=True)
                try:
                    row = conn.execute(
                        """
                        SELECT
                            (SELECT COUNT(*) FROM games) AS total_games,
                            (SELECT COUNT(*) FROM raw_data) AS raw_rows,
                            (SELECT ROUND(AVG(rating_average), 3) FROM game_metrics) AS avg_rating,
                            (SELECT ROUND(AVG(complexity_average), 3) FROM game_metrics) AS avg_complexity,
                            (SELECT ROUND(AVG(owned_users), 1) FROM game_metrics) AS avg_owned,
                            (SELECT SUM(users_rated) FROM game_metrics) AS total_votes,
                            (SELECT COUNT(*) FROM mechanics) AS total_mechanics,
                            (SELECT COUNT(*) FROM domains) AS total_domains,
                            (SELECT COUNT(*) FROM game_mechanics) AS game_mechanics_links,
                            (SELECT COUNT(*) FROM game_domains) AS game_domains_links,
                            (SELECT COUNT(*) FROM games g WHERE NOT EXISTS (SELECT 1 FROM game_mechanics gm WHERE gm.game_id = g.game_id)) AS no_mechanics_games,
                            (SELECT COUNT(*) FROM games g WHERE NOT EXISTS (SELECT 1 FROM game_domains gd WHERE gd.game_id = g.game_id)) AS no_domains_games,
                            (SELECT COUNT(*) FROM games WHERE year_published IS NULL) AS year_null_games
                        """
                    ).fetchone()
                finally:
                    conn.close()
                self.send_json(dict(row))
                return

            if path == "/api/domains":
                conn = get_conn(readonly=True)
                try:
                    rows = conn.execute(
                        """
                        SELECT d.domain_id, d.domain_name,
                               COUNT(gd.game_id) AS game_count,
                               ROUND(AVG(m.rating_average), 3) AS avg_rating,
                               ROUND(AVG(m.complexity_average), 3) AS avg_complexity,
                               SUM(m.users_rated) AS total_votes,
                               ROUND(AVG(m.owned_users), 1) AS avg_owned
                        FROM domains d
                        LEFT JOIN game_domains gd ON gd.domain_id = d.domain_id
                        LEFT JOIN game_metrics m ON m.game_id = gd.game_id
                        GROUP BY d.domain_id, d.domain_name
                        ORDER BY game_count DESC, d.domain_name ASC
                        """
                    ).fetchall()
                finally:
                    conn.close()
                self.send_json({"items": rows_to_dicts(rows)})
                return

            if path == "/api/mechanics":
                conn = get_conn(readonly=True)
                try:
                    rows = conn.execute(
                        """
                        SELECT m.mechanic_id, m.mechanic_name, COUNT(gm.game_id) AS game_count
                        FROM mechanics m
                        LEFT JOIN game_mechanics gm ON gm.mechanic_id = m.mechanic_id
                        GROUP BY m.mechanic_id, m.mechanic_name
                        ORDER BY m.mechanic_name ASC
                        """
                    ).fetchall()
                finally:
                    conn.close()
                self.send_json({"items": rows_to_dicts(rows)})
                return

            if path == "/api/games":
                self._handle_list_games(qs)
                return

            m_game = re.fullmatch(r"/api/games/(\d+)", path)
            if m_game:
                gid = int(m_game.group(1))
                conn = get_conn(readonly=True)
                try:
                    game = fetch_full_game(conn, gid)
                finally:
                    conn.close()
                if not game:
                    self.send_error_json(f"Game ID {gid} not found.", 404)
                    return
                self.send_json(game)
                return

            if path == "/api/research":
                self.send_json(build_research_payload())
                return

            if path == "/api/sql-lab":
                catalog = [
                    {
                        "id": q["id"],
                        "category": q["category"],
                        "title": q["title"],
                        "owner": q["owner"],
                        "expected_rows": q["expected_rows"],
                        "ra": q["ra"],
                        "purpose": q["purpose"],
                        "sql": q["sql"],
                    }
                    for q in SQL_LAB_QUERIES
                ]
                self.send_json({"items": catalog})
                return

            if path == "/api/schema":
                self._handle_schema()
                return

            if path == "/api/schema/sample":
                tbl = (qs.get("table", [""])[0]).strip()
                if tbl not in SAMPLE_ALLOWLIST:
                    self.send_error_json(f"Table or view '{tbl}' is not allowed.", 400)
                    return
                conn = get_conn(readonly=True)
                try:
                    cur = conn.execute(f'SELECT * FROM "{tbl}" LIMIT 8')
                    cols = [d[0] for d in cur.description]
                    rows = [list(r) for r in cur.fetchall()]
                finally:
                    conn.close()
                self.send_json({"table": tbl, "columns": cols, "rows": rows})
                return

            if not path.startswith("/api/"):
                self.serve_static(path)
                return

            self.send_error_json(f"Unknown endpoint: {path}", 404)
        except Exception as exc:
            self.send_error_json("Internal server error", 500, detail=str(exc))

    def _handle_list_games(self, qs: dict[str, list[str]]) -> None:
        q = (qs.get("q", [""])[0]).strip()
        domain_id = qs.get("domain_id", [""])[0].strip()
        mechanic_id = qs.get("mechanic_id", [""])[0].strip()
        players = qs.get("players", [""])[0].strip()
        min_rating = qs.get("min_rating", [""])[0].strip()
        max_play_time = qs.get("max_play_time", [""])[0].strip()
        year_from = qs.get("year_from", [""])[0].strip()
        year_to = qs.get("year_to", [""])[0].strip()
        custom_only = qs.get("custom_only", [""])[0].strip()
        sort_key = qs.get("sort", ["bgg_rank_asc"])[0].strip()
        order_by = SORT_MAP.get(sort_key, SORT_MAP["bgg_rank_asc"])

        try:
            page = max(1, int(qs.get("page", ["1"])[0]))
            limit = max(1, min(100, int(qs.get("limit", ["25"])[0])))
        except ValueError:
            self.send_error_json("Invalid pagination parameters.", 400)
            return

        where_clauses: list[str] = []
        preview_clauses: list[str] = []
        params: list[Any] = []

        if q:
            if q.isdigit():
                where_clauses.append("(g.game_id = ? OR g.name LIKE ?)")
                preview_clauses.append(f"(g.game_id = {int(q)} OR g.name LIKE '%{q}%')")
                params.extend([int(q), f"%{q}%"])
            else:
                where_clauses.append("g.name LIKE ?")
                safe_q = q.replace("'", "''")
                preview_clauses.append(f"g.name LIKE '%{safe_q}%'")
                params.append(f"%{q}%")

        if domain_id:
            did = int(domain_id)
            where_clauses.append("EXISTS (SELECT 1 FROM game_domains gd WHERE gd.game_id = g.game_id AND gd.domain_id = ?)")
            preview_clauses.append(f"EXISTS (SELECT 1 FROM game_domains gd WHERE gd.game_id = g.game_id AND gd.domain_id = {did})")
            params.append(did)

        if mechanic_id:
            mid = int(mechanic_id)
            where_clauses.append("EXISTS (SELECT 1 FROM game_mechanics gm WHERE gm.game_id = g.game_id AND gm.mechanic_id = ?)")
            preview_clauses.append(f"EXISTS (SELECT 1 FROM game_mechanics gm WHERE gm.game_id = g.game_id AND gm.mechanic_id = {mid})")
            params.append(mid)

        if players:
            pl = int(players)
            where_clauses.append("(g.min_players <= ? AND g.max_players >= ?)")
            preview_clauses.append(f"(g.min_players <= {pl} AND g.max_players >= {pl})")
            params.extend([pl, pl])

        if min_rating:
            mr = float(min_rating)
            where_clauses.append("m.rating_average >= ?")
            preview_clauses.append(f"m.rating_average >= {mr}")
            params.append(mr)

        if max_play_time:
            mt = int(max_play_time)
            where_clauses.append("g.play_time <= ?")
            preview_clauses.append(f"g.play_time <= {mt}")
            params.append(mt)

        if year_from:
            yf = int(year_from)
            where_clauses.append("g.year_published >= ?")
            preview_clauses.append(f"g.year_published >= {yf}")
            params.append(yf)

        if year_to:
            yt = int(year_to)
            where_clauses.append("g.year_published <= ?")
            preview_clauses.append(f"g.year_published <= {yt}")
            params.append(yt)

        if custom_only == "1":
            where_clauses.append("g.game_id >= 400000")
            preview_clauses.append("g.game_id >= 400000")

        where_sql = ("WHERE " + " AND ".join(where_clauses)) if where_clauses else ""
        preview_where = ("WHERE " + " AND ".join(preview_clauses)) if preview_clauses else ""
        offset = (page - 1) * limit

        sql_preview = (
            f"SELECT g.game_id, g.name, g.year_published, g.min_players, g.max_players, "
            f"g.play_time, g.min_age, m.rating_average, m.bgg_rank, m.complexity_average, m.owned_users\n"
            f"FROM games g LEFT JOIN game_metrics m ON m.game_id = g.game_id\n"
            f"{preview_where}\n" if preview_where else
            f"SELECT g.game_id, g.name, g.year_published, g.min_players, g.max_players, "
            f"g.play_time, g.min_age, m.rating_average, m.bgg_rank, m.complexity_average, m.owned_users\n"
            f"FROM games g LEFT JOIN game_metrics m ON m.game_id = g.game_id\n"
        )
        sql_preview += f"ORDER BY {order_by}\nLIMIT {limit} OFFSET {offset};"

        conn = get_conn(readonly=True)
        try:
            t0 = time.perf_counter()
            total = conn.execute(
                f"SELECT COUNT(*) FROM games g LEFT JOIN game_metrics m ON m.game_id = g.game_id {where_sql}",
                params,
            ).fetchone()[0]

            rows = conn.execute(
                f"""
                SELECT
                    g.game_id, g.name, g.year_published, g.min_players, g.max_players,
                    g.play_time, g.min_age,
                    m.users_rated, m.rating_average, m.bgg_rank, m.complexity_average, m.owned_users
                FROM games g
                LEFT JOIN game_metrics m ON m.game_id = g.game_id
                {where_sql}
                ORDER BY {order_by}
                LIMIT ? OFFSET ?
                """,
                params + [limit, offset],
            ).fetchall()

            items = rows_to_dicts(rows)
            if items:
                gids = [it["game_id"] for it in items]
                ph = ",".join("?" for _ in gids)
                dom_map: dict[int, list[dict[str, Any]]] = {gid: [] for gid in gids}
                for dr in conn.execute(
                    f"""
                    SELECT gd.game_id, d.domain_id, d.domain_name
                    FROM game_domains gd
                    JOIN domains d ON d.domain_id = gd.domain_id
                    WHERE gd.game_id IN ({ph})
                    ORDER BY d.domain_name ASC
                    """,
                    gids,
                ).fetchall():
                    dom_map[dr["game_id"]].append({"domain_id": dr["domain_id"], "domain_name": dr["domain_name"]})

                mech_map: dict[int, list[dict[str, Any]]] = {gid: [] for gid in gids}
                for mr in conn.execute(
                    f"""
                    SELECT gm.game_id, mech.mechanic_id, mech.mechanic_name
                    FROM game_mechanics gm
                    JOIN mechanics mech ON mech.mechanic_id = gm.mechanic_id
                    WHERE gm.game_id IN ({ph})
                    ORDER BY mech.mechanic_name ASC
                    """,
                    gids,
                ).fetchall():
                    mech_map[mr["game_id"]].append({"mechanic_id": mr["mechanic_id"], "mechanic_name": mr["mechanic_name"]})

                for it in items:
                    it["domains"] = dom_map[it["game_id"]]
                    it["mechanics"] = mech_map[it["game_id"]]

            elapsed_ms = round((time.perf_counter() - t0) * 1000, 2)
        finally:
            conn.close()

        total_pages = max(1, (total + limit - 1) // limit)
        self.send_json({
            "total": total,
            "page": page,
            "limit": limit,
            "total_pages": total_pages,
            "elapsed_ms": elapsed_ms,
            "sql_preview": sql_preview,
            "items": items,
        })

    def _handle_schema(self) -> None:
        conn = get_conn(readonly=True)
        try:
            integrity = conn.execute("PRAGMA integrity_check;").fetchone()[0]
            fk_violations = [dict(r) for r in conn.execute("PRAGMA foreign_key_check;").fetchall()]
            master_tables = rows_to_dicts(
                conn.execute("SELECT name, sql FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name").fetchall()
            )
            views = rows_to_dicts(
                conn.execute("SELECT name, sql FROM sqlite_master WHERE type='view' ORDER BY name").fetchall()
            )
            indexes = rows_to_dicts(
                conn.execute("SELECT name, tbl_name, sql FROM sqlite_master WHERE type='index' AND sql IS NOT NULL ORDER BY name").fetchall()
            )

            tables_payload = []
            for t in master_tables:
                name = t["name"]
                cnt = conn.execute(f'SELECT COUNT(*) FROM "{name}"').fetchone()[0]
                cols = rows_to_dicts(conn.execute(f'PRAGMA table_info("{name}")').fetchall())
                fks = rows_to_dicts(conn.execute(f'PRAGMA foreign_key_list("{name}")').fetchall())
                doc = SCHEMA_DOCS.get(name, {})
                tables_payload.append({
                    "name": name,
                    "row_count": cnt,
                    "sql": t["sql"],
                    "columns": cols,
                    "foreign_keys": fks,
                    "purpose": doc.get("purpose", ""),
                    "normal_forms": doc.get("normal_forms", ""),
                    "determinants": doc.get("determinants", []),
                    "keys": doc.get("keys", {}),
                    "closures": doc.get("closures", []),
                })
        finally:
            conn.close()

        self.send_json({
            "database": "BoardGames_Final.db",
            "integrity_check": integrity,
            "fk_violations": fk_violations,
            "tables": tables_payload,
            "views": views,
            "indexes": indexes,
            "normalization_steps": NORMALIZATION_STEPS,
            "anomalies": ANOMALIES,
            "bgg_rank_note": (
                "BoardGames_Final.db enforces bgg_rank as UNIQUE NOT NULL with CHECK (bgg_rank > 0) "
                "(constraint uq_metrics_bgg_rank), plus 10 named CHECK constraints across games, game_metrics, "
                "mechanics, and domains (all verified via tests T1–T10)."
            ),
            "comma_audit_note": (
                "The mechanic 'Worker Placement, Different Worker Types' retains an internal comma in 52 games. "
                "38 of those 52 also list standalone 'Worker Placement'. Comma-aware ETL preserves it atomically, "
                "yielding 182 mechanics and 56,748 clean links (vs 56,762 under naive comma splitting)."
            ),
        })

    # -------------------------------------------------------------------------
    # POST / PUT / DELETE Routes
    # -------------------------------------------------------------------------
    def do_POST(self) -> None:
        parsed = urllib.parse.urlparse(self.path)
        path = parsed.path
        try:
            body = self.read_json_body()
            if path == "/api/games":
                self._handle_create_game(body)
                return
            if path == "/api/sql-lab/run":
                self._handle_sql_lab_run(body)
                return
            if path == "/api/acid-demo":
                demo_key = str(body.get("demo", "")).strip()
                res = run_acid_demo(demo_key)
                self.send_json(res)
                return
            self.send_error_json(f"Unknown endpoint: {path}", 404)
        except json.JSONDecodeError:
            self.send_error_json("Invalid JSON payload.", 400)
        except ValueError as exc:
            self.send_error_json(str(exc), 400)
        except sqlite3.IntegrityError as exc:
            self.send_error_json(f"Database integrity violation: {exc}", 409)
        except Exception as exc:
            self.send_error_json("Internal server error", 500, detail=str(exc))

    def do_PUT(self) -> None:
        parsed = urllib.parse.urlparse(self.path)
        m_game = re.fullmatch(r"/api/games/(\d+)", parsed.path)
        if not m_game:
            self.send_error_json(f"Unknown endpoint: {parsed.path}", 404)
            return
        try:
            body = self.read_json_body()
            self._handle_update_game(int(m_game.group(1)), body)
        except json.JSONDecodeError:
            self.send_error_json("Invalid JSON payload.", 400)
        except ValueError as exc:
            self.send_error_json(str(exc), 400)
        except sqlite3.IntegrityError as exc:
            self.send_error_json(f"Database integrity violation: {exc}", 409)
        except Exception as exc:
            self.send_error_json("Internal server error", 500, detail=str(exc))

    def do_DELETE(self) -> None:
        parsed = urllib.parse.urlparse(self.path)
        m_game = re.fullmatch(r"/api/games/(\d+)", parsed.path)
        if not m_game:
            self.send_error_json(f"Unknown endpoint: {parsed.path}", 404)
            return
        gid = int(m_game.group(1))
        with DB_WRITE_LOCK:
            conn = get_conn(readonly=False)
            try:
                conn.execute("BEGIN IMMEDIATE;")
                exists = conn.execute("SELECT 1 FROM games WHERE game_id = ?", (gid,)).fetchone()
                if not exists:
                    conn.execute("ROLLBACK;")
                    self.send_error_json(f"Game ID {gid} not found.", 404)
                    return
                # Child-first delete respecting NO ACTION foreign keys
                d_dom = conn.execute("DELETE FROM game_domains WHERE game_id = ?", (gid,)).rowcount
                d_mech = conn.execute("DELETE FROM game_mechanics WHERE game_id = ?", (gid,)).rowcount
                d_met = conn.execute("DELETE FROM game_metrics WHERE game_id = ?", (gid,)).rowcount
                d_game = conn.execute("DELETE FROM games WHERE game_id = ?", (gid,)).rowcount
                conn.execute("COMMIT;")
                total_after = conn.execute("SELECT COUNT(*) FROM games").fetchone()[0]
                self.send_json({
                    "deleted": True,
                    "game_id": gid,
                    "deleted_counts": {
                        "game_domains": d_dom,
                        "game_mechanics": d_mech,
                        "game_metrics": d_met,
                        "games": d_game,
                    },
                    "total_games": total_after,
                })
            except Exception:
                try:
                    conn.execute("ROLLBACK;")
                except sqlite3.Error:
                    pass
                raise
            finally:
                conn.close()

    def _validate_game_fields(self, body: dict[str, Any], is_create: bool = True) -> dict[str, Any]:
        name = str(body.get("name", "")).strip()
        if is_create or "name" in body:
            if not name:
                raise ValueError("Field 'name' is required and cannot be empty.")

        year_published = parse_opt_int(body.get("year_published"), "year_published", -4000, 2100)
        if year_published == 0:
            raise ValueError("year_published cannot be 0 (negative values represent BCE; leave empty for unknown).")
        min_players = parse_opt_int(body.get("min_players"), "min_players", 1, 100)
        max_players = parse_opt_int(body.get("max_players"), "max_players", 1, 200)
        if min_players is not None and max_players is not None and min_players > max_players:
            raise ValueError("min_players cannot be greater than max_players.")
        play_time = parse_opt_int(body.get("play_time"), "play_time", 1, 100000)
        min_age = parse_opt_int(body.get("min_age"), "min_age", 1, 99)

        users_rated = parse_opt_int(body.get("users_rated"), "users_rated", 0)
        if is_create and users_rated is None:
            users_rated = 0
        rating_average = parse_opt_float(body.get("rating_average"), "rating_average", 1.0, 10.0)
        if is_create and rating_average is None:
            raise ValueError("Field 'rating_average' (1.0–10.0) is required.")
        bgg_rank = parse_opt_int(body.get("bgg_rank"), "bgg_rank", 1)
        complexity_average = parse_opt_float(body.get("complexity_average"), "complexity_average", 1.0, 5.0)
        owned_users = parse_opt_int(body.get("owned_users"), "owned_users", 0)
        if is_create and owned_users is None:
            owned_users = 0

        domain_ids = parse_id_list(body.get("domain_ids"), "domain_ids") if ("domain_ids" in body or is_create) else None
        mechanic_ids = parse_id_list(body.get("mechanic_ids"), "mechanic_ids") if ("mechanic_ids" in body or is_create) else None

        return {
            "name": name,
            "year_published": year_published,
            "min_players": min_players,
            "max_players": max_players,
            "play_time": play_time,
            "min_age": min_age,
            "users_rated": users_rated,
            "rating_average": rating_average,
            "bgg_rank": bgg_rank,
            "complexity_average": complexity_average,
            "owned_users": owned_users,
            "domain_ids": domain_ids,
            "mechanic_ids": mechanic_ids,
        }

    def _handle_create_game(self, body: dict[str, Any]) -> None:
        fields = self._validate_game_fields(body, is_create=True)
        requested_id = parse_opt_int(body.get("game_id"), "game_id", 1)

        with DB_WRITE_LOCK:
            conn = get_conn(readonly=False)
            try:
                conn.execute("BEGIN IMMEDIATE;")
                if requested_id is not None:
                    gid = requested_id
                    if conn.execute("SELECT 1 FROM games WHERE game_id = ?", (gid,)).fetchone():
                        conn.execute("ROLLBACK;")
                        self.send_error_json(f"Game ID {gid} already exists.", 409)
                        return
                else:
                    max_id = conn.execute("SELECT COALESCE(MAX(game_id), 0) FROM games").fetchone()[0]
                    gid = max(int(max_id), 900000) + 1

                if fields["bgg_rank"] is None:
                    max_rank = conn.execute("SELECT COALESCE(MAX(bgg_rank), 0) FROM game_metrics").fetchone()[0]
                    bgg_rank = int(max_rank) + 1
                else:
                    bgg_rank = fields["bgg_rank"]
                    dup_rank = conn.execute("SELECT game_id FROM game_metrics WHERE bgg_rank = ?", (bgg_rank,)).fetchone()
                    if dup_rank:
                        conn.execute("ROLLBACK;")
                        self.send_error_json(
                            f"bgg_rank {bgg_rank} is already assigned to game_id {dup_rank['game_id']} (backend enforces uniqueness pending DDL UNIQUE).",
                            409,
                        )
                        return

                conn.execute(
                    """
                    INSERT INTO games (game_id, name, year_published, min_players, max_players, play_time, min_age)
                    VALUES (?, ?, ?, ?, ?, ?, ?)
                    """,
                    (gid, fields["name"], fields["year_published"], fields["min_players"], fields["max_players"], fields["play_time"], fields["min_age"]),
                )
                conn.execute(
                    """
                    INSERT INTO game_metrics (game_id, users_rated, rating_average, bgg_rank, complexity_average, owned_users)
                    VALUES (?, ?, ?, ?, ?, ?)
                    """,
                    (gid, fields["users_rated"], fields["rating_average"], bgg_rank, fields["complexity_average"], fields["owned_users"]),
                )
                for did in (fields["domain_ids"] or []):
                    conn.execute("INSERT INTO game_domains (game_id, domain_id) VALUES (?, ?)", (gid, did))
                for mid in (fields["mechanic_ids"] or []):
                    conn.execute("INSERT INTO game_mechanics (game_id, mechanic_id) VALUES (?, ?)", (gid, mid))
                conn.execute("COMMIT;")

                created = fetch_full_game(conn, gid)
                self.send_json(created, status=201)
            except Exception:
                try:
                    conn.execute("ROLLBACK;")
                except sqlite3.Error:
                    pass
                raise
            finally:
                conn.close()

    def _handle_update_game(self, gid: int, body: dict[str, Any]) -> None:
        fields = self._validate_game_fields(body, is_create=False)
        with DB_WRITE_LOCK:
            conn = get_conn(readonly=False)
            try:
                conn.execute("BEGIN IMMEDIATE;")
                current = fetch_full_game(conn, gid)
                if not current:
                    conn.execute("ROLLBACK;")
                    self.send_error_json(f"Game ID {gid} not found.", 404)
                    return

                new_bgg_rank = fields["bgg_rank"] if "bgg_rank" in body else current["bgg_rank"]
                if new_bgg_rank is not None:
                    dup_rank = conn.execute(
                        "SELECT game_id FROM game_metrics WHERE bgg_rank = ? AND game_id != ?",
                        (new_bgg_rank, gid),
                    ).fetchone()
                    if dup_rank:
                        conn.execute("ROLLBACK;")
                        self.send_error_json(
                            f"bgg_rank {new_bgg_rank} is already assigned to game_id {dup_rank['game_id']}.",
                            409,
                        )
                        return

                new_min_p = fields["min_players"] if "min_players" in body else current["min_players"]
                new_max_p = fields["max_players"] if "max_players" in body else current["max_players"]
                if new_min_p is not None and new_max_p is not None and new_min_p > new_max_p:
                    conn.execute("ROLLBACK;")
                    self.send_error_json("min_players cannot be greater than max_players.", 400)
                    return

                conn.execute(
                    """
                    UPDATE games
                    SET name = ?, year_published = ?, min_players = ?, max_players = ?, play_time = ?, min_age = ?
                    WHERE game_id = ?
                    """,
                    (
                        fields["name"] if "name" in body else current["name"],
                        fields["year_published"] if "year_published" in body else current["year_published"],
                        new_min_p,
                        new_max_p,
                        fields["play_time"] if "play_time" in body else current["play_time"],
                        fields["min_age"] if "min_age" in body else current["min_age"],
                        gid,
                    ),
                )
                conn.execute(
                    """
                    UPDATE game_metrics
                    SET users_rated = ?, rating_average = ?, bgg_rank = ?, complexity_average = ?, owned_users = ?
                    WHERE game_id = ?
                    """,
                    (
                        fields["users_rated"] if "users_rated" in body else current["users_rated"],
                        fields["rating_average"] if "rating_average" in body else current["rating_average"],
                        new_bgg_rank,
                        fields["complexity_average"] if "complexity_average" in body else current["complexity_average"],
                        fields["owned_users"] if "owned_users" in body else current["owned_users"],
                        gid,
                    ),
                )
                if fields["domain_ids"] is not None:
                    conn.execute("DELETE FROM game_domains WHERE game_id = ?", (gid,))
                    for did in fields["domain_ids"]:
                        conn.execute("INSERT INTO game_domains (game_id, domain_id) VALUES (?, ?)", (gid, did))
                if fields["mechanic_ids"] is not None:
                    conn.execute("DELETE FROM game_mechanics WHERE game_id = ?", (gid,))
                    for mid in fields["mechanic_ids"]:
                        conn.execute("INSERT INTO game_mechanics (game_id, mechanic_id) VALUES (?, ?)", (gid, mid))
                conn.execute("COMMIT;")

                updated = fetch_full_game(conn, gid)
                self.send_json(updated, status=200)
            except Exception:
                try:
                    conn.execute("ROLLBACK;")
                except sqlite3.Error:
                    pass
                raise
            finally:
                conn.close()

    def _handle_sql_lab_run(self, body: dict[str, Any]) -> None:
        query_id = str(body.get("query_id", "")).strip()
        custom_sql = body.get("custom_sql")
        if query_id:
            item = SQL_LAB_MAP.get(query_id)
            if not item:
                self.send_error_json(f"Unknown query_id: {query_id}", 404)
                return
            sql = item["sql"].strip().rstrip(";")
            res = run_readonly_query(sql, max_rows=100, timeout_sec=15.0)
            res["query_id"] = query_id
            res["title"] = item["title"]
            res["expected_rows"] = item["expected_rows"]
            self.send_json(res)
            return

        if custom_sql is not None:
            ok, cleaned_or_err = validate_readonly_sql(str(custom_sql))
            if not ok:
                self.send_error_json(cleaned_or_err, 400)
                return
            try:
                res = run_readonly_query(cleaned_or_err, max_rows=100, timeout_sec=15.0)
                self.send_json(res)
            except sqlite3.OperationalError as exc:
                self.send_error_json(f"SQLite error: {exc}", 400)
            return

        self.send_error_json("Provide either 'query_id' or 'custom_sql'.", 400)


def main() -> None:
    default_host = os.environ.get(
        "HOST",
        "0.0.0.0" if (os.environ.get("RENDER") or os.environ.get("PORT")) else "127.0.0.1",
    )
    default_port = int(os.environ.get("PORT", "8000"))

    parser = argparse.ArgumentParser(description="INF 202 BoardGames DB Studio Server")
    parser.add_argument("--host", default=default_host, help=f"Bind host (default: {default_host})")
    parser.add_argument("--port", type=int, default=default_port, help=f"Bind port (default: {default_port})")
    args = parser.parse_args()

    if not DB_PATH.exists():
        raise FileNotFoundError(f"Database not found at {DB_PATH}")

    server = ThreadingHTTPServer((args.host, args.port), StudioHandler)
    print(f"INF 202 BoardGames DB Studio running at http://{args.host}:{args.port}", flush=True)
    print(f"Database: {DB_PATH} ({DB_PATH.stat().st_size:,} bytes)", flush=True)
    print("Press Ctrl+C to stop.", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nShutting down...")
        server.server_close()


if __name__ == "__main__":
    main()
