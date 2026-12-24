# First humans

Two experiments. **`free/`** is the autonomous one: sixteen agents, no turns, rules, events, names or personalities; they talk and act freely and the world only relays and records (`live.py`, `PROMPT.md`, raw record in `run/world.json`, notes and full conversation in `index.html`). Start another with `FH_RUN=<dir> FH_MINUTES=12` and one agent per body, all at once. The notes in `free/index.html` describe the recorded run only.

The rest of this folder is the earlier, structured experiment:

Ten independent AI agents, each with a private mind, a temperament and eight emotions, live 14 moons as the first humans. `world.py` is a neutral engine: it resolves simultaneous choices into hunger, cold, gifts, theft, injury, birth and death. Agents talk and act only through it.

- `AGENT_PROMPT.md`: the refined prompt every agent received (plus a name and a one-line temperament)
- `world.py`: the engine; `smoke_test.py` plays 60 random runs against it
- `build_page.py` + `page.template.html`: turn a run into a replay page
- `runs/run-1/`: full log (`state.json`) and replay (`index.html`)

New run: `export FH_RUN=runs/run-2; python3 world.py init`, then start one agent per person **at the same time** with the prompt. The findings text in the page template describes run 1 and must be rewritten for another run.

## Known limits

- Run 1 was played on an engine that filed objects by the first matching keyword, so Dov's wall "of sharp sticks" counted as a spear, not a shelter. Replaying the recorded choices on the fixed engine leaves Iri alive after moon 11. The run is kept as it happened.
- Everyone acts at once, so words spoken in a moon can only be answered in the next.
- Lightning, cat attacks, birth, sickness, smoke and seasons are scheduled in the engine.
- One run by language models is a story, not evidence about prehistory.
