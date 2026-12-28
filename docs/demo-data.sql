-- Made-up data for trying the dashboard without a Garmin account, and for its screenshots.
-- The tables must exist first (the sync creates them on its first round):
--   docker compose exec -T db psql -U garmin -d garmin < docs/demo-data.sql
-- It is deterministic and relative to today, so the dashboard's default "last year" is filled.
SELECT setseed(0.42);

TRUNCATE activities, daily_steps, sleep, weight;

INSERT INTO activities (id, started, started_local, type, name, distance_m, duration_s, moving_s, avg_hr, max_hr,
                        avg_speed_ms, elevation_gain_m, elevation_loss_m, calories, cadence_spm, stride_cm,
                        aerobic_te, vo2max, raw)
SELECT row_number() OVER (ORDER BY d), (d + make_interval(hours => h, mins => m)) AT TIME ZONE 'Europe/Amsterdam',
       d + make_interval(hours => h, mins => m), type, name, km * 1000, duration, duration * 0.97, hr, hr + 12 + random() * 14,
       speed, gain, gain * (0.95 + random() * 0.1), km * per_km, cadence, speed * 6000 / NULLIF(cadence, 0),
       2 + random() * 2.5, CASE WHEN type = 'running' AND random() < 0.7 THEN 44 + 4 * p + random() * 1.5 END, '{}'::jsonb
FROM (
  SELECT d, p, kind, 6 + floor(random() * 12)::int AS h, floor(random() * 60)::int AS m,
         CASE kind WHEN 'long' THEN 'running' ELSE kind END AS type,
         CASE kind WHEN 'running' THEN 'Morning run' WHEN 'long' THEN 'Long run' WHEN 'walking' THEN 'Walk'
                   WHEN 'cycling' THEN 'Ride' ELSE 'Strength' END AS name,
         km, speed
  FROM (
    SELECT d, p, kind,
           CASE kind WHEN 'running' THEN 5 + random() * 7 WHEN 'long' THEN 14 + random() * 8
                     WHEN 'walking' THEN 3 + random() * 3 WHEN 'cycling' THEN 20 + random() * 20 ELSE 0 END AS km,
           CASE kind WHEN 'running' THEN 2.8 + 0.45 * p + (random() - 0.5) * 0.3
                     WHEN 'long' THEN 2.6 + 0.4 * p + (random() - 0.5) * 0.2
                     WHEN 'walking' THEN 1.4 + (random() - 0.5) * 0.2 WHEN 'cycling' THEN 6.5 + (random() - 0.5)
                     ELSE NULL END AS speed
    FROM (
      SELECT d::date AS d, (d::date - (current_date - 1100)) / 1100.0 AS p,
             CASE WHEN extract(dow FROM d) IN (2, 4, 6) AND random() < 0.85 THEN 'running'
                  WHEN extract(dow FROM d) = 0 AND random() < 0.5 THEN 'long'
                  WHEN extract(dow FROM d) = 1 AND random() < 0.25 THEN 'walking'
                  WHEN extract(dow FROM d) = 5 AND random() < 0.2 THEN 'cycling'
                  WHEN extract(dow FROM d) = 3 AND random() < 0.3 THEN 'strength_training' END AS kind
      FROM generate_series(current_date - 1100, current_date, '1 day') d
    ) planned
    WHERE kind IS NOT NULL
  ) base
) a
CROSS JOIN LATERAL (
  SELECT CASE WHEN type = 'strength_training' THEN 2400 + random() * 1200 ELSE km * 1000 / speed END AS duration,
         CASE type WHEN 'running' THEN 132 + 20 * (speed - 2.8) + random() * 10 WHEN 'walking' THEN 105 + random() * 15
                   WHEN 'cycling' THEN 125 + random() * 20 ELSE 105 + random() * 20 END AS hr,
         CASE type WHEN 'running' THEN km * (5 + random() * 10) WHEN 'walking' THEN km * 6 WHEN 'cycling' THEN km * 8
                   ELSE 0 END AS gain,
         CASE type WHEN 'running' THEN 62 WHEN 'walking' THEN 48 WHEN 'cycling' THEN 28 ELSE 150 END AS per_km,
         CASE WHEN type = 'running' THEN 160 + 10 * (speed - 2.8) + random() * 6 END AS cadence
) x;

INSERT INTO sleep (day, sleep_s, deep_s, light_s, rem_s, awake_s, nap_s, fell_asleep, woke_up, avg_respiration)
SELECT day, deep + light + rem, deep, light, rem, awake, 0, fell, fell + make_interval(secs => deep + light + rem + awake),
       12 + random() * 3
FROM (
  SELECT day, total, (total * (0.15 + random() * 0.06))::int AS deep, (total * (0.2 + random() * 0.06))::int AS rem,
         (total * 0.03)::int AS awake, total - (total * 0.38)::int - (total * 0.03)::int AS light,
         ((day - 1) + time '22:30' + make_interval(mins => floor(random() * 90)::int)) AT TIME ZONE 'Europe/Amsterdam' AS fell
  FROM (SELECT d::date AS day, (6.4 + random() * 2 + CASE WHEN extract(dow FROM d) IN (5, 6) THEN 0.5 ELSE 0 END) * 3600 AS total
        FROM generate_series(current_date - 730, current_date, '1 day') d) t
) s;

INSERT INTO daily_steps (day, steps, distance_m, step_goal)
SELECT d::date, steps, steps * 0.75, 10000
FROM (SELECT d, (5500 + random() * 7500)::int AS steps FROM generate_series(current_date - 730, current_date, '1 day') d) s;

INSERT INTO weight (day, weight_kg)
SELECT d::date, round((82 - 3 * (d::date - (current_date - 730)) / 730.0 + (random() - 0.5))::numeric, 1)
FROM generate_series(current_date - 730, current_date, '12 days') d;
