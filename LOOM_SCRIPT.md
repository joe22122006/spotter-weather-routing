# Loom walkthrough (aim for 7 minutes)

1. **The problem (0:00–0:30)** — Pick the safest truck route using the forecast at the time the truck reaches each point, not the weather now.
2. **Demo (0:30–3:00)** — Enter Chicago → Dallas, departure tomorrow morning, 42,000 lb, 25 mi. Point out: 3 routes, the recommendation and its reason, the risk bar on each card, hovering a checkpoint (ETA, wind, rain, snow, which factor set the level). Switch to 10 mi, then 50 mi.
3. **Load rules (3:00–3:40)** — Re-plan with 25,000 lb and show Severe miles drop where wind is 35–44 mph.
4. **Heatmap (3:40–4:40)** — Press play. The heat moves hour by hour and the A/B/C trucks move along their routes, pausing at rest stops.
5. **Code tour (4:40–6:30)** — `risk.py` (table + load rules), `planner.py` (checkpoints, ETAs with truck speed cap and HOS, ranking order), `routing.py` (detours to reach 3 routes), `weather.py` (batched, cached, grid snapping), `heatLayer.js` (canvas layer, only values change on the slider). Mention 70+ tests with mocked APIs and CI.
6. **Trade-offs (6:30–7:00)** — Car routing profile, free API limits, Unknown for beyond-forecast miles. Thank them.
