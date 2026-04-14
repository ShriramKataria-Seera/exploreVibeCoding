# exploreVibeCoding

## Addition game

Open `addition-game/index.html` to play.

For best results (especially on iPad/iPhone), run a tiny local server:

```bash
cd addition-game
python3 -m http.server 8000
```

Then visit `http://localhost:8000`.

## Todo list

Open `todo-list/index.html` to use the todo app.

For best results, run a tiny local server:

```bash
cd todo-list
python3 -m http.server 8000
```

Then visit `http://localhost:8000`.

## API security tester (curl input)

Run:

```bash
cd api-sec-tester
python3 server.py
```

Then open `http://127.0.0.1:8787` in Chrome.

## API load tester (Gatling, curl input)

Generate a Gatling Java Simulation from a `curl` command and run a load test:

```bash
cd api-loadtest-gatling
./scripts/generate-sim.sh curl.txt
./scripts/run.sh -DusersPerSec=5 -DrampSeconds=10 -DdurationSeconds=60
```
