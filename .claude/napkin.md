# Napkin — الموسوعة الحية

## Dose workflow (highest priority)
1. Check `data/index.json` → `doses` list; skip if last dose < 4h old. `data/topics.json` is `{note, covered:[{date,field,region,topic}]}`.
2. Fastest reliable pattern: one research+writing subagent per topic in parallel, each writes its article + a section JSON to scratchpad; then assemble dose/index/topics with a script.
3. Reverse `related` links: script that appends new id to each old article listed in the new article's `related` and bumps `reviewed` — touch nothing else.
4. `cd scripts && python3 validate.py && python3 build.py` must be 0 errors; `_site/` is not committed.

## Content pitfalls
1. Subagents sometimes add unsourced inferences (e.g. causal claims); grep for them before commit.
2. Some sites (shamela, unesco.org, time.com) can be blocked in fetch; use dorar.net, sunnah.com, OpenITI raw text instead.
3. Word count: use Python split, `wc -w` miscounts Arabic.
