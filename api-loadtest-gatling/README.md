# API load testing with Gatling (Java DSL)

This project generates a Gatling Java Simulation from a `curl` command and runs it as a load test.

## Prereqs

- Java 17+
- Maven 3.9+

## 1) Put your curl in a file

Create `curl.txt`:

```bash
cd api-loadtest-gatling
cat > curl.txt <<'CURL'
curl -X GET "https://httpbin.org/get?hello=world" -H "Accept: application/json"
CURL
```

## 2) Generate a Gatling Simulation from curl

```bash
./scripts/generate-sim.sh curl.txt
```

This writes `src/test/java/simulations/CurlSimulation.java`.

## 3) Run the load test

```bash
./scripts/run.sh \
  -DusersPerSec=5 \
  -DrampSeconds=10 \
  -DdurationSeconds=60
```

Reports are generated under `target/gatling/`.

## Notes / supported curl flags

Supported (common) flags:

- URL as the last argument (or `--url`)
- `-X/--request` (method)
- `-H/--header` (headers)
- `-d/--data/--data-raw/--data-binary/--data-urlencode` (body)
- `-u/--user` (basic auth)
- `-b/--cookie` (cookies)
- `-G` (treat `-d` data as query string)

Not currently supported: multipart form uploads (`-F/--form`), `--resolve`, client certs, and advanced curl features.

