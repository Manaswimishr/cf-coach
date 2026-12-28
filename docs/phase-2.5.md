# Phase 2.5: how the dashboard works

## In one paragraph

The page remembers the last handle in the browser and loads it when you come back. Two new endpoints
calculate activity (days and streaks) and breakdowns (difficulty and verdicts) from the submissions
that we already store. Nothing new is saved in the database.

## Step by step

1. `App.tsx` reads the remembered handle. If there is one, it loads that profile immediately.
2. After `/summary`, the page asks for the other four parts at the same time. For `/activity` it adds
   the browser's time zone, for example `Asia/Calcutta`.
3. `count_by_local_day` converts each submission time to that zone and counts per date.
4. `find_streaks` walks through the dates and counts days in a row.
5. `/breakdown` uses `summarize_problems` from Phase 2, so twins and repeated solutions count once.
6. The handle is saved only after everything loaded, in its official spelling.

## The important files

| File | Job |
|---|---|
| `backend/app/services/activity.py` | days, streaks and the start of the heatmap |
| `backend/app/api/profile.py` | the endpoints `/activity` and `/breakdown` |
| `frontend/src/rememberedHandle.ts` | save, load and clear the handle |
| `frontend/src/ActivityCard.tsx` | heatmap and streaks |
| `frontend/src/DifficultyChart.tsx`, `Verdicts.tsx` | the two breakdowns |

## Streaks with an example

Today is the 10th. There were submissions on the 3rd, 4th, 5th, 8th and 9th.

- Longest streak: 3 days (3rd to 5th).
- Current streak: 2 days (8th and 9th). Nothing yet today, but the day is not over.
- If the 9th were empty too, the current streak would be 0.

## Interview questions

**1. Why does the heatmap need the viewer's time zone?**
The database stores moments in UTC. The date of a moment depends on where you are: 20:00 UTC on
Monday is already 01:30 on Tuesday in India. With UTC dates, late-night practice would appear on the
wrong day and could break a streak that is real for the user.

**2. Why send a zone name such as Asia/Kolkata instead of an offset such as +5:30?**
An offset is only right for one moment. New York is UTC-5 in winter and UTC-4 in summer. The heatmap
covers a year, so the backend needs the zone's rules to use the right offset for each submission.

**3. How do you find the longest streak, and how fast is it?**
Remove duplicate days with a set, sort them, and walk through once. If a day is exactly one after the
previous one, the length grows; otherwise it starts again at 1. Sorting costs O(n log n) for n active
days, and the walk O(n).

**4. How do you stop an old answer from replacing a newer one?**
Every search gets a number. When an answer arrives, the page compares its number with the latest one
and ignores it if they differ. Pressing "Forget" also increases the number, so a slow answer cannot
bring the forgotten handle back.

**5. Is it safe to keep the handle in localStorage?**
Yes, because a handle is public. Every script on the page can read localStorage, so secrets such as
login tokens should not be there. That matters for Phase 5.5.
