#!/usr/bin/env bash
set -euo pipefail

cd "$(dirname "$0")/.."

if [[ $# -eq 0 ]]; then
  echo "Usage:"
  echo "  ./scripts/generate-sim.sh curl.txt"
  echo "  ./scripts/generate-sim.sh -- \"curl ...\""
  exit 1
fi

curl_file=""
tmpfile=""

cleanup() {
  if [[ -n "${tmpfile}" && -f "${tmpfile}" ]]; then
    rm -f "${tmpfile}"
  fi
}
trap cleanup EXIT

if [[ "$1" == "--" ]]; then
  shift
  tmpfile="$(mktemp)"
  printf "%s " "$@" > "${tmpfile}"
  curl_file="${tmpfile}"
elif [[ -f "$1" ]]; then
  curl_file="$1"
else
  tmpfile="$(mktemp)"
  printf "%s " "$@" > "${tmpfile}"
  curl_file="${tmpfile}"
fi

mvn -q -DskipTests exec:java \
  -Dexec.mainClass=com.example.loadtest.curl.Curl2Gatling \
  -Dexec.args="--curlFile ${curl_file} --out src/test/java/simulations/CurlSimulation.java --package simulations --className CurlSimulation"

echo "Generated: src/test/java/simulations/CurlSimulation.java"

